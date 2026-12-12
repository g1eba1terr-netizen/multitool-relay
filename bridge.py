import io,os,sys,json,threading,queue,uuid,time,urllib.request,hmac,re,base64,binascii,socket,select,hashlib,math
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from collections import deque
from dataclasses import dataclass
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/"vendor-r74"))
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry
from pypdf import PdfReader
PORT=int(os.environ.get("MT_BRIDGE_PORT","37923"))
MEDIA_PROBE=False
MODELS=('deepseek-v4.1-flash','deepseek-v4-flash','gigachat-4','gigachat-4-moa')
jobs={}
pending=deque()
monitor_history=deque(maxlen=30)
session_stats={'completed':0,'tools':0,'errors':0,'prompt_tokens':0,'completion_tokens':0,'total_tokens':0}
lock=threading.Lock()
has_job=threading.Condition(lock)
keys={}
KEY_TTL=600
KEY_CAPACITY=512
MAX_QUEUE_WAIT=int(os.environ.get("MT_BRIDGE_QUEUE_WAIT","300"))
REQUEST_DEADLINE=int(os.environ.get("MT_BRIDGE_REQUEST_DEADLINE","0"))
# A queued request or tool-enabled step may think for minutes without an answer
# delta. Open the stream before the caller's response-header timeout without
# turning fast validation failures into SSE events. Comments carry no output.
SSE_HEADER_GRACE=2.0
SSE_KEEPALIVE_INTERVAL=5.0
IDLE_TIMEOUT=int(os.environ.get("MT_BRIDGE_IDLE_TIMEOUT","300"))
def load_runtime_timeouts():
 global MAX_QUEUE_WAIT,REQUEST_DEADLINE,IDLE_TIMEOUT
 try: cfg=json.loads((ROOT/'runtime.json').read_text(encoding='utf-8'))
 except (OSError,ValueError): return
 if not isinstance(cfg,dict): return
 if 'MT_BRIDGE_QUEUE_WAIT' not in os.environ and type(cfg.get('max_queue_wait')) is int and 30<=cfg['max_queue_wait']<=1800:
  MAX_QUEUE_WAIT=cfg['max_queue_wait']
 if 'MT_BRIDGE_REQUEST_DEADLINE' not in os.environ and type(cfg.get('request_deadline')) is int and (cfg['request_deadline']==0 or 60<=cfg['request_deadline']<=86400):
  REQUEST_DEADLINE=cfg['request_deadline']
 if 'MT_BRIDGE_IDLE_TIMEOUT' not in os.environ and type(cfg.get('idle_timeout')) is int and 30<=cfg['idle_timeout']<=1800:
  IDLE_TIMEOUT=cfg['idle_timeout']
load_runtime_timeouts()
@dataclass
class Job:
 payload:dict
 replies:queue.Queue
 stream:bool
 deadline:float
 claim_by:float
 phase:str="queued"
 started_at:float=0.0
 last_activity:float=0.0
 chars:int=0
 delta_chars:int=0
 stage:str="queued"
 reasoning_buf:str=""
 reasoning_first:float|None=None
 reasoning_last:float|None=None
 native_reasoning_ms:int|None=None
 text_buf:str=""
 title:str=""
 last_tool:str=""
 step:int=1
 input_chars:int=0
 created_at:float=0.0
 prompt_full:str=""
 origin_session:str=""
 origin_harness:str=""

