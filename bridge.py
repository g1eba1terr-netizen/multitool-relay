import os,sys,json,threading,queue,uuid,time,urllib.request,hmac,re,base64,binascii,socket,select,hashlib,math
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from collections import deque
from dataclasses import dataclass
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/"vendor-r73"))
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry
PORT=int(os.environ.get("MT_BRIDGE_PORT","37923"))
MEDIA_PROBE=False
MODELS=('deepseek-v4.1-flash','deepseek-v4-flash','gigachat-4','gigachat-4-moa')
jobs={}
pending=deque()
lock=threading.Lock()
has_job=threading.Condition(lock)
keys={}
KEY_TTL=600
KEY_CAPACITY=512
MAX_QUEUE_WAIT=60
REQUEST_DEADLINE=180
@dataclass
class Job:
 payload:dict
 replies:queue.Queue
 stream:bool
 deadline:float
 claim_by:float
 phase:str="queued"

def strict_pairs(pairs):
 out={}
 for k,v in pairs:
  if k in out:raise ValueError("duplicate JSON key")
  out[k]=v
 return out

def reject_number(value):
 raise ValueError("non-finite number")

def strict_float(value):
 number=float(value)
 if not math.isfinite(number):raise ValueError("non-finite number")
 return number

def prepare_tools(d):
 incoming=d.get('tools',[])
 if not isinstance(incoming,list) or len(incoming)>128:raise ValueError("tools must be an array of at most 128 entries")
 tools={}; validators={}
 if d.get('tool_choice')=='none':return tools,validators
 for item in incoming:
  f=item.get('function') if isinstance(item,dict) else None
  name=f.get('name') if isinstance(f,dict) else None
  if not isinstance(name,str) or not re.fullmatch(r'[\w-]{1,64}',name,re.ASCII) or name in tools:
   raise ValueError("Invalid or duplicate tool name")
  schema=f.get('parameters',{})
  if not isinstance(schema,dict) or len(json.dumps(schema))>128000:raise ValueError("Invalid tool schema")
  try: Draft202012Validator.check_schema(schema)
  except (SchemaError,RecursionError,TypeError,ValueError):raise ValueError("Invalid tool schema") from None
  tools[name]=f
  validators[name]=Draft202012Validator(schema,registry=Registry())
 return tools,validators

gate=threading.BoundedSemaphore(4)
secret=(ROOT/'local.key').read_text().strip()
UPSTREAM_ERRORS={
 'CONTEXT_OVERFLOW':(400,'context_length_exceeded','MultiTool rejected the request: context is too long.'),
 'UPSTREAM_LIMIT':(429,'upstream_limit','MultiTool reported a usage limit or billing restriction.'),
 'MODEL_UNAVAILABLE':(503,'upstream_model_unavailable','The model is not available in MultiTool.'),
 'UPSTREAM_TOOL_FORMAT':(422,'upstream_tool_format','MultiTool returned an invalid tool request. No tool was run.'),
 'UPSTREAM_FAILURE':(502,'upstream_error','MultiTool could not complete the request. No more specific cause was reported.'),
}
def valid_usage(u):
 if not isinstance(u,dict):return None
 p,c,t=(u.get(k) for k in ('prompt_tokens','completion_tokens','total_tokens'))
 if not all(type(v) is int and 0<=v<=10_000_000 for v in (p,c,t)) or p==0 or p+c!=t:return None
 out={'prompt_tokens':p,'completion_tokens':c,'total_tokens':t}
 for group,key,total in [('prompt_tokens_details','cached_tokens',p),('completion_tokens_details','reasoning_tokens',c)]:
  details=u.get(group)
  v=details.get(key) if isinstance(details,dict) else None
  if type(v) is int and 0<=v<=total:out[group]={key:v}
 return out
