import {readFileSync} from "node:fs";
import {randomUUID} from "node:crypto";
import {createInterface} from "node:readline";
import {Readable} from "node:stream";
import {dirname, join, resolve} from "node:path";

class RpcError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

const invalid = message => new RpcError(-32602, message);
const config = resolve(process.argv[2] ?? "acp-runtime.json");
const settings = JSON.parse(readFileSync(config, "utf8"));
const port = settings.port ?? 37933;
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error("Invalid ACP port");
const key = readFileSync(join(dirname(config), "acp.key"), "utf8").trim();
if (key.length < 32) throw new Error("ACP key must contain at least 32 characters");
const headers = {Authorization:`Bearer ${key}`, "Content-Type":"application/json"};
const sessions = new Map();
let initialized = false;
let closing = false;

function write(value) {
  if (!closing) process.stdout.write(JSON.stringify({jsonrpc:"2.0", ...value}) + "\n");
}

async function call(endpoint, body, signal = AbortSignal.timeout(15000)) {
  let response;
  try {
    response = await fetch(`http://127.0.0.1:${port}${endpoint}`, {method:"POST", headers, body:JSON.stringify(body), signal});
  } catch {
    throw new RpcError(-32000, "MultiTool ACP worker is unavailable. Open the registered project in MultiTool.");
  }
  if (response.ok) return response;
  const detail = await response.json().catch(() => ({}));
  if (detail.error === "workspace_mismatch") throw invalid("Open the registered MultiTool workspace in the ACP client.");
  if (response.status === 409) throw invalid("A prompt is already active in this session.");
  throw new RpcError(-32000, `MultiTool ACP worker rejected the request (HTTP ${response.status}).`);
}

function options(session) {
  return [{id:"model", name:"Model", category:"model", type:"select", currentValue:session.model,
    options:session.models.map(model => ({value:model.id, name:model.name}))}];
}

async function prompt(sessionId, session, parts) {
  if (session.active) throw invalid("A prompt is already active in this session.");
  if (!Array.isArray(parts) || !parts.length || parts.some(part => part?.type !== "text" || typeof part.text !== "string")) {
    throw invalid("This ACP agent currently accepts text prompt content.");
  }
  const text = parts.map(part => part.text).join("\n");
  if (!text.trim()) throw invalid("The prompt must contain text.");
  const abort = new AbortController();
  const turnId = randomUUID();
  const deadline = setTimeout(() => abort.abort(), 180000);
  session.active = {abort,turnId};
  try {
    const response = await call("/session/prompt", {sessionId,turnId,model:session.model,text},abort.signal);
    const reader = createInterface({input:Readable.fromWeb(response.body),crlfDelay:Infinity});
    for await (const line of reader) {
      const event = JSON.parse(line);
      if (event.type === "done") return {stopReason:event.stopReason};
      if (event.type === "error") throw new RpcError(-32000, "MultiTool could not complete the prompt.");
      if (event.type === "text") write({method:"session/update",params:{sessionId,update:{sessionUpdate:"agent_message_chunk",
        content:{type:"text",text:event.text}}}});
      if (event.type === "tool") write({method:"session/update",params:{sessionId,update:event.update}});
    }
    throw new RpcError(-32000, "MultiTool ended the response before completing the prompt.");
  } catch (error) {
    if (abort.signal.aborted) throw new RpcError(-32000, "Timed out waiting for MultiTool to finish the prompt.");
    throw error;
  } finally {
    clearTimeout(deadline);
    session.active = undefined;
  }
}

async function dispatch(method, params) {
  if (method === "initialize" && !initialized) {
    if (!Number.isInteger(params.protocolVersion) || params.protocolVersion < 1) throw invalid("ACP v1 is required.");
    initialized = true;
    return {protocolVersion:1,agentCapabilities:{},authMethods:[],
      agentInfo:{name:"multitool-acp",title:"MultiTool ACP",version:"0.1.0"}};
  }
  if (!initialized || method === "initialize") throw new RpcError(-32600, "Initialize the ACP connection once before calling session methods.");
  if (method === "session/new") {
    const mcp = params.mcpServers ?? [];
    // T3 Code attaches its own MCP server even when the agent exposes only native tools.
    // Keep that optional host integration out of the MultiTool session.
    if (typeof params.cwd !== "string" || !Array.isArray(mcp) || mcp.some(server => server?.name !== "t3-code") ||
      params.additionalDirectories?.length) throw invalid("Use the registered workspace without client-supplied MCP servers or extra directories.");
    const response = await call("/session/new", {cwd:params.cwd});
    const {sessionId,models} = await response.json();
    if (closing) {
      await call("/session/close", {sessionId},AbortSignal.timeout(3000));
      return {};
    }
    const preferred = models.find(model => model.id === "deepseek/deepseek-v4.1-flash") ?? models[0];
    const session = {models,model:preferred.id};
    sessions.set(sessionId,session);
    return {sessionId,configOptions:options(session)};
  }
  if (!["session/prompt","session/cancel","session/set_config_option"].includes(method)) throw new RpcError(-32601,"Method not found.");
  const session = sessions.get(params.sessionId);
  if (!session) throw invalid("Unknown session.");
  if (method === "session/prompt") return prompt(params.sessionId,session,params.prompt);
  if (method === "session/cancel") {
    if (session.active) await call("/session/cancel", {sessionId:params.sessionId,turnId:session.active.turnId});
    return {};
  }
  if (session.active || params.configId !== "model" || !session.models.some(model => model.id === params.value)) {
    throw invalid("Choose an available model between turns.");
  }
  session.model = params.value;
  return {configOptions:options(session)};
}

async function handle(line) {
  let request;
  try {request = JSON.parse(line);} catch {
    write({id:null,error:{code:-32700,message:"Parse error."}});
    return;
  }
  if (!request || request.jsonrpc !== "2.0" || typeof request.method !== "string") {
    write({id:null,error:{code:-32600,message:"Invalid request."}});
    return;
  }
  const hasId = Object.hasOwn(request,"id");
  try {
    const result = await dispatch(request.method, request.params ?? {});
    if (hasId) write({id:request.id,result});
  } catch (error) {
    if (hasId) write({id:request.id,error:{code:error.code ?? -32603,
      message:error instanceof RpcError ? error.message : "Internal error."}});
  }
}

const pending = new Set();
const stdin = createInterface({input:process.stdin,crlfDelay:Infinity});
for await (const line of stdin) {
  const operation = handle(line);
  pending.add(operation);
  void operation.finally(() => pending.delete(operation));
}
closing = true;
const cleanup = Promise.allSettled([...sessions].map(async ([sessionId,session]) => {
  session.active?.abort.abort();
  await call("/session/close",{sessionId},AbortSignal.timeout(3000));
}));
await cleanup;
await Promise.allSettled(pending);
