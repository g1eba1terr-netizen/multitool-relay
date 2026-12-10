import assert from "node:assert/strict";
import {setTimeout as sleep} from "node:timers/promises";
import {run,decodeDeepSeekCall,decodeNativeToolCall} from "./engine.mjs";
const models=[{providerID:"deepseek",modelID:"deepseek-v4.1-flash",variants:["low"]},{providerID:"gigachat",modelID:"GigaChat-3.5-Ultra-Reasoning",variants:[]}];
for (const [name,tools,first,last,want] of [
 ["text",[],"Привет"," мир!","Привет мир!"],
 ["withTools",[{name:"fake"}],"FINAL_ANSWER: Привет"," мир!",""],
 ["plainWithTools",[{name:"fake"}],"Ordinary prose begins immediately with a longer sentence"," and does not call any tools.",""],
 ["dsml",[{name:"fake"}],"<｜DSML｜tool_calls>\n<｜DSML｜invoke name=\"fake\">","\n</｜DSML｜invoke>\n</｜DSML｜tool_calls>",""],
 ["wrappedJSON",[{name:"fake"}],"<json>\n",'{\"call\":{\"name\":\"fake\",\"arguments\":{}}}\n</json>',""],
 ["gcml",[{name:"shell"}],'<｜GCML｜tool_calls>\n<｜GCML｜invoke name="shell">\n<｜GCML｜parameter name="command" string="true">','python -B qa_doctor.py</｜GCML｜parameter>\n</｜GCML｜invoke>\n</｜GCML｜tool_calls>',""],
 ["tool",[{name:"fake"}],'{"call":','{"name":"fake","arguments":{}}}',""],
]) {
 let recv,ending=false,values=[];
 const job={model:name==="gcml"?"gigachat-4-moa":models[0].modelID,stream:true,tools,messages:[{role:"user",content:"test"}]};
 const ctx={client:{session:{
  create:async()=>({data:{id:"test-session"}}),
  prompt:async()=>{const a={sessionID:"test-session",messageID:"assistant",partID:"assistant-text",field:"text"};
    recv?.({type:"message.updated",properties:{info:{role:"assistant",id:"assistant"}}});
    recv?.({type:"message.part.updated",properties:{part:{type:"reasoning",sessionID:"test-session",messageID:"assistant",id:"thoughts"}}});
    recv?.({type:"message.part.delta",properties:{...a,partID:"thoughts",delta:"NOT DISPLAYABLE EVEN WITH FIELD TEXT"}});
    recv?.({type:"message.part.delta",properties:{...a,messageID:"user",delta:"NOT OUTPUT"}});
    recv?.({type:"message.part.updated",properties:{part:{type:"text",sessionID:"test-session",messageID:"assistant",id:"assistant-text"}}});
    recv?.({type:"message.part.delta",properties:{...a,field:"reasoning",delta:"HIDDEN"}});
    recv?.({type:"message.part.delta",properties:{...a,delta:first}});
    await sleep(125);
    if(want)assert.equal(values.length,1);
    recv?.({type:"message.part.delta",properties:{...a,delta:last}});
    await sleep(125);ending=true;
    return {data:{parts:[{type:"text",text:first+last}],info:{}}};
  }
 }}};
 const value=await run(ctx,".",job,models,()=>{},(_,cb)=>{recv=cb;return()=>{recv=undefined;};},async d=>{assert.equal(ending,false);values.push(d);});
 assert.equal(values.join(""),want);
 if(name==="plainWithTools")assert.deepEqual(value,{answer:first+last});
 if(name==="withTools")assert.deepEqual(value,{answer:"Привет мир!"});
 if(name==="gcml"){assert.equal(value.call.name,"shell");assert.equal(value.call.arguments.command,"python -B qa_doctor.py");}
 if(name==="tool"||name==="dsml"||name==="wrappedJSON")assert.equal(value.call.name,"fake");
 assert.equal(recv,undefined);
 console.log("PASS "+name);
}


const wrap=(name,body)=>'<｜DSML｜tool_calls><｜DSML｜invoke name="'+name+'">'+body+'</｜DSML｜invoke></｜DSML｜tool_calls>';
const param=(n,t,v)=>'<｜DSML｜parameter name="'+n+'" string="'+t+'">'+v+'</｜DSML｜parameter>';
const toolset=[{name:"csvqa_replace_source"}];
const obj=decodeDeepSeekCall(wrap("csvqa_replace_source",param("source","true","  a\n")+param("limit","false","2")),toolset);
assert.equal(obj.call.arguments.source,"  a\n");
assert.equal(obj.call.arguments.limit,2);
assert.throws(()=>decodeDeepSeekCall(wrap("no_tool",""),toolset));
assert.throws(()=>decodeDeepSeekCall(wrap("csvqa_replace_source",param("a","true","1")+param("a","true","2")),toolset));
assert.throws(()=>decodeDeepSeekCall(wrap("csvqa_replace_source",param("__proto__","false","{}")),toolset));
assert.throws(()=>decodeDeepSeekCall(wrap("csvqa_replace_source","")+wrap("csvqa_replace_source",""),toolset));
console.log("PASS strict DeepSeek DSML parser");

const real='<｜GCML｜tool_calls>\n<｜GCML｜invoke name="shell">\n<｜GCML｜parameter name="command" string="true">python -B qa_doctor.py</｜GCML｜parameter>\n</｜GCML｜invoke>\n</｜GCML｜tool_calls>';
assert.throws(()=>decodeNativeToolCall(real,[{name:"read"}],"GCML"));
assert.throws(()=>decodeNativeToolCall(real.replace("</｜GCML｜invoke>",""),[{name:"shell"}],"GCML"));
assert.throws(()=>decodeNativeToolCall(real+real,[{name:"shell"}],"GCML"));
assert.throws(()=>decodeNativeToolCall(real,[{name:"shell"}],"DSML"));
const second='<｜GCML｜invoke name="read"></｜GCML｜invoke>';
const multi=real.replace('</｜GCML｜tool_calls>',second+'</｜GCML｜tool_calls>');
const multiTools=[{name:"shell"},{name:"read"}];
assert.throws(()=>decodeNativeToolCall(multi,multiTools,"GCML"));
assert.deepEqual(decodeNativeToolCall(multi,multiTools,"GCML",true).calls.map(call=>call.name),["shell","read"]);
console.log("PASS reject unlisted, incomplete, multiple and wrong-dialect GCML calls");