class Server(BaseHTTPRequestHandler):
 def log_message(self,*args): pass
 def send(self,code,obj):
  raw=json.dumps(obj).encode()
  self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
 def auth(self):
  return hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+secret).encode())
 def do_GET(self):
  if not self.auth(): return self.send(401,{'error':'unauthorized'})
  if self.path=='/v1/models': return self.send(200,{'object':'list','data':[{'id':m,'object':'model','owned_by':'local'} for m in MODELS]})
  return self.send(404,{'error':'not found'})
 def do_POST(self):
  if not self.auth(): return self.send(401,{'error':'unauthorized'})
  try:
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=8500000: return self.send(413,{'error':'invalid body size'})
   self.connection.settimeout(15)
   d=json.loads(self.rfile.read(n),object_pairs_hook=strict_pairs,parse_constant=reject_number,parse_float=strict_float)
   if not isinstance(d,dict): raise ValueError()
  except TimeoutError:return self.send(408,{'error':'request body timed out'})
  except (ConnectionResetError,BrokenPipeError,ConnectionAbortedError):return
  except (ValueError,TypeError,RecursionError): return self.send(400,{'error':'invalid JSON'})
  if self.path=='/claim':
   until=time.monotonic()+25
   found=None
   with has_job:
    while not found:
     while pending:
      jid=pending.popleft()
      job=jobs.get(jid)
      if job and job.phase=="queued" and time.monotonic()<job.claim_by:
       job.phase="running"
       found={'status':'job','id':jid,**job.payload}
       break
     if found:break
     left=until-time.monotonic()
     if left<=0:break
     has_job.wait(left)
   return self.send(200,found or {'status':'idle'})
  if self.path in ('/status','/delta','/finish'):
   jid=d.get('id')
   status,payload=200,{'status':'received'}
   with lock:
    job=jobs.get(jid) if isinstance(jid,str) else None
    if self.path=='/status':
     payload={'status':job.phase if job and time.monotonic()<job.deadline else 'inactive'}
    elif not job or time.monotonic()>=job.deadline:
     status,payload=410,{'error':'job cancelled or expired'}
    elif job.phase!='running':
     status,payload=409,{'error':'job is not accepting results'}
    elif self.path=='/delta':
     delta=d.get('delta')
     if not job.stream or not isinstance(delta,str) or not delta or len(delta)>262144:
      status,payload=400,{'error':'invalid delta'}
     else:
      try:job.replies.put_nowait(('delta',delta))
      except queue.Full:status,payload=429,{'error':'stream buffer full'}
    else:
     answer=d.get('result',d.get('text'))
     if not isinstance(answer,(str,dict)) or not answer:
      status,payload=400,{'error':'invalid result'}
     else:
      try:
       job.replies.put_nowait(('end',(answer,valid_usage(d.get('usage')))))
       job.phase='done'
      except queue.Full:status,payload=429,{'error':'stream buffer full'}
   return self.send(status,payload)
  if self.path!='/v1/chat/completions': return self.send(404,{'error':'not found'})
  model=d.get('model')
  if model not in MODELS: return self.send(404,{'error':{'message':'Model not found.'}})
  variant=self.headers.get('X-MultiTool-Variant') or None
  levels={'deepseek-v4.1-flash':('low','medium','high','max'),'deepseek-v4-flash':('low','medium','high','max'),'gigachat-4':('low','high')}
  if variant and variant not in levels.get(model,()): return self.send(400,{'error':{'message':'Unsupported reasoning level for this model.'}})
  msgs=d.get('messages')
  if not isinstance(msgs,list) or not msgs: return self.send(400,{'error':'messages required'})
  clean=[]
  files=[]
  for m in msgs:
   if not isinstance(m,dict): return self.send(400,{'error':'invalid message'})
   role=m.get('role')
   c=m.get('content')
   if isinstance(c,list):
    chunks=[]
    for part in c:
     if not isinstance(part,dict): return self.send(400,{'error':'Invalid content part.'})
     kind=part.get('type')
     if kind=='text' and isinstance(part.get('text'),str): chunks.append(part['text']); continue
     v=part.get('image_url') if kind=='image_url' else part.get('file') if kind=='file' else None
     url=v.get('url',v.get('file_data')) if isinstance(v,dict) else v
     if not isinstance(url,str) or role not in ('user','tool'):
      return self.send(400,{'error':{'message':'Unsupported attachment. Supply a local PNG, JPEG, WebP or PDF file as a data URL.'}})
     match=re.fullmatch(r'data:(image/(?:png|jpeg|webp)|application/pdf'+(r'|audio/wav|video/mp4' if MEDIA_PROBE else '')+r');base64,([A-Za-z0-9+/=]+)',url)
     if not match: return self.send(400,{'error':'Only inline PNG, JPEG, WebP and PDF data URLs are supported; remote URLs are not fetched.'})
     mime,encoded=match.groups()
     if mime=='application/pdf' and model!='gigachat-4-moa': return self.send(400,{'error':{'message':'PDF is verified only with MultiTool GigaChat 4 MoA.'}})
     try: blob=base64.b64decode(encoded,validate=True)
     except (ValueError,binascii.Error): return self.send(400,{'error':'Invalid attachment encoding.'})
     valid=(mime=='audio/wav' and blob.startswith(b'RIFF') and blob[8:12]==b'WAVE') or (mime=='video/mp4' and blob[4:8]==b'ftyp') or (mime=='image/png' and blob.startswith(b'\x89PNG\r\n\x1a\n')) or (mime=='image/jpeg' and blob.startswith(b'\xff\xd8\xff')) or (mime=='image/webp' and blob.startswith(b'RIFF') and blob[8:12]==b'WEBP') or (mime=='application/pdf' and blob.startswith(b'%PDF-'))
     if not valid or len(blob)>5500000 or len(files)>=4: return self.send(400,{'error':'Invalid file, file too large, or more than four attachments.'})
     ext={'image/png':'png','image/jpeg':'jpg','image/webp':'webp','application/pdf':'pdf','audio/wav':'wav','video/mp4':'mp4'}[mime]
     name=f'attachment-{len(files)+1}.{ext}'
     files.append({'type':'file','mime':mime,'filename':name,'url':url})
     chunks.append(f'[See attached {name}]')
    c='\n'.join(chunks)
   if c is None and role=='assistant' and m.get('tool_calls'): c=''
   if not isinstance(c,str) or role not in ('system','developer','user','assistant','tool'): return self.send(400,{'error':{'message':'Unsupported message type.'}})
   row={'role':role,'content':c}
   for field in ('tool_calls','tool_call_id'):
    if field in m: row[field]=m[field]
   clean.append(row)
  if not clean: return self.send(400,{'error':'no user messages'})
  try: tools,validators=prepare_tools(d)
  except (ValueError,TypeError,RecursionError) as e:return self.send(400,{'error':{'message':str(e),'code':'invalid_tool_catalog'}})
  parallel=d.get('parallel_tool_calls') is True
  tag=self.headers.get('Idempotency-Key')
  digest=None
  if tag is not None:
   if not re.fullmatch(r'[!-~]{1,128}',tag):return self.send(400,{'error':{'code':'invalid_idempotency_key'}})
   digest=hashlib.sha256(tag.encode('ascii')).digest()
  rejection=None
  with lock:
   now=time.monotonic()
   for k in [k for k,v in keys.items() if v<=now]:keys.pop(k,None)
   if digest is not None and digest in keys:rejection=(409,{'error':{'message':'Request key already admitted; do not replay tools blindly.','code':'duplicate_request'}})
   elif digest is not None and len(keys)>=KEY_CAPACITY:rejection=(429,{'error':{'message':'Bridge request ledger is full.','code':'bridge_busy'}})
   elif not gate.acquire(blocking=False):rejection=(429,{'error':{'message':'Bridge request queue is full.','code':'bridge_busy'}})
   elif digest is not None:keys[digest]=now+KEY_TTL
  if rejection:return self.send(*rejection)
  jid=uuid.uuid4().hex
  reply=queue.Queue(maxsize=256)
  streaming=d.get('stream') is True
  started=False
  emitted=''
  began=time.monotonic()
  deadline=began+REQUEST_DEADLINE
  job=Job({'model':model,'variant':variant,'messages':clean,'files':files,'tools':list(tools.values()),'stream':streaming,'parallelToolCalls':parallel},reply,streaming,deadline,began+MAX_QUEUE_WAIT)
  base={'id':'chatcmpl-'+jid,'created':int(time.time()),'model':model}
  def sse(obj):
   self.wfile.write(('data: '+(obj if isinstance(obj,str) else json.dumps(obj))+'\n\n').encode('utf-8'))
   self.wfile.flush()
  def chunk(delta,finish=None):
   sse({**base,'object':'chat.completion.chunk','choices':[{'index':0,'delta':delta,'finish_reason':finish}]})
  def start():
   nonlocal started
   if started:return
   self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.send_header('Cache-Control','no-cache'); self.send_header('Connection','close'); self.end_headers()
   started=True
   chunk({'role':'assistant'})
  def fail(code,message,label='bridge_error'):
   err={'error':{'message':message,'type':label,'code':label}}
   if started:
    sse(err); sse('[DONE]')
   else: self.send(code,err)
  try:
   with has_job:
    jobs[jid]=job
    pending.append(jid)
    has_job.notify()
   while True:
    if self.peer_gone():return
    now=time.monotonic()
    if now>=deadline:raise queue.Empty()
    with lock:
     queue_wait_expired=job.phase=="queued" and now>=job.claim_by
    if queue_wait_expired:return fail(503,"Expired before the MultiTool worker could start.",'bridge_queue_timeout')
    try:kind,result=reply.get(timeout=min(.15,deadline-now))
    except queue.Empty:continue
    if self.peer_gone():return
    if kind=='end':break
    if streaming:
     start()
     chunk({'content':result})
     emitted+=result
   result,usage=result
   if isinstance(result,dict) and isinstance(result.get('error'),str) and result['error'] in UPSTREAM_ERRORS:
    code,label,message=UPSTREAM_ERRORS[result['error']]
    return fail(code,message,label)
   try: delta,finish=translate(result,tools,validators,parallel)
   except (ValueError,TypeError,RecursionError):return fail(422,'Invalid tool response; no tool was dispatched.','upstream_tool_format')
   if streaming:
    if emitted:
     content=delta.get('content')
     if not isinstance(content,str) or not content.startswith(emitted):
      if MEDIA_PROBE and isinstance(content,str):
       cut=next((i for i,(a,b) in enumerate(zip(content,emitted)) if a!=b),min(len(content),len(emitted)))
       diag={'model':model,'variant':variant,'tools':bool(tools),'emitted':len(emitted),'final':len(content),'matching_prefix':cut,'offset_at_final':content.find(emitted[:32]),'offset_at_emitted':emitted.find(content[:32])}
       with (ROOT/'stream-mismatch.log').open('a',encoding='utf-8') as f:f.write(json.dumps(diag)+'\n')
      return fail(502,'MultiTool stream differs from its final response.')
     start()
     if content[len(emitted):]: chunk({'content':content[len(emitted):]})
    else:
     start()
     if 'tool_calls' in delta: chunk({'tool_calls':[dict(x,index=i) for i,x in enumerate(delta['tool_calls'])]})
     elif delta.get('content'): chunk({'content':delta['content']})
    chunk({},finish)
    if usage and isinstance(d.get('stream_options'),dict) and d['stream_options'].get('include_usage') is True:
     sse({**base,'object':'chat.completion.chunk','choices':[],'usage':usage})
    sse('[DONE]')
    return
   self.send(200,{**base,**({'usage':usage} if usage else {}),'object':'chat.completion','choices':[{'index':0,'message':delta,'finish_reason':finish}]})
  except queue.Empty: self.fail_safe(lambda: fail(504,'Timed out waiting for MultiTool to finish.','multitool_timeout'))
  except queue.Full: self.fail_safe(lambda: fail(429,'The local bridge queue is full.','bridge_busy'))
  except (ConnectionResetError,BrokenPipeError,ConnectionAbortedError): pass
  finally:
   with lock:
    jobs.pop(jid,None)
    if job.phase=="queued":
     try:pending.remove(jid)
     except ValueError:pass
    gate.release()
 def peer_gone(self):
  try:
   readable,_,_=select.select([self.connection],[],[],0)
   return bool(readable) and not self.connection.recv(1,socket.MSG_PEEK)
  except OSError:return True
 def fail_safe(self,op):
  try:op()
  except (ConnectionResetError,BrokenPipeError,ConnectionAbortedError):pass
