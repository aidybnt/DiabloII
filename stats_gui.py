import ctypes
import sys
from ctypes import wintypes

import sqlite_utils
from drops_dialog import DropDialog, load_daily_drop_map, load_run_drop_map
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from table_helpers import apply_proportional_widths, fill_table, make_table
from theme import DARK_GOLD_QSS
from tracker import DB_PATH, FarmTrackerThread

SUMMARY_CARDS = [
    ("今日场次", "场次汇总"),
    ("今日刷怪", "刷怪总量"),
    ("BOSS", "BOSS击杀"),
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

class _WIN_MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]

class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("暗黑2 刷怪统计看板")
        self.resize(1240, 620)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self._drag_pos = None
        self.tracker: FarmTrackerThread | None = None

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.top_bar = QFrame()
        self.top_bar.setObjectName("TopBar")
        bar = QHBoxLayout(self.top_bar)
        bar.setContentsMargins(14, 6, 8, 6)
        bar.setSpacing(6)
        title_lbl = QLabel("暗黑2 刷怪统计看板")
        title_lbl.setObjectName("AppTitle")
        bar.addWidget(title_lbl)
        bar.addStretch(1)

        self.pin_btn = QPushButton("置顶")
        self.pin_btn.setObjectName("PinBtn")
        self.pin_btn.setCheckable(True)
        self.pin_btn.toggled.connect(self.set_always_on_top)
        bar.addWidget(self.pin_btn)
        min_btn = QPushButton("—")
        min_btn.setObjectName("WinBtn")
        min_btn.clicked.connect(self.showMinimized)
        bar.addWidget(min_btn)
        self.max_btn = QPushButton("□")
        self.max_btn.setObjectName("WinBtn")
        self.max_btn.clicked.connect(self._toggle_maximize)
        bar.addWidget(self.max_btn)
        close_btn = QPushButton("×")
        close_btn.setObjectName("WinCloseBtn")
        close_btn.clicked.connect(self.close)
        bar.addWidget(close_btn)
        layout.addWidget(self.top_bar)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(8)
        self.card_labels: dict[str, QLabel] = {}
        for key, title in SUMMARY_CARDS:
            card = QFrame()
            card.setObjectName("StatCard")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(10, 8, 10, 8)
            cv.setSpacing(2)
            t_lbl = QLabel(title)
            t_lbl.setObjectName("CardTitle")
            v_lbl = QLabel("0")
            v_lbl.setObjectName("CardValue")
            cv.addWidget(t_lbl)
            cv.addWidget(v_lbl)
            cards_row.addWidget(card, 1)
            self.card_labels[key] = v_lbl
        layout.addLayout(cards_row)
        banner = QFrame()
        banner.setObjectName("StatusBanner")
        bv = QHBoxLayout(banner)
        bv.setContentsMargins(12, 8, 12, 8)
        self.status_label = QLabel("状态: 初始化中...")
        self.status_label.setObjectName("StatusText")
        bv.addWidget(self.status_label)
        layout.addWidget(banner)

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
        self.tabs.currentChanged.connect(lambda _idx: self._fit_all_tables())
        layout.addWidget(self.tabs, 1)

        self.refresh_all()
        QTimer.singleShot(0, self._fit_all_tables)
        self.start_tracker()

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
            self.max_btn.setText("□")
        else:
            self.showMaximized()
            self.max_btn.setText("❐")

    def set_always_on_top(self, checked: bool) -> None:
        self.pin_btn.setText("已置顶" if checked else "置顶")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
        self.show()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.top_bar.geometry().contains(event.position().toPoint()):
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and not self.isMaximized():
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.top_bar.geometry().contains(event.position().toPoint()):
            self._toggle_maximize()
        super().mouseDoubleClickEvent(event)

    def _fit_all_tables(self) -> None:
        for tbl in (self.tbl_scene_sum, self.tbl_deltas, self.tbl_runs, self.tbl_daily):
            apply_proportional_widths(tbl)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_all_tables()
    def _row_dict_by_header(self, tbl, row_idx: int) -> dict[str, str]:
        result: dict[str, str] = {}
        for c in range(tbl.columnCount()):
            h = tbl.horizontalHeaderItem(c)
            item = tbl.item(row_idx, c)
            if h is not None and item is not None:
                result[h.text()] = item.text().strip()
        return result

    def _open_run_drops(self, row_idx: int, _col: int) -> None:
        row = self._row_dict_by_header(self.tbl_runs, row_idx)
        date_str = row.get("结束时间", "")[:10]
        raw_no = row.get("场次编号", "")
        run_no = int(raw_no) if raw_no.isdigit() else None
        if not date_str:
            return
        dlg = DropDialog(DB_PATH, date_str, run_no, self)
        dlg.exec()
        self.refresh_all()

    def _open_daily_drops(self, row_idx: int, _col: int) -> None:
        row = self._row_dict_by_header(self.tbl_daily, row_idx)
        date_str = row.get("日期", "")
        if not date_str:
            return
        dlg = DropDialog(DB_PATH, date_str, None, self)
        dlg.exec()
        self.refresh_all()

    def _refresh_summary_cards(self, db: sqlite_utils.Database) -> None:
        totals = {key: 0 for key, _ in SUMMARY_CARDS}
        if db["daily_totals"].exists():
            for row in db.query("SELECT * FROM daily_totals"):
                for key, _ in SUMMARY_CARDS:
                    totals[key] += int(row.get(key) or 0)
        for key, lbl in self.card_labels.items():
            lbl.setText(str(totals[key]))

    def start_tracker(self) -> None:
        tracker = FarmTrackerThread()
        tracker.status_changed.connect(self.status_label.setText)
        tracker.data_updated.connect(self.refresh_all)
        tracker.start()
        self.tracker = tracker

    def refresh_all(self) -> None:
        db = sqlite_utils.Database(DB_PATH)
        self._refresh_summary_cards(db)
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

    def nativeEvent(self, eventType, message):
        if eventType == b"windows_generic_MSG" and not self.isMaximized():
            msg = _WIN_MSG.from_address(int(message))
            if msg.message == 0x0084:
                border, dpr = 6, self.devicePixelRatioF()
                x = ctypes.c_short(msg.lParam & 0xFFFF).value / dpr
                y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value / dpr
                rect = self.frameGeometry()
                left, right = rect.left() <= x < rect.left() + border, rect.right() - border < x <= rect.right()
                top, bottom = rect.top() <= y < rect.top() + border, rect.bottom() - border < y <= rect.bottom()
                for cond, code in ((top and left, 13), (top and right, 14), (bottom and left, 16), (bottom and right, 17), (left, 10), (right, 11), (top, 12), (bottom, 15)):
                    if cond:
                        return True, code
        return super().nativeEvent(eventType, message)

    def closeEvent(self, event) -> None:
        if self.tracker is not None and self.tracker.isRunning():
            self.tracker.stop()
            self.tracker.wait(2000)
        super().closeEvent(event)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_GOLD_QSS)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
