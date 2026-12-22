"""Tray + window UI (PySide6). The proxy runs as its own background process so
closing or crashing the window never cuts off a coding session."""
from __future__ import annotations

import os
import sys
import time
import traceback

import threading

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QBrush, QColor, QFont, QIcon, QPainter, QPainterPath,
                           QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFrame,
                               QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QSizePolicy, QStackedWidget, QSystemTrayIcon,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
                               QHeaderView, QAbstractItemView, QScrollArea, QPlainTextEdit)

from . import config, extras, integrate, proxy

BG, PANEL, PANEL2, LINE = "#0b1220", "#111a2e", "#16213a", "#22304d"
TEXT, MUTED, ACCENT, ACCENT2, WARN = "#e6edf7", "#8a9bb8", "#34d399", "#10b981", "#f59e0b"

QSS = f"""
* {{ font-family: 'Segoe UI', 'IBM Plex Sans', sans-serif; color: {TEXT}; }}
QMainWindow, QWidget#root {{ background: {BG}; }}
QWidget#rail {{ background: {PANEL}; border-right: 1px solid {LINE}; }}
QPushButton#nav {{ text-align: left; padding: 10px 14px; border: none; border-radius: 8px;
  color: {MUTED}; font-size: 14px; background: transparent; }}
QPushButton#nav:hover {{ background: {PANEL2}; color: {TEXT}; }}
QPushButton#nav:checked {{ background: {PANEL2}; color: {ACCENT}; }}
QFrame#card {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 12px; }}
QLabel#h1 {{ font-size: 22px; font-weight: 700; }}
QLabel#h2 {{ font-size: 15px; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; font-size: 12px; }}
QLabel#big {{ font-size: 30px; font-weight: 700; color: {ACCENT}; }}
QLabel#pill {{ padding: 4px 12px; border-radius: 12px; font-size: 12px; font-weight: 600; }}
QPushButton#btn {{ background: {ACCENT2}; color: #04130d; border: none; border-radius: 8px;
  padding: 8px 16px; font-weight: 600; }}
QPushButton#btn:hover {{ background: {ACCENT}; }}
QPushButton#ghost {{ background: transparent; border: 1px solid {LINE}; border-radius: 8px; padding: 8px 16px; }}
QPushButton#ghost:hover {{ border-color: {ACCENT}; }}
QPushButton#danger {{ background: transparent; border: 1px solid {WARN}; color: {WARN}; border-radius: 8px; padding: 8px 16px; }}
QTableWidget {{ background: transparent; border: none; gridline-color: {LINE}; font-size: 12px; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QScrollBar {{ background: transparent; width: 0px; height: 0px; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: transparent; color: {MUTED}; border: none; padding: 6px; font-size: 11px; }}
QComboBox, QDoubleSpinBox {{ background: {PANEL2}; border: 1px solid {LINE}; border-radius: 8px; padding: 6px 10px; }}
QComboBox QAbstractItemView {{ background: {PANEL2}; selection-background-color: {ACCENT2}; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {LINE}; background: {PANEL2}; }}
QCheckBox::indicator:checked {{ background: {ACCENT2}; border-color: {ACCENT}; }}
"""

PRESET_INFO = {
    "safe": ("Safe", "Keeps the 8 newest tool results untouched. About 63% on the benchmark."),
    "balanced": ("Balanced", "Keeps 6. About 70% on the benchmark."),
    "max": ("Max", "Keeps 4. About 78% on the benchmark. Older outputs are shortened sooner."),
}


# --- AUTO-TOOLTIP (hover) injection: Qt buttons get a tooltip matching their label ---
def _install_auto_tooltips_qt():
    try:
        from PySide6 import QtWidgets
    except Exception:
        return

    def _patch(cls):
        if getattr(cls, '_auto_tip_patched', False):
            return
        _orig_init = cls.__init__

        def _patched_init(self, *a, **kw):
            _orig_init(self, *a, **kw)
            try:
                t = self.text()
                if t and str(t).strip():
                    self.setToolTip(str(t).strip())
            except Exception:
                pass

        cls.__init__ = _patched_init
        _orig_set_text = cls.setText

        def _patched_set_text(self, text):
            _orig_set_text(self, text)
            try:
                if text and str(text).strip():
                    self.setToolTip(str(text).strip())
            except Exception:
                pass

        cls.setText = _patched_set_text
        cls._auto_tip_patched = True

    for _cls in (QtWidgets.QPushButton, QtWidgets.QToolButton):
        try:
            _patch(_cls)
        except Exception:
            pass


