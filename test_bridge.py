import tempfile,subprocess,time,json,sys,os,urllib.request,threading,shutil,socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from setup_global import ensure_vendor
def test():
 with tempfile.TemporaryDirectory() as td:
  root=Path(td)
  ensure_vendor(root)
  shutil.copyfile(Path(__file__).parent/'bridge.py',root/'bridge.py')
  (root/'local.key').write_text('synthetic-only')
  with socket.socket() as s:
   s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
  def req(path,body=None):
   return urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}'+path,None if body is None else json.dumps(body).encode(),{'Authorization':'Bearer synthetic-only','Content-Type':'application/json'}),timeout=10)
  proc=subprocess.Popen([sys.executable,str(root/'bridge.py'),'serve'],env={**os.environ,'MT_BRIDGE_PORT':str(port)})
  try:
   for _ in range(30):
    try:
     with req('/v1/models') as response: assert response.status==200
     break
    except OSError: time.sleep(.15)
   sentDone=threading.Event();seen=threading.Event()
   def runner():
    with req('/claim',{}) as r: job=json.load(r)
    assert job['stream']
    for delta in ['Hello',' мир']:
     with req('/delta',{'id':job['id'],'delta':delta}) as r: assert r.status==200
    assert seen.wait(5),'first output did not arrive before worker finish'
    with req('/finish',{'id':job['id'],'usage':{'prompt_tokens':100,'completion_tokens':5,'total_tokens':105,'prompt_tokens_details':{'cached_tokens':30}},'result':'Hello мир!'}) as r: assert r.status==200
    sentDone.set()
   t=threading.Thread(target=runner,daemon=True);t.start()
   d={'model':'deepseek-v4.1-flash','messages':[{'role':'user','content':'request'}],'stream':True,'stream_options':{'include_usage':True}}
   chunks=[]; usage=None
   with req('/v1/chat/completions',d) as r:
    for line in r:
     if not line.startswith(b'data: '):continue
     payload=line[6:].strip()
     if payload==b'[DONE]':break
     parsed=json.loads(payload)
     if not parsed['choices']:
      usage=parsed['usage'];continue
     item=parsed['choices'][0]
     if item['delta'].get('content'):
      if not chunks: assert not sentDone.is_set();seen.set()
      chunks.append(item['delta']['content'])
   t.join(5)
   assert chunks==['Hello',' мир','!'],chunks
   assert usage['total_tokens']==105 and usage['prompt_tokens_details']['cached_tokens']==30
   print('PASS HTTP SSE, Unicode, suffix and requested usage')
   def fail_runner():
    with req('/claim',{}) as r:job=json.load(r)
    with req('/finish',{'id':job['id'],'result':{'error':'CONTEXT_OVERFLOW'}}) as r:assert r.status==200
   tf=threading.Thread(target=fail_runner,daemon=True);tf.start()
   try:
    with req('/v1/chat/completions',d):raise AssertionError('Expected context error')
   except urllib.error.HTTPError as e:
    assert e.code==400 and json.load(e)['error']['code']=='context_length_exceeded'
   tf.join(5)
   print('PASS HTTP context overflow is distinguishable')
   def invalid_runner():
    with req('/claim',{}) as r:job=json.load(r)
    with req('/finish',{'id':job['id'],'result':{'error':'UPSTREAM_TOOL_FORMAT'}}) as r:assert r.status==200
   ti=threading.Thread(target=invalid_runner,daemon=True);ti.start()
   try:
    with req('/v1/chat/completions',d):raise AssertionError('Expected malformed tool response')
   except urllib.error.HTTPError as e:
    assert e.code==422 and json.load(e)['error']['code']=='upstream_tool_format'
   ti.join(5)
   print('PASS HTTP 422 malformed command; no tool dispatched')
   tool={'type':'function','function':{'name':'fixture','parameters':{'type':'object',
         'properties':{'value':{'type':'string'}},'required':['value']}}}
   actions=[{'name':'fixture','arguments':{'value':'first'}},{'name':'fixture','arguments':{'value':'second'}}]
   def group_request(stream,parallel,group):
    def finish_group():
     with req('/claim',{}) as r:job=json.load(r)
     assert job['parallelToolCalls'] is parallel
     with req('/finish',{'id':job['id'],'result':{'calls':group}}) as r:assert r.status==200
    runner=threading.Thread(target=finish_group,daemon=True);runner.start()
    try:
     with req('/v1/chat/completions',{**d,'stream':stream,'tools':[tool],'parallel_tool_calls':parallel}) as r:
      if not stream:
       choice=json.load(r)['choices'][0]
       return choice['message']['tool_calls'],choice['finish_reason']
      chunks=[json.loads(line[6:].strip())['choices'][0] for line in r if line.startswith(b'data: ') and line[6:].strip()!=b'[DONE]']
      return next(c['delta']['tool_calls'] for c in chunks if 'tool_calls' in c['delta']),chunks[-1]['finish_reason']
    except urllib.error.HTTPError as err:
     assert err.code==422 and json.load(err)['error']['code']=='upstream_tool_format'
     return None
    finally:runner.join(5)
   for stream in (False,True):
    calls,finish=group_request(stream,True,actions)
    assert finish=='tool_calls' and len({c['id'] for c in calls})==2
    assert [json.loads(c['function']['arguments'])['value'] for c in calls]==['first','second']
    if stream:assert [c['index'] for c in calls]==[0,1]
   prior=(root/'actions.log').read_bytes()
   assert group_request(True,False,actions) is None
   assert group_request(True,True,[actions[0],{'name':'fixture','arguments':{'value':2}}]) is None
   assert (root/'actions.log').read_bytes()==prior
   print('PASS opt-in tool groups, SSE indexes, and atomic validation before dispatch')
   # /health endpoint (Bearer and x-api-key)
   (root/'status.json').write_text(json.dumps({'stage':'listening','build':'test'}),encoding='utf-8')
   def areq(path,body=None):
    return urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}'+path,None if body is None else json.dumps(body).encode(),{'x-api-key':'synthetic-only','Content-Type':'application/json','anthropic-version':'2023-06-01'}),timeout=10)
   with areq('/health') as r:
    health=json.load(r)
   assert health['status']=='ok' and health['worker']['stage']=='listening' and len(health['models'])==4 and health['queue']['capacity']==4
   print('PASS /health reports bridge status, models, worker stage, and queue')
   # Anthropic /v1/messages non-streaming text
   def a_text_runner():
    with req('/claim',{}) as r: job=json.load(r)
    assert job['messages'][0]['role']=='system' and job['messages'][0]['content']=='Be concise.'
    with req('/finish',{'id':job['id'],'usage':{'prompt_tokens':20,'completion_tokens':4,'total_tokens':24},'result':'Anthropic OK'}) as r: assert r.status==200
   ta=threading.Thread(target=a_text_runner,daemon=True);ta.start()
   with areq('/v1/messages',{'model':'deepseek-v4.1-flash','max_tokens':64,'system':'Be concise.','messages':[{'role':'user','content':'hi'}]}) as r:
    msg=json.load(r)
   ta.join(5)
   assert msg['type']=='message' and msg['stop_reason']=='end_turn' and msg['content']==[{'type':'text','text':'Anthropic OK'}]
   assert msg['usage']=={'input_tokens':20,'output_tokens':4}
   # Anthropic /v1/messages SSE streaming text
   def a_stream_runner():
    with req('/claim',{}) as r: job=json.load(r)
    for delta in ['Hi ','there']:
     with req('/delta',{'id':job['id'],'delta':delta}) as r: assert r.status==200
    with req('/finish',{'id':job['id'],'usage':{'prompt_tokens':10,'completion_tokens':3,'total_tokens':13},'result':'Hi there!'}) as r: assert r.status==200
   tas=threading.Thread(target=a_stream_runner,daemon=True);tas.start()
   events=[]
   with areq('/v1/messages',{'model':'deepseek-v4.1-flash','max_tokens':64,'stream':True,'messages':[{'role':'user','content':'hi'}]}) as r:
    cur_ev=None
    for raw in r:
     line=raw.decode('utf-8').strip()
     if line.startswith('event: '): cur_ev=line[7:]
     elif line.startswith('data: '): events.append((cur_ev,json.loads(line[6:])))
   tas.join(5)
   text_out=''.join(p['delta']['text'] for ev,p in events if ev=='content_block_delta')
   assert text_out=='Hi there!' and events[0][0]=='message_start' and events[-1][0]=='message_stop'
   # Anthropic /v1/messages tool_use + tool_result roundtrip (non-streaming & streaming)
   a_tool={'name':'ping','description':'Ping tool','input_schema':{'type':'object','properties':{'tag':{'type':'string'}},'required':['tag']}}
   def a_tool_runner():
    with req('/claim',{}) as r: job=json.load(r)
    assert job['tools'][0]['name']=='ping'
    with req('/finish',{'id':job['id'],'result':{'call':{'name':'ping','arguments':{'tag':'claude'}}}}) as r: assert r.status==200
   tat=threading.Thread(target=a_tool_runner,daemon=True);tat.start()
   with areq('/v1/messages',{'model':'deepseek-v4.1-flash','max_tokens':64,'tools':[a_tool],'messages':[{'role':'user','content':'ping'}]}) as r:
    tmsg=json.load(r)
   tat.join(5)
   assert tmsg['stop_reason']=='tool_use' and tmsg['content'][0]['type']=='tool_use' and tmsg['content'][0]['name']=='ping' and tmsg['content'][0]['input']=={'tag':'claude'}
   call_id=tmsg['content'][0]['id']
   def a_tool_result_runner():
    with req('/claim',{}) as r: job=json.load(r)
    assert any(m['role']=='tool' and m.get('tool_call_id')==call_id and m['content']=='PONG:claude' for m in job['messages'])
    with req('/finish',{'id':job['id'],'result':{'answer':'Done: PONG:claude'}}) as r: assert r.status==200
   tatr=threading.Thread(target=a_tool_result_runner,daemon=True);tatr.start()
   with areq('/v1/messages',{'model':'deepseek-v4.1-flash','max_tokens':64,'tools':[a_tool],'messages':[
       {'role':'user','content':'ping'},
       {'role':'assistant','content':[{'type':'tool_use','id':call_id,'name':'ping','input':{'tag':'claude'}}]},
       {'role':'user','content':[{'type':'tool_result','tool_use_id':call_id,'content':'PONG:claude'}]},
   ]}) as r:
    fmsg=json.load(r)
   tatr.join(5)
   assert fmsg['stop_reason']=='end_turn' and fmsg['content']==[{'type':'text','text':'Done: PONG:claude'}]
   # Anthropic /v1/messages invalid tool response returns HTTP 422 error envelope
   def a_bad_runner():
    with req('/claim',{}) as r: job=json.load(r)
    with req('/finish',{'id':job['id'],'result':{'call':{'name':'ping','arguments':{'tag':123}}}}) as r: assert r.status==200
   tab=threading.Thread(target=a_bad_runner,daemon=True);tab.start()
   try:
    with areq('/v1/messages',{'model':'deepseek-v4.1-flash','max_tokens':64,'tools':[a_tool],'messages':[{'role':'user','content':'ping'}]}):
     raise AssertionError('Expected 422')
   except urllib.error.HTTPError as err:
    body=json.load(err)
    assert err.code==422 and body['type']=='error' and body['error']['type']=='upstream_tool_format'
   tab.join(5)
   print('PASS Anthropic /v1/messages text, SSE streaming, tool_use/tool_result, and 422 validation')
   # PDF extraction for non-MoA models + native PDF pass-through for GigaChat 4 MoA
   import base64
   def make_pdf(text=None):
    stream=(f'BT /F1 18 Tf 72 720 Td ({text}) Tj ET' if text else '').encode('ascii')
    objs=[b'1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n',
          b'2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n',
          b'3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n',
          b'4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n',
          b'5 0 obj << /Length '+str(len(stream)).encode()+b' >> stream\n'+stream+b'\nendstream endobj\n']
    buf=bytearray(b'%PDF-1.4\n'); offs=[]
    for o in objs: offs.append(len(buf)); buf.extend(o)
    xref=len(buf); buf.extend(f'xref\n0 {len(objs)+1}\n0000000000 65535 f \n'.encode())
    for off in offs: buf.extend(f'{off:010d} 00000 n \n'.encode())
    buf.extend(f'trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return 'data:application/pdf;base64,'+base64.b64encode(bytes(buf)).decode('ascii')
   pdf_text_url=make_pdf('PDF-EXTRACT-MARKER-99')
   pdf_scan_url=make_pdf(None)
   def ds_pdf_runner():
    with req('/claim',{}) as r: job=json.load(r)
    assert not job['files'] and 'PDF-EXTRACT-MARKER-99' in job['messages'][0]['content']
    with req('/finish',{'id':job['id'],'result':'PDF-EXTRACT-MARKER-99'}) as r: assert r.status==200
   tpdf=threading.Thread(target=ds_pdf_runner,daemon=True);tpdf.start()
   with req('/v1/chat/completions',{'model':'deepseek-v4.1-flash','messages':[{'role':'user','content':[{'type':'text','text':'Read PDF'},{'type':'file','file':{'file_data':pdf_text_url}}]}]}) as r:
    assert json.load(r)['choices'][0]['message']['content']=='PDF-EXTRACT-MARKER-99'
   tpdf.join(5)
   try:
    with req('/v1/chat/completions',{'model':'deepseek-v4.1-flash','messages':[{'role':'user','content':[{'type':'text','text':'Read scan'},{'type':'file','file':{'file_data':pdf_scan_url}}]}]}):
     raise AssertionError('Expected 400 on scanned PDF for DeepSeek')
   except urllib.error.HTTPError as err:
    assert err.code==400 and 'GigaChat 4 MoA' in json.load(err)['error']['message']
   def moa_pdf_runner():
    with req('/claim',{}) as r: job=json.load(r)
    assert len(job['files'])==1 and job['files'][0]['mime']=='application/pdf'
    with req('/finish',{'id':job['id'],'result':'MOA-PDF-OK'}) as r: assert r.status==200
   tmoa=threading.Thread(target=moa_pdf_runner,daemon=True);tmoa.start()
   with req('/v1/chat/completions',{'model':'gigachat-4-moa','messages':[{'role':'user','content':[{'type':'text','text':'Read scan'},{'type':'file','file':{'file_data':pdf_scan_url}}]}]}) as r:
    assert json.load(r)['choices'][0]['message']['content']=='MOA-PDF-OK'
   tmoa.join(5)
   print('PASS text PDF extraction for DeepSeek and native PDF pass-through for GigaChat 4 MoA')
   # Live status page (GET /), /status-data, and /progress heartbeat
   with urllib.request.urlopen(f'http://127.0.0.1:{port}/',timeout=10) as r:
    html=r.read().decode('utf-8')
    assert r.status==200 and 'MultiTool Relay' in html
   prog_ready=threading.Event(); prog_done=threading.Event()
   def prog_runner():
    with req('/claim',{}) as r: job=json.load(r)
    with req('/progress',{'id':job['id'],'chars':1234,'stage':'retrying_tool_format','reasoning':'Thinking step 1...','text':'Drafting reply'}) as r: assert r.status==200
    prog_ready.set()
    assert prog_done.wait(5)
    with req('/finish',{'id':job['id'],'result':'OK'}) as r: assert r.status==200
   tp=threading.Thread(target=prog_runner,daemon=True);tp.start()
   def prog_client():
    with req('/v1/chat/completions',{'model':'deepseek-v4.1-flash','messages':[{'role':'user','content':'Check telemetry task title'}]}) as r:
     assert json.load(r)['choices'][0]['message']['content']=='OK'
   tc=threading.Thread(target=prog_client,daemon=True);tc.start()
   assert prog_ready.wait(5)
   with urllib.request.urlopen(f'http://127.0.0.1:{port}/status-data',timeout=10) as r:
    snap=json.load(r)
   assert snap['active']['chars']==1234 and snap['active']['stage']=='retrying_tool_format'
   assert snap['active']['title']=='Check telemetry task title' and snap['active']['step']==1
   assert snap['live']['reasoning']=='Thinking step 1...' and snap['live']['text']=='Drafting reply' and isinstance(snap['history'],list)
   assert len(snap['active_jobs'])==1 and snap['active_jobs'][0]['title']=='Check telemetry task title'
   with req('/monitor-data') as r:
    msnap=json.load(r)
   assert msnap['active_jobs'][0]['stage']=='retrying_tool_format' and isinstance(msnap['stats'],dict)
   prog_done.set()
   tp.join(5); tc.join(5)
   with req('/monitor-data') as r:
    after_snap=json.load(r)
   assert after_snap['stats']['completed']>=1 and after_snap['history'][-1]['title']=='Check telemetry task title'
   assert after_snap['history'][-1]['snippet']=='OK'
   assert isinstance(after_snap['config'],dict) and after_snap['config']['idle_timeout']==300 and after_snap['config']['request_deadline']==0
   print('PASS live monitor page, auth-gated /monitor-data (reasoning/text/history/cards), and /progress')
   # /config updates live timeout and persists to runtime.json
   with req('/config',{'idle_timeout':180,'request_deadline':3600}) as r:
    cfg_resp=json.load(r)
   assert cfg_resp['idle_timeout']==180 and cfg_resp['request_deadline']==3600
   assert json.loads((root/'runtime.json').read_text(encoding='utf-8'))['idle_timeout']==180
   with req('/config',{'request_deadline':0}) as r:
    assert json.load(r)['request_deadline']==0
   with req('/monitor-data') as r:
    mon_cfg=json.load(r)['config']
    assert mon_cfg['idle_timeout']==180 and mon_cfg['request_deadline']==0
   # /cancel aborts an active running job cleanly with 409 bridge_cancelled and /status -> inactive
   cancel_ready=threading.Event(); cancel_job_id={}
   def cancel_runner():
    with req('/claim',{}) as r: j=json.load(r)
    cancel_job_id['id']=j['id']
    cancel_ready.set()
   tcr=threading.Thread(target=cancel_runner,daemon=True);tcr.start()
   def cancel_client():
    try:
     with req('/v1/chat/completions',{'model':'deepseek-v4.1-flash','messages':[{'role':'user','content':'Cancel me'}]}):
      raise AssertionError('Expected 409 cancellation')
    except urllib.error.HTTPError as err:
     body=json.load(err)
     assert err.code==409 and body['error']['code']=='bridge_cancelled'
   tcc=threading.Thread(target=cancel_client,daemon=True);tcc.start()
   assert cancel_ready.wait(5)
   with req('/cancel',{'id':cancel_job_id['id'][:12]}) as r:
    cresp=json.load(r)
   assert cresp['cancelled']==1
   with req('/status',{'id':cancel_job_id['id']}) as r:
    assert json.load(r)['status']=='inactive'
   tcr.join(5); tcc.join(5)
   print('PASS /config runtime timeout update and /cancel immediate job abort')

   def stream_request(title):
    try:
     with req('/v1/chat/completions',{'model':'deepseek-v4-flash','messages':[{'role':'user','content':title}],'stream':True}) as r:
      return r.status,r.read()
    except urllib.error.HTTPError as err:
     return err.code,err.read()
   with ThreadPoolExecutor(max_workers=2) as pool:
    first=pool.submit(stream_request,'First request')
    with req('/claim',{}) as r: jid=json.load(r)['id']
    second=pool.submit(stream_request,'Second request')
    for _ in range(50):
     with req('/monitor-data') as r: current=json.load(r)
     if current['queue']['queued']==1: break
     time.sleep(.02)
    assert current['queue']['running']==current['queue']['queued']==1
    queued=next(j['id'] for j in current['active_jobs'] if j['phase']=='queued')
    for bad in ({},{'id':''},{'id':jid[:1]}):
     try: req('/cancel',bad)
     except urllib.error.HTTPError as err: assert err.code==400
     else: raise AssertionError('Missing or ambiguous cancellation target accepted')
    with req('/cancel',{'id':queued}) as r: assert json.load(r)['cancelled']==1
    assert second.result(timeout=3)[0]==409
    for part in ('abc','def'):
     with req('/progress',{'id':jid,'chars':3 if part=='abc' else 6,'text':part}) as r: assert r.status==200
     with req('/delta',{'id':jid,'delta':part}) as r: assert r.status==200
    with req('/monitor-data') as r: current=json.load(r)
    assert current['active']['chars']==6 and current['live']['text']=='abcdef'
    result='abcdef'+'x'*8500+' final words'
    with req('/finish',{'id':jid,'result':result}) as r: assert r.status==200
    code,body=first.result(timeout=3)
    assert code==200 and b'final words' in body
    with req('/monitor-data') as r: current=json.load(r)
    entry=current['history'][-1]
    assert entry['job_id']==jid[:12] and entry['title']=='First request'
    assert entry['output_full'].startswith('abcdef') and entry['output_full'].endswith(' final words')
    assert len(entry['output_full'])<=8192
    mismatch=pool.submit(stream_request,'Mismatched response')
    with req('/claim',{}) as r: jid=json.load(r)['id']
    with req('/delta',{'id':jid,'delta':'abc'}) as r: assert r.status==200
    with req('/finish',{'id':jid,'result':'xyz'}) as r: assert r.status==200
    assert b'stream differs' in mismatch.result(timeout=3)[1]
    with req('/monitor-data') as r: final=json.load(r)
    assert final['history'][-1]['kind']=='error' and final['history'][-1]['job_id']==jid[:12]
    assert final['stats']['completed']==current['stats']['completed']
    assert final['stats']['errors']==current['stats']['errors']+1
   print('PASS mismatched SSE is recorded as a single failure')
   print('PASS isolated queue cancellation, no double counting of streamed text, final lines retained')
  finally:
   proc.terminate();proc.wait(5)
test()

