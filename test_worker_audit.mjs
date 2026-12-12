// Reproduction for the post-update host: emulate the SDK, never contact a real
// provider, launch a bridge process, or read installation data.
import assert from "node:assert/strict";
import {copyFileSync,mkdtempSync,readFileSync,rmSync,writeFileSync} from "node:fs";
import {dirname,join,resolve} from "node:path";
import {tmpdir} from "node:os";
import {pathToFileURL} from "node:url";
import {setImmediate as next} from "node:timers/promises";
import {run as modern} from "./engine.mjs";
import {run as legacy} from "./legacy-engine.mjs";

const root=mkdtempSync(join(tmpdir(),"relay-audit-"));
const real={interval:globalThis.setInterval,fetch:globalThis.fetch,
  clock:Object.getOwnPropertyDescriptor(globalThis,"performance")};
const failures=[];
async function check(label,test) {
  try { await test(); console.log("PASS",label); }
  catch(e) { failures.push(label);console.error("FAIL",label,e.message); }
}
try {
  const dir=join(root,"workspace");
  const old={providerID:"gigachat",modelID:"GigaChat-3.5-432B-A28B",variants:[]};
  const instant={providerID:"gigachat",modelID:"GigaChat-4",variants:[]};
  const thinking={providerID:"gigachat",modelID:"GigaChat-4-Reasoning",variants:["low","high"]};
  const job={model:"gigachat-4",messages:[{role:"user",content:"fixture"}]};
  for(const run of [modern,legacy]) {
    const runner=run===modern?"modern":"legacy";
    let creates=0, sent=[];
    const ctx={client:{session:{
      create:async()=>({data:{id:"fake-"+(++creates)}}),
      prompt:async({body})=>{
        sent.push(body.model.modelID);
        return {data:{info:{variant:body.variant},parts:[{type:"text",text:"ok"}]}};
      },
    }}};
    const invoke=(models,variant,ctl)=>run(ctx,dir,{...job,variant},models,()=>{},undefined,undefined,undefined,ctl);
    await check(runner+" rejects unrelated 3.5 rather than silently substituting it",async()=>{
      const before=creates;
      await assert.rejects(invoke([old]),/configured_built_in_model_not_found/);
      assert.equal(creates,before);
    });
    await check(runner+" honors high and low when the first model lacks variants",async()=>{
      sent=[];
      for(const level of ["high","low",undefined])await invoke([old,instant,thinking],level);
      assert.deepEqual(sent,[thinking.modelID,thinking.modelID,instant.modelID]);
      await assert.rejects(invoke([instant,old],"high"),/configured_built_in_model_not_found/);
      assert.equal(sent.length,3);
    });
    await check(runner+" checks cancellation before opening any native session",async()=>{
      const before=creates;
      await assert.rejects(invoke([thinking],undefined,{assertActive(){throw Error("cancelled");}}),/cancelled/);
      assert.equal(creates,before);
    });
  }
  for(const f of ["worker.mjs","engine.mjs","legacy-engine.mjs"])
    copyFileSync(new URL(f,import.meta.url),join(root,f));
  writeFileSync(join(root,"enabled"),"");
  writeFileSync(join(root,"local.key"),"fixture");
  writeFileSync(join(root,"runtime.json"),JSON.stringify({port:39876}));
  const model="deepseek-v4.1-flash";
  const noClient={error:{status:429}};
  const ok={data:{connected:["deepseek"],all:[{id:"deepseek",models:{[model]:{}}}]}};
  let catalog=ok, tick, generate, id=0, now=133, hook, releaseStage, sessionCount=0;
  const progress=[], ack=[];
  Object.defineProperty(globalThis,"performance",{configurable:true,value:{now:()=>now}});
  globalThis.setInterval=(f,millis)=>{if(millis===1200)tick=f;return {unref(){}};};
  globalThis.fetch=async(url,opts)=>{
    const u=new URL(url);
    assert.equal(u.origin,"http://127.0.0.1:39876");
    const p=JSON.parse(opts.body??"{}");
    let data={};
    switch(u.pathname) {
      case "/v1/models":break;
      case "/claim":data={...job,id:String(++id),model,status:"job"};break;
      case "/status":data={status:"running"};break;
      case "/progress":
        progress.push(p);
        if(releaseStage===null && p.chars===0)
          await new Promise(done=>{releaseStage=done;});
        break;
      case "/finish":ack.push(p);break;
      default:throw Error("Unexpected route");
    }
    return {ok:true,json:async()=>data};
  };
  const m=await import(pathToFileURL(join(root,"worker.mjs")).href);
  hook=await m.AutoBridgeGlobal({directory:dir,client:{
    provider:{list:async()=>catalog},
    session:{
      create:async()=>({data:{id:"native-"+(++sessionCount)}}),
      prompt:async({path})=>{
        await generate(path.id);
        return {data:{parts:[{type:"text",text:"ok"}]}};
      },
    },
  }});
  async function runJob(fn){
    generate=fn; progress.length=ack.length=0;
    tick();
    for(let n=0;n<200 && !ack.length;n++)await next();
    assert.equal(ack.length,1,"missing completion");
    assert.ok(progress.every(p=>p.id===ack[0].id));
  }
  function pulse(sid,delta,id,extra={}) {
    return hook.event({event:{id,type:"message.part.delta",properties:{
      sessionID:sid,field:"reasoning",delta,...extra}}});
  }
  await check("first native progress bypasses throttle after busy stage; nonempty unique events determine span",async()=>{
    let seenBeforeFinish=false;
    releaseStage=null;
    await runJob(async sid=>{
      await pulse(sid,"a","first");
      now+=83;
      await pulse(sid,"a","first");
      assert.equal(typeof releaseStage,"function");
      releaseStage();
      await next();
      seenBeforeFinish=progress.some(p=>p.reasoning==="a");
      now+=29;
      await pulse(sid,"b","second");
      now+=601;
      await pulse(sid,"","trailing");
    });
    assert.equal(ack[0].result,"ok");
    assert.equal(seenBeforeFinish,true,"first progress was deferred to the final answer");
    assert.equal(progress.map(p=>p.reasoning).join(""),"ab");
    assert.equal(progress.at(-1).reasoning_span_ms,112);
  });
  await check("single event and its replay never create a measured duration",async()=>{
    await runJob(async sid=>{
      await pulse(sid,"x","event");
      now+=105;
      await pulse(sid,"x","event");
    });
    assert.equal(progress.map(p=>p.reasoning).join(""),"x");
    assert.ok(progress.every(p=>!("reasoning_span_ms" in p)));
  });
  await check("conflicting source IDs cannot forward data from another session",async()=>{
    await runJob(async sid=>{
      await pulse(sid,"wrong","first",{part:{sessionID:"different"}});
      await pulse(sid,"ok","second");
    });
    assert.equal(progress.map(p=>p.reasoning).join(""),"ok");
  });
  await check("a transient SDK error preserves the last valid catalog and original cause",async()=>{
    const cat=join(root,"variant-catalog.json");
    const before=readFileSync(cat,"utf8");
    assert.ok(JSON.parse(before).length);
    const count=sessionCount;
    catalog=noClient;
    await runJob(()=>{throw Error("no generation expected");});
    assert.equal(readFileSync(cat,"utf8"),before);
    assert.equal(ack[0].result.error,"UPSTREAM_LIMIT");
    assert.equal(sessionCount,count);
  });
} finally {
  globalThis.setInterval=real.interval;globalThis.fetch=real.fetch;
  Object.defineProperty(globalThis,"performance",real.clock);
  assert.equal(dirname(resolve(root)),resolve(tmpdir()));
  rmSync(root,{recursive:true,force:true});
}
if(failures.length)process.exitCode=1;