_install_auto_tooltips_qt()
# --- END AUTO-TOOLTIP injection ---

def fmt(n: float) -> str:
    n = float(n)
    for unit, d in (("B", 1e9), ("M", 1e6), ("k", 1e3)):
        if abs(n) >= d:
            return f"{n / d:.1f}{unit}"
    return str(int(n))


def make_icon(size: int = 256) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(size * .04, size * .04, size * .92, size * .92), size * .22, size * .22)
    p.fillPath(path, QColor(ACCENT2))
    pen = QPen(QColor("#04130d"), size * .09, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    # three shrinking bars = tokens trimmed
    for i, w in enumerate((.56, .40, .24)):
        y = size * (.30 + i * .20)
        p.drawLine(QPointF(size * .22, y), QPointF(size * (.22 + w), y))
    p.end()
    return QIcon(pm)


class Card(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(18, 16, 18, 16)
        self.lay.setSpacing(6)


def label(text, name=None, wrap=False):
    l = QLabel(text)
    if name:
        l.setObjectName(name)
    l.setWordWrap(wrap)
    return l


class Stat(Card):
    def __init__(self, title):
        super().__init__()
        self.lay.addWidget(label(title, "muted"))
        self.value = label("0", "big")
        self.sub = label("", "muted")
        self.lay.addWidget(self.value)
        self.sub.setWordWrap(True)
        self.lay.addWidget(self.sub)


class Chart(QWidget):
    """Last requests: slate bar = before, green bar = after."""

    def __init__(self):
        super().__init__()
        self.rows: list[dict] = []
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rows = self.rows[-40:]
        if not rows:
            p.setPen(QColor(MUTED))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No requests yet. Start a Claude Code session.")
            return
        mx = max(r["before"] for r in rows) or 1
        w = self.width() / len(rows)
        h = self.height() - 6
        for i, r in enumerate(rows):
            x = i * w + w * .15
            bw = w * .7
            hb = h * r["before"] / mx
            ha = h * r["after"] / mx
            p.setBrush(QBrush(QColor("#2a3a5c")))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(x, h - hb + 3, bw, hb), 3, 3)
            p.setBrush(QBrush(QColor(ACCENT)))
            p.drawRoundedRect(QRectF(x, h - ha + 3, bw, ha), 3, 3)


class Bus(QObject):
    extra_done = Signal(str, bool, str)
    statuses = Signal(dict)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.up = False
        self.settings = config.load_settings()
        self.port = self.settings["port"]
        self.setWindowTitle(config.APP_NAME)
        self.setWindowIcon(make_icon())
        self.resize(940, 640)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        rail = QWidget()
        rail.setObjectName("rail")
        rail.setFixedWidth(200)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(14, 18, 14, 14)
        rl.setSpacing(4)
        logo = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(make_icon(64).pixmap(30, 30))
        logo.addWidget(ic)
        logo.addWidget(label("Token Saver", "h2"))
        logo.addStretch()
        rl.addLayout(logo)
        rl.addSpacing(14)
        self.stack = QStackedWidget()
        self.navs: list[QPushButton] = []
        for i, name in enumerate(("Dashboard", "Connections", "Extras", "Settings")):
            b = QPushButton(name)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, i=i: self.go(i))
            rl.addWidget(b)
            self.navs.append(b)
        rl.addStretch()
        self.ver = label(f"v{config.VERSION}  ·  independent engine", "muted")
        rl.addWidget(self.ver)
        outer.addWidget(rail)
        outer.addWidget(self.stack, 1)

        self.stack.addWidget(self.build_dashboard())
        self.stack.addWidget(self.build_connections())
        self.stack.addWidget(self.build_extras())
        self.stack.addWidget(self.build_settings())
        self.bus = Bus()
        self.bus.extra_done.connect(self.on_extra_done)
        self.bus.statuses.connect(self.apply_statuses)
        self.busy: set[str] = set()
        self.go(0)
        self.refresh_connections()
        self.refresh_extras()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.tick()

    # -- pages
    def page(self, title, subtitle):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(14)
        lay.addWidget(label(title, "h1"))
        lay.addWidget(label(subtitle, "muted"))
        return w, lay

    def build_dashboard(self):
        w, lay = self.page("Dashboard", "Every request to your coding agent passes through the local compressor first.")
        top = QHBoxLayout()
        self.pill = label("", "pill")
        top.addWidget(self.pill)
        top.addStretch()
        self.toggle = QPushButton("Pause")
        self.toggle.setObjectName("ghost")
        self.toggle.clicked.connect(self.on_toggle)
        top.addWidget(self.toggle)
        lay.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.s_saved, self.s_pct, self.s_req, self.s_usd = Stat("Tokens saved"), Stat("Saved"), Stat("Requests"), Stat("Est. input cost saved")
        for s in (self.s_saved, self.s_pct, self.s_req, self.s_usd):
            row.addWidget(s)
        lay.addLayout(row)
        c = Card()
        c.lay.addWidget(label("Recent requests: size before (grey) vs after (green)", "h2"))
        self.chart = Chart()
        c.lay.addWidget(self.chart, 1)
        lay.addWidget(c, 1)
        c2 = Card()
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Time", "Model", "Before", "After", "Saved"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setFixedHeight(200)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setShowGrid(False)
        c2.lay.addWidget(self.table)
        lay.addWidget(c2)
        return w

    def build_connections(self):
        w, lay = self.page("Connections", "Point your coding agents at the local proxy. Fully reversible.")
        self.cards = {}
        for key, name, desc in (
            ("claude", "Claude Code", "Sets ANTHROPIC_BASE_URL in ~/.claude/settings.json and adds a start-up check so the proxy is always running."),
            ("codex", "Codex (API key mode)", "Sets openai_base_url in ~/.codex/config.toml. Experimental: not verified against every Codex login type."),
        ):
            c = Card()
            r = QHBoxLayout()
            col = QVBoxLayout()
            col.addWidget(label(name, "h2"))
            col.addWidget(label(desc, "muted", True))
            st = label("", "muted")
            col.addWidget(st)
            r.addLayout(col, 1)
            btn = QPushButton("Connect")
            btn.setObjectName("btn")
            btn.clicked.connect(lambda _=False, k=key: self.connect_toggle(k))
            r.addWidget(btn)
            c.lay.addLayout(r)
            lay.addWidget(c)
            self.cards[key] = (st, btn)
        self.hr_card = Card()
        self.hr_title = label("Leftovers from other tools", "h2")
        self.hr_text = label("", "muted", True)
        self.hr_btn = QPushButton("Remove them (backups are made)")
        self.hr_btn.setObjectName("danger")
        self.hr_btn.clicked.connect(self.clean_old)
        for x in (self.hr_title, self.hr_text, self.hr_btn):
            self.hr_card.lay.addWidget(x)
        lay.addWidget(self.hr_card)
        lay.addStretch()
        return w

    def build_extras(self):
        w, lay = self.page("Extras", "Optional tools that cut tokens in other ways. Install and remove them here.")
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setStyleSheet("QScrollArea{background:transparent}")
        sc.viewport().setAutoFillBackground(False)
        inner = QWidget()
        inner.setObjectName("inner")
        inner.setStyleSheet("QWidget#inner{background:transparent}")
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 8, 0)
        il.setSpacing(10)
        self.ex = {}
        for e in extras.CATALOG:
            c = Card()
            r = QHBoxLayout()
            col = QVBoxLayout()
            col.addWidget(label(e.name, "h2"))
            col.addWidget(label(e.desc + ("  " + e.conflicts if e.conflicts else ""), "muted", True))
            col.addWidget(label(e.url, "muted"))
            st = label("Checking…", "muted", True)
            col.addWidget(st)
            r.addLayout(col, 1)
            btn = QPushButton("…")
            btn.setObjectName("ghost")
            btn.setEnabled(False)
            btn.setMinimumWidth(110)
            btn.clicked.connect(lambda _=False, x=e.id: self.extra_click(x))
            r.addWidget(btn, 0, Qt.AlignmentFlag.AlignTop)
            c.lay.addLayout(r)
            log = QPlainTextEdit()
            log.setReadOnly(True)
            log.setMaximumHeight(110)
            log.hide()
            c.lay.addWidget(log)
            il.addWidget(c)
            self.ex[e.id] = {"status": st, "btn": btn, "log": log, "state": "?"}
        il.addStretch()
        sc.setWidget(inner)
        lay.addWidget(sc, 1)
        return w

    def refresh_extras(self):
        def work():
            pl = extras.plugin_list()
            self.bus.statuses.emit({e.id: extras.status(e, pl) for e in extras.CATALOG})
        threading.Thread(target=work, daemon=True).start()

    def apply_statuses(self, d):
        for k, stt in d.items():
            if k in self.busy:
                continue
            row = self.ex[k]
            row["state"] = stt
            btn = row["btn"]
            if stt == "installed":
                txt, col, label_, en = "Installed", ACCENT, "Uninstall", True
            elif stt == "outside":
                txt, col, label_, en = "Installed by you. Left alone: manage it with the tool you used.", MUTED, "Installed", False
            elif stt.startswith("missing:"):
                txt, col, label_, en = f"Needs {stt[8:]} on PATH", WARN, "Install", False
            else:
                txt, col, label_, en = "Not installed", MUTED, "Install", True
            row["status"].setText(txt)
            row["status"].setStyleSheet(f"color:{col}")
            btn.setText(label_)
            btn.setEnabled(en)
            btn.setObjectName("btn" if label_ == "Install" else "ghost")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def extra_click(self, key):
        row = self.ex[key]
        e = extras.BY_ID[key]
        install = row["state"] == "not-installed"
        row["btn"].setEnabled(False)
        row["btn"].setText("Working…")
        row["status"].setText("Installing…" if install else "Removing…")
        row["log"].show()
        row["log"].setPlainText("")
        self.busy.add(key)
        fn = extras.install if install else extras.uninstall
        threading.Thread(target=lambda: self.bus.extra_done.emit(key, *fn(e)), daemon=True).start()

    def on_extra_done(self, key, ok, log):
        self.busy.discard(key)
        self.ex[key]["log"].setPlainText(("OK" if ok else "FAILED") + chr(10) + log)
        self.refresh_extras()

    def build_settings(self):
        w, lay = self.page("Settings", "Changes apply to the next request. No restart needed.")
        c = Card()
        c.lay.addWidget(label("Compression level", "h2"))
        self.preset = QComboBox()
        for k, (n, _) in PRESET_INFO.items():
            self.preset.addItem(n, k)
        self.preset.setCurrentIndex(list(PRESET_INFO).index(self.settings["preset"]))
        self.preset.currentIndexChanged.connect(self.save_ui)
        self.preset_desc = label("", "muted", True)
        c.lay.addWidget(self.preset)
        c.lay.addWidget(self.preset_desc)
        lay.addWidget(c)
        c = Card()
        c.lay.addWidget(label("General", "h2"))
        self.auto = QCheckBox("Start with Windows (runs hidden in the tray)")
        self.auto.setChecked(bool(self.settings["autostart"]))
        self.auto.toggled.connect(self.save_ui)
        c.lay.addWidget(self.auto)
        r = QHBoxLayout()
        r.addWidget(label("Input price for the $ estimate (per million tokens)", "muted"))
        self.price = QDoubleSpinBox()
        self.price.setRange(0.1, 100)
        self.price.setDecimals(2)
        self.price.setValue(float(self.settings["price_per_mtok"]))
        self.price.valueChanged.connect(self.save_ui)
        r.addWidget(self.price)
        r.addStretch()
        c.lay.addLayout(r)
        c.lay.addWidget(label(f"Proxy: http://127.0.0.1:{self.port}   ·   data: {config.data_dir()}", "muted", True))
        lay.addWidget(c)
        lay.addStretch()
        self.update_preset_text()
        return w

    # -- logic
    def go(self, i):
        self.stack.setCurrentIndex(i)
        for j, b in enumerate(self.navs):
            b.setChecked(j == i)

    def update_preset_text(self):
        self.preset_desc.setText(PRESET_INFO[self.preset.currentData()][1])

    def save_ui(self, *_):
        self.settings.update(preset=self.preset.currentData(), autostart=self.auto.isChecked(),
                             price_per_mtok=self.price.value())
        config.save_settings(self.settings)
        set_autostart(self.settings["autostart"])
        self.update_preset_text()

    def toggle_enabled(self):
        self.settings["enabled"] = not self.settings.get("enabled", True)
        config.save_settings(self.settings)
        self.tick()

    def tick(self):
        d = proxy.stats(self.port)
        on = self.settings.get("enabled", True)
        if d is None:
            self.pill.setText("● Proxy not running")
            self.pill.setStyleSheet(f"background:#3a2a10;color:{WARN}")
            self.toggle.setText("Start proxy")
            self.up = False
            return
        self.up = True
        self.toggle.setText("Pause" if on else "Resume")
        self.pill.setText("● Protecting" if on else "● Paused")
        self.pill.setStyleSheet(f"background:#0d3326;color:{ACCENT}" if on else f"background:#3a2a10;color:{WARN}")
        b, a = d["tokens_before"], d["tokens_after"]
        saved = max(0, b - a)
        self.s_saved.value.setText(fmt(saved))
        self.s_saved.sub.setText(f"{fmt(b)} in, {fmt(a)} sent")
        self.s_pct.value.setText(f"{(100 * saved / b) if b else 0:.0f}%")
        self.s_pct.sub.setText("of input, all time")
        self.s_req.value.setText(str(d["requests"]))
        self.s_req.sub.setText(f"{d['errors']} errors")
        self.s_usd.value.setText(f"${saved / 1e6 * float(self.settings['price_per_mtok']):.2f}")
        self.s_usd.sub.setText("before cache discounts")
        rows = d["recent"]
        self.chart.rows = rows
        self.chart.update()
        show = list(reversed(rows[-5:]))
        self.table.setRowCount(len(show))
        for i, r in enumerate(show):
            vals = [time.strftime("%H:%M:%S", time.localtime(r["t"])), r.get("model", ""), fmt(r["before"]),
                    fmt(r["after"]), f"{100 * (1 - r['after'] / r['before']) if r['before'] else 0:.0f}%"]
            for j, v in enumerate(vals):
                self.table.setItem(i, j, QTableWidgetItem(v))

    def on_toggle(self):
        if self.up:
            self.toggle_enabled()
        else:
            proxy.spawn_serve()

    def refresh_connections(self):
        for key, (st, btn) in self.cards.items():
            on = integrate.claude_connected(self.port) if key == "claude" else integrate.codex_connected(self.port)
            st.setText("Connected" if on else "Not connected")
            st.setStyleSheet(f"color:{ACCENT}" if on else f"color:{MUTED}")
            btn.setText("Disconnect" if on else "Connect")
            btn.setObjectName("ghost" if on else "btn")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        found = integrate.find_headroom()
        self.hr_card.setVisible(bool(found))
        if found:
            self.hr_text.setText("Still wired into this PC (dead links break your tools once that program is gone):\n" + "\n".join(found))

    def connect_toggle(self, key):
        try:
            if key == "claude":
                if integrate.claude_connected(self.port):
                    integrate.disconnect_claude(self.port)
                else:
                    if not proxy.running(self.port):
                        proxy.spawn_serve()
                    integrate.connect_claude(self.port)
            else:
                if integrate.codex_connected(self.port):
                    integrate.disconnect_codex()
                else:
                    err = integrate.connect_codex(self.port)
                    if err:
                        QMessageBox.warning(self, config.APP_NAME, err)
        except Exception as exc:
            QMessageBox.warning(self, config.APP_NAME, f"Could not change the configuration:\n{exc}")
        self.refresh_connections()

    def clean_old(self):
        files = integrate.find_headroom()
        if QMessageBox.question(self, config.APP_NAME, "Remove these entries? A backup of each file is saved next to it.\n\n" + "\n".join(files)) \
                != QMessageBox.StandardButton.Yes:
            return
        integrate.clean_headroom()
        self.refresh_connections()

    def closeEvent(self, e):
        e.ignore()
        self.hide()


