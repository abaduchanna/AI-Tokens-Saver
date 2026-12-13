import http.client, json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"]
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tokensaver import config, proxy

SEEN = {}
LOG = "\n".join(f"Compiling crate{i} v1.{i}.0" for i in range(400)) + "\nerror: boom\n"


class Up(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        n = int(self.headers["Content-Length"]); SEEN["body"] = self.rfile.read(n)
        SEEN["headers"] = dict(self.headers)
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        for part in (b'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":11,"cache_read_input_tokens":5}}}\n\n',
                     b'data: {"type":"content_block_delta","delta":{"text":"hi"}}\n\n',
                     b'data: {"type":"message_delta","usage":{"output_tokens":7}}\n\n'):
            self.wfile.write(part); self.wfile.flush()


def body(n):
    m = [{"role": "user", "content": "go"}]
    for i in range(n):
        m.append({"role": "assistant", "content": [{"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"command": "x"}}]})
        m.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": LOG}]})
    return {"model": "claude-x", "stream": True, "messages": m}


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.up = ThreadingHTTPServer(("127.0.0.1", 0), Up)
        threading.Thread(target=cls.up.serve_forever, daemon=True).start()
        s = config.load_settings(); s["upstream_anthropic"] = f"http://127.0.0.1:{cls.up.server_port}"
        config.save_settings(s)
        cls.srv = proxy.start_background(0)
        cls.port = cls.srv.server_port

    def post(self, payload, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Content-Type": "application/json", "x-api-key": "sk-test", "anthropic-version": "2023-06-01"}
        h.update(headers or {})
        c.request("POST", "/v1/messages", body=payload if isinstance(payload, (bytes, str)) else json.dumps(payload), headers=h)
        r = c.getresponse(); data = r.read(); c.close(); return r.status, data

    def test_streams_and_compresses(self):
        raw = json.dumps(body(20))
        st, data = self.post(raw)
        self.assertEqual(st, 200)
        self.assertIn(b"message_start", data); self.assertIn(b'"hi"', data)
        sent = SEEN["body"]
        self.assertLess(len(sent), len(raw) * 0.5)
        self.assertEqual(SEEN["headers"].get("x-api-key"), "sk-test")
        self.assertEqual(SEEN["headers"].get("anthropic-version"), "2023-06-01")
        snap = self.srv.state.snapshot()
        self.assertGreaterEqual(snap["requests"], 1)
        self.assertEqual(snap["recent"][-1]["usage"]["output_tokens"], 7)

    def test_invalid_json_fails_open(self):
        st, data = self.post(b"{not json")
        self.assertEqual(st, 200)
        self.assertEqual(SEEN["body"], b"{not json")

    def test_health(self):
        self.assertTrue(proxy.running(self.port))

    def test_disabled_passthrough(self):
        s = config.load_settings(); s["enabled"] = False; config.save_settings(s)
        os.utime(config.settings_path(), (1, 2**31 - 1 - 5))
        raw = json.dumps(body(20)).encode()
        self.post(raw)
        self.assertEqual(SEEN["body"], raw)
        s["enabled"] = True; config.save_settings(s)

    def test_upstream_down_502(self):
        s = config.load_settings(); s["upstream_anthropic"] = "http://127.0.0.1:1"; config.save_settings(s)
        os.utime(config.settings_path(), (2, 2**31 - 1 - 3))
        st, data = self.post(body(2))
        self.assertEqual(st, 502)


if __name__ == "__main__":
    unittest.main()
