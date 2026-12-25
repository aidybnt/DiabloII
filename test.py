import sqlite3
import struct
import sys
import time
from datetime import datetime
import pymem
import pymem.process
from openpyxl import Workbook
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)
from scenes import DEFAULT_SCENES

DB_PATH = "d2_farm_stats.db"
SCENE_ADDR = ("D2Client.dll", 0x11C310)
SPECS = [
    ("b_boss", "B Boss", "d2hackmap.dll", 0xDEB04C),
    ("s_super", "S 固定金怪", "d2hackmap.dll", 0xDEB050),
    ("r_rare", "R 金怪", "d2hackmap.dll", 0xDEB048),
    ("c_champ", "C 头目", "d2hackmap.dll", 0xDEB044),
    ("m_minion", "M 随从", "d2hackmap.dll", 0xDEB040),
    ("total", "Total", "d2hackmap.dll", 0xDEB054),
    ("loads", "Loads", "d2hackmap.dll", 0xDEB058),
]
KEYS = [s[0] for s in SPECS]
LABELS = [s[1] for s in SPECS]

def init_db():
    cols = ", ".join(f"{k} INTEGER NOT NULL DEFAULT 0" for k in KEYS)
    with sqlite3.connect(DB_PATH) as c:
        c.execute("CREATE TABLE IF NOT EXISTS scene_dict (level_id INTEGER PRIMARY KEY, scene_name TEXT NOT NULL)")
        c.executemany("INSERT OR IGNORE INTO scene_dict VALUES (?, ?)", DEFAULT_SCENES.items())
        c.execute(f"CREATE TABLE IF NOT EXISTS farm_delta_records (id INTEGER PRIMARY KEY AUTOINCREMENT, level_id INTEGER NOT NULL, scene_name TEXT NOT NULL, {cols}, created_at TEXT NOT NULL)")

def scene_of(lid):
    with sqlite3.connect(DB_PATH) as c:
        r = c.execute("SELECT scene_name FROM scene_dict WHERE level_id=?", (lid,)).fetchone()
    return r[0] if r else f"未知场景({lid})"

def fetch(mode, flt):
    w, p = ("", ()) if flt in ("", "全部") else ("WHERE scene_name=?", (flt,))
    if mode == "summary":
        s = ", ".join(f"SUM({k})" for k in KEYS)
        sql = f"SELECT level_id, scene_name, COUNT(*), {s} FROM farm_delta_records {w} GROUP BY level_id, scene_name ORDER BY level_id"
    else:
        sql = f"SELECT created_at, level_id, scene_name, {', '.join(KEYS)} FROM farm_delta_records {w} ORDER BY id DESC LIMIT 500"
    with sqlite3.connect(DB_PATH) as c:
        return c.execute(sql, p).fetchall()

class NumItem(QTableWidgetItem):
    def __init__(self, v):
        super().__init__(str(v))
        self.v = v
        self.setTextAlignment(Qt.AlignCenter)

    def __lt__(self, other):
        if isinstance(other, NumItem) and isinstance(self.v, (int, float)) and isinstance(other.v, (int, float)):
            return self.v < other.v
        return super().__lt__(other)

class Worker(QThread):
    status = Signal(str)
    saved = Signal()
    err = Signal(str)

    def __init__(self):
        super().__init__()
        self.run_flag = True

    def run(self):
        try:
            pm = pymem.Pymem("Game.exe")
            bases = {}
            def ru32(mod, off):
                k = mod.lower()
                if k not in bases:
                    m = pymem.process.module_from_name(pm.process_handle, mod)
                    if m is None:
                        raise RuntimeError(f"未找到模块: {mod}")
                    bases[k] = m.lpBaseOfDll
                return struct.unpack("<I", pm.read_bytes(bases[k] + off, 4))[0]
        except Exception as e:
            self.err.emit(str(e))
            return
        last_lid, last_m = None, None
        while self.run_flag:
            try:
                lid = ru32(*SCENE_ADDR)
                cur = {k: ru32(m, o) for k, _, m, o in SPECS}
            except Exception as e:
                self.err.emit(str(e))
                return
            if not (0 < lid < 256):
                last_lid, last_m = None, None
                self.status.emit("状态：等待进入房间...")
                time.sleep(0.5)
                continue
            if last_lid is not None and last_m is not None:
                d = {k: max(0, cur[k] - last_m[k]) for k in KEYS}
                if any(d.values()):
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    ph = ", ".join(["?"] * (len(KEYS) + 3))
                    with sqlite3.connect(DB_PATH) as c:
                        c.execute(f"INSERT INTO farm_delta_records (level_id, scene_name, {', '.join(KEYS)}, created_at) VALUES ({ph})", [last_lid, scene_of(last_lid), *(d[k] for k in KEYS), now])
                    self.saved.emit()
            last_lid, last_m = lid, cur
            self.status.emit(f"[{lid}] {scene_of(lid)} || " + " | ".join(f"{lb}:{cur[k]}" for k, lb, _, _ in SPECS))
            time.sleep(0.5)

