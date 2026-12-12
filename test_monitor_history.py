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
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError

from setup_global import ensure_vendor


@unittest.skipUnless(os.name == 'nt', 'Relay disk history uses Windows DPAPI')
class MonitorHistoryTest(unittest.TestCase):
    def test_history_survives_listener_restart_and_is_not_public(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copyfile(Path(__file__).with_name('bridge.py'), root/'bridge.py')
            ensure_vendor(root)
            (root/'local.key').write_text('test-relay-key')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]

            def request(path, body=None, authorized=True):
                headers = {'Content-Type': 'application/json'}
                if authorized:
                    headers['Authorization'] = 'Bearer test-relay-key'
                if path=='/v1/chat/completions':
                    headers.update({'X-OpenCode-Client':'relay-t3','X-OpenCode-Session-ID':'ses_fixture'})
                url = f'http://127.0.0.1:{port}{path}'
                payload = None if body is None else json.dumps(body).encode()
                with urllib.request.urlopen(urllib.request.Request(url, payload, headers), timeout=10) as r:
                    return json.load(r)

            def start():
                p = subprocess.Popen([sys.executable, str(root/'bridge.py'), 'serve'],
                                     env={**os.environ, 'MT_BRIDGE_PORT': str(port)})
                deadline = time.monotonic() + 12
                while time.monotonic() < deadline and p.poll() is None:
                    try:
                        request('/health')
                        return p
                    except OSError:
                        time.sleep(.1)
                stop(p)
                self.fail('Listener did not start')

            def stop(p):
                p.terminate()
                p.wait(timeout=10)

            p = start()
            try:
                text = 'private reasoning \u2022 \u041c\u044b\u0441\u043b\u0438 \U0001f4be'
                with ThreadPoolExecutor() as pool:
                    result = pool.submit(request, '/v1/chat/completions', {
                        'model': 'deepseek-v4.1-flash',
                        'messages': [{'role':'user', 'content':'Synthetic restart check'}]})
                    jid = request('/claim', {})['id']
                    request('/progress', {'id':jid, 'reasoning':text[:4], 'chars':4})
                    self.assertIsNone(request('/monitor-data')['active_jobs'][0]['reasoning_span_ms'])
                    time.sleep(.13)
                    request('/progress', {'id':jid, 'reasoning':text[4:], 'chars':len(text)})
                    span = request('/monitor-data')['active_jobs'][0]['reasoning_span_ms']
                    self.assertGreaterEqual(span, 100)
                    time.sleep(.16)
                    request('/progress', {'id':jid, 'text':'5'})
                    self.assertEqual(request('/monitor-data')['active_jobs'][0]['reasoning_span_ms'], span)
                    self.assertEqual(request('/monitor-data')['live']['reasoning'], text)
                    # Native event spacing is measured before the worker's packet coalescing.
                    for invalid in (True,-1,2_147_483_648,'7',1.5):
                        request('/progress',{'id':jid,'reasoning_span_ms':invalid})
                    self.assertEqual(request('/monitor-data')['active_jobs'][0]['reasoning_span_ms'],span)
                    for native in (120,42):
                        request('/progress',{'id':jid,'reasoning_span_ms':native})
                    span=120
                    self.assertEqual(request('/monitor-data')['active_jobs'][0]['reasoning_span_ms'],span)
                    request('/finish', {'id':jid, 'result':'5'})
                    message = result.result(timeout=10)['choices'][0]['message']
                    self.assertEqual(message, {'role':'assistant','content':'5'})

                before = request('/monitor-data')
                self.assertTrue(before['history_saved_locally'])
                entry = before['history'][-1]
                self.assertEqual(entry['reasoning'], text)
                self.assertEqual(entry['reasoning_span_ms'], span)
                self.assertEqual((entry['origin_session'],entry['origin_harness']),('ses_fixture','T3'))
                self.assertEqual(entry['output_full'], '5')
                archive = root/'relay-monitor-history.dpapi'
                self.assertNotIn(text.encode('utf-8'), archive.read_bytes())
                self.assertNotIn(b'private reasoning', archive.read_bytes())
                self.assertEqual(list(root.glob('relay-monitor-history.dpapi.*.tmp')), [])
            finally:
                stop(p)

            p = start()
            try:
                after = request('/monitor-data')
                self.assertEqual(after['history'], [entry])
                self.assertEqual(after['stats']['completed'], 0)
                self.assertNotIn('reasoning', request('/status-data', authorized=False)['history'][0])
                with self.assertRaises(HTTPError) as denied:
                    request('/monitor-data', authorized=False)
                self.assertEqual(denied.exception.code, 401)
                denied.exception.close()
            finally:
                stop(p)

            archive.write_bytes(b'corrupt test archive')
            p = start()
            try:
                corrupt = request('/monitor-data')
                self.assertFalse(corrupt['history_saved_locally'])
                self.assertEqual(corrupt['history'], [])
            finally:
                stop(p)


if __name__ == '__main__':
    unittest.main()
