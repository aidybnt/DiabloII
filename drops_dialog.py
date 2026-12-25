from datetime import datetime

import sqlite_utils
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

DROP_TYPES = ["符文", "四神", "20大", "20小", "底材", "珠宝", "SC", "LC", "GC", "其他"]
RUNE_OPTIONS = [
    ("27#", "27# 欧姆"),
    ("28#", "28# 罗"),
    ("29#", "29# 瑟"),
    ("30#", "30# 贝"),
    ("31#", "31# 乔"),
    ("32#", "32# 查姆"),
    ("33#", "33# 萨德"),
]

def ensure_drops_table(db: sqlite_utils.Database) -> None:
    if not db["drops"].exists():
        db["drops"].create(
            {
                "时间": str,
                "日期": str,
                "场次编号": int,
                "出货类型": str,
                "装备名称": str,
                "备注": str,
            }
        )

def load_run_drop_map(db: sqlite_utils.Database) -> dict[tuple[str, int], str]:
    if not db["drops"].exists():
        return {}
    buckets: dict[tuple[str, int], list[str]] = {}
    for row in db.query("SELECT 日期, 场次编号, 出货类型, 装备名称 FROM drops ORDER BY rowid ASC"):
        run_no = row.get("场次编号")
        if run_no is None:
            continue
        key = (str(row.get("日期") or ""), int(run_no))
        text = f"{row.get('出货类型')}: {row.get('装备名称')}"
        buckets.setdefault(key, []).append(text)
    return {k: " / ".join(v) for k, v in buckets.items()}

def load_daily_drop_map(db: sqlite_utils.Database) -> dict[str, str]:
    if not db["drops"].exists():
        return {}
    by_day: dict[str, list[dict]] = {}
    for row in db.query("SELECT 日期, 出货类型, 装备名称 FROM drops ORDER BY rowid ASC"):
        day = str(row.get("日期") or "")
        by_day.setdefault(day, []).append(row)

    result: dict[str, str] = {}
    for day, items in by_day.items():
        parts: list[str] = []
        rune_counts: dict[str, int] = {}
        type_counts: dict[str, int] = {}
        for item in items:
            dtype = str(item.get("出货类型") or "其他")
            name = str(item.get("装备名称") or "").strip()
            if dtype == "符文":
                tag = next((code for code, _ in RUNE_OPTIONS if name.startswith(code)), name or "符文")
                rune_counts[tag] = rune_counts.get(tag, 0) + 1
            else:
                type_counts[dtype] = type_counts.get(dtype, 0) + 1
        if rune_counts:
            ordered_codes = [code for code, _ in reversed(RUNE_OPTIONS) if code in rune_counts]
            extra_codes = [k for k in rune_counts if k not in ordered_codes]
            rune_text = " ".join(f"{k}×{rune_counts[k]}" for k in ordered_codes + extra_codes)
            parts.append(f"符文: {rune_text}")
        for dtype in DROP_TYPES:
            if dtype != "符文" and type_counts.get(dtype, 0) > 0:
                parts.append(f"{dtype}×{type_counts[dtype]}")
        result[day] = "、".join(parts)
    return result

