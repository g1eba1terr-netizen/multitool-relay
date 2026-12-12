import {timingSafeEqual, randomUUID} from "node:crypto";
import {createServer} from "node:http";
import {existsSync, readFileSync, realpathSync} from "node:fs";
import {isAbsolute, join} from "node:path";
import {fileURLToPath} from "node:url";
import {streamText, visibleText} from "./engine.mjs";

const folder = fileURLToPath(new URL(".", import.meta.url));
const scope = Symbol.for(`multitool-acp:${folder.toLowerCase()}`);
const config = join(folder, "acp-runtime.json");
const maximumBody = 1024 * 1024;
const localAddress = "127.0.0.1";

function canonical(directory) {
  const real = realpathSync(directory);
  return process.platform === "win32" ? real.toLowerCase() : real;
}

function send(response, status, body) {
  response.writeHead(status, {"Content-Type":"application/json"});
  response.end(JSON.stringify(body));
}

async function readBody(request) {
  const length = Number(request.headers["content-length"]);
  if (!Number.isInteger(length) || length < 2 || length > maximumBody) return;
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  const value = JSON.parse(Buffer.concat(chunks).toString("utf8"));
  if (value && typeof value === "object" && !Array.isArray(value)) return value;
}

const configuredModel = /^(?:deepseek-v4(?:\.1)?-flash|GigaChat-4(?:-(?:Reasoning|MoA))?|GigaChat-3\.5-(?:Ultra-Reasoning|432B-A28B))$/i;