class App(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("暗黑2 实时刷怪统计")
        self.resize(1120, 540)
        self.mode, self.w = "summary", None
        box = QWidget()
        self.setCentralWidget(box)
        v = QVBoxLayout(box)
        bar = QHBoxLayout()
        self.btn = QPushButton("开始采集")
        self.btn.clicked.connect(self.toggle)
        bar.addWidget(self.btn)
        self.cb = QComboBox()
        self.cb.currentTextChanged.connect(self.refresh)
        bar.addWidget(self.cb)
        for text, m in [("按场景汇总", "summary"), ("增量明细", "detail")]:
            b = QPushButton(text)
            b.clicked.connect(lambda _, x=m: (setattr(self, "mode", x), self.refresh()))
            bar.addWidget(b)
        eb = QPushButton("导出 Excel")
        eb.clicked.connect(self.export_xlsx)
        bar.addWidget(eb)
        self.id_in, self.nm_in = QLineEdit(), QLineEdit()
        self.id_in.setFixedWidth(48)
        self.nm_in.setFixedWidth(110)
        sb = QPushButton("保存场景名")
        sb.clicked.connect(self.save_alias)
        for w in (QLabel("ID:"), self.id_in, QLabel("名:"), self.nm_in, sb):
            bar.addWidget(w)
        v.addLayout(bar)
        self.lbl = QLabel("状态：未启动")
        v.addWidget(self.lbl)
        self.tb = QTableWidget()
        self.tb.setSortingEnabled(True)
        self.tb.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tb.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        v.addWidget(self.tb)
        self.reload_cb()
        self.refresh()

    def toggle(self):
        if self.w and self.w.isRunning():
            self.w.run_flag = False
            self.w.wait(1500)
            self.w = None
            self.btn.setText("开始采集")
            return
        self.w = Worker()
        self.w.status.connect(self.lbl.setText)
        self.w.saved.connect(lambda: (self.reload_cb(), self.refresh()))
        self.w.err.connect(lambda e: (self.btn.setText("开始采集"), QMessageBox.warning(self, "读取中断", e)))
        self.w.start()
        self.btn.setText("停止采集")

    def save_alias(self):
        i, n = self.id_in.text().strip(), self.nm_in.text().strip()
        if i.isdigit() and n:
            with sqlite3.connect(DB_PATH) as c:
                c.execute("INSERT INTO scene_dict VALUES (?, ?) ON CONFLICT(level_id) DO UPDATE SET scene_name=excluded.scene_name", (int(i), n))
                c.execute("UPDATE farm_delta_records SET scene_name=? WHERE level_id=?", (n, int(i)))
            self.reload_cb()
            self.refresh()

    def export_xlsx(self):
        p, _ = QFileDialog.getSaveFileName(self, "导出 Excel", "d2_farm_report.xlsx", "Excel (*.xlsx)")
        if not p:
            return
        wb = Workbook()
        ws1 = wb.active
        ws1.title = "按场景汇总"
        ws1.append(["ID", "场景", "变动次数", *LABELS])
        for r in fetch("summary", "全部"):
            ws1.append(list(r))
        ws2 = wb.create_sheet("增量明细")
        ws2.append(["时间", "ID", "场景", *LABELS])
        for r in fetch("detail", "全部"):
            ws2.append(list(r))
        wb.save(p)

    def reload_cb(self):
        cur = self.cb.currentText()
        with sqlite3.connect(DB_PATH) as c:
            opts = ["全部"] + [r[0] for r in c.execute("SELECT DISTINCT scene_name FROM farm_delta_records ORDER BY scene_name")]
        self.cb.blockSignals(True)
        self.cb.clear()
        self.cb.addItems(opts)
        if cur in opts:
            self.cb.setCurrentText(cur)
        self.cb.blockSignals(False)

    def refresh(self):
        hdr = (["ID", "场景", "变动次数"] if self.mode == "summary" else ["时间", "ID", "场景"]) + LABELS
        rows = fetch(self.mode, self.cb.currentText() or "全部")
        s = self.tb.isSortingEnabled()
        self.tb.setSortingEnabled(False)
        self.tb.setColumnCount(len(hdr))
        self.tb.setHorizontalHeaderLabels(hdr)
        self.tb.setRowCount(len(rows))
        for ri, row in enumerate(rows):
            for ci, val in enumerate(row):
                self.tb.setItem(ri, ci, NumItem(val))
        self.tb.setSortingEnabled(s)

    def closeEvent(self, e):
        if self.w and self.w.isRunning():
            self.w.run_flag = False
            self.w.wait(1500)
        super().closeEvent(e)

if __name__ == "__main__":
    init_db()
    app = QApplication(sys.argv)
    win = App()
    win.show()
    sys.exit(app.exec())
