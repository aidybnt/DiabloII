import sys

import sqlite_utils
from drops_dialog import DropDialog, load_daily_drop_map, load_run_drop_map
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from table_helpers import fill_table, make_table
from tracker import DB_PATH, FarmTrackerThread
from pathlib import Path

SUMMARY_CARDS = [
    ("今日场次", "场次"),
    ("今日刷怪", "刷怪"),
    ("BOSS", "BOSS"),
    ("固定金怪", "固定金怪"),
    ("金怪", "金怪"),
    ("头目", "头目"),
    ("随从", "随从"),
]

SCENE_SUMMARY_SQL = """
SELECT 场景, 难度, PP,
    COUNT(*) AS 进图次数,
    SUM(COALESCE(今日刷怪, 0)) AS 刷怪总量,
    SUM(COALESCE(BOSS, 0)) AS BOSS,
    SUM(COALESCE(固定金怪, 0)) AS 固定金怪,
    SUM(COALESCE(金怪, 0)) AS 金怪,
    SUM(COALESCE(头目, 0)) AS 头目,
    SUM(COALESCE(随从, 0)) AS 随从
FROM kill_deltas
GROUP BY 场景, 难度, PP
ORDER BY 刷怪总量 DESC
"""

class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("暗黑2 刷怪统计看板")
        self.resize(1180, 600)
        self.tracker: FarmTrackerThread | None = None

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        top = QHBoxLayout()
        self.summary_label = QLabel()
        self.status_label = QLabel("状态: 初始化中...")
        self.summary_label.setObjectName("SummaryBar")
        self.status_label.setObjectName("StatusBar")
        pin_box = QCheckBox("置顶")
        pin_box.toggled.connect(self.set_always_on_top)
        top.addWidget(self.summary_label)
        top.addStretch(1)
        top.addWidget(self.status_label)
        top.addWidget(pin_box)
        layout.addLayout(top)

        self.tabs = QTabWidget()
        self.tbl_scene_sum = make_table("scene_summary")
        self.tbl_deltas = make_table("kill_deltas")
        self.tbl_runs = make_table("run_summaries")
        self.tbl_daily = make_table("daily_totals")
        self.tbl_runs.cellDoubleClicked.connect(self._open_run_drops)
        self.tbl_daily.cellDoubleClicked.connect(self._open_daily_drops)
        self.tabs.addTab(self.tbl_scene_sum, "场景汇总")
        self.tabs.addTab(self.tbl_deltas, "击杀增量")
        self.tabs.addTab(self.tbl_runs, "每场小结")
        self.tabs.addTab(self.tbl_daily, "每日总计")
        layout.addWidget(self.tabs, 1)

        self.refresh_all()
        tracker = FarmTrackerThread()
        tracker.status_changed.connect(self.status_label.setText)
        tracker.data_updated.connect(self.refresh_all)
        tracker.start()
        self.tracker = tracker

    def set_always_on_top(self, checked: bool) -> None:
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
        self.show()

    def _row_dict(self, tbl, row_idx: int) -> dict[str, str]:
        data: dict[str, str] = {}
        for c in range(tbl.columnCount()):
            h, item = tbl.horizontalHeaderItem(c), tbl.item(row_idx, c)
            if h is not None and item is not None:
                data[h.text()] = item.text().strip()
        return data

    def _open_run_drops(self, row_idx: int, _col: int) -> None:
        row = self._row_dict(self.tbl_runs, row_idx)
        date_str = row.get("结束时间", "")[:10]
        raw_no = row.get("场次编号", "")
        if date_str:
            DropDialog(DB_PATH, date_str, int(raw_no) if raw_no.isdigit() else None, self).exec()
            self.refresh_all()

    def _open_daily_drops(self, row_idx: int, _col: int) -> None:
        date_str = self._row_dict(self.tbl_daily, row_idx).get("日期", "")
        if date_str:
            DropDialog(DB_PATH, date_str, None, self).exec()
            self.refresh_all()

    def refresh_all(self) -> None:
        db = sqlite_utils.Database(DB_PATH)
        totals = {k: 0 for k, _ in SUMMARY_CARDS}
        if db["daily_totals"].exists():
            for row in db.query("SELECT * FROM daily_totals"):
                for k, _ in SUMMARY_CARDS:
                    totals[k] += int(row.get(k) or 0)
        self.summary_label.setText("  |  ".join(f"{label}: {totals[k]}" for k, label in SUMMARY_CARDS))
        run_drops = load_run_drop_map(db)
        daily_drops = load_daily_drop_map(db)
        fill_table(self.tbl_scene_sum, db, "kill_deltas", SCENE_SUMMARY_SQL)
        fill_table(self.tbl_deltas, db, "kill_deltas", "SELECT * FROM kill_deltas ORDER BY rowid DESC LIMIT 300")
        fill_table(
            self.tbl_runs, db, "run_summaries", "SELECT * FROM run_summaries ORDER BY rowid DESC LIMIT 300",
            extra_col=("掉落记录", lambda r: run_drops.get((str(r.get("结束时间") or "")[:10], int(r["场次编号"])), "") if r.get("场次编号") is not None else ""),
        )
        fill_table(
            self.tbl_daily, db, "daily_totals", "SELECT * FROM daily_totals ORDER BY 日期 DESC",
            extra_col=("出货记录", lambda r: daily_drops.get(str(r.get("日期") or ""), "")),
        )

    def closeEvent(self, event) -> None:
        if self.tracker is not None and self.tracker.isRunning():
            self.tracker.stop()
            self.tracker.wait(2000)
        super().closeEvent(event)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    qss_path = base_dir / "style.qss"
    if qss_path.exists():
        app.setStyleSheet(qss_path.read_text(encoding="utf-8"))
    win = MainWindow()
    win.show()
    sys.exit(app.exec())

