from collections.abc import Callable

import sqlite_utils
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QTableWidget, QTableWidgetItem

HIDDEN_COLS = {"校验码", "异常标记"}

class NumItem(QTableWidgetItem):
    def __init__(self, value) -> None:
        super().__init__("" if value is None else str(value))
        self._val = value
        self.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

    def __lt__(self, other) -> bool:
        if isinstance(other, NumItem) and isinstance(self._val, (int, float)) and isinstance(other._val, (int, float)):
            return self._val < other._val
        return super().__lt__(other)

def make_table(table_name: str) -> QTableWidget:
    tbl = QTableWidget()
    tbl.setObjectName(table_name)
    tbl.setSortingEnabled(True)
    tbl.setAlternatingRowColors(True)
    tbl.setShowGrid(False)
    tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    tbl.verticalHeader().setVisible(False)
    tbl.verticalHeader().setDefaultSectionSize(32)
    header = tbl.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    header.setStretchLastSection(False)
    return tbl

def apply_proportional_widths(tbl: QTableWidget) -> None:
    col_count = tbl.columnCount()
    viewport_w = tbl.viewport().width()
    if col_count == 0 or viewport_w <= 0:
        return
    weights, mins = [], []
    for c in range(col_count):
        header_item = tbl.horizontalHeaderItem(c)
        name = header_item.text() if header_item is not None else ""
        if name in ("掉落记录", "出货记录"):
            weights.append(2.8)
            mins.append(180)
        elif "时间" in name:
            weights.append(2.5)
            mins.append(160)
        elif name in ("场景", "日期"):
            weights.append(1.6)
            mins.append(105)
        else:
            weights.append(1.0)
            mins.append(62)
    total_wt, used = sum(weights), 0
    for c, (wt, min_w) in enumerate(zip(weights, mins)):
        if c == col_count - 1:
            tbl.setColumnWidth(c, max(min_w, viewport_w - used))
        else:
            w = max(min_w, int(viewport_w * wt / total_wt))
            tbl.setColumnWidth(c, w)
            used += w

def fill_table(
    tbl: QTableWidget,
    db: sqlite_utils.Database,
    source_table: str,
    sql: str,
    extra_col: tuple[str, Callable[[dict], str]] | None = None,
) -> None:
    if not db[source_table].exists():
        tbl.setRowCount(0)
        tbl.setColumnCount(0)
        return
    rows = list(db.query(sql))
    if not rows:
        tbl.setRowCount(0)
        return
    headers = [k for k in rows[0].keys() if k not in HIDDEN_COLS]
    if extra_col is not None:
        headers.append(extra_col[0])
    was_sorting = tbl.isSortingEnabled()
    tbl.setSortingEnabled(False)
    tbl.setColumnCount(len(headers))
    tbl.setHorizontalHeaderLabels(headers)
    tbl.setRowCount(len(rows))
    for r_idx, row in enumerate(rows):
        for c_idx, key in enumerate(headers):
            if extra_col is not None and key == extra_col[0]:
                val = extra_col[1](row)
            else:
                val = row.get(key)
            item = NumItem(val)
            if c_idx == 0:
                item.setData(Qt.ItemDataRole.UserRole, row)
            tbl.setItem(r_idx, c_idx, item)
    tbl.setSortingEnabled(was_sorting)
    apply_proportional_widths(tbl)
