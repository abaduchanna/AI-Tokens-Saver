import json, os, sys, tempfile, unittest
from pathlib import Path
T = tempfile.mkdtemp()
os.environ.update(USERPROFILE=T, HOME=T, LOCALAPPDATA=T, XDG_DATA_HOME=T)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tokensaver import extras as X

H = Path(T); (H / ".claude").mkdir()
(H / ".claude.json").write_text(json.dumps({"mcpServers": {"serena": {}, "context7": {}}}))
(H / ".claude" / "CLAUDE.md").write_text("my rules\n")
CALLS = []


def runner(argv):
    CALLS.append(argv); return 0, "ok"


class T_(unittest.TestCase):
    def test_catalog_complete(self):
        self.assertEqual([e.id for e in X.CATALOG], ["ponytail", "chisle", "serena", "codebase-memory", "context7", "markitdown", "caveman", "rtk"])

    def test_outside_is_left_alone(self):
        CALLS.clear(); e = X.BY_ID["context7"]
        self.assertEqual(X.status(e, ""), "outside")
        ok, msg = X.uninstall(e, runner)
        self.assertFalse(ok); self.assertEqual(CALLS, [])

    def test_markitdown_install_uninstall(self):
        import shutil
        real = shutil.which
        X.shutil.which = lambda n: "C:/fake/" + n          # pretend tools exist
        try:
            e = X.BY_ID["markitdown"]
            ok, log = X.install(e, runner)
            self.assertTrue(ok, log)
            self.assertIn(X.MD_OPEN, (H / ".claude" / "CLAUDE.md").read_text())
            self.assertIn("markitdown", X.ours())
            ok, log = X.uninstall(e, runner)
            self.assertTrue(ok, log)
            self.assertEqual((H / ".claude" / "CLAUDE.md").read_text(), "my rules\n")
            self.assertNotIn("markitdown", X.ours())
        finally:
            X.shutil.which = real

    def test_failure_is_reported(self):
        import shutil
        real = shutil.which
        X.shutil.which = lambda n: "C:/fake/" + n
        try:
            ok, log = X.install(X.BY_ID["caveman"], lambda a: (1, "boom"))
            self.assertFalse(ok); self.assertIn("boom", log); self.assertIn("exit code 1", log)
            self.assertNotIn("caveman", X.ours())
        finally:
            X.shutil.which = real

    def test_winget_already_installed_is_ok(self):
        real = X.shutil.which
        X.shutil.which = lambda n: "C:/fake/" + n
        try:
            codes = iter([-1978335189, 0])
            ok, log = X.install(X.BY_ID["rtk"], lambda a: (next(codes), "up to date"))
            self.assertTrue(ok, log)
        finally:
            X.shutil.which = real

    def test_448_gets_hint(self):
        real = X.shutil.which
        X.shutil.which = lambda n: "C:/fake/" + n
        try:
            ok, log = X.install(X.BY_ID["markitdown"], lambda a: (2, "failed (os error 448)"))
            self.assertFalse(ok); self.assertIn("Start menu", log)
        finally:
            X.shutil.which = real

    def test_codebase_memory_allows_install_script(self):
        self.assertIn("--allow-scripts=codebase-memory-mcp", X.BY_ID["codebase-memory"].install[0])

    def test_missing_tool(self):
        real = X.shutil.which
        X.shutil.which = lambda n: None
        try:
            self.assertEqual(X.status(X.BY_ID["caveman"], ""), "missing:claude")
        finally:
            X.shutil.which = real

if __name__ == "__main__":
    unittest.main()
