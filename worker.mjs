import { readFileSync, writeFileSync, appendFileSync, existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { spawn } from "node:child_process";
import { run, measuredUsage, friendlyError } from "./engine.mjs";
import { run as runLegacy } from "./legacy-engine.mjs";

const root=fileURLToPath(new URL(".",import.meta.url));

const gateway=Symbol.for("multitool-opencode-bridge-"+root.toLowerCase());

const lease=Symbol.for("multitool-opencode-bridge-events-"+root.toLowerCase());
const subscribers=globalThis[lease]??=(new Map());
const pulseKey=Symbol.for("multitool-opencode-bridge-pulse-v2-"+root.toLowerCase());
const pulsesBySession=globalThis[pulseKey]??=(new Map());

// At most one progress request in flight per job. A short pause after the
// last event must not leave its pending tail stranded until another event.
function progressWriter(send, active) {
  let chars=0, stage="generating", reasoning="", text="";
  let timer, sending, last=0, dirty=false, closed=false;
  let firstReasoning, reasoningSpan, urgent=false;
  const flush=()=>{
    clearTimeout(timer);
    timer=undefined;
    if(!dirty || sending || !active()) return;
    const packet={chars,stage,reasoning,text};
    if(reasoningSpan!==undefined)packet.reasoning_span_ms=reasoningSpan;
    urgent=false;
    dirty=false;
    reasoning=text="";
    last=performance.now();
    sending=send(packet).catch(()=>{}).finally(()=>{
      sending=undefined;
      if(!closed && dirty) schedule();
    });
  };
  const schedule=()=>{
    if(sending || closed || !active())return;
    // A short answer can finish before a 350 ms batch. Do not delay its first
    // progress signal, even if an initial stage packet was still in flight.
    if(urgent)return flush();
    if(timer)return;
    const wait=350-(performance.now()-last);
    if(wait<=0)flush(); else timer=setTimeout(flush,wait);
  };
  return {
    stage(value){
      if(closed)return;
      stage=value; dirty=true; flush();
    },
    pulse(delta,kind){
      if(closed || !active())return;
      chars+=delta.length;
      if(kind==="reasoning" && delta){
        // Native event span only, not request/transport duration. Deduplication
        // happens before pulse(), and a single native event has no known span.
        const now=performance.now();
        if(firstReasoning===undefined){firstReasoning=now;urgent=true;}
        else reasoningSpan=Math.max(0,Math.min(2147483647,Math.round(now-firstReasoning)));
        reasoning=(reasoning+delta).slice(-32768);
      } else text=(text+delta).slice(-32768);
      dirty=true; schedule();
    },
    async close(){
      closed=true;
      clearTimeout(timer);
      await sending;
      flush();
      await sending;
    },
  };
}

export const AutoBridgeGlobal = async (ctx) => {
  if (!existsSync(join(root,"enabled"))) return {};
  const debug=existsSync(join(root,"debug-events"));
  const isWorkerDirectory=String(ctx.directory??"").replaceAll("/","\\").replace(/\\+$/,"").toLowerCase()===join(root,"workspace").replaceAll("/","\\").toLowerCase();
  const hook={event:async ({event})=>{
    if(!isWorkerDirectory)return;
    const p=event?.properties??event?.data??{};
    const sid=p.sessionID??p.sessionId??p.part?.sessionID??p.info?.sessionID;
    // A malformed event with conflicting session IDs belongs to neither job.
    if(!sid || [p.sessionID,p.sessionId,p.part?.sessionID,p.info?.sessionID].some(id=>id!=null&&id!==sid))return;
    const pulseState=pulsesBySession.get(sid);
    if(pulseState){
      if(event.type==="message.part.updated"&&p.part?.id&&p.part?.type){
        pulseState.partTypes.set(p.part.id,p.part.type);
      }
      const delta=typeof p.delta==="string"?p.delta:"";
      const kind=(p.field==="reasoning"||p.part?.type==="reasoning"||pulseState.partTypes.get(p.partID)==="reasoning")?"reasoning":"text";
      if(delta||["message.updated","message.part.updated","session.step.started"].includes(event.type)){
        pulseState.onPulse(delta,kind,event);
      }
    }
    const receive=sid&&subscribers.get(sid);
    if(!receive)return;
    if(debug&&["message.updated","message.part.updated","message.part.delta"].includes(event.type)){
      const kind=p.part?.type??p.field??p.info?.role;
      const traceKey=event.type+":"+kind;
      if(!receive.seen.has(traceKey)){
        receive.seen.add(traceKey);
        appendFileSync(join(root,"legacy-event.log"),JSON.stringify({type:event.type,kind,hasEventId:typeof event.id==="string",chars:typeof p.delta==="string"?p.delta.length:undefined})+"\n");
      }
    }
    receive(event);
  }};
  if(debug)appendFileSync(join(root,"legacy-event.log"),JSON.stringify({registration:globalThis[gateway]?"additional":"first",isWorkerDirectory})+"\n");
  if(globalThis[gateway])return hook;
  const key=readFileSync(join(root,"local.key"),"utf8").trim();
  const settings=JSON.parse(readFileSync(join(root,"runtime.json"),"utf8"));
  const dir=join(root,"workspace");
  const port=settings.port??37923;
  const address="http://127.0.0.1:"+port;

  const headers={Authorization:"Bearer "+key,"Content-Type":"application/json"};
  const slots=settings.parallel_requests===1?1:2;
  const active=new Set();
  // Allow only one claim poll at a time, but never await generation under that lock.
  let child=null, claiming=false;
  const mark=(stage,extra={})=>writeFileSync(join(root,"status.json"),JSON.stringify({stage,pid:process.pid,build:"native-text-three-models-r7.3",parallel_requests:slots,...extra}));
  const req=async(path,body,timeout=28000)=>{
    const options=body===undefined?{}:{method:"POST",body:JSON.stringify(body)};
    const r=await fetch(address+path,{...options,headers,signal:AbortSignal.timeout(timeout)});
    if (!r.ok) throw new Error("http_"+r.status);
    return r.json();
  };
  async function ensure(){
    try { await req("/v1/models",undefined,1100); return true; }
    catch(e) {
      if(String(e?.message).startsWith("http_")||child) return false;
      child=spawn(settings.python,[join(root,"bridge.py"),"serve"],{cwd:root,env:{...process.env,MT_BRIDGE_PORT:String(port)},windowsHide:true,stdio:"ignore"});
      child.once("error",()=>{child=null;});
      child.once("exit",()=>{child=null;});
      return false;
    }
  }
  mark("loaded");
  globalThis[gateway]=true;
  process.once("exit",()=>{if(child) child.kill();});
  const executeJob=async(job)=>{
    let watchdog,sessionID,pulseState,progress,stopped=false,checking=false,abortSent=false;
    try {
      const abortIfReady=()=>{
        if(stopped&&sessionID&&!abortSent&&typeof ctx.client.session.abort==="function"){
          abortSent=true;
          Promise.resolve().then(()=>ctx.client.session.abort({path:{id:sessionID},query:{directory:dir}})).catch(()=>{});
        }
      };
      const probe=async()=>{
        if(checking||stopped)return;
        checking=true;
        try {
          const state=await req("/status",{id:job.id},1100);
          if(state.status!=="running"){stopped=true;abortIfReady();}
        } catch{} finally {checking=false;}
      };
      await probe();
      progress=progressWriter(packet=>req("/progress",{id:job.id,...packet},1500),()=>!stopped);
      const markJob=(stage,extra={})=>{
        if(stage==="generating"||stage==="retrying_tool_format"){
          progress.stage(stage);
        }
        mark(stage,extra);
      };
      const control={onSession:id=>{
        if(sessionID===id && pulseState)return;
        if(pulsesBySession.has(id))throw new Error("duplicate_worker_session");
        if(sessionID && pulsesBySession.get(sessionID)===pulseState)pulsesBySession.delete(sessionID);
        sessionID=id;
        const seen=new WeakSet(), ids=new Set();
        pulseState={partTypes:new Map(),onPulse(delta,kind,event){
          if(seen.has(event) || (event.id && ids.has(event.id)))return;
          seen.add(event);
          if(event.id)ids.add(event.id);
          progress.pulse(delta,kind);
        }};
        pulsesBySession.set(id,pulseState);
        abortIfReady();
      },
        assertActive:()=>{if(stopped)throw new Error("bridge_job_cancelled");}};
      control.assertActive();
      watchdog=setInterval(()=>void probe(),250);watchdog.unref?.();
      const listed=await ctx.client.provider.list({query:{directory:dir}});
      control.assertActive();
      const response=listed?.data;
      if(listed?.error || !Array.isArray(response?.all) || !Array.isArray(response?.connected)){
        // Do not replace a valid catalog with [] on a transient SDK error.
        throw new Error("native_catalog_unavailable",{cause:listed?.error});
      }
      const matches=(response?.all||[]).filter(p=>["deepseek","gigachat"].includes(p.id)&&(response.connected||[]).includes(p.id)).flatMap(p=>Object.keys(p.models||{}).filter(m=>/^(?:deepseek-v4(?:\.1)?-flash|GigaChat-4(?:-(?:Reasoning|MoA))?|GigaChat-3\.5-(?:Ultra-Reasoning|432B-A28B))$/i.test(m)).map(m=>({providerID:p.id,modelID:m,name:p.models[m]?.name,variants:Object.keys(p.models[m]?.variants??{})})));
      writeFileSync(join(root,"variant-catalog.json"),JSON.stringify(matches));
      const watch=async(id,receive)=>{
        receive.seen=new Set();
        subscribers.set(id,receive);
        return ()=>subscribers.delete(id);
      };
      const execute=["deepseek-v4.1-flash","deepseek-v4-flash","gigachat-4-moa"].includes(job.model)?run:runLegacy;
      let usage;
      const answer=await execute(ctx,dir,job,matches,markJob,watch,
        (delta)=>req("/delta",{id:job.id,delta},3000),(...attempts)=>{usage=measuredUsage(...attempts);},control);
      await progress.close();
      await probe();
      control.assertActive();
      await req("/finish",{id:job.id,result:answer,usage});
      mark("answered",{model:job.model});
    } catch(e) {
      await progress?.close();
      if(stopped){mark("cancelled");return;}
      mark("error",{reason:String(e?.message||"unknown").replace(/[^a-zA-Z0-9 _.-]/g,"").slice(0,100)});
      if(job?.id) try { await req("/finish",{id:job.id,result:{error:friendlyError(e)}},3000); } catch {}
    } finally {
      if(sessionID && pulsesBySession.get(sessionID)===pulseState)pulsesBySession.delete(sessionID);
      clearInterval(watchdog);
      active.delete(job.id);
    }
  };
  const tick=async()=>{
    if(claiming || active.size>=slots || !existsSync(join(root,"enabled")))return;
    claiming=true;
    let job;
    try {
      if(!await ensure())return;
      if(!active.size)mark("listening");
      const claim=await req("/claim",{});
      if(claim.status!=="job" || active.has(claim.id))return;
      job=claim;
      active.add(job.id);
    }catch(e){
      if(!active.size)mark("error",{reason:String(e?.message||"claim_failed").replace(/[^a-zA-Z0-9 _.-]/g,"").slice(0,100)});
      return;
    }finally{claiming=false;}
    await executeJob(job);
  };
  setInterval(()=>void tick(),1200).unref?.();
  return hook;
};
