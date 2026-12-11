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
const pulseKey=Symbol.for("multitool-opencode-bridge-pulse-"+root.toLowerCase());
const pulseState=globalThis[pulseKey]??={sid:null,onPulse:null,partTypes:new Map()};

export const AutoBridgeGlobal = async (ctx) => {
  if (!existsSync(join(root,"enabled"))) return {};
  const debug=existsSync(join(root,"debug-events"));
  const isWorkerDirectory=String(ctx.directory??"").replaceAll("/","\\").replace(/\\+$/,"").toLowerCase()===join(root,"workspace").toLowerCase();
  const hook={event:async ({event})=>{
    if(!isWorkerDirectory)return;
    const p=event?.properties??event?.data??{};
    const sid=p.sessionID??p.sessionId??p.part?.sessionID??p.info?.sessionID;
    if(sid&&pulseState.sid===sid&&typeof pulseState.onPulse==="function"){
      if(event.type==="message.part.updated"&&p.part?.id&&p.part?.type){
        pulseState.partTypes.set(p.part.id,p.part.type);
      }
      const delta=typeof p.delta==="string"?p.delta:"";
      const kind=(p.field==="reasoning"||pulseState.partTypes.get(p.partID)==="reasoning")?"reasoning":"text";
      if(delta||["message.updated","message.part.updated","session.step.started"].includes(event.type)){
        pulseState.onPulse(delta,kind);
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
  let child=null, busy=false;
  const mark=(stage,extra={})=>writeFileSync(join(root,"status.json"),JSON.stringify({stage,pid:process.pid,build:"native-text-three-models-r7.3",...extra}));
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
  const tick=async()=>{
    if(busy || !existsSync(join(root,"enabled"))) return;
    busy=true;
    let job,watchdog,sessionID,stopped=false,checking=false,abortSent=false;
    try {
      if(!await ensure()) return;
      mark("listening");
      job=await req("/claim",{});
      if(job.status!=="job")return;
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
      let pulseChars=0, lastPulseSent=0, pulseStage="generating", pendingReasoning="", pendingText="";
      const pushProgress=(force=false)=>{
        if(!job?.id||stopped)return;
        const now=Date.now();
        if(!force&&now-lastPulseSent<350)return;
        lastPulseSent=now;
        const rChunk=pendingReasoning, tChunk=pendingText;
        pendingReasoning=""; pendingText="";
        req("/progress",{id:job.id,chars:pulseChars,stage:pulseStage,reasoning:rChunk,text:tChunk},1500).catch(()=>{});
      };
      const markJob=(stage,extra={})=>{
        if(stage==="generating"||stage==="retrying_tool_format"){
          pulseStage=stage;
          pushProgress(true);
        }
        mark(stage,extra);
      };
      const control={onSession:id=>{
        sessionID=id;
        pulseState.sid=id;
        pulseState.partTypes.clear();
        pulseState.onPulse=(delta,kind)=>{
          if(delta){
            pulseChars+=delta.length;
            if(kind==="reasoning")pendingReasoning=(pendingReasoning+delta).slice(-16384);
            else pendingText=(pendingText+delta).slice(-16384);
          }
          pushProgress(false);
        };
        abortIfReady();
      },
        assertActive:()=>{if(stopped)throw new Error("bridge_job_cancelled");}};
      control.assertActive();
      watchdog=setInterval(()=>void probe(),250);watchdog.unref?.();
      const response=(await ctx.client.provider.list({query:{directory:dir}})).data;
      const matches=(response?.all||[]).filter(p=>["deepseek","gigachat"].includes(p.id)&&(response.connected||[]).includes(p.id)).flatMap(p=>Object.keys(p.models||{}).filter(m=>/^(?:deepseek-v4(?:\.1)?-flash|GigaChat-4(?:-Reasoning)?|GigaChat-3\.5-(?:Ultra-Reasoning|432B-A28B))$/i.test(m)).map(m=>({providerID:p.id,modelID:m,name:p.models[m]?.name,variants:Object.keys(p.models[m]?.variants??{})})));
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
      await probe();
      control.assertActive();
      await req("/finish",{id:job.id,result:answer,usage});
      mark("answered",{model:job.model});
    } catch(e) {
      if(stopped){mark("cancelled");return;}
      mark("error",{reason:String(e?.message||"unknown").replace(/[^a-zA-Z0-9 _.-]/g,"").slice(0,100)});
      if(job?.id) try { await req("/finish",{id:job.id,result:{error:friendlyError(e)}},3000); } catch {}
    } finally {pulseState.sid=null;pulseState.onPulse=null;pulseState.partTypes.clear();clearInterval(watchdog);busy=false;}
  };
  setInterval(()=>void tick(),1200).unref?.();
  return hook;
};
