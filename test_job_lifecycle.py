"""Loopback-only regression tests for per-request lifetime and timing."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import importlib.util
import json
from pathlib import Path
import queue
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch


class JobLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root=Path(tmp.name)
        shutil.copyfile(Path(__file__).with_name('bridge.py'),root/'bridge.py')
        (root/'local.key').write_text('lifecycle-fixture')
        spec=importlib.util.spec_from_file_location('_relay_job_fixture',root/'bridge.py')
        cls.b=importlib.util.module_from_spec(spec)
        # The tests do not use tool schemas or PDF extraction. Stub only these
        # imports: a native validator DLL loaded from a temp directory would
        # remain file-locked until Python exited on Windows.
        deps={name:Mock(spec=attrs) for name, attrs in (
            ('jsonschema',['Draft202012Validator']),('jsonschema.exceptions',['SchemaError']),
            ('referencing',['Registry']),('pypdf',['PdfReader']))}
        with patch.dict(sys.modules, {spec.name: cls.b, **deps}):
            with patch.object(sys,'path',sys.path.copy()):
                spec.loader.exec_module(cls.b)
            # Real HTTP framing, local ephemeral server, no user process or config.
            cls.server=cls.b.ThreadingHTTPServer(('127.0.0.1',0),cls.b.Server)
            cls.addClassCleanup(cls.server.server_close)
            cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
            cls.thread.start()
            cls.addClassCleanup(cls.thread.join,5)
            cls.addClassCleanup(cls.server.shutdown)

    def rpc(self,path,body=None,key=None):
        c=http.client.HTTPConnection(*self.server.server_address,timeout=5)
        try:
            headers={'Authorization':'Bearer lifecycle-fixture','Content-Type':'application/json'}
            if key:headers['Idempotency-Key']=key
            c.request('GET' if body is None else 'POST',path,None if body is None else json.dumps(body),headers)
            r=c.getresponse()
            return r.status,json.loads(r.read())
        finally:
            c.close()

    def test_replay_key_remains_reserved_while_job_is_active(self):
        # Make the normal post-completion replay window expire before the first
        # request settles. The caller must still be told "duplicate".
        b=self.b
        msg={'model':'deepseek-v4.1-flash','messages':[{'role':'user','content':'fixture'}]}
        with patch.object(b,'KEY_TTL',0.25), ThreadPoolExecutor(max_workers=2) as pool:
            first=pool.submit(self.rpc,'/v1/chat/completions',msg,'long-call')
            claim=self.rpc('/claim',{})[1]
            try:
                time.sleep(.32)
                second=pool.submit(self.rpc,'/v1/chat/completions',msg,'long-call')
                self.assertEqual(second.result(timeout=2)[0],409)
                self.assertEqual(self.rpc('/health')[1]['queue']['queued'],0)
                self.assertEqual(self.rpc('/finish',{'id':claim['id'],'result':'ok'})[0],200)
                self.assertEqual(first.result(timeout=3)[0],200)
            finally:
                self.rpc('/cancel',{'id':'all'})

    def test_skip_expired_request_and_preserve_coalesced_timing(self):
        b=self.b
        now=time.monotonic()
        old=b.Job({},queue.Queue(),True,now-1,now+10)
        new=b.Job({},queue.Queue(),True,now+10,now+10)
        with b.lock:
            b.jobs.update(old=old,new=new)
            b.pending.extend(('old','new'))
        try:
            self.assertEqual(self.rpc('/claim',{})[1]['id'],'new')
            self.assertEqual(self.rpc('/progress',{'id':'new','reasoning':'fixture','reasoning_span_ms':27})[0],200)
            measured=next(item for item in self.rpc('/monitor-data')[1]['active_jobs'] if item['id']=='new')
            self.assertEqual(measured['reasoning_span_ms'],27)
            self.assertEqual(self.rpc('/finish',{'id':'old','result':'stale'})[0],410)
        finally:
            with b.lock:
                b.jobs.clear()
                b.pending.clear()


if __name__=='__main__':
    unittest.main()
