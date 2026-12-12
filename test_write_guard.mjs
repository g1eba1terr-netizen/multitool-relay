import assert from "node:assert/strict";
import {run} from "./engine.mjs";
const model="deepseek-v4.1-flash",models=[{providerID:"deepseek",modelID:model,variants:[]}];
const call=(path="proof.txt",content="marker")=>JSON.stringify({call:{name:"write",arguments:{path,content}}});
const good="Wrote file successfully: proof.txt";
const latest=[{role:"user",content:"Create proof.txt."},{role:"assistant",content:"",tool_calls:[{id:"call-1",function:{name:"write",arguments:'{"content":"marker","path":"proof.txt"}'}}]},{role:"tool",tool_call_id:"call-1",content:good}];
for(const c of [
    {label:"verified duplicate resolved",retry:"FINAL_ANSWER: saved",expected:{answer:"saved"}},
    {label:"verified duplicate is not issued twice",retry:call(),expected:{answer:good}},
    {label:"different work allowed",retry:call("next.txt"),expected:JSON.parse(call("next.txt"))},
    {label:"new turn unaffected",turn:[...latest,{role:"user",content:"Now repeat that write."}],expected:JSON.parse(call())},
    {label:"failed write unaffected",turn:[...latest.slice(0,2),{...latest[2],content:"Error: permission denied"}],expected:JSON.parse(call())},
]){
    const seen=[];
    const ctx={client:{session:{create:async()=>({data:{id:"fixture"}}),prompt:async req=>{
      seen.push(req);return {data:{parts:[{type:"text",text:seen.length===1?call():c.retry}]}};
    }}}};
    const out=await run(ctx,".",{model,tools:[{name:"write"}],messages:c.turn??latest},models,()=>{},async()=>()=>{},()=>{},()=>{},{});
    assert.deepEqual(out,c.expected);
    assert.equal(seen.length,c.retry?2:1);
    console.log("PASS "+c.label);
}

