import assert from "node:assert/strict";
import {setTimeout as sleep} from "node:timers/promises";
import {run, friendlyError, measuredUsage} from "./engine.mjs";

const model = "deepseek-v4-flash";
const models = [{providerID:"deepseek", modelID:model, variants:[]}];
const tools = [{name:"test_tool"}];
const messages = [{role:"user", content:"Use the test tool if needed."}];
const call = value => JSON.stringify({call:{name:"test_tool",arguments:{value}}});
const original = call("discard-me");
const fresh = call("fresh");
const answer = '{"answer":"Finished without the tool."}';
const tokens = {input:20, output:3, reasoning:2, cache:{read:4,write:1}, total:30};

for (const fixture of [
  {name:"leading prose", first:`Let me use the test tool now. ${original}`, retry:fresh, pause:true},
  {name:"trailing prose", first:`${original}\nThen I will check the result.`, retry:fresh},
  {name:"fenced call after prose", first:`First, use the tool.\n\x60\x60\x60json\n${original}\n\x60\x60\x60`, retry:answer},
  {name:"embedded DSML", first:'I will use it. <｜DSML｜tool_calls><｜DSML｜invoke name="test_tool"></｜DSML｜invoke></｜DSML｜tool_calls>', retry:fresh},
  {name:"noncanonical DSML browser request needs retry", first:'<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ invoke name="execute">\n<｜｜DSML｜｜ parameter name="code" string="true">return 1;</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>', retry:fresh},
  {name:"truncated JSON", first:original.slice(0,-1), retry:fresh, stream:false},
  {name:"second mixed response", first:`Try this. ${original}`, retry:`Try again. ${original}`, error:"upstream_incomplete_tool_request"},
  {name:"second prose response", first:`Try this. ${original}`, retry:"Still working on it.", error:"upstream_incomplete_tool_request"},
  {name:"unlisted tool on retry", first:`Try this. ${original}`, retry:fresh.replace("test_tool","unknown"), error:"native_invalid_tool_call"},
  {name:"two calls on retry", first:`Try this. ${original}`, retry:`${fresh}\n${original}`, error:"upstream_incomplete_tool_request"},
  {name:"cancellation before retry", first:`Try this. ${original}`, cancelled:true, error:"bridge_job_cancelled"},
  {name:"whole call", first:fresh, expectedCall:true},
  {name:"final prefix with browser call on its own line", first:'FINAL_ANSWER: Opening the page.\n{"call":{"name":"execute","arguments":{"code":"bogus"}}}', retry:fresh},
  {name:"unknown browser tool triggers fresh request", first:'{"call":{"name":"execute","arguments":{"code":"bogus"}}}', retry:fresh},
  {name:"literal fenced example stays text", first:`FINAL_ANSWER: Example:\n\x60\x60\x60json\n${original}\n\x60\x60\x60`, sent:`Example:\n\x60\x60\x60json\n${original}\n\x60\x60\x60`},
  {name:"browser unavailable before discovery", first:"Cannot open the page: browser tools are not in the catalog.", retry:fresh, browser:true},
  {name:"ordinary prose", first:"I can answer this without the test tool."},
  {name:"explicit answer quotes a call", first:`FINAL_ANSWER: Example ${original}`, sent:`Example ${original}`},
]) {
  const prompts = [], deltas = [], stages = [];
  let receive, usage;
  const ctx = {client:{session:{
    create:async () => ({data:{id:"same-session"}}),
    prompt:async prompt => {
      prompts.push(prompt);
      const text = prompts.length === 1 ? fixture.first : fixture.retry;
      if (prompts.length === 1) {
        receive?.({type:"session.text.delta", properties:{delta:text.slice(0,30)}});
        if (fixture.pause) {
          await sleep(125);
          assert.deepEqual(deltas, []);
        }
        receive?.({type:"session.text.delta", properties:{delta:text.slice(30)}});
      }
      return {data:{parts:[{type:"text",text}], info:{tokens}}};
    },
  }}};
  const job = {model,tools:fixture.browser?[...tools,{name:"execute"}]:tools,
    messages:fixture.browser?[{role:"user",content:"Открой http://localhost:39003/ во встроенном браузере."}]:messages,
    stream:fixture.stream ?? true};
  const execute = () => run(ctx, ".", job, models, stage => stages.push(stage),
    (_, listener) => {
      receive = listener;
      return () => {receive = undefined;};
    }, delta => deltas.push(delta), (...attempts) => {usage = measuredUsage(...attempts);},
    {assertActive:() => {
      if (fixture.cancelled && stages.includes("retrying_tool_format")) throw new Error("bridge_job_cancelled");
    }});

  if (fixture.error) await assert.rejects(execute, new RegExp(fixture.error));
  else {
    const result = await execute();
    if (fixture.retry === fresh || fixture.expectedCall) assert.deepEqual(result, JSON.parse(fresh));
    else if (fixture.retry === answer) assert.deepEqual(result, JSON.parse(answer));
    else assert.deepEqual(result, {answer:fixture.sent ?? fixture.first});
    assert.equal(usage?.total_tokens, fixture.retry ? 60 : 30);
  }
  assert.equal(prompts.length, fixture.retry ? 2 : 1);
  assert.ok(prompts.every(p => p.body.tools["*"] === false && p.path.id === "same-session"));
  if (fixture.retry) assert.ok(!prompts[1].body.parts[0].text.includes("discard-me"));
  if (fixture.browser) assert.match(prompts[1].body.parts[0].text,/Call execute with its documented discovery helper/);
  assert.equal(deltas.join(""), "");
  assert.equal(receive, undefined);
  console.log(`PASS ${fixture.name}`);
}