def extract_pdf_text(blob,max_chars=120000):
 try:
  reader=PdfReader(io.BytesIO(blob),strict=False)
  if reader.is_encrypted:
   raise ValueError('Encrypted PDF is not supported on this model. Use MultiTool GigaChat 4 MoA or decrypt the file.')
  pages=[]
  total=0
  for idx,page in enumerate(reader.pages,1):
   text=(page.extract_text() or '').strip()
   if not text: continue
   block=f'[Page {idx}]\n{text}'
   if total+len(block)>max_chars:
    remain=max_chars-total
    if remain>0: pages.append(block[:remain])
    pages.append('[PDF text truncated at limit]')
    break
   pages.append(block)
   total+=len(block)
 except ValueError:
  raise
 except Exception:
  raise ValueError('Could not extract text from PDF.') from None
 out='\n\n'.join(pages).strip()
 if not out:
  raise ValueError('This PDF has no extractable text (scanned PDF). Use MultiTool GigaChat 4 MoA for scanned PDFs.')
 return out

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
 'JOB_CANCELLED':(409,'bridge_cancelled','The request was cancelled from the MultiTool Relay widget.'),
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
def anthropic_to_openai(d):
 out={'model':d.get('model'),'stream':d.get('stream') is True}
 msgs=[]
 system=d.get('system')
 if isinstance(system,str) and system:
  msgs.append({'role':'system','content':system})
 elif isinstance(system,list):
  parts=[b.get('text') for b in system if isinstance(b,dict) and b.get('type')=='text' and isinstance(b.get('text'),str)]
  if len(parts)!=len(system): raise ValueError('Invalid system content block.')
  if parts: msgs.append({'role':'system','content':'\n'.join(parts)})
 elif system is not None:
  raise ValueError('Invalid system field.')
 incoming=d.get('messages')
 if not isinstance(incoming,list) or not incoming: raise ValueError('messages required')
 for m in incoming:
  if not isinstance(m,dict) or m.get('role') not in ('user','assistant'): raise ValueError('Unsupported message type.')
  role=m['role']; content=m.get('content')
  if isinstance(content,str):
   msgs.append({'role':role,'content':content}); continue
  if not isinstance(content,list): raise ValueError('Invalid message content.')
  parts=[]; tool_calls=[]; tool_results=[]
  for b in content:
   if not isinstance(b,dict): raise ValueError('Invalid content block.')
   kind=b.get('type')
   if kind=='text' and isinstance(b.get('text'),str):
    parts.append({'type':'text','text':b['text']})
   elif kind in ('image','document') and isinstance(b.get('source'),dict) and b['source'].get('type')=='base64':
    mt,data=b['source'].get('media_type'),b['source'].get('data')
    if not isinstance(mt,str) or not isinstance(data,str): raise ValueError('Invalid attachment block.')
    url=f'data:{mt};base64,{data}'
    parts.append({'type':'image_url','image_url':{'url':url}} if kind=='image' else {'type':'file','file':{'file_data':url}})
   elif kind=='tool_use' and role=='assistant' and isinstance(b.get('id'),str) and isinstance(b.get('name'),str) and isinstance(b.get('input'),dict):
    tool_calls.append({'id':b['id'],'type':'function','function':{'name':b['name'],'arguments':json.dumps(b['input'])}})
   elif kind=='tool_result' and role=='user' and isinstance(b.get('tool_use_id'),str):
    rc=b.get('content','')
    if isinstance(rc,list):
     rparts=[]
     for rb in rc:
      if isinstance(rb,dict) and rb.get('type')=='text' and isinstance(rb.get('text'),str): rparts.append(rb['text'])
      else: raise ValueError('Unsupported tool_result block.')
     rc='\n'.join(rparts)
    if not isinstance(rc,str): raise ValueError('Invalid tool_result content.')
    tool_results.append({'role':'tool','tool_call_id':b['tool_use_id'],'content':rc})
   else:
    raise ValueError('Unsupported content block.')
  if tool_results:
   msgs.extend(tool_results)
   if parts: msgs.append({'role':'user','content':parts})
  elif tool_calls:
   text='\n'.join(p['text'] for p in parts if p.get('type')=='text')
   msgs.append({'role':'assistant','content':text or None,'tool_calls':tool_calls})
  else:
   msgs.append({'role':role,'content':parts})
 out['messages']=msgs
 if 'tools' in d:
  if not isinstance(d['tools'],list): raise ValueError('tools must be an array')
  converted=[]
  for t in d['tools']:
   if not isinstance(t,dict) or not isinstance(t.get('name'),str): raise ValueError('Invalid tool definition')
   fn={'name':t['name'],'parameters':t.get('input_schema',{})}
   if isinstance(t.get('description'),str): fn['description']=t['description']
   converted.append({'type':'function','function':fn})
  out['tools']=converted
 tc=d.get('tool_choice')
 if isinstance(tc,dict) and tc.get('type')=='none': out['tool_choice']='none'
 return out

