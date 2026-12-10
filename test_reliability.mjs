import assert from "node:assert/strict";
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