assert.equal(measuredUsage(tokens, undefined), undefined);
assert.deepEqual(measuredUsage(tokens, tokens), {
  prompt_tokens:50, completion_tokens:10, total_tokens:60,
  prompt_tokens_details:{cached_tokens:8}, completion_tokens_details:{reasoning_tokens:4},
});
assert.equal(friendlyError(new Error("upstream_incomplete_tool_request")), "UPSTREAM_TOOL_FORMAT");

const alternate='<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ invoke name="execute">\n<｜｜DSML｜｜ parameter name="code" string="true">return 1;</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>';
const model41="deepseek-v4.1-flash";
let alternateReplies=[];
const alternateCtx={client:{session:{create:async()=>({data:{id:"alt"}}),prompt:async()=>({data:{parts:[{type:"text",text:alternateReplies.shift()}]}})}}};
const runAlternate=()=>run(alternateCtx,".",{model:model41,messages,tools:[{name:"execute"}]},[{providerID:"deepseek",modelID:model41,variants:[]}],()=>{});
alternateReplies=[alternate];
assert.deepEqual(await runAlternate(),{call:{name:"execute",arguments:Object.assign(Object.create(null),{code:"return 1;"})}});
alternateReplies=[`Surrounding prose. ${alternate}`,alternate.replace('name="execute"','name="unlisted"')];
await assert.rejects(runAlternate,/native_invalid_tool_call/);
console.log("PASS DeepSeek V4.1 accepts only the complete alternate envelope with an advertised tool");

const group = {calls:[JSON.parse(original).call,JSON.parse(fresh).call]};
const ctx = {client:{session:{
  create:async () => ({data:{id:"group"}}),
  prompt:async () => ({data:{parts:[{type:"text",text:JSON.stringify(group)}]}}),
}}};
const executeGroup = parallelToolCalls => run(ctx,".",{model,tools,messages,parallelToolCalls},models,()=>{});
assert.deepEqual(await executeGroup(true),group);
await assert.rejects(()=>executeGroup(false),/native_invalid_tool_call/);

const schemaTools=[{
  name:"bash",
  parameters:{type:"object",properties:{command:{type:"string"},description:{type:"string"}},required:["command","description"],additionalProperties:false},
}];
let retryPrompts=[], schemaReplies=[];
const schemaCtx={client:{session:{
  create:async()=>({data:{id:"schema"}}),
  prompt:async(req)=>{retryPrompts.push(req.body.parts[0].text); return {data:{parts:[{type:"text",text:schemaReplies.shift()}]}};},
}}};
// 1) Missing required argument triggers guided retry
retryPrompts=[]; schemaReplies=[
  '{"call":{"name":"bash","arguments":{"command":"git status"}}}',
  '{"call":{"name":"bash","arguments":{"command":"git status","description":"Check repo status"}}}',
];
const r1=await run(schemaCtx,".",{model:model41,tools:schemaTools,messages},[{providerID:"deepseek",modelID:model41,variants:[]}],()=>{});
assert.equal(r1.call.arguments.description,"Check repo status");
assert.match(retryPrompts[1],/Missing required parameter\(s\) \[description\]/);
// 2) Unescaped Windows path backslash in JSON triggers backslash-escape hint
retryPrompts=[]; schemaReplies=[
  '{"call":{"name":"bash","arguments":{"command":"cd C:\\Users\\test\\proj","description":"Open folder"}}}'.replace("\\\\Users\\\\test\\\\proj","\\Users\\test\\proj"),
  '{"call":{"name":"bash","arguments":{"command":"cd C:\\\\Users\\\\test\\\\proj","description":"Open folder"}}}',
];
const r2=await run(schemaCtx,".",{model:model41,tools:schemaTools,messages},[{providerID:"deepseek",modelID:model41,variants:[]}],()=>{});
assert.equal(r2.call.arguments.command,"cd C:\\Users\\test\\proj");
assert.match(retryPrompts[1],/escape backslashes/);
// 3) Multiple calls when parallel is disabled triggers single-call hint
retryPrompts=[]; schemaReplies=[
  JSON.stringify({calls:[{name:"bash",arguments:{command:"a",description:"a"}},{name:"bash",arguments:{command:"b",description:"b"}}]}),
  '{"call":{"name":"bash","arguments":{"command":"a","description":"a"}}}',
];
const r3=await run(schemaCtx,".",{model:model41,tools:schemaTools,messages,parallelToolCalls:false},[{providerID:"deepseek",modelID:model41,variants:[]}],()=>{});
assert.equal(r3.call.arguments.command,"a");
assert.match(retryPrompts[1],/Only one tool call is allowed/);
console.log("PASS guided retry recovers missing required args, unescaped Windows paths, and disabled parallel calls");