export const MultiToolAcp = async ctx => {
  if (!existsSync(config)) return {};
  const settings = JSON.parse(readFileSync(config, "utf8"));
  if (!isAbsolute(settings.workspace)) throw new Error("ACP workspace must be absolute");
  const directory = realpathSync(settings.workspace);
  if (!ctx.directory || canonical(ctx.directory) !== canonical(directory)) return {};
  const subscribers = globalThis[scope]?.subscribers ?? new Map();
  const hook = {event: async ({event}) => {
    const properties = event?.properties ?? event?.data;
    const sid = properties?.sessionID ?? properties?.sessionId ?? properties?.part?.sessionID ?? properties?.info?.sessionID;
    subscribers.get(sid)?.(event);
  }};
  if (globalThis[scope]) return hook;
  const port = settings.port ?? 37933;
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error("Invalid ACP port");
  const secret = readFileSync(join(folder, "acp.key"), "utf8").trim();
  if (secret.length < 32) throw new Error("ACP key must contain at least 32 characters");
  const expected = Buffer.from(`Bearer ${secret}`);
  const query = {directory};
  const readOnly = settings.readOnly === true;
  const permission = [{permission:"*",pattern:"*",action:"deny"}];
  if (readOnly) {
    for (const path of new Set([directory,directory.replaceAll("\\","/")])) {
      permission.push({permission:"read",pattern:path,action:"allow"});
      permission.push({permission:"read",pattern:`${path}${path.includes("\\") ? "\\" : "/"}*`,action:"allow"});
    }
  }
  const sessions = new Map();
  const watch = (id, receive) => {
    subscribers.set(id, receive);
    return () => subscribers.delete(id);
  };
  const abort = async session => {
    if (session.active && !session.active.cancelled) {
      session.active.cancelled = true;
      await ctx.client.session.abort?.({path:{id:session.id}, query});
    }
  };

  async function route(request, response) {
    const header = Buffer.from(request.headers.authorization ?? "");
    if (header.length !== expected.length || !timingSafeEqual(header, expected)) return send(response, 401, {error:"unauthorized"});
    if (request.method !== "POST") return send(response, 404, {error:"unknown_route"});
    let body;
    try {body = await readBody(request);} catch {return send(response, 400, {error:"invalid_json"});}
    if (!body) return send(response, 400, {error:"invalid_request"});
    if (request.url === "/session/new") {
      try {
        if (typeof body.cwd !== "string" || canonical(body.cwd) !== canonical(directory)) return send(response, 400, {error:"workspace_mismatch"});
      } catch {return send(response, 400, {error:"workspace_mismatch"});}
      const catalog = (await ctx.client.provider.list({query})).data;
      const models = (catalog?.all ?? []).filter(provider => ["deepseek","gigachat"].includes(provider.id) &&
        catalog.connected?.includes(provider.id)).flatMap(provider => Object.entries(provider.models ?? {})
        .filter(([id]) => configuredModel.test(id)).map(([id,model]) => ({id:`${provider.id}/${id}`, name:model.name || id,
          providerID:provider.id, modelID:id})));
      if (!models.length) return send(response, 503, {error:"no_multitool_models"});
      const created = await ctx.client.session.create({query,body:{title:"MultiTool ACP",permission}});
      if (!created.data?.id || created.error) return send(response, 502, {error:"session_create_failed"});
      const sessionId = randomUUID();
      sessions.set(sessionId, {id:created.data.id, models});
      return send(response, 200, {sessionId, models:models.map(({id,name}) => ({id,name}))});
    }
    const session = sessions.get(body.sessionId);
    if (!session) return send(response, 404, {error:"unknown_session"});
    if (request.url === "/session/cancel") {
      if (typeof body.turnId !== "string") return send(response, 400, {error:"invalid_turn"});
      if (session.active?.id === body.turnId) await abort(session);
      else if (!session.active && session.lastTurn !== body.turnId) session.earlyCancel = body.turnId;
      return send(response, 200, {});
    }
    if (request.url === "/session/close") {
      sessions.delete(body.sessionId);
      await abort(session);
      return send(response, 200, {});
    }
    if (request.url !== "/session/prompt") return send(response, 404, {error:"unknown_route"});
    if (session.active) return send(response, 409, {error:"turn_in_progress"});
    const model = session.models.find(item => item.id === body.model);
    if (!model || typeof body.turnId !== "string" || typeof body.text !== "string" || !body.text.trim()) {
      return send(response, 400, {error:"invalid_prompt"});
    }

    const turn = {id:body.turnId,cancelled:session.earlyCancel === body.turnId};
    session.earlyCancel = undefined;
    session.active = turn;
    const push = event => {
      if (!response.destroyed && !response.writableEnded) response.write(JSON.stringify(event) + "\n");
    };
    response.on("close", () => {
      if (!response.writableEnded) void abort(session).catch(() => {});
    });
    response.writeHead(200, {"Content-Type":"application/x-ndjson", "Cache-Control":"no-store"});
    response.flushHeaders();
    let live, sent = "";
    try {
      if (readOnly) {
        const calls = new Map();
        const stop = watch(session.id,event => {
          if (turn.cancelled || event.type !== "message.part.updated") return;
          const part = (event.properties ?? event.data)?.part;
          if (part?.type !== "tool" || part.tool !== "read" || !part.callID || !part.state) return;
          const native = part.state.status;
          const status = {pending:"pending",running:"in_progress",completed:"completed",error:"failed"}[native];
          if (!status || calls.get(part.callID) === status) return;
          if (!calls.has(part.callID)) push({type:"tool", update:{sessionUpdate:"tool_call",toolCallId:part.callID,
            title:"Read project file",kind:"read",status:"pending"}});
          calls.set(part.callID,status);
          if (status !== "pending") push({type:"tool",update:{sessionUpdate:"tool_call_update",toolCallId:part.callID,status}});
        });
        live = {stop,finish:async()=>{}};
      } else {
        live = await streamText(watch, delta => {
          if (!turn.cancelled) {
            sent += delta;
            push({type:"text", text:delta});
          }
        }, session.id, false);
      }
      if (!turn.cancelled) {
        const {data,error} = await ctx.client.session.prompt({path:{id:session.id},query,body:{
          model:{providerID:model.providerID,modelID:model.modelID},tools:readOnly ? {"*":false,read:true} : {"*":false},
          parts:[{type:"text",text:body.text}],
        }});
        if (!turn.cancelled) {
          if (error || data?.info?.error) throw new Error("model_error");
          await live.finish();
          if (!turn.cancelled) {
            const text = visibleText(data);
            if (!text || !text.startsWith(sent)) throw new Error("incomplete_model_output");
            if (text.length > sent.length) push({type:"text", text:text.slice(sent.length)});
          }
        }
      }
      push({type:"done", stopReason:turn.cancelled ? "cancelled" : "end_turn"});
    } catch {
      push(turn.cancelled ? {type:"done", stopReason:"cancelled"} : {type:"error",error:"multitool_prompt_failed"});
    } finally {
      live?.stop();
      session.active = undefined;
      session.lastTurn = turn.id;
      response.end();
    }
  }

  const server = createServer((request,response) => {
    void route(request,response).catch(() => {
      if (!response.headersSent) send(response,502,{error:"multitool_sdk_failed"});
      else response.destroy();
    });
  });
  await new Promise((resolve,reject) => {
    server.once("error",reject);
    server.listen(port,localAddress,() => {
      server.off("error",reject);
      resolve();
    });
  });
  server.unref();
  globalThis[scope] = {subscribers};
  return hook;
};
