import os,sys,json,time,socket,tempfile,subprocess,shutil,http.client,threading,concurrent.futures
from pathlib import Path
from setup_global import ensure_vendor
root0=Path(__file__).parent
with tempfile.TemporaryDirectory(prefix="mt-hardening-test-") as td:
 root=Path(td);shutil.copyfile(root0/'bridge.py',root/'bridge.py');(root/'local.key').write_text('audit-fixture')
 ensure_vendor(root)
 with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 proc=subprocess.Popen([sys.executable,str(root/'bridge.py'),'serve'],cwd=root,env={**os.environ,'MT_BRIDGE_PORT':str(port)},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 h={'Authorization':'Bearer audit-fixture','Content-Type':'application/json'}
 def req(path,body=None,headers=None,raw=None):
  c=http.client.HTTPConnection('127.0.0.1',port,timeout=6)
  try:
   c.request('POST' if body is not None or raw is not None else 'GET',path,raw if raw is not None else json.dumps(body).encode() if body is not None else None,{**h,**(headers or {})})
   r=c.getresponse();return r.status,json.loads(r.read())
  finally:c.close()
 def post(b,**kw):return req('/v1/chat/completions',b,**kw)
 def make_client(b):
  raw=json.dumps(b).encode()
  c=socket.create_connection(('127.0.0.1',port),timeout=4)
  c.sendall((f'POST /v1/chat/completions HTTP/1.1\r\nHost: localhost\r\nAuthorization: audit-placeholder\r\nContent-Type: application/json\r\nContent-Length: {len(raw)}\r\n\r\n').replace('audit-placeholder','Bearer audit-fixture').encode()+raw)
  return c
 def wait_inactive(id):
  end=time.monotonic()+3
  while time.monotonic()<end:
   if req('/status',{'id':id})[1]['status']=='inactive':return
   time.sleep(.04)
  raise AssertionError("disconnected job still active")
 def claim():
  c,j=req('/claim',{});assert c==200 and j['status']=='job',(c,j)
  return j
 def mock(b,result,headers=None):
  with concurrent.futures.ThreadPoolExecutor() as pool:
   f=pool.submit(post,b,headers=headers)
   job=claim()
   assert req('/finish',{'id':job['id'],'result':result})[0]==200
   c,r=f.result(timeout=7)
   assert req('/finish',{'id':job['id'],'result':result})[0] in (409,410)
   return c,r
 msg={'model':'deepseek-v4.1-flash','messages':[{'role':'user','content':'safe fixture'}]}
 tool={'type':'function','function':{'name':'fixture','parameters':{'type':'object','properties':{'path':{'type':'string'},'count':{'type':'integer','minimum':1},'options':{'type':'object','properties':{'enabled':{'type':'boolean'}},'required':['enabled'],'additionalProperties':False}},'required':['path','count','options'],'additionalProperties':False}}}
 good={'path':'file.txt','count':1,'options':{'enabled':True}}
 def call(name,args):return {'call':{'name':name,'arguments':args}}
 try:
  for _ in range(40):
   try:
    if req('/v1/models')[0]==200:break
   except OSError:time.sleep(.1)
  for args,count in [(good,200),({**good,'path':9},422),({**good,'count':0},422),({**good,'options':{'enabled':'true'}},422),({**good,'options':{}},422),({**good,'extra':1},422),(None,422)]:
   c,r=mock({**msg,'tools':[tool]},call('fixture',args));assert c==count,(c,r)
  assert mock({**msg,'tools':[tool]},call('not-allowed',good))[0]==422
  # Standard schema local references work without network retrieval.
  refs={'type':'object','$defs':{'name':{'type':'string'}},'properties':{'name':{'$ref':'#/$defs/name'}},'required':['name']}
  assert mock({**msg,'tools':[{'type':'function','function':{'name':'fixture','parameters':refs}}]},call('fixture',{'name':'x'}))[0]==200
  from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
  requests=[]
  class RefProbe(BaseHTTPRequestHandler):
   def log_message(self,*args):pass
   def do_GET(self):
    requests.append(self.path); raw=b'{}'
    self.send_response(200); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
  target=ThreadingHTTPServer(('127.0.0.1',0),RefProbe)
  watch=threading.Thread(target=target.serve_forever,daemon=True);watch.start()
  try:
   refs2={'$ref':f'http://127.0.0.1:{target.server_port}/schema.json'}
   assert mock({**msg,'tools':[{'type':'function','function':{'name':'fixture','parameters':refs2}}]},call('fixture',{'name':'x'}))[0]==422
   assert requests==[], requests
  finally:target.shutdown();target.server_close();watch.join(2)
  print("PASS strict recursive schema, unsupported name, local references and no remote lookup policy",flush=True)
  for m in ({**msg,'tools':7},{**msg,'tools':[tool,tool]},{**msg,'tools':[{'type':'function','function':{'name':'fixture','parameters':{'type':'inexistent'}}}]}):
   assert post(m)[0]==400
  for raw in (b'{"model":"a","model":"b"}',b'{"number":NaN}',b'{"number":1e999}'):
   assert req('/v1/chat/completions',raw=raw)[0]==400
  print("PASS malformed request/catalog is a clean 400",flush=True)
  # A malformed past turn must not take either a queue slot or a replay key.
  for row in (dict(role='assistant',content='',tool_calls=1), dict(role='assistant',content='',tool_calls=['bad']),
              dict(role='tool',content='synthetic',tool_call_id=[])):
   assert post({**msg,'messages':[row]},headers={'Idempotency-Key':'bad-history'})[0]==400
  assert mock(msg,'valid history',headers={'Idempotency-Key':'bad-history'})[0]==200
  print("PASS malformed history is rejected before reserving slots or replay keys",flush=True)
  clients=[]; ids=[]
  for _ in range(4):
   c=make_client(msg);clients.append(c);ids.append(claim()['id'])
  assert post(msg)[0]==429
  assert req('/status',{'id':ids[0]})[1]['status']=='running'
  clients[0].shutdown(socket.SHUT_RDWR);clients[0].close()
  wait_inactive(ids[0])
  assert req('/finish',{'id':ids[0],'result':'late'})[0]==410
  assert mock(msg,'accepted after disconnect')[0]==200
  for id in ids[1:]:assert req('/finish',{'id':id,'result':'done'})[0]==200
  for c in clients[1:]:c.close()
  c=make_client({**msg,'messages':[{'role':'user','content':'queued to cancel'}]})
  time.sleep(.2);c.shutdown(socket.SHUT_RDWR);c.close();time.sleep(.35)
  q=make_client(msg)
  j=claim();assert j['messages'][0]['content']=='safe fixture';assert req('/finish',{'id':j['id'],'result':'done'})[0]==200
  q.close()
  print("PASS queued disconnect never claimed; active disconnect frees a slot; late completion rejected",flush=True)
  first={'Idempotency-Key':'harness-same-request'}
  assert post({**msg,'tools':7},headers=first)[0]==400
  assert mock(msg,'once',headers=first)[0]==200
  race=concurrent.futures.ThreadPoolExecutor(max_workers=4)
  try:
   assert [f.result(timeout=7)[0] for f in [race.submit(post,msg,headers=first) for _ in range(4)]]==[409]*4
  finally:race.shutdown()
  assert mock(msg,'different key',headers={'Idempotency-Key':'harness-different'})[0]==200
  racekey={'Idempotency-Key':'harness-first-admission-race'}
  with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
   waiting=[pool.submit(post,msg,headers=racekey) for _ in range(4)]
   j=claim()
   assert req('/finish',{'id':j['id'],'result':'exactly one admission'})[0]==200
   assert sorted(f.result(timeout=7)[0] for f in waiting)==[200,409,409,409]
  assert mock(msg,'new without header')[0]==200
  print("PASS duplicate finish rejected and explicit idempotency key prevents replay; new requests still work",flush=True)
 finally:
  proc.terminate();proc.wait(5)

