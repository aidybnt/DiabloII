DARK_GOLD_QSS = """
QMainWindow, QWidget {
    background-color: #14161a;
    color: #e6e1d6;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame#TopBar, QFrame#StatusBanner {
    background-color: #1c1f26;
    border: 1px solid #2c313c;
    border-radius: 8px;
}
QFrame#StatCard {
    background-color: #1c1f26;
    border: 1px solid #352f24;
    border-top: 2px solid #c7a052;
    border-radius: 8px;
}
QLabel#CardTitle {
    color: #9aa1ad;
    font-size: 12px;
}
QLabel#CardValue {
    color: #e8c374;
    font-size: 22px;
    font-weight: 700;
}
QLabel#StatusText {
    color: #cfd5df;
    font-size: 12px;
}
QPushButton {
    background-color: #262b35;
    color: #ece6d9;
    border: 1px solid #3a4150;
    border-radius: 6px;
    padding: 6px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #313846;
    border-color: #c7a052;
}
QPushButton#PrimaryBtn {
    background-color: #8c6a2b;
    border-color: #c7a052;
    color: #fff8e7;
}
QPushButton#PrimaryBtn:hover {
    background-color: #a67f36;
}
QCheckBox {
    spacing: 6px;
    color: #c8cdd6;
}
QTabWidget::pane {
    border: 1px solid #2c313c;
    border-radius: 8px;
    background-color: #181b21;
    top: -1px;
}
QTabBar::tab {
    background-color: #1c1f26;
    color: #9aa1ad;
    border: 1px solid #2c313c;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 7px 16px;
    margin-right: 4px;
}
QTabBar::tab:selected {
    background-color: #252933;
    color: #e8c374;
    border-color: #c7a052;
    font-weight: 600;
}
QTableWidget {
    background-color: #181b21;
    alternate-background-color: #1e222a;
    color: #e4e6eb;
    gridline-color: #2a2f3a;
    border: none;
    selection-background-color: #3a3222;
    selection-color: #f5d896;
}
QTableWidget::item {
    padding: 5px 8px;
}
QHeaderView::section {
    background-color: #222630;
    color: #d8be82;
    border: none;
    border-right: 1px solid #2e3440;
    border-bottom: 1px solid #3c3426;
    padding: 7px 8px;
    font-weight: 600;
}
QScrollBar:vertical, QScrollBar:horizontal {
    background: #16191f;
    width: 10px;
    height: 10px;
}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: #363c48;
    border-radius: 5px;
    min-height: 24px;
    min-width: 24px;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0px;
    height: 0px;
}
QPushButton#WinBtn, QPushButton#WinCloseBtn {
    background-color: transparent;
    border: none;
    border-radius: 5px;
    color: #b8bec9;
    font-size: 14px;
    font-weight: 600;
    min-width: 34px;
    min-height: 28px;
    padding: 0px;
}
QPushButton#WinBtn:hover {
    background-color: #2c323e;
    color: #f0e6d2;
}
QPushButton#WinCloseBtn:hover {
    background-color: #b83b3b;
    color: #ffffff;
}
QLabel#AppTitle {
    color: #e8c374;
    font-size: 14px;
    font-weight: 700;
    padding-right: 10px;
}
QLabel#AppTitle {
    background-color: transparent;
    color: #e8c374;
    font-size: 14px;
    font-weight: 700;
}
QPushButton#PinBtn {
    background-color: transparent;
    border: 1px solid #353c4a;
    border-radius: 5px;
    color: #9aa3b2;
    font-size: 12px;
    font-weight: 600;
    padding: 3px 10px;
    min-height: 24px;
}
QPushButton#PinBtn:hover {
    border-color: #c7a052;
    color: #f0e6d2;
}
QPushButton#PinBtn:checked {
    background-color: #3a2e16;
    border-color: #e8c374;
    color: #f5d68a;
}
"""
