import json, os, sys, tempfile, unittest
from pathlib import Path
HOME = tempfile.mkdtemp()
os.environ["USERPROFILE"] = HOME; os.environ["HOME"] = HOME
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tokensaver import integrate as I

H = Path(HOME)
(H / ".claude").mkdir(); (H / ".codex").mkdir()
(H / ".claude" / "settings.json").write_text(json.dumps({
    "env": {"ANTHROPIC_BASE_URL": "http://127.0.0.1:6767", "KEEP": "1"},
    "statusLine": {"type": "command", "command": "source headroom-statusline.sh"},
    "hooks": {"SessionStart": [
        {"matcher": "startup", "hooks": [{"type": "command", "command": "\"C:/x/Headroom/venv/python.exe\" headroom-claude-guard.py"}]},
        {"matcher": "startup", "hooks": [{"type": "command", "command": "echo user-hook"}]}]}}))
(H / ".claude.json").write_text(json.dumps({"mcpServers": {"headroom": {"command": "x"}, "caveman": {"command": "y"}}}))
(H / ".bashrc").write_text("alias a=b\n# >>> headroom:claude_code >>>\nexport X=1\n# <<< headroom:claude_code <<<\nalias c=d\n")
(H / ".claude" / "CLAUDE.md").write_text("my rules\n# >>> headroom:markitdown_office >>>\nstuff\n# <<< headroom:markitdown_office <<<\n")
(H / ".codex" / "config.toml").write_text('# >>> headroom:codex_cli >>>\nopenai_base_url = "http://127.0.0.1:6767/v1"\n# <<< headroom:codex_cli <<<\nmodel = "gpt"\n\n# --- Headroom MCP server ---\n[mcp_servers.headroom]\ncommand = "h"\n[mcp_servers.headroom.env]\nA = "b"\n\n[mcp_servers.other]\ncommand = "o"\n')


class T(unittest.TestCase):
    def test_flow(self):
        self.assertTrue(len(I.find_headroom()) >= 5)
        I.clean_headroom()
        self.assertEqual(I.find_headroom(), [])
        s = json.loads((H / ".claude" / "settings.json").read_text())
        self.assertEqual(s["env"], {"KEEP": "1"}); self.assertNotIn("statusLine", s)
        cmds = [h["command"] for g in s["hooks"]["SessionStart"] for h in g["hooks"]]
        self.assertEqual(cmds, ["echo user-hook"])
        self.assertEqual(list(json.loads((H / ".claude.json").read_text())["mcpServers"]), ["caveman"])
        self.assertEqual((H / ".bashrc").read_text(), "alias a=b\nalias c=d\n")
        self.assertEqual((H / ".claude" / "CLAUDE.md").read_text(), "my rules\n")
        toml = (H / ".codex" / "config.toml").read_text()
        self.assertIn("[mcp_servers.other]", toml); self.assertNotIn("headroom", toml.lower())
        # connect / disconnect
        I.connect_claude(47821); self.assertTrue(I.claude_connected(47821))
        I.connect_claude(47821)   # idempotent
        s = json.loads((H / ".claude" / "settings.json").read_text())
        ours = [h for g in s["hooks"]["SessionStart"] for h in g["hooks"] if I._is_our_hook(h["command"])]
        self.assertEqual(len(ours), 1)
        self.assertIsNone(I.connect_codex(47821)); self.assertTrue(I.codex_connected(47821))
        I.disconnect_claude(47821); I.disconnect_codex()
        self.assertFalse(I.claude_connected(47821)); self.assertFalse(I.codex_connected(47821))
        s = json.loads((H / ".claude" / "settings.json").read_text())
        self.assertEqual(s["env"], {"KEEP": "1"})
        self.assertEqual([h["command"] for g in s["hooks"]["SessionStart"] for h in g["hooks"]], ["echo user-hook"])
        self.assertEqual((H / ".codex" / "config.toml").read_text(), toml)

if __name__ == "__main__":
    unittest.main()
