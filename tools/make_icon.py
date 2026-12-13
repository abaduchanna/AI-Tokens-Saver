"""Render assets/app.ico (multi-size) from the in-app icon painter."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from tokensaver.app import make_icon
import struct
q = QApplication([])
sizes = (16, 24, 32, 48, 64, 128, 256)
pngs = []
for s in sizes:
    pm = make_icon(256).pixmap(s, s)
    ba = QByteArray(); buf = QBuffer(ba); buf.open(QIODevice.OpenModeFlag.WriteOnly); pm.save(buf, "PNG"); pngs.append(bytes(ba))
head = struct.pack("<HHH", 0, 1, len(sizes))
off = 6 + 16 * len(sizes); entries = b""; data = b""
for s, p in zip(sizes, pngs):
    entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(p), off + len(data)); data += p
open(os.path.join(os.path.dirname(__file__), "..", "assets", "app.ico"), "wb").write(head + entries + data)
print("icon ok")
