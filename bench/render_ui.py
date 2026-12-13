"""Render each UI page offscreen with real fonts to PNG (visual check)."""
import os, sys, tempfile, json, time
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(); os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"]
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tokensaver import config, proxy
log = config.data_dir() / "stats.jsonl"
import random; r = random.Random(3)
with open(log, "w") as f:
    for i in range(40):
        b = r.randint(20000, 160000); a = int(b * r.uniform(.12, .35))
        f.write(json.dumps({"t": int(time.time()) - (40 - i) * 30, "kind": "anthropic", "model": "claude-sonnet-4-5", "before": b, "after": a, "items": 12, "ms": 9}) + "\n")
srv = proxy.start_background(config.load_settings()["port"])
from PySide6.QtWidgets import QApplication
from tokensaver import app as A
q = QApplication([]); q.setStyleSheet(A.QSS)
w = A.Window(); w.show()
for i, name in enumerate(("dashboard", "connections", "settings")):
    w.go(i); w.tick(); q.processEvents()
    w.grab().save(os.path.join(sys.argv[1], f"{name}.png"))
print("ok")
