import assert from "node:assert/strict";
import {mkdtempSync,copyFileSync,writeFileSync,rmSync} from "node:fs";
import {join} from "node:path";
import {tmpdir} from "node:os";
import {pathToFileURL} from "node:url";
const wait=ms=>new Promise(r=>setTimeout(r,ms));
async function until(f){for(let i=0;i<300;i++){if(f())return;await wait(5);}throw new Error("fixture timed out");}

async function runTest(slots){
  const fixture=mkdtempSync(join(tmpdir(),"relay-worker-slots-"));
  const restore={fetch:globalThis.fetch,setInterval:globalThis.setInterval};
  let tick,hook,n=0,peak=0,claimed=0;
  const active=new Map(),known=new Map(),cancelled=new Set(),completed=new Map(),aborts=[],frames=new Map(),timers=[];
  try {
    for(const f of ["worker.mjs","engine.mjs","legacy-engine.mjs"])
      copyFileSync(new URL("./"+f,import.meta.url),join(fixture,f));
    writeFileSync(join(fixture,"enabled"),"");
    writeFileSync(join(fixture,"local.key"),"synthetic");
    writeFileSync(join(fixture,"runtime.json"),JSON.stringify({parallel_requests:slots}));
    globalThis.setInterval=(fn,ms)=>{
      if(ms===1200)tick=fn;else if(ms===250)timers.push(fn);
      return {unref(){}};
    };
    globalThis.fetch=async(url,opts)=>{
      const body=JSON.parse(opts.body??"{}");
      let data={};
      switch(new URL(url).pathname){
        case "/claim":
          claimed++;
          data={status:"job",id:String(claimed),model:"deepseek-v4.1-flash",stream:true,
            messages:[{role:"user",content:"fixture-"+claimed}]};
          break;
        case "/status":data={status:cancelled.has(body.id)?"inactive":"running"};break;
        case "/progress":case "/delta":
          if(!frames.has(body.id))frames.set(body.id,[]);
          frames.get(body.id).push(body);
          break;
        case "/finish":completed.set(body.id,body);break;
      }
      return {ok:true,json:async()=>data};
    };
    const signal=async(sid,field,delta,id)=>hook.event({event:{id,type:"message.part.delta",properties:{sessionID:sid,field,delta}}});
    const worker=await import(pathToFileURL(join(fixture,"worker.mjs")).href);
    hook=await worker.AutoBridgeGlobal({directory:join(fixture,"workspace"),client:{
      provider:{list:async()=>({data:{connected:["deepseek"],all:[{id:"deepseek",models:{"deepseek-v4.1-flash":{}}}]}})},
      session:{
        create:async()=>({data:{id:"s"+(++n)}}),
        abort:async({path:{id}})=>{aborts.push(id);known.get(id).finish();},
        prompt:async({path:{id:sid},body})=>{
          const id=body.parts[0].text.split("-").at(-1);
          let finish;
          const work=new Promise(resolve=>{finish=resolve;});
          active.set(id,sid);known.set(sid,{id,finish});
          peak=Math.max(peak,active.size);
          await signal(sid,"reasoning","reason-"+id,"same-source-event-id");
          await signal(sid,"reasoning","reason-"+id,"same-source-event-id");
          await signal(sid,"text","answer-"+id,"one-text-event");
          await work;
          active.delete(id);
          return {data:{parts:[{type:"text",text:"answer-"+id}]}};
        }
      }
    }});
    const tasks=[tick()];
    await until(()=>active.has("1"));
    await until(()=>frames.get("1")?.some(x=>x.reasoning));
    if(slots===1){
      await Promise.all([tick(),tick(),tick()]);
      assert.equal(claimed,1,"rollback mode must stay serial");
      known.get(active.get("1")).finish();
      await until(()=>completed.has("1"));
      assert.equal(completed.get("1").result,"answer-1");
      return;
    }
    tasks.push(tick(),tick());
    await until(()=>active.has("2"));
    await until(()=>frames.get("2")?.some(x=>x.reasoning));
    assert.equal(active.size,2,"secondary request should run before the primary finishes");
    const sid1=active.get("1"),sid2=active.get("2");
    assert.notEqual(sid1,sid2);
    await Promise.all([tick(),tick(),tick()]);
    assert.equal(claimed,2,"third request must remain queued");
    cancelled.add("1");
    await Promise.all(timers.map(fn=>fn()));
    await until(()=>aborts.length===1);
    assert.deepEqual(aborts,[sid1]);
    assert.equal(completed.has("1"),false,"cancelled job must not finish");
    assert.equal(active.get("2"),sid2);
    await until(()=>{tick();return active.has("3");});
    await until(()=>frames.get("3")?.some(x=>x.reasoning));
    await signal(sid1,"reasoning","stale-cross-session","late");
    known.get(active.get("3")).finish();
    known.get(sid2).finish();
    await until(()=>completed.has("2") && completed.has("3"));
    assert.equal(peak,2);
    assert.equal(completed.get("2").result,"answer-2");
    assert.equal(completed.get("3").result,"answer-3");
    for(const id of ["1","2","3"]){
      assert.equal(frames.get(id).map(x=>x.reasoning??"").join(""),"reason-"+id);
      assert.ok(frames.get(id).every(x=>!x.delta||x.delta==="answer-"+id));
      if(id!=="1")assert.equal(frames.get(id).map(x=>x.text??"").join(""),"answer-"+id);
    }
  } finally {
    Object.assign(globalThis,restore);
    rmSync(fixture,{recursive:true,force:true});
  }
}
await runTest(1);
await runTest(2);
console.log("PASS two independent active requests, third waits, cancellation and late-event isolation, serial fallback");

