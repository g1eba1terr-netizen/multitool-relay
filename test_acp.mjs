import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {copyFile, mkdir, mkdtemp, rm, writeFile} from "node:fs/promises";
import {createServer} from "node:net";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {createInterface} from "node:readline";
import {once} from "node:events";
import {pathToFileURL} from "node:url";

const temp = await mkdtemp(join(tmpdir(),"multitool-acp-test-"));
const workspace = join(temp,"project");
let child;
try {
  await mkdir(workspace);
  const reservation = createServer();
  await new Promise(resolve => reservation.listen(0,"127.0.0.1",resolve));
  const port = reservation.address().port;
  await new Promise((resolve,reject) => reservation.close(error => error ? reject(error) : resolve()));
  await Promise.all(["acp-worker.mjs","acp-agent.mjs","engine.mjs"].map(name => copyFile(new URL(name,import.meta.url),join(temp,name))));
  const config = join(temp,"acp-runtime.json");
  await writeFile(config,JSON.stringify({workspace,port}));
  await writeFile(join(temp,"acp.key"),"local-only-test-key-with-32-characters");

  const calls = [];
  let workerHook, cancel, aborts = 0, creates = 0;
  const {MultiToolAcp} = await import(pathToFileURL(join(temp,"acp-worker.mjs")));
  workerHook = await MultiToolAcp({directory:workspace,client:{provider:{list:async()=>({data:{
    connected:["deepseek","gigachat"],all:[{id:"deepseek",models:{"deepseek-v4.1-flash":{},"deepseek-v4-flash":{}}},
      {id:"gigachat",models:{"GigaChat-4-MoA":{},"GigaChat-3.5-Ultra-Reasoning":{}}}],
  }})},session:{
    create:async({body}) => {
      assert.deepEqual(body.permission,[{permission:"*",pattern:"*",action:"deny"}]);
      return {data:{id:`native-${++creates}`}};
    },
    prompt:async({path,body}) => {
      calls.push({id:path.id,model:body.model.modelID});
      assert.deepEqual(body.tools,{"*":false});
      const input = body.parts[0].text;
      const text = input === "wait" ? "First chunk" : `Answer to ${input}`;
      if (input === "wait") {
        await new Promise(resolve => {
          cancel=resolve;
          void workerHook.event({event:{type:"session.text.delta",properties:{sessionID:path.id,delta:text}}});
        });
      }
      return {data:{parts:[{type:"text",text}]}};
    },
    abort:async({path}) => {
      assert.equal(path.id,"native-1");
      ++aborts;
      cancel();
    },
  }}});
  const auth = await fetch(`http://127.0.0.1:${port}/session/new`,{method:"POST",body:"{}"});
  assert.equal(auth.status,401);

  child = spawn(process.execPath,[join(temp,"acp-agent.mjs"),config],{cwd:workspace,stdio:["pipe","pipe","inherit"]});
  const closed = once(child,"exit");
  const messages = createInterface({input:child.stdout,crlfDelay:Infinity})[Symbol.asyncIterator]();
  let id=0;
  function send(method,params,requestId) {
    child.stdin.write(JSON.stringify({jsonrpc:"2.0",method,params,...(requestId ? {id:requestId} : {})})+"\n");
  }
  async function rpc(method,params,onText) {
    const requestId=++id;
    send(method,params,requestId);
    const text=[];
    while (true) {
      const line=await messages.next();
      assert.equal(line.done,false);
      const msg=JSON.parse(line.value);
      if (msg.id===requestId) return {...msg,text:text.join("")};
      assert.equal(msg.method,"session/update");
      text.push(msg.params.update.content.text);
      onText?.();
    }
  }
  assert.equal((await rpc("initialize",{protocolVersion:1})).result.protocolVersion,1);
  assert.equal((await rpc("session/new",{cwd:temp,mcpServers:[]})).error.code,-32602);
  assert.equal((await rpc("session/new",{cwd:workspace,mcpServers:[{name:"untrusted"}]})).error.code,-32602);
  const {sessionId}=(await rpc("session/new",{cwd:workspace,mcpServers:[{name:"t3-code"}]})).result;
  const prompt=(text,onText)=>rpc("session/prompt",{sessionId,prompt:[{type:"text",text}]},onText);
  assert.equal((await prompt("hello")).text,"Answer to hello");
  const stopped=await prompt("wait",()=>send("session/cancel",{sessionId}));
  assert.equal(stopped.text,"First chunk");
  assert.equal(stopped.result.stopReason,"cancelled");
  assert.equal(aborts,1);
  const selected=await rpc("session/set_config_option",{sessionId,configId:"model",value:"deepseek/deepseek-v4-flash"});
  assert.equal(selected.result.configOptions[0].currentValue,"deepseek/deepseek-v4-flash");
  assert.equal((await prompt("again")).result.stopReason,"end_turn");
  assert.deepEqual(calls.map(call=>call.id),["native-1","native-1","native-1"]);
  assert.equal(calls.at(-1).model,"deepseek-v4-flash");
  for (const native of ["GigaChat-4-MoA", "GigaChat-3.5-Ultra-Reasoning"]) {
    const value="gigachat/"+native;
    const picked=await rpc("session/set_config_option",{sessionId,configId:"model",value});
    assert.equal(picked.result.configOptions[0].currentValue,value);
    assert.equal((await prompt("relay-moa")).result.stopReason,"end_turn");
    assert.equal(calls.at(-1).model,native);
  }
  console.log("PASS direct ACP exposes both MultiTool MoA names and routes the requested ID");
  child.stdin.end();
  assert.equal((await closed)[0],0);
  console.log("PASS direct ACP initialization, auth, workspace boundary, reused native session, cancellation and model change");
} finally {
  if (child && child.exitCode===null) child.kill();
  await rm(temp,{force:true,recursive:true});
}
