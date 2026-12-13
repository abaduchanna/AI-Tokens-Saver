"""Local streaming proxy. Compresses request bodies, relays responses
unbuffered. Fails open: any problem in the engine means the original request
goes through untouched."""
from __future__ import annotations

import gzip
import http.client
import json
import os
import subprocess
import sys
import threading
import traceback
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from . import config as cfgmod
from . import engine

HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
       "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length",
       "accept-encoding"}
ANTHROPIC_PATHS = ("/v1/messages",)
OPENAI_PATHS = ("/v1/chat/completions", "/v1/responses", "/responses", "/chat/completions")


class State:
    """Shared counters + settings reload."""

    def __init__(self):
        self.lock = threading.Lock()
        self.settings = cfgmod.load_settings()
        self._mtime = self._stamp()
        self.requests = 0
        self.tokens_before = 0
        self.tokens_after = 0
        self.errors = 0
        self.recent: list[dict] = []
        self.log_path = cfgmod.data_dir() / "stats.jsonl"
        self._load_totals()

    def _stamp(self):
        try:
            return cfgmod.settings_path().stat().st_mtime
        except OSError:
            return 0

    def _load_totals(self):
        try:
            with open(self.log_path, encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    self.requests += 1
                    self.tokens_before += r.get("before", 0)
                    self.tokens_after += r.get("after", 0)
                    self.recent.append(r)
            self.recent = self.recent[-60:]
        except OSError:
            pass

    def current(self) -> dict:
        m = self._stamp()
        if m != self._mtime:
            self._mtime = m
            self.settings = cfgmod.load_settings()
        return self.settings

    def record(self, rec: dict):
        with self.lock:
            self.requests += 1
            self.tokens_before += rec["before"]
            self.tokens_after += rec["after"]
            self.recent.append(rec)
            del self.recent[:-60]
            try:
                if self.log_path.exists() and self.log_path.stat().st_size > 8_000_000:
                    keep = self.log_path.read_text(encoding="utf-8").splitlines()[-20000:]
                    self.log_path.write_text("\n".join(keep) + "\n", encoding="utf-8")
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec) + "\n")
            except OSError:
                pass

    def snapshot(self) -> dict:
        with self.lock:
            return {"ok": True, "version": cfgmod.VERSION, "requests": self.requests,
                    "tokens_before": self.tokens_before, "tokens_after": self.tokens_after,
                    "errors": self.errors, "enabled": self.settings.get("enabled", True),
                    "preset": self.settings.get("preset"), "recent": list(self.recent[-30:])}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    server_version = "AITokenSaver"

    def log_message(self, *a):  # silence
        pass

    # -- helpers
    def _read_body(self) -> bytes:
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            out = b""
            while True:
                size = int(self.rfile.readline().split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    self.rfile.readline()
                    return out
                out += self.rfile.read(size)
                self.rfile.readline()
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _upstream(self):
        s = self.server.state.current()
        path = self.path.split("?")[0]
        if path.startswith(ANTHROPIC_PATHS):
            return s["upstream_anthropic"], "anthropic"
        if path.endswith(OPENAI_PATHS):
            return s["upstream_openai"], "openai"
        if "anthropic-version" in self.headers or "x-api-key" in self.headers:
            return s["upstream_anthropic"], None
        return s["upstream_openai"], None

    def _transform(self, kind: str, raw: bytes, settings: dict):
        enc = self.headers.get("Content-Encoding", "").lower()
        data = raw
        if enc == "gzip":
            data = gzip.decompress(raw)
        elif enc not in ("", "identity"):
            return raw, None, enc
        obj = json.loads(data)
        if os.environ.get("ATS_DEBUG"):
            if len(data) > 100000:
                (cfgmod.data_dir() / "big_request.json").write_bytes(data)
        cfg = cfgmod.engine_config(settings)
        t0 = time.time()
        if kind == "anthropic":
            obj, st = engine.compress_request(obj, cfg)
        else:
            obj, st = engine.compress_openai(obj, cfg)
        rec = {"t": int(time.time()), "kind": kind, "model": str(obj.get("model", ""))[:40],
               "before": int(st.body_before / engine.CHARS_PER_TOKEN),
               "after": int(st.body_after / engine.CHARS_PER_TOKEN),
               "items": st.items, "ms": int((time.time() - t0) * 1000)}
        if st.body_after >= st.body_before:
            return raw, rec, enc
        new = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return new, rec, ""

    # -- main
    def _proxy(self):
        state: State = self.server.state
        if self.path.startswith("/__ats/"):
            return self._control()
        try:
            raw = self._read_body()
        except Exception:
            return self._fail(400, "bad request body")
        settings = state.current()
        base, kind = self._upstream()
        rec, body, enc = None, raw, self.headers.get("Content-Encoding", "")
        if raw and kind and self.command == "POST" and settings.get("enabled", True):
            try:
                body, rec, enc = self._transform(kind, raw, settings)
            except Exception:                       # fail open
                state.errors += 1
                if os.environ.get("ATS_DEBUG"):
                    traceback.print_exc()
                body, rec, enc = raw, None, self.headers.get("Content-Encoding", "")
        u = urlsplit(base)
        conn_cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        headers["Host"] = u.netloc
        headers["Accept-Encoding"] = "identity"
        headers["Content-Length"] = str(len(body))
        if enc:
            headers["Content-Encoding"] = enc
        else:
            headers = {k: v for k, v in headers.items() if k.lower() != "content-encoding"}
        try:
            conn = conn_cls(u.netloc, timeout=900)
            conn.request(self.command, (u.path.rstrip("/") + self.path) if u.path.strip("/") else self.path,
                         body=body or None, headers=headers)
            resp = conn.getresponse()
        except Exception as exc:
            state.errors += 1
            return self._fail(502, f"upstream unreachable: {exc}")
        self.send_response(resp.status)
        chunked = False
        for k, v in resp.getheaders():
            lk = k.lower()
            if lk in ("transfer-encoding", "connection", "keep-alive"):
                chunked = chunked or lk == "transfer-encoding"
                continue
            self.send_header(k, v)
        self.end_headers()
        usage = {}
        buf = b""
        parse = "text/event-stream" in resp.getheader("Content-Type", "") and not resp.getheader("Content-Encoding")
        try:
            while True:
                chunk = resp.read1(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
                if parse:
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        if line.startswith(b"data:") and b'"usage"' in line:
                            try:
                                d = json.loads(line[5:])
                                u2 = d.get("usage") or d.get("message", {}).get("usage") or {}
                                for key in ("input_tokens", "cache_read_input_tokens",
                                            "cache_creation_input_tokens", "output_tokens"):
                                    if key in u2:
                                        usage[key] = u2[key]
                            except ValueError:
                                pass
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            conn.close()
        if rec:
            if usage:
                rec["usage"] = usage
            state.record(rec)

    def _control(self):
        path = self.path.split("?")[0]
        if path == "/__ats/health" or path == "/__ats/stats":
            body = json.dumps(self.server.state.snapshot()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/__ats/quit" and self.command == "POST" and self.headers.get("X-ATS") == "1":
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")
            threading.Thread(target=self.server.shutdown, daemon=True).start()
        else:
            self._fail(404, "unknown control path")

    def _fail(self, code: int, msg: str):
        body = json.dumps({"type": "error", "error": {"type": "proxy_error", "message": msg}}).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = _proxy


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, port: int, state: State | None = None):
        self.state = state or State()
        super().__init__((cfgmod.HOST, port), Handler)


def start_background(port: int, state: State | None = None) -> Server:
    srv = Server(port, state)
    threading.Thread(target=srv.serve_forever, daemon=True, name="ats-proxy").start()
    return srv


def running(port: int) -> bool:
    try:
        c = http.client.HTTPConnection(cfgmod.HOST, port, timeout=1.5)
        c.request("GET", "/__ats/health")
        ok = json.loads(c.getresponse().read()).get("ok") is True
        c.close()
        return ok
    except Exception:
        return False


def stats(port: int):
    try:
        c = http.client.HTTPConnection(cfgmod.HOST, port, timeout=1.0)
        c.request("GET", "/__ats/stats")
        d = json.loads(c.getresponse().read())
        c.close()
        return d
    except Exception:
        return None


def stop(port: int) -> None:
    try:
        c = http.client.HTTPConnection(cfgmod.HOST, port, timeout=2)
        c.request("POST", "/__ats/quit", headers={"X-ATS": "1"})
        c.getresponse().read()
        c.close()
    except Exception:
        pass


def spawn_serve() -> None:
    cmd = [sys.executable, "--serve"] if getattr(sys, "frozen", False) else [sys.executable, "-m", "tokensaver", "--serve"]
    flags = 0
    if sys.platform == "win32":
        flags = 0x00000008 | 0x08000000 | 0x00000200   # DETACHED | NO_WINDOW | NEW_GROUP
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
