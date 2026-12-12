"""Exercise real HTTP framing without MultiTool or external model requests."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from urllib.error import HTTPError

from setup_global import ensure_vendor


class SSEWaitTest(unittest.TestCase):
    def test_queued_and_thinking_sse_starts_without_answer_then_keeps_connection_alive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(Path(__file__).with_name('bridge.py'), root/'bridge.py')
            ensure_vendor(root)
            (root/'local.key').write_text('test-relay-sse-key')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]

            def request(path, body=None, timeout=5):
                headers = {
                    'Content-Type': 'application/json',
                    'Authorization': 'Bearer test-relay-sse-key'}
                url = f'http://127.0.0.1:{port}{path}'
                payload = None if body is None else json.dumps(body).encode()
                return urllib.request.urlopen(urllib.request.Request(url, payload, headers), timeout=timeout)

            def rpc(path, body=None):
                with request(path, body) as r:
                    return json.load(r)

            def receive(response, expected):
                line = response.readline()
                self.assertEqual(line, expected)
                self.assertEqual(response.readline(), b'\n')

            proc = subprocess.Popen([sys.executable, str(root/'bridge.py'), 'serve'],
                                    env={**os.environ, 'MT_BRIDGE_PORT': str(port)})
            try:
                for _ in range(80):
                    try:
                        rpc('/health')
                        break
                    except OSError:
                        time.sleep(.1)
                else:
                    self.fail('Bridge did not start')

                spec = {'model':'deepseek-v4.1-flash',
                        'messages':[{'role':'user','content':'Synthetic SSE test'}],
                        'stream':True,
                        'tools':[{'type':'function','function':{
                            'name':'fixture','parameters':{'type':'object','properties':{}}}}]}
                started = time.monotonic()
                # Old bridge times out here, before any worker claims the job.
                with request('/v1/chat/completions', spec, timeout=7) as r:
                    delay = time.monotonic()-started
                    self.assertLess(delay, 3.8)
                    self.assertIn('text/event-stream', r.headers['Content-Type'])
                    self.assertEqual(rpc('/health')['queue']['queued'], 1)
                    role = json.loads(r.readline()[len(b'data: '):])
                    self.assertEqual(role['choices'][0]['delta'], {'role':'assistant'})
                    self.assertEqual(r.readline(), b'\n')
                    receive(r,b': relay keepalive\n')
                    self.assertEqual(rpc('/health')['queue']['queued'], 1)
                    job = rpc('/claim', {})
                    rpc('/progress', {'id':job['id'],'reasoning':'Synthetic deliberation'})
                    self.assertEqual(rpc('/health')['queue']['running'], 1)
                    receive(r,b': relay keepalive\n')
                    rpc('/finish', {'id':job['id'],'result':{'answer':'done'}})
                    lines = r.read().splitlines()
                    frames = [json.loads(l[6:]) for l in lines if l.startswith(b'data: ') and l != b'data: [DONE]']
                    self.assertEqual([x['choices'][0]['delta'] for x in frames],[{'content':'done'},{}])
                    self.assertEqual(frames[-1]['choices'][0]['finish_reason'],'stop')
                    self.assertIn(b'data: [DONE]', lines)
                    print(f'PASS early headers {delay:.2f}s; queued and reasoning-only keepalives; exact tool-enabled output')

                # A queued job canceled after headers must emit a structured SSE
                # error, a terminal marker, and release the slot.
                with request('/v1/chat/completions', spec, timeout=7) as r:
                    snapshot = rpc('/monitor-data')
                    queued = next(j for j in snapshot['active_jobs'] if j['phase']=='queued')
                    self.assertEqual(rpc('/cancel',{'id':queued['id']})['cancelled'],1)
                    lines = r.read().splitlines()
                    messages = [json.loads(l[6:]) for l in lines if l.startswith(b'data: ') and l != b'data: [DONE]']
                    self.assertEqual(messages[-1]['error']['code'],'bridge_cancelled')
                    self.assertIn(b'data: [DONE]', lines)
                    print('PASS error after headers and terminal marker')

                with self.assertRaises(HTTPError) as failure:
                    request('/v1/chat/completions', {**spec,'model':'unknown-local'})
                failure.exception.close()
                self.assertEqual(failure.exception.code,404)
                self.assertEqual(rpc('/health')['queue']['queued'],0)
            finally:
                proc.terminate()
                proc.wait(timeout=10)


if __name__ == '__main__':
    unittest.main()