class DropDialog(QDialog):
    def __init__(self, db_path: str, date_str: str, run_no: int | None = None, parent=None) -> None:
        super().__init__(parent)
        self.db_path = db_path
        self.date_str = date_str
        self.run_no = run_no
        scope = f"{date_str} 第 {run_no} 场" if run_no is not None else f"{date_str} 当日全部"
        self.setWindowTitle(f"出货记录 - {scope}")
        self.resize(560, 420)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        type_row = QHBoxLayout()
        type_row.setSpacing(4)
        self.type_group = QButtonGroup(self)
        self.type_group.setExclusive(True)
        for idx, dtype in enumerate(DROP_TYPES):
            btn = QPushButton(dtype)
            btn.setObjectName("PinBtn")
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            self.type_group.addButton(btn, idx)
            type_row.addWidget(btn)
        layout.addLayout(type_row)

        self.rune_bar = QWidget()
        rune_layout = QHBoxLayout(self.rune_bar)
        rune_layout.setContentsMargins(0, 0, 0, 0)
        rune_layout.setSpacing(4)
        for code, full_name in RUNE_OPTIONS:
            rbtn = QPushButton(code)
            rbtn.setObjectName("PinBtn")
            rbtn.clicked.connect(lambda _checked=False, n=full_name: self._pick_rune(n))
            rune_layout.addWidget(rbtn)
        layout.addWidget(self.rune_bar)

        self.type_group.idToggled.connect(self._on_type_changed)

        input_row = QHBoxLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("装备名称（如 30# 贝、无形巨长斧4S、7mf）")
        self.name_edit.returnPressed.connect(self._add_drop)
        self.note_edit = QLineEdit()
        self.note_edit.setPlaceholderText("备注（可选，如变量/场景）")
        self.note_edit.returnPressed.connect(self._add_drop)
        add_btn = QPushButton("添加")
        add_btn.clicked.connect(self._add_drop)
        input_row.addWidget(self.name_edit, 2)
        input_row.addWidget(self.note_edit, 1)
        input_row.addWidget(add_btn)
        layout.addLayout(input_row)

        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget, 1)

        bottom_row = QHBoxLayout()
        bottom_row.addWidget(QLabel("选中条目后点击删除可撤销误录"))
        bottom_row.addStretch(1)
        del_btn = QPushButton("删除选中")
        del_btn.clicked.connect(self._delete_selected)
        close_btn = QPushButton("完成")
        close_btn.clicked.connect(self.accept)
        bottom_row.addWidget(del_btn)
        bottom_row.addWidget(close_btn)
        layout.addLayout(bottom_row)

        self._reload_list()

    def _on_type_changed(self, btn_id: int, checked: bool) -> None:
        if checked:
            self.rune_bar.setVisible(DROP_TYPES[btn_id] == "符文")

    def _pick_rune(self, full_name: str) -> None:
        self.name_edit.setText(full_name)
        self.name_edit.setFocus()

    def _add_drop(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            return
        dtype = DROP_TYPES[max(0, self.type_group.checkedId())]
        db = sqlite_utils.Database(self.db_path)
        ensure_drops_table(db)
        db["drops"].insert(
            {
                "时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "日期": self.date_str,
                "场次编号": self.run_no,
                "出货类型": dtype,
                "装备名称": name,
                "备注": self.note_edit.text().strip(),
            },
            alter=True,
        )
        self.name_edit.clear()
        self.note_edit.clear()
        self._reload_list()

    def _delete_selected(self) -> None:
        item = self.list_widget.currentItem()
        if item is None:
            return
        rowid = item.data(Qt.ItemDataRole.UserRole)
        db = sqlite_utils.Database(self.db_path)
        db.execute("DELETE FROM drops WHERE rowid = ?", [rowid])
        db.conn.commit()
        self._reload_list()

    def _reload_list(self) -> None:
        self.list_widget.clear()
        db = sqlite_utils.Database(self.db_path)
        ensure_drops_table(db)
        if self.run_no is not None:
            sql = "SELECT rowid, * FROM drops WHERE 日期 = ? AND 场次编号 = ? ORDER BY rowid DESC"
            params = [self.date_str, self.run_no]
        else:
            sql = "SELECT rowid, * FROM drops WHERE 日期 = ? ORDER BY rowid DESC"
            params = [self.date_str]
        for row in db.query(sql, params):
            note = f"（{row['备注']}）" if row.get("备注") else ""
            run_tag = f"[#{row['场次编号']}] " if row.get("场次编号") is not None else ""
            text = f"{run_tag}{row['出货类型']}: {row['装备名称']}{note}"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, row["rowid"])
            self.list_widget.addItem(item)
