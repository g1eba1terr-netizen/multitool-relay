import assert from "node:assert/strict";
import {run,friendlyError} from "./engine.mjs";
const models=[{providerID:"gigachat",modelID:"GigaChat-3.5-Ultra-Reasoning",variants:[]}];
const job={model:"gigachat-4-moa",stream:true,tools:[{name:"shell"}],
messages:[{role:"user",content:"Run the supplied test once."}]};
const broken='{"call":{"name":"shell","arguments":{"command":"python -B qa_doctor.py"}}';
const valid=broken+"}";
for(const x of [
 {name:"complete once",answers:[valid],count:1,call:true},
 {name:"same session retry once",answers:[broken,valid],count:2,call:true},
 {name:"truncated a second time",answers:[broken,broken],count:2,error:"upstream_incomplete_tool_request"},
 {name:"retry cannot approve unlisted tool",answers:[broken,valid.replace('"shell"','"unknown"')],count:2,error:"native_invalid_tool_call"},
 {name:"retry cannot approve array arguments",answers:[broken,'{"call":{"name":"shell","arguments":[]}}'],count:2,error:"native_invalid_tool_call"},
 {name:"truncated call key",answers:['{"cal',valid],count:2,call:true},
 {name:"unlisted tool",answers:[valid.replace('"shell"','"unknown"')],count:1,error:"native_invalid_tool_call"},
 {name:"array arguments",answers:['{"call":{"name":"shell","arguments":[]}}'],count:1,error:"native_invalid_tool_call"},
 {name:"broken JSON wrapper",answers:["<json>"+broken,valid],count:2,call:true},
 {name:"broken GCML wrapper",answers:['<｜GCML｜tool_calls><｜GCML｜invoke name="shell">',valid],count:2,call:true},
 {name:"ordinary prose not replayed",answers:["I do not need a tool to answer."],count:1,text:true},
 {name:"complete with unexpected extra fields",answers:[valid.slice(0,-1)+',"extra":1}'],count:1,error:"native_invalid_tool_call"},
]){
 let recv,calls=[],sent=[],marks=[];
 const ctx={client:{session:{create:async()=>({data:{id:"same"}}),prompt:async p=>{
   const i=calls.length;calls.push(p);
   if(i===0)recv?.({type:"session.text.delta",properties:{delta:x.answers[i]}});
   return {data:{info:{},parts:[{type:"text",text:x.answers[i]}]}};
 }}}};
 const exec=()=>run(ctx,".",job,models,m=>marks.push(m),async(_,cb)=>{recv=cb;return()=>{recv=undefined;};},async d=>sent.push(d));
 if(x.error)await assert.rejects(exec,new RegExp(x.error));
 else {
   const result=await exec();
   if(x.call){assert.equal(result.call.name,"shell");assert.equal(result.call.arguments.command,"python -B qa_doctor.py");}
   if(x.text)assert.equal(result.answer,x.answers[0]);
 }
 assert.equal(calls.length,x.count);
 assert.ok(calls.every(p=>p.body.tools["*"]===false&&p.path.id==="same"));
 assert.equal(marks.filter(m=>m==="retrying_tool_format").length,x.count-1);
 if(!x.text)assert.deepEqual(sent,[]);
 assert.equal(recv,undefined);
 console.log("PASS "+x.name);
}
assert.equal(friendlyError(new Error("upstream_incomplete_tool_request")),"UPSTREAM_TOOL_FORMAT");