def translate(result,tools,validators,parallel=False):
 if isinstance(result,str): return {'role':'assistant','content':result},'stop'
 if 'error' in result: raise ValueError(str(result['error'])[:100])
 if 'calls' in result:
  actions=result['calls']
  if not parallel or set(result)!={'calls'} or not isinstance(actions,list) or len(actions)<2:
   raise ValueError('Invalid or disabled parallel tool call group.')
 else:
  if isinstance(result.get('answer'),str) and result['answer'].strip(): return {'role':'assistant','content':result['answer']},'stop'
  actions=[result.get('call')]
 calls=[]
 for action in actions:
  if not isinstance(action,dict) or not isinstance(action.get('name'),str) or action['name'] not in tools:
   raise ValueError('MultiTool did not return an allowed tool name.')
  name=action['name']
  args=action.get('arguments')
  if not isinstance(args,dict): raise ValueError('Tool arguments must be an object.')
  try:validators[name].validate(args)
  except Exception:raise ValueError("Tool arguments do not match the declared schema") from None
  calls.append({'id':'call_'+uuid.uuid4().hex,'type':'function','function':{'name':name,'arguments':json.dumps(args)}})
 with (ROOT/'actions.log').open('a',encoding='ascii') as log:
  log.writelines(call['function']['name']+'\n' for call in calls)
 return {'role':'assistant','content':None,'tool_calls':calls},'tool_calls'