STATUS_HTML=r"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MultiTool Relay — Live Monitor</title>
<style>
  :root{color-scheme:dark}
  *{box-sizing:border-box}
  body{margin:0;min-height:100vh;padding:24px 16px;display:flex;justify-content:center;background:#0b0f17;color:#e2e8f0;font:14px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif}
  .wrap{width:min(860px,96vw);display:flex;flex-direction:column;gap:14px}
  .card{background:#111827;border:1px solid #1f2937;border-radius:16px;padding:18px 20px;box-shadow:0 16px 40px rgba(0,0,0,.4)}
  .top{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px}
  .title{font-size:18px;font-weight:700;letter-spacing:-.01em;color:#f8fafc}
  .pill{display:inline-flex;align-items:center;gap:8px;padding:5px 12px;border-radius:999px;font-size:13px;font-weight:600;background:#1e293b;color:#94a3b8}
  .pill.ok{background:rgba(34,197,94,.14);color:#4ade80}
  .pill.work{background:rgba(56,189,248,.16);color:#38bdf8}
  .pill.warn{background:rgba(245,158,11,.16);color:#fbbf24}
  .dot{width:8px;height:8px;border-radius:50%;background:currentColor}
  .pill.work .dot{animation:pulse 1.2s ease-in-out infinite}
  @keyframes pulse{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.35;transform:scale(.8)}}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}
  .box{background:#0f172a;border:1px solid #1e293b;border-radius:12px;padding:10px 12px}
  .label{font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.04em;margin-bottom:3px}
  .val{font-size:15px;font-weight:600;color:#f8fafc;word-break:break-word}
  .streams{display:grid;grid-template-columns:1fr 1fr;gap:14px}
  @media(max-width:740px){.streams{grid-template-columns:1fr}}
  .pane-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;font-size:12px;font-weight:600;color:#94a3b8;text-transform:uppercase;letter-spacing:.05em}
  pre{margin:0;height:260px;overflow:auto;background:#090d16;border:1px solid #1e293b;border-radius:10px;padding:12px;white-space:pre-wrap;word-break:break-word;font:13px/1.5 ui-monospace,SFMono-Regular,Consolas,monospace;color:#cbd5e1}
  #reasoning{color:#93c5fd}
  .hist{display:flex;flex-direction:column;gap:6px;max-height:190px;overflow:auto}
  .row{display:flex;align-items:center;gap:10px;padding:7px 10px;background:#0f172a;border:1px solid #1e293b;border-radius:9px;font-size:13px}
  .ts{color:#64748b;font-family:ui-monospace,Consolas,monospace;font-size:12px;flex:0 0 auto}
  .badge{padding:2px 8px;border-radius:6px;font-size:11px;font-weight:600;flex:0 0 auto}
  .badge.tool{background:rgba(129,140,248,.18);color:#a5b4fc}
  .badge.answer{background:rgba(34,197,94,.16);color:#4ade80}
  .badge.error{background:rgba(248,113,113,.16);color:#f87171}
  .lock{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;color:#94a3b8;font-size:13px}
  code{background:#0f172a;padding:2px 6px;border-radius:6px;color:#38bdf8}
  .foot{font-size:12px;color:#64748b;display:flex;justify-content:space-between}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <div class="top">
      <div class="title">MultiTool Relay · Live Monitor</div>
      <div id="pill" class="pill"><span class="dot"></span><span id="state">Загрузка...</span></div>
    </div>
    <div class="grid">
      <div class="box"><div class="label">Модель</div><div id="model" class="val">—</div></div>
      <div class="box"><div class="label">Стадия</div><div id="stage" class="val">—</div></div>
      <div class="box"><div class="label">Время</div><div id="elapsed" class="val">—</div></div>
      <div class="box"><div class="label">Символов</div><div id="chars" class="val">—</div></div>
      <div class="box"><div class="label">Пульс</div><div id="idle" class="val">—</div></div>
      <div class="box"><div class="label">Очередь</div><div id="queue" class="val">—</div></div>
    </div>
  </div>
  <div id="liveWrap" class="streams">
    <div class="card">
      <div class="pane-head"><span>Рассуждения (Thinking)</span><span id="rlen">0</span></div>
      <pre id="reasoning">Ожидание рассуждений модели...</pre>
    </div>
    <div class="card">
      <div class="pane-head"><span>Генерация / Вызов инструмента</span><span id="tlen">0</span></div>
      <pre id="output">Ожидание генерации...</pre>
    </div>
  </div>
  <div id="histCard" class="card">
    <div class="pane-head"><span>Последние шаги и инструменты</span><span id="hcount">0</span></div>
    <div id="hist" class="hist"></div>
  </div>
  <div class="foot"><span>127.0.0.1 — локальный монитор</span><span id="updated">—</span></div>
</div>
<script>
if(location.hash.startsWith('#key=')) history.replaceState(null,'','/');
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmt=s=>s<60?`${s}с`:`${Math.floor(s/60)}м ${s%60}с`;
const stick=(el,val)=>{
  const atBottom=el.scrollHeight-el.scrollTop-el.clientHeight<40;
  if(el.textContent!==val){el.textContent=val; if(atBottom)el.scrollTop=el.scrollHeight;}
};
async function tick(){
  try{
    const res=await fetch('/status-data',{cache:'no-store'});
    const d=await res.json();
    const pill=document.getElementById('pill'), st=document.getElementById('state');
    const a=d.active;
    if(a){
      pill.className='pill '+(a.idle_sec>30?'warn':'work');
      st.textContent=a.idle_sec>30?'Ожидание модели':'Модель работает';
      document.getElementById('model').textContent=a.model+(a.variant?` (${a.variant})`:'');
      document.getElementById('stage').textContent=a.stage;
      document.getElementById('elapsed').textContent=fmt(a.elapsed_sec);
      document.getElementById('chars').textContent=a.chars.toLocaleString('ru-RU');
      document.getElementById('idle').textContent=a.idle_sec<=1?'сейчас':`${fmt(a.idle_sec)} назад`;
    }else{
      pill.className='pill ok';
      st.textContent='Готов к работе';
      document.getElementById('model').textContent=`${d.models.length} модели`;
      document.getElementById('stage').textContent=(d.worker&&d.worker.stage)||'listening';
      document.getElementById('elapsed').textContent='—';
      document.getElementById('chars').textContent='—';
      document.getElementById('idle').textContent='—';
    }
    document.getElementById('queue').textContent=`${d.queue.running} / ${d.queue.queued}`;
    document.getElementById('updated').textContent=new Date().toLocaleTimeString('ru-RU');
    const r=(d.live&&d.live.reasoning)||'', t=(d.live&&d.live.text)||'';
    document.getElementById('rlen').textContent=r.length?`${r.length} симв.`:'—';
    document.getElementById('tlen').textContent=t.length?`${t.length} симв.`:'—';
    stick(document.getElementById('reasoning'),r||(a?'Модель думает...':'Нет активного запроса.'));
    stick(document.getElementById('output'),t||(a?'Ожидание вывода...':'Нет активного запроса.'));
    const hist=d.history||[];
    document.getElementById('hcount').textContent=hist.length;
    const hc=document.getElementById('hist');
    hc.innerHTML=hist.length?hist.slice().reverse().map(x=>
      `<div class="row"><span class="ts">${esc(x.ts)}</span><span class="badge ${esc(x.kind)}">${x.kind==='tool'?'ИНСТРУМЕНТ':x.kind==='answer'?'ОТВЕТ':'ОШИБКА'}</span><span>${esc(x.detail)}</span></div>`
    ).join(''):'<div class="row"><span class="ts">—</span><span>Пока нет выполненных шагов в этой сессии моста.</span></div>';
  }catch{
    document.getElementById('pill').className='pill warn';
    document.getElementById('state').textContent='Нет связи с мостом';
  }
}
tick(); setInterval(tick,700);
</script>
</body>
</html>
""".encode('utf-8')

def summarize_job_context(msgs):
 title=''
 prompt_full=''
 input_chars=0
 step=1
 tool_names={}
 last_tool=''
 for m in msgs:
  c=m.get('content') or ''
  input_chars+=len(c)
  role=m.get('role')
  if role=='assistant':
   step+=1
   for tc in (m.get('tool_calls') or ()):
    if isinstance(tc,dict) and isinstance(tc.get('id'),str):
     fn=tc.get('function')
     if isinstance(fn,dict) and isinstance(fn.get('name'),str):
      tool_names[tc['id']]=fn['name']
  elif role=='user':
   if c.strip():
    prompt_full=c.strip()[:4096]
   for line in c.splitlines():
    cleaned=re.sub(r'\s+',' ',line).strip()
    if cleaned and not cleaned.startswith('['):
     title=cleaned[:80]
     break
  elif role=='tool':
   tid=m.get('tool_call_id')
   if tid in tool_names:
    last_tool=tool_names[tid]
 return title or 'Relay request',last_tool,step,input_chars,prompt_full

def history_excerpt(text):
 # Bound the repeated monitor payload, retaining both context and the final lines.
 text=text or ''
 if len(text)<=8192:return text
 return text[:4094]+'\n…\n'+text[-4095:]


# Persist only the existing bounded monitor journal, not worker context or credentials.
# The Windows account that runs Relay is the only account that can decrypt this file.
HISTORY_FILE='relay-monitor-history.dpapi'
HISTORY_LIMIT=4*1024*1024
history_storage_ok=None

def protect_history(payload, decrypt=False):
 import ctypes as c
 from ctypes import wintypes as w
 class Blob(c.Structure):
  _fields_=[('size',w.DWORD),('data',c.POINTER(c.c_ubyte))]
 buffer=(c.c_ubyte*len(payload)).from_buffer_copy(payload)
 source=Blob(len(payload),c.cast(buffer,c.POINTER(c.c_ubyte)))
 target=Blob()
 crypt=c.WinDLL('crypt32',use_last_error=True)
 kernel=c.WinDLL('kernel32',use_last_error=True)
 f=crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
 f.argtypes=[c.POINTER(Blob),c.c_void_p,c.POINTER(Blob),c.c_void_p,c.c_void_p,w.DWORD,c.POINTER(Blob)]
 f.restype=w.BOOL
 kernel.LocalFree.argtypes=[c.c_void_p]
 kernel.LocalFree.restype=c.c_void_p
 if not f(c.byref(source),None,None,None,None,1,c.byref(target)):
  raise c.WinError(c.get_last_error())
 try:
  if target.size>HISTORY_LIMIT:raise ValueError('Relay history exceeds limit')
  return c.string_at(target.data,target.size)
 finally:
  kernel.LocalFree(c.cast(target.data,c.c_void_p))

def load_monitor_history():
 global history_storage_ok
 if os.name!='nt':return
 try:
  with (ROOT/HISTORY_FILE).open('rb') as f:
   raw=f.read(HISTORY_LIMIT+1)
  if len(raw)>HISTORY_LIMIT:raise ValueError('Relay history exceeds limit')
  data=json.loads(protect_history(raw,True))
  if not isinstance(data,list):raise ValueError('Invalid Relay history')
  for e in data[-monitor_history.maxlen:]:
   if isinstance(e,dict) and isinstance(e.get('id'),str) and e.get('kind') in ('answer','tool','error'):
    monitor_history.append(e)
  history_storage_ok=True
 except FileNotFoundError:pass
 except (OSError,ValueError):history_storage_ok=False

def save_monitor_history():
 global history_storage_ok
 if os.name!='nt':return
 import tempfile
 temp=None
 try:
  raw=json.dumps(list(monitor_history),ensure_ascii=False,separators=(',',':')).encode('utf-8','backslashreplace')
  if len(raw)>HISTORY_LIMIT:raise ValueError('Relay history exceeds limit')
  encrypted=protect_history(raw)
  with tempfile.NamedTemporaryFile(prefix=HISTORY_FILE+'.',suffix='.tmp',dir=ROOT,delete=False) as f:
   temp=f.name
   f.write(encrypted)
   f.flush()
   os.fsync(f.fileno())
  os.replace(temp,ROOT/HISTORY_FILE)
  temp=None
  history_storage_ok=True
 except (OSError,ValueError):history_storage_ok=False
 finally:
  if temp:
   try:os.unlink(temp)
   except OSError:pass

def reasoning_span_ms(job):
 # A worker may coalesce several native events into one HTTP progress packet.
 # The worker's monotonic measurement is independent of transport delay.
 if job.native_reasoning_ms is not None:return job.native_reasoning_ms
 if job.reasoning_first is None or job.reasoning_last is None:return None
 return min(2_147_483_647,max(0,round((job.reasoning_last-job.reasoning_first)*1000)))

def record_history(kind,detail,model=None,variant=None,title='',duration_sec=0,usage=None,snippet='',prompt_full='',reasoning='',output_full='',job_id='',origin_session='',origin_harness='',reasoning_ms=None):
 ts=time.strftime('%H:%M:%S')
 entry={
  'id':uuid.uuid4().hex[:12],
  'job_id':job_id[:12],
  'origin_session':origin_session,
  'origin_harness':origin_harness,
  'ts':ts,
  'epoch':time.time(),
  'kind':kind,
  'detail':str(detail)[:220],
  'model':model,
  'variant':variant,
  'title':(title or '')[:80],
  'duration_sec':max(0,int(duration_sec)),
  'usage':usage,
  'snippet':re.sub(r'\s+',' ',snippet or '').strip()[:160],
  'prompt_full':(prompt_full or '')[:4096],
  'reasoning':history_excerpt(reasoning),
  'reasoning_span_ms':reasoning_ms,
  'output_full':history_excerpt(output_full),
 }
 with lock:
  monitor_history.append(entry)
  save_monitor_history()
  if kind=='answer': session_stats['completed']+=1
  elif kind=='tool': session_stats['tools']+=1
  elif kind=='error': session_stats['errors']+=1
  if isinstance(usage,dict):
   session_stats['prompt_tokens']+=int(usage.get('prompt_tokens') or 0)
   session_stats['completion_tokens']+=int(usage.get('completion_tokens') or 0)
   session_stats['total_tokens']+=int(usage.get('total_tokens') or 0)

def build_status_snapshot(include_live=False):
 worker=None
 try: worker=json.loads((ROOT/'status.json').read_text(encoding='utf-8'))
 except (OSError,ValueError): pass
 now=time.monotonic()
 active=None
 live={'reasoning':'','text':''}
 active_jobs=[]
 with lock:
  queued=sum(1 for j in jobs.values() if j.phase=='queued')
  running_jobs=[j for j in jobs.values() if j.phase=='running']
  running=len(running_jobs)
  if running_jobs:
   cur=running_jobs[0]
   active={
    'model':cur.payload.get('model'),
    'variant':cur.payload.get('variant'),
    'stage':cur.stage,
    'title':cur.title,
    'last_tool':cur.last_tool,
    'step':cur.step,
    'input_chars':cur.input_chars,
    'elapsed_sec':max(0,int(now-cur.started_at)) if cur.started_at else 0,
    'idle_sec':max(0,int(now-cur.last_activity)) if cur.last_activity else 0,
    'chars':cur.chars,
   }
   if include_live:
    live={'reasoning':cur.reasoning_buf,'text':cur.text_buf}
  if include_live:
   for jid,j in jobs.items():
    if j.phase in ('running','queued'):
     ref_t=j.started_at if j.started_at else (j.created_at or now)
     act_t=j.last_activity if j.last_activity else ref_t
     active_jobs.append({
      'id':jid[:12],
      'origin_session':j.origin_session,
      'origin_harness':j.origin_harness,
      'phase':j.phase,
      'model':j.payload.get('model'),
      'variant':j.payload.get('variant'),
      'stage':j.stage,
      'title':j.title,
      'last_tool':j.last_tool,
      'step':j.step,
      'input_chars':j.input_chars,
      'elapsed_sec':max(0,int(now-ref_t)),
      'idle_sec':max(0,int(now-act_t)),
      'chars':j.chars,
      'reasoning':j.reasoning_buf[-4096:],
      'reasoning_span_ms':reasoning_span_ms(j),
      'text':j.text_buf[-4096:],
      'prompt_full':j.prompt_full,
     })
   hist=list(monitor_history)
   stats=dict(session_stats)
   cfg={'idle_timeout':IDLE_TIMEOUT,'request_deadline':REQUEST_DEADLINE,'max_queue_wait':MAX_QUEUE_WAIT,'enabled':(ROOT/'enabled').is_file()}
 out={'status':'ok','models':list(MODELS),'worker':worker,'queue':{'queued':queued,'running':running,'capacity':4},'active':active}
 if include_live:
  out['live']=live
  out['history']=hist
  out['history_saved_locally']=history_storage_ok
  out['active_jobs']=active_jobs
  out['stats']=stats
  out['config']=cfg
 return out

class Server(BaseHTTPRequestHandler):
 def log_message(self,*args): pass
 def send(self,code,obj):
  raw=json.dumps(obj).encode()
  self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
 def auth(self):
  bearer=hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+secret).encode())
  apikey=hmac.compare_digest(self.headers.get('x-api-key','').encode(),secret.encode())
  return bearer or apikey
 def same_loopback(self):
  host=(self.headers.get('Host') or '').lower()
  if host not in (f'127.0.0.1:{PORT}',f'localhost:{PORT}'): return False
  origin=(self.headers.get('Origin') or '').lower()
  if origin and origin not in (f'http://127.0.0.1:{PORT}',f'http://localhost:{PORT}'): return False
  return True
 def do_GET(self):
  if self.path in ('/','/index.html'):
   if not self.same_loopback(): return self.send(403,{'error':'forbidden'})
   self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(STATUS_HTML))); self.end_headers(); self.wfile.write(STATUS_HTML); return
  if self.path=='/status-data':
   if not self.same_loopback(): return self.send(403,{'error':'forbidden'})
   snapshot=build_status_snapshot(True)
   for job in snapshot['active_jobs']:
    job.pop('origin_session',None);job.pop('origin_harness',None);job.pop('reasoning_span_ms',None)
   snapshot['history']=[{k:e.get(k) for k in ('ts','kind','detail')} for e in snapshot['history']]
   return self.send(200,snapshot)
  if not self.auth(): return self.send(401,{'error':'unauthorized'})
  if self.path=='/monitor-data':
   return self.send(200,build_status_snapshot(True))
  if self.path=='/v1/models': return self.send(200,{'object':'list','data':[{'id':m,'object':'model','owned_by':'local'} for m in MODELS]})
  if self.path=='/health':
   return self.send(200,build_status_snapshot(False))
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
      now_t=time.monotonic()
      if job and job.phase=="queued" and now_t<min(job.claim_by,job.deadline):
       job.phase="running"
       job.started_at=now_t
       job.last_activity=now_t
       job.stage="generating"
       found={'status':'job','id':jid,**job.payload}
       break
     if found:break
     left=until-time.monotonic()
     if left<=0:break
     has_job.wait(left)
   return self.send(200,found or {'status':'idle'})
  if self.path in ('/status','/delta','/finish','/progress'):
   jid=d.get('id')
   status,payload=200,{'status':'received'}
   with lock:
    job=jobs.get(jid) if isinstance(jid,str) else None
    if self.path=='/status':
     payload={'status':job.phase if job and job.phase in ('queued','running') and time.monotonic()<job.deadline else 'inactive'}
    elif not job or time.monotonic()>=job.deadline:
     status,payload=410,{'error':'job cancelled or expired'}
    elif job.phase!='running':
     status,payload=409,{'error':'job is not accepting results'}
    elif self.path=='/progress':
     job.last_activity=time.monotonic()
     chars=d.get('chars')
     if type(chars) is int and 0<=chars<=10_000_000: job.chars=max(job.chars,chars)
     stage=d.get('stage')
     if isinstance(stage,str) and stage in ('generating','retrying_tool_format'): job.stage=stage
     r_chunk=d.get('reasoning')
     if isinstance(r_chunk,str) and r_chunk:
      if job.reasoning_first is None:job.reasoning_first=job.last_activity
      else:job.reasoning_last=job.last_activity
      job.reasoning_buf=(job.reasoning_buf+r_chunk)[-32768:]
     span=d.get('reasoning_span_ms')
     if job.reasoning_buf and type(span) is int and 0<=span<=2_147_483_647:
      job.native_reasoning_ms=max(job.native_reasoning_ms or 0,span)
     t_chunk=d.get('text')
     if isinstance(t_chunk,str) and t_chunk: job.text_buf=(job.text_buf+t_chunk)[-32768:]
    elif self.path=='/delta':
     delta=d.get('delta')
     if not job.stream or not isinstance(delta,str) or not delta or len(delta)>262144:
      status,payload=400,{'error':'invalid delta'}
     else:
      try:
       job.replies.put_nowait(('delta',delta))
       job.last_activity=time.monotonic()
       # Progress and SSE describe overlapping streams, not additive counters.
       job.delta_chars+=len(delta)
       job.chars=max(job.chars,job.delta_chars)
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
  if self.path=='/cancel':
   target=d.get('id')
   if target!='all' and (not isinstance(target,str) or not re.fullmatch(r'(?:[a-f0-9]{12}|[a-f0-9]{32})',target)):
    return self.send(400,{'error':'expected a job id or explicit all'})
   cancelled=0
   with has_job:
    matches=[(jid,j) for jid,j in jobs.items() if j.phase in ('running','queued') and (target=='all' or jid.startswith(target))]
    if target=='all' or len(matches)<=1:
     for jid,j in matches:
      j.phase='cancelled'
      try: pending.remove(jid)
      except ValueError: pass
      # Readers may lag behind a full stream. Never drop the cancellation marker.
      while True:
       try: j.replies.get_nowait()
       except queue.Empty: break
      j.replies.put_nowait(('end',({'error':'JOB_CANCELLED'},None)))
      cancelled+=1
    has_job.notify_all()
   if target!='all' and len(matches)>1:return self.send(409,{'error':'ambiguous job id'})
   return self.send(200,{'status':'ok','cancelled':cancelled})
  if self.path=='/config':
   global IDLE_TIMEOUT,REQUEST_DEADLINE,MAX_QUEUE_WAIT
   updates={}
   for key,lo,hi in (('idle_timeout',30,1800),('request_deadline',60,86400),('max_queue_wait',30,1800)):
    if key in d:
     val=d[key]
     valid_zero=(key=='request_deadline' and val==0)
     if type(val) is not int or (not valid_zero and not (lo<=val<=hi)):
      msg=f'{key} must be 0 or an integer between {lo} and {hi}' if key=='request_deadline' else f'{key} must be an integer between {lo} and {hi}'
      return self.send(400,{'error':msg})
     updates[key]=val
   if updates:
    with lock:
     if 'idle_timeout' in updates: IDLE_TIMEOUT=updates['idle_timeout']
     if 'request_deadline' in updates: REQUEST_DEADLINE=updates['request_deadline']
     if 'max_queue_wait' in updates: MAX_QUEUE_WAIT=updates['max_queue_wait']
     rt_path=ROOT/'runtime.json'
     try: rt=json.loads(rt_path.read_text(encoding='utf-8')) if rt_path.is_file() else {}
     except (OSError,ValueError): rt={}
     if not isinstance(rt,dict): rt={}
     rt.update(updates)
     rt_path.write_text(json.dumps(rt,indent=2),encoding='utf-8')
   return self.send(200,{'status':'ok','idle_timeout':IDLE_TIMEOUT,'request_deadline':REQUEST_DEADLINE,'max_queue_wait':MAX_QUEUE_WAIT})
  anthropic=self.path=='/v1/messages'
  if self.path not in ('/v1/chat/completions','/v1/messages'): return self.send(404,{'error':'not found'})
  if anthropic:
   try: d=anthropic_to_openai(d)
   except (ValueError,TypeError) as e: return self.send(400,{'type':'error','error':{'type':'invalid_request_error','message':str(e)}})
  model=d.get('model')
  if model not in MODELS: return self.send(404,{'error':{'message':'Model not found.'}})
  variant=self.headers.get('X-MultiTool-Variant') or None
  levels={'deepseek-v4.1-flash':('low','medium','high','max'),'deepseek-v4-flash':('low','medium','high','max'),'gigachat-4':('low','high')}
  if variant and variant not in levels.get(model,()): return self.send(400,{'error':{'message':'Unsupported reasoning level for this model.'}})
  msgs=d.get('messages')
  if not isinstance(msgs,list) or not msgs: return self.send(400,{'error':'messages required'})
  clean=[]
  files=[]
  attachments=0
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
     try: blob=base64.b64decode(encoded,validate=True)
     except (ValueError,binascii.Error): return self.send(400,{'error':'Invalid attachment encoding.'})
     valid=(mime=='audio/wav' and blob.startswith(b'RIFF') and blob[8:12]==b'WAVE') or (mime=='video/mp4' and blob[4:8]==b'ftyp') or (mime=='image/png' and blob.startswith(b'\x89PNG\r\n\x1a\n')) or (mime=='image/jpeg' and blob.startswith(b'\xff\xd8\xff')) or (mime=='image/webp' and blob.startswith(b'RIFF') and blob[8:12]==b'WEBP') or (mime=='application/pdf' and blob.startswith(b'%PDF-'))
     if not valid or len(blob)>5500000 or attachments>=4: return self.send(400,{'error':'Invalid file, file too large, or more than four attachments.'})
     attachments+=1
     ext={'image/png':'png','image/jpeg':'jpg','image/webp':'webp','application/pdf':'pdf','audio/wav':'wav','video/mp4':'mp4'}[mime]
     name=f'attachment-{attachments}.{ext}'
     if mime=='application/pdf' and model!='gigachat-4-moa':
      try: extracted=extract_pdf_text(blob)
      except ValueError as err: return self.send(400,{'error':{'message':str(err)}})
      chunks.append(f'[Extracted text from {name}]\n{extracted}\n[/Extracted text from {name}]')
     else:
      files.append({'type':'file','mime':mime,'filename':name,'url':url})
      chunks.append(f'[See attached {name}]')
    c='\n'.join(chunks)
   if c is None and role=='assistant' and m.get('tool_calls'): c=''
   if not isinstance(c,str) or role not in ('system','developer','user','assistant','tool'): return self.send(400,{'error':{'message':'Unsupported message type.'}})
   # The telemetry summary and the worker both consume history. Reject
   # malformed metadata before acquiring a queue slot or an idempotency key.
   calls=m.get('tool_calls')
   if calls is not None and (not isinstance(calls,list) or any(not isinstance(tc,dict) for tc in calls)):
    return self.send(400,{'error':{'message':'Invalid tool history.'}})
   if m.get('tool_call_id') is not None and not isinstance(m['tool_call_id'],str):
    return self.send(400,{'error':{'message':'Invalid tool call id.'}})
   row={'role':role,'content':c}
   for field in ('tool_calls','tool_call_id'):
    if field in m: row[field]=m[field]
   clean.append(row)
  if not clean: return self.send(400,{'error':'no user messages'})
  try: tools,validators=prepare_tools(d)
  except (ValueError,TypeError,RecursionError) as e:return self.send(400,{'error':{'message':str(e),'code':'invalid_tool_catalog'}})
  job_title,last_tool,job_step,input_chars,prompt_full=summarize_job_context(clean)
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
   # A long-running job must not become replayable while it is still active.
   elif digest is not None:keys[digest]=float('inf')
  if rejection:return self.send(*rejection)
  jid=uuid.uuid4().hex
  reply=queue.Queue(maxsize=256)
  streaming=d.get('stream') is True
  started=False
  emitted=''
  began=time.monotonic()
  deadline=(began+REQUEST_DEADLINE) if REQUEST_DEADLINE>0 else float('inf')
  reported=self.headers.get_all('X-OpenCode-Session-ID') or []
  legacy=self.headers.get_all('X-OpenCode-Session') or []
  source=(reported or legacy or [''])[0]
  if not re.fullmatch(r'ses_[A-Za-z0-9_-]{1,120}',source) or any(v!=source for v in reported+legacy):
   source=''
  surface=(self.headers.get('X-OpenCode-Client') or '').strip().lower()
  harness='T3' if surface=='relay-t3' else 'OpenCode' if (
   (self.headers.get('X-Relay-Harness') or '').strip().lower()=='opencode' or surface in ('desktop','cli','app','opencode-desktop')
  ) else ''
  job=Job({'model':model,'variant':variant,'messages':clean,'files':files,'tools':list(tools.values()),'stream':streaming,'parallelToolCalls':parallel},reply,streaming,deadline,began+MAX_QUEUE_WAIT,title=job_title,last_tool=last_tool,step=job_step,input_chars=input_chars,created_at=began,prompt_full=prompt_full,origin_session=source,origin_harness=harness if source else '')
  base={'id':'chatcmpl-'+jid,'created':int(time.time()),'model':model}
  msg_id='msg_'+jid
  def sse(obj,event=None):
   nonlocal last_wire_activity
   prefix=(f'event: {event}\n' if event else '')
   self.wfile.write((prefix+'data: '+(obj if isinstance(obj,str) else json.dumps(obj))+'\n\n').encode('utf-8'))
   self.wfile.flush()
   last_wire_activity=time.monotonic()
  def chunk(delta,finish=None):
   sse({**base,'object':'chat.completion.chunk','choices':[{'index':0,'delta':delta,'finish_reason':finish}]})
  text_block_open=False
  last_wire_activity=began
  def start():
   nonlocal started
   if started:return
   self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.send_header('Cache-Control','no-cache'); self.send_header('Connection','close'); self.end_headers()
   started=True
   if anthropic:
    sse({'type':'message_start','message':{'id':msg_id,'type':'message','role':'assistant','model':model,'content':[],'stop_reason':None,'stop_sequence':None,'usage':{'input_tokens':0,'output_tokens':0}}},'message_start')
   else:
    chunk({'role':'assistant'})
  def anthropic_text_delta(piece):
   nonlocal text_block_open
   start()
   if not text_block_open:
    sse({'type':'content_block_start','index':0,'content_block':{'type':'text','text':''}},'content_block_start')
    text_block_open=True
   sse({'type':'content_block_delta','index':0,'delta':{'type':'text_delta','text':piece}},'content_block_delta')
  usage=None
  recorded=False
  def record_step(kind,detail,snippet,output):
   nonlocal recorded
   if recorded:return
   elapsed=max(0,int(time.monotonic()-(job.started_at or began)))
   record_history(kind,f'{model}: {detail}',model=model,variant=variant,title=job_title,
                  duration_sec=elapsed,usage=usage,snippet=snippet,job_id=jid,
                  prompt_full=prompt_full,reasoning=job.reasoning_buf,output_full=output,origin_session=job.origin_session,origin_harness=job.origin_harness,reasoning_ms=reasoning_span_ms(job))
   recorded=True
  def fail(code,message,label='bridge_error'):
   record_step('error',label,message,job.text_buf)
   err={'type':'error','error':{'type':label,'message':message}} if anthropic else {'error':{'message':message,'type':label,'code':label}}
   if started:
    if anthropic: sse(err,'error')
    else: sse(err); sse('[DONE]')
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
     idle_expired=job.phase=="running" and IDLE_TIMEOUT>0 and job.last_activity>0 and (now-job.last_activity)>=IDLE_TIMEOUT
    if queue_wait_expired:return fail(503,"Expired before the MultiTool worker could start.",'bridge_queue_timeout')
    if idle_expired:return fail(504,f"MultiTool stopped responding (no activity for {IDLE_TIMEOUT}s).",'multitool_idle_timeout')
    try:kind,result=reply.get(timeout=min(.15,deadline-now))
    except queue.Empty:
     if streaming:
      now=time.monotonic()
      if not started and now-began>=SSE_HEADER_GRACE:
       start()
      elif started and now-last_wire_activity>=SSE_KEEPALIVE_INTERVAL:
       self.wfile.write(b': relay keepalive\n\n')
       self.wfile.flush()
       last_wire_activity=time.monotonic()
     continue
    if self.peer_gone():return
    if kind=='end':break
    if streaming:
     if anthropic: anthropic_text_delta(result)
     else:
      start()
      chunk({'content':result})
     emitted+=result
   result,usage=result
   if isinstance(result,dict) and isinstance(result.get('error'),str) and result['error'] in UPSTREAM_ERRORS:
    code,label,message=UPSTREAM_ERRORS[result['error']]
    return fail(code,message,label)
   try: delta,finish=translate(result,tools,validators,parallel)
   except (ValueError,TypeError,RecursionError):
    return fail(422,'Invalid tool response; no tool was dispatched.','upstream_tool_format')
   if emitted:
    content=delta.get('content')
    if not isinstance(content,str) or not content.startswith(emitted):
     if MEDIA_PROBE and isinstance(content,str):
      cut=next((i for i,(a,b) in enumerate(zip(content,emitted)) if a!=b),min(len(content),len(emitted)))
      diag={'model':model,'variant':variant,'tools':bool(tools),'emitted':len(emitted),'final':len(content),'matching_prefix':cut,'offset_at_final':content.find(emitted[:32]),'offset_at_emitted':emitted.find(content[:32])}
      with (ROOT/'stream-mismatch.log').open('a',encoding='utf-8') as f:f.write(json.dumps(diag)+'\n')
     return fail(502,'MultiTool stream differs from its final response.')
   if 'tool_calls' in delta:
    tool_list=', '.join(c['function']['name'] for c in delta['tool_calls'])
    tool_dump=json.dumps([{'name':c['function']['name'],'arguments':json.loads(c['function']['arguments'])} for c in delta['tool_calls']],ensure_ascii=False,indent=2)
    record_step('tool',tool_list,f'Dispatch tool: {tool_list}',tool_dump)
   else:
    ans_text=delta.get('content') or ''
    record_step('answer',f'{len(ans_text)} симв.',ans_text[:160],ans_text)
   if anthropic:
    a_usage={'input_tokens':usage['prompt_tokens'] if usage else 0,'output_tokens':usage['completion_tokens'] if usage else 0}
    stop_reason='tool_use' if finish=='tool_calls' else 'end_turn'
    if streaming:
     if emitted:
      if content[len(emitted):]: anthropic_text_delta(content[len(emitted):])
      sse({'type':'content_block_stop','index':0},'content_block_stop')
     else:
      start()
      if 'tool_calls' in delta:
       for i,call in enumerate(delta['tool_calls']):
        sse({'type':'content_block_start','index':i,'content_block':{'type':'tool_use','id':call['id'],'name':call['function']['name'],'input':{}}},'content_block_start')
        sse({'type':'content_block_delta','index':i,'delta':{'type':'input_json_delta','partial_json':call['function']['arguments']}},'content_block_delta')
        sse({'type':'content_block_stop','index':i},'content_block_stop')
      elif delta.get('content'):
       anthropic_text_delta(delta['content'])
       sse({'type':'content_block_stop','index':0},'content_block_stop')
     sse({'type':'message_delta','delta':{'stop_reason':stop_reason,'stop_sequence':None},'usage':{'output_tokens':a_usage['output_tokens']}},'message_delta')
     sse({'type':'message_stop'},'message_stop')
     return
    blocks=([{'type':'tool_use','id':c['id'],'name':c['function']['name'],'input':json.loads(c['function']['arguments'])} for c in delta['tool_calls']]
            if 'tool_calls' in delta else [{'type':'text','text':delta.get('content') or ''}])
    self.send(200,{'id':msg_id,'type':'message','role':'assistant','model':model,'content':blocks,'stop_reason':stop_reason,'stop_sequence':None,'usage':a_usage})
    return
   if streaming:
    if emitted:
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
    if digest is not None:keys[digest]=time.monotonic()+KEY_TTL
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
 if sys.argv[1]=='serve':
  with ThreadingHTTPServer(('127.0.0.1',PORT),Server) as server:
   load_monitor_history()
   server.serve_forever()
 elif sys.argv[1]=='mcp': mcp()


