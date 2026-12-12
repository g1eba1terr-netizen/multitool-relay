import assert from "node:assert/strict";
import {copyFileSync,mkdtempSync,rmSync,writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {pathToFileURL} from "node:url";
import {run,decodeLegacyAnswer} from "./legacy-engine.mjs";
import {measuredUsage,friendlyError} from "./engine.mjs";
const short='{"call":{"name":"csvqa_run_tests","arguments":{}}';
assert.equal(decodeLegacyAnswer(short),undefined);
const group={calls:[{name:"fixture",arguments:{}},{name:"fixture",arguments:{a:1}}]};
assert.deepEqual(decodeLegacyAnswer(JSON.stringify(group),[{name:"fixture"}],true),group);
assert.throws(()=>decodeLegacyAnswer(JSON.stringify(group),[{name:"fixture"}],false),/native_invalid_tool_call/);
const start={parts:[{type:"text",text:short}],info:{}};
let steps=0;
const calls=[];
const ctx={client:{session:{
 create:async()=>({data:{id:"one"}}),
 prompt:async(p)=>{calls.push(p);return {data:++steps===1?start:{parts:[{type:"text",text:short+"}"}],info:{}}};}
}}};
const args=[ctx,".",{model:"gigachat-4",tools:[{name:"csvqa_run_tests"}],messages:[{role:"user",content:"fixture"}]},[{providerID:"gigachat",modelID:"GigaChat-4-Reasoning"}],()=>{}];
assert.equal((await run(...args)).call.name,"csvqa_run_tests");
assert.equal(steps,2);
assert.ok(calls.every(p=>p.body.tools["*"]===false));
console.log("PASS incomplete GigaChat envelope is only retried as text; no early tool dispatch");
assert.equal(measuredUsage({input:0,output:0,total:0}),undefined);
assert.equal(measuredUsage({input:40,output:2,total:53,reasoning:5,cache:{read:3,write:3}}).prompt_tokens,46);
assert.equal(measuredUsage({input:40,output:2,total:100}),undefined);
assert.equal(friendlyError(new Error("x",{cause:{statusCode:429}})),"UPSTREAM_LIMIT");
assert.equal(friendlyError(new Error("x",{cause:{name:"ContextOverflowError"}})),"CONTEXT_OVERFLOW");
assert.equal(friendlyError(new Error("x",{cause:{name:"UnknownError"}})),"UPSTREAM_FAILURE");
console.log("PASS native usage validation and structured failures");

const entry = await import("./worker.mjs");
assert.deepEqual(Object.keys(entry),["AutoBridgeGlobal"]);
console.log("PASS MultiTool plugin entrypoint exports only the plugin");

// Isolate the plugin, its event subscription and its complete transport.
// No MultiTool installation, classifier or network is involved in this test.
const fixture=mkdtempSync(join(tmpdir(),"relay-progress-"));
const restore={fetch:globalThis.fetch,setInterval:globalThis.setInterval};
try {
  for(const f of ["worker.mjs","engine.mjs","legacy-engine.mjs"])
    copyFileSync(new URL("./"+f,import.meta.url),join(fixture,f));
  writeFileSync(join(fixture,"enabled"),"");
  writeFileSync(join(fixture,"local.key"),"synthetic");
  writeFileSync(join(fixture,"runtime.json"),"{}");
  let tick,n=0,inflight=0,hook,sawIntermediate=false;
  const packets=[],finished=[];
  const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  globalThis.setInterval=(fn,ms)=>{
    if(ms===1200)tick=fn;
    return {unref(){}};
  };
  globalThis.fetch=async(url,options)=>{
    const path=new URL(url).pathname;
    const body=JSON.parse(options.body??"{}");
    let reply={};
    if(path==="/claim")reply={status:"job",id:"j"+(++n),model:"deepseek-v4-flash",messages:[{role:"user",content:"fixture"}]};
    if(path==="/status")reply={status:"running"};
    if(path==="/progress"){
      inflight++;
      await pause(10);
      packets.push(body);
      inflight--;
    }
    if(path==="/finish")finished.push({id:body.id,inflight,packets:packets.splice(0)});
    return {ok:true,json:async()=>reply};
  };
  const worker=await import(pathToFileURL(join(fixture,"worker.mjs")).href);
  hook=await worker.AutoBridgeGlobal({directory:join(fixture,"workspace"),client:{
    provider:{list:async()=>({data:{connected:["deepseek"],all:[{id:"deepseek",models:{"deepseek-v4-flash":{}}}]}})},
    session:{
      create:async()=>({data:{id:"s"+n}}),
      prompt:async()=>{
        const event={type:"message.part.delta",id:"repeat",properties:{sessionID:"s"+n,field:"reasoning",delta:"note "+n}};
        await hook.event({event});
        await hook.event({event:{...event}});
        await hook.event({event:{type:"session.text.delta",properties:{sessionID:"s"+n,delta:"tail "+n}}});
        if(n===2)throw new Error("synthetic failure");
        if(n===3){
          await pause(500);
          sawIntermediate=packets.some(p=>p.text==="tail 3");
          await hook.event({event:{type:"session.text.delta",properties:{sessionID:"s3",delta:" end"}}});
        }
        return {data:{parts:[{type:"text",text:"tail "+n}]}};
      }
    }
  }});
  for(let expected=1;expected<=3;expected++){
    tick();
    for(let i=0;i<200 && finished.length<expected;i++)await pause(10);
  }
  assert.equal(finished.length,3);
  assert.ok(sawIntermediate,"last delta during a pause was not sent");
  for(const [index,final] of finished.entries()){
    assert.equal(final.inflight,0);
    assert.ok(final.packets.every(p=>p.id===final.id));
    assert.equal(final.packets.map(p=>p.reasoning).join(""),"note "+(index+1));
    assert.equal(final.packets.map(p=>p.text).join(""),"tail "+(index+1)+(index===2?" end":""));
  }
  console.log("PASS progress drains before success and failure, independent jobs and duplicate events");
} finally {
  Object.assign(globalThis,restore);
  rmSync(fixture,{recursive:true,force:true});
}