def post(path,data,timeout=28):
 req=urllib.request.Request(f'http://127.0.0.1:{PORT}'+path,json.dumps(data).encode(),{'Authorization':'Bearer '+secret,'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=timeout) as r: return json.load(r)
def mcp():
 tools=[{'name':'claim','description':'Wait for and receive one local OpenCode text job. No files or external tools are required.','inputSchema':{'type':'object','properties':{},'additionalProperties':False}},{'name':'finish','description':'Return your text answer to the local bridge.','inputSchema':{'type':'object','properties':{'id':{'type':'string'},'text':{'type':'string'}},'required':['id','text'],'additionalProperties':False}}]
 for line in sys.stdin:
  try:
   x=json.loads(line)
   if 'id' not in x: continue
   m=x.get('method'); p=x.get('params',{}); err=False
   if m=='initialize': r={'protocolVersion':p.get('protocolVersion','2024-11-05'),'capabilities':{'tools':{}},'serverInfo':{'name':'local-text-bridge','version':'0.1.0'}}
   elif m=='ping': r={}
   elif m=='tools/list': r={'tools':tools}
   elif m=='tools/call' and p.get('name') in ('claim','finish'):
    try: v=post('/'+p['name'],p.get('arguments',{}))
    except Exception as e: v={'status':'bridge_error','message':str(e)}; err=True
    r={'content':[{'type':'text','text':json.dumps(v,ensure_ascii=False)}],'isError':err}
   else: r=None
   resp={'jsonrpc':'2.0','id':x['id']}
   if r is None: resp['error']={'code':-32601,'message':'method not found'}
   else: resp['result']=r
   print(json.dumps(resp,ensure_ascii=True),flush=True)
  except (ValueError,TypeError,KeyError): continue
if __name__=='__main__':
 if sys.argv[1]=='serve': ThreadingHTTPServer(('127.0.0.1',PORT),Server).serve_forever()
 elif sys.argv[1]=='mcp': mcp()


