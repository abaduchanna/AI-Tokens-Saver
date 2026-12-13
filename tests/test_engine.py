import json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tokensaver import engine
from tokensaver.engine import Config, compress_request, compress_text

LOG = "\n".join(f"Compiling crate{i} v1.{i}.0" for i in range(300)) + "\nerror[E0432]: unresolved import `foo`\n --> src/main.rs:3:5\n" + "\n".join(f"  note line {i}" for i in range(40))


def conv(n, big):
    msgs = [{"role": "user", "content": "go"}]
    for i in range(n):
        msgs.append({"role": "assistant", "content": [{"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"command": f"c{i}"}}]})
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": big}]})
    return {"model": "m", "system": "SYS", "messages": msgs}


class T(unittest.TestCase):
    def test_log_keeps_error_and_shrinks(self):
        out, kind = compress_text(LOG, "Bash")
        self.assertLess(len(out), len(LOG) * 0.5)
        self.assertIn("unresolved import", out)
        self.assertIn("src/main.rs:3:5", out)

    def test_deterministic(self):
        self.assertEqual(compress_text(LOG, "Bash"), compress_text(LOG, "Bash"))

    def test_short_untouched(self):
        self.assertEqual(compress_text("hello", "Bash")[0], "hello")

    def test_recent_read_is_exact(self):
        txt = "\n".join(f"{i:>6}→    x = {i}   " for i in range(1, 400))
        b = {"messages": [
            {"role": "assistant", "content": [{"type": "tool_use", "id": "r", "name": "Read", "input": {"file_path": "/a.py"}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "r", "content": txt}]}]}
        out, _ = compress_request(b)
        self.assertEqual(out["messages"][1]["content"][0]["content"], txt)

    def test_aging_and_untouched_parts(self):
        b = conv(30, LOG)
        before_sys = b["system"]
        out, st = compress_request(b)
        self.assertEqual(out["system"], before_sys)
        self.assertEqual(out["messages"][0]["content"], "go")
        self.assertGreater(1 - st.body_after / st.body_before, 0.6)
        last = out["messages"][-1]["content"][0]["content"]
        self.assertIn("unresolved import", last)

    def test_cache_stability_between_turns(self):
        """Prefix of turn N+1 must equal prefix of turn N except at aging steps."""
        cfg = Config()
        a, _ = compress_request(conv(20, LOG), cfg)
        b, _ = compress_request(conv(21, LOG), cfg)
        same = sum(1 for x, y in zip(a["messages"], b["messages"]) if x == y)
        self.assertGreaterEqual(same, len(a["messages"]) - 2 * cfg.quantum - 2 * cfg.keep_recent)

    def test_stale_read_stubbed(self):
        txt = "\n".join(f"{i:>6}→line {i}" for i in range(1, 200))
        m = []
        for i in range(2):
            m.append({"role": "assistant", "content": [{"type": "tool_use", "id": f"r{i}", "name": "Read", "input": {"file_path": "/a.py"}}]})
            m.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"r{i}", "content": txt}]})
        out, _ = compress_request({"messages": m})
        self.assertIn("omitted", out["messages"][1]["content"][0]["content"])
        self.assertEqual(out["messages"][3]["content"][0]["content"], txt)

    def test_json_minified(self):
        obj = {"items": [{"id": i, "name": "x" * 30, "v": None} for i in range(200)]}
        out, kind = compress_text(json.dumps(obj, indent=2), "Bash")
        self.assertEqual(kind, "json")
        self.assertLess(len(out), 3000)

    def test_errors_untouched(self):
        b = conv(1, LOG)
        b["messages"][2]["content"][0]["is_error"] = True
        out, _ = compress_request(b)
        self.assertEqual(out["messages"][2]["content"][0]["content"], LOG)

    def test_garbage_shape_does_not_raise(self):
        for body in ({}, {"messages": None}, {"messages": [1, "x", {"content": 5}]}):
            compress_request(body)


if __name__ == "__main__":
    unittest.main()
