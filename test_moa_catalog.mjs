// Offline provider-discovery regression: no native app, credentials or real network.
import assert from "node:assert/strict";
import {copyFileSync,mkdtempSync,writeFileSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join,dirname,resolve} from "node:path";
import {pathToFileURL} from "node:url";
import {run as legacy} from "./legacy-engine.mjs";

const moa="GigaChat-4-MoA", legacyMoa="GigaChat-3.5-Ultra-Reasoning";
const regular=["GigaChat-3.5-432B-A28B","GigaChat-4-Reasoning"];
const cases=[
 ["current native alias",[...regular,moa],moa],
 ["old version",[...regular,legacyMoa],legacyMoa],
 ["new wins even if legacy is first",[...regular,legacyMoa,moa],moa],
 ["new wins if legacy is last",[moa,legacyMoa,...regular],moa],
 ["pass through native casing",["gigachat-4-MOA"],"gigachat-4-MOA"],
 ["missing MoA in the post-update filtered catalog",regular,null],
 ["no fallback for similarly named ID",["GigaChat-4",...regular,"GigaChat-4-MoA-X"],null],
 ["disconnected provider",[moa],null,false],
];
const job={model:"gigachat-4-moa",stream:false,messages:[{role:"user",content:"fixture"}]};
const folder=mkdtempSync(join(tmpdir(),"relay-moa-probe-"));
const originalFetch=globalThis.fetch, originalInterval=globalThis.setInterval;
try {
  for(const f of ["worker.mjs","engine.mjs","legacy-engine.mjs"]) copyFileSync(new URL(f,import.meta.url),join(folder,f));
  writeFileSync(join(folder,"enabled"),"");
  writeFileSync(join(folder,"local.key"),"test-only");
  writeFileSync(join(folder,"runtime.json"),JSON.stringify({port:39777}));
  let tick, fixture, id=0, result, created=0, used=[];
  globalThis.setInterval=(fn,ms)=>{
    if(ms===1200) tick=fn;
    return {unref(){}};
  };
  globalThis.fetch=async(url,opts)=>{
    const u=new URL(url);
    assert.equal(u.origin,"http://127.0.0.1:39777");
    let data={};
    switch(u.pathname) {
      case "/v1/models":break;
      case "/claim":data={...job,id:String(++id),status:"job"};break;
      case "/status":data={status:"running"};break;
      case "/progress":break;
      case "/finish":result=JSON.parse(opts.body).result;break;
      default:throw new Error("Unexpected URL "+u.pathname);
    }
    return {ok:true,json:async()=>data};
  };
  const ctx={directory:join(folder,"workspace"),client:{
    provider:{list:async()=>({data:fixture})},
    session:{
      create:async()=>({data:{id:"s"+(++created)}}),
      prompt:async({body})=>{
        used.push(body.model);
        return {data:{parts:[{type:"text",text:"accepted"}]}};
      },
    },
  }};
  const {AutoBridgeGlobal}=await import(pathToFileURL(join(folder,"worker.mjs")).href);
  await AutoBridgeGlobal(ctx);
  assert.equal(typeof tick,"function");
  for(const [label,ids,wanted,connected=true] of cases){
    const all=[
      {id:"deepseek",models:{"deepseek-v4.1-flash":{},"deepseek-v4-flash":{}}},
      {id:"gigachat",models:Object.fromEntries(ids.map(id=>[id,{name:id}]))},
      {id:"other",models:{[moa]:{}}},
    ];
    fixture={all,connected:["deepseek","other",...(connected?["gigachat"]:[])]};
    result=null; used.length=created=0;
    tick();
    for(let n=0;n<150 && result===null;n++) await new Promise(r=>setTimeout(r,5));
    assert.notEqual(result,null,"worker timed out: "+label);
    const expected=wanted?[{providerID:"gigachat",modelID:wanted}]:[];
    assert.deepEqual(used,expected,label);
    assert.equal(created,expected.length,label);
    if(wanted)assert.equal(result,"accepted",label); else assert.ok(result?.error,label);
    // Legacy runner accepts the same IDs, but receives only connected models.
    const matches=connected?ids.map(modelID=>({providerID:"gigachat",modelID,variants:[]})):[];
    used.length=created=0;
    const invoke=()=>legacy(ctx,ctx.directory,job,matches,()=>{});
    if(wanted)assert.equal(await invoke(),"accepted",label);
    else await assert.rejects(invoke,/configured_built_in_model_not_found/);
    assert.deepEqual(used,expected,label); assert.equal(created,expected.length,label);
    console.log("PASS",label,"(worker + legacy)");
  }
} finally {
  globalThis.fetch=originalFetch; globalThis.setInterval=originalInterval;
  assert.equal(dirname(resolve(folder)),resolve(tmpdir()));
  rmSync(folder,{recursive:true,force:true});
}