def set_autostart(on: bool) -> None:
    if sys.platform != "win32" or os.environ.get("ATS_NO_AUTOSTART"):
        return
    import winreg
    cmd = f'"{sys.executable}" --hidden' if getattr(sys, "frozen", False) else f'"{sys.executable}" -m tokensaver --hidden'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "AITokenSaver", 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(k, "AITokenSaver")
            except FileNotFoundError:
                pass


def run(hidden: bool = False) -> int:
    def hook(t, v, tb):
        try:
            (config.data_dir() / "error.log").open("a", encoding="utf-8").write("".join(traceback.format_exception(t, v, tb)))
        except OSError:
            pass
    sys.excepthook = hook
    app = QApplication(sys.argv)
    try:
        from tokensaver import ui_tooltips_qt
        ui_tooltips_qt.install(app)
    except Exception:
        pass  # tooltips are cosmetic
    app.setStyleSheet(QSS)
    app.setQuitOnLastWindowClosed(False)
    s = config.load_settings()
    if not proxy.running(s["port"]):
        proxy.spawn_serve()
    win = Window()
    tray = QSystemTrayIcon(make_icon(), app)
    menu = QMenu()
    a_open = QAction("Open AI Token Saver")
    a_open.triggered.connect(lambda: (win.show(), win.raise_(), win.activateWindow()))
    a_pause = QAction("Pause / resume")
    a_pause.triggered.connect(win.toggle_enabled)
    a_quit = QAction("Quit window (proxy keeps running)")
    a_quit.triggered.connect(app.quit)
    a_stop = QAction("Stop proxy and quit")
    a_stop.triggered.connect(lambda: (proxy.stop(win.port), app.quit()))
    for a in (a_open, a_pause, a_quit, a_stop):
        menu.addAction(a)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda r: a_open.trigger() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.setToolTip(config.APP_NAME)
    tray.show()
    if not hidden:
        win.show()
    return app.exec()
