import json, os, sys, tempfile, unittest
from pathlib import Path
T = tempfile.mkdtemp()
os.environ.update(USERPROFILE=T, HOME=T, LOCALAPPDATA=T, XDG_DATA_HOME=T, QT_QPA_PLATFORM="offscreen", ATS_NO_AUTOSTART="1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PySide6.QtWidgets import QApplication
from tokensaver import app as A, config, proxy

(Path(T) / ".claude").mkdir(); (Path(T) / ".codex").mkdir()
Q = QApplication.instance() or QApplication([])


class T_(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        s = config.load_settings(); s["port"] = 0; config.save_settings(s)
        cls.srv = proxy.start_background(0)
        s["port"] = cls.srv.server_port; config.save_settings(s)
        cls.w = A.Window()

    def test_connect_buttons_and_pause(self):
        w = self.w
        st, btn = w.cards["claude"]
        btn.click(); Q.processEvents()
        env = json.loads((Path(T) / ".claude" / "settings.json").read_text())["env"]
        self.assertEqual(env["ANTHROPIC_BASE_URL"], f"http://127.0.0.1:{w.port}")
        self.assertEqual(btn.text(), "Disconnect")
        btn.click(); Q.processEvents()
        self.assertNotIn("ANTHROPIC_BASE_URL", json.loads((Path(T) / ".claude" / "settings.json").read_text()).get("env", {}))
        _, cbtn = w.cards["codex"]
        cbtn.click(); self.assertIn("openai_base_url", (Path(T) / ".codex" / "config.toml").read_text())
        cbtn.click(); self.assertNotIn("openai_base_url", (Path(T) / ".codex" / "config.toml").read_text())
        w.tick(); self.assertTrue(w.up)
        w.toggle.click(); self.assertFalse(config.load_settings()["enabled"])
        w.toggle.click(); self.assertTrue(config.load_settings()["enabled"])

    def test_settings_save(self):
        w = self.w
        w.preset.setCurrentIndex(1); w.price.setValue(5.0)
        s = config.load_settings()
        self.assertEqual(s["preset"], "balanced"); self.assertEqual(s["price_per_mtok"], 5.0)

    def test_pages(self):
        for i in range(3):
            self.w.go(i); Q.processEvents()

if __name__ == "__main__":
    unittest.main()
