"""Colour tokens and the application style sheet."""
from __future__ import annotations

DARK = {
    "bg": "#0e131d", "sidebar": "#0a0e16", "panel": "#151c2a", "panel2": "#1b2435",
    "panel3": "#222d42", "line": "#263149", "line2": "#33415e",
    "text": "#e7ecf6", "muted": "#8d99b0", "faint": "#5d6a83",
    "accent": "#4f8cff", "accent_hover": "#6a9dff", "accent_soft": "rgba(79,140,255,0.16)",
    "ok": "#2ecc8f", "ok_soft": "rgba(46,204,143,0.15)",
    "warn": "#f5b041", "warn_soft": "rgba(245,176,65,0.15)",
    "err": "#ff6b6b", "err_soft": "rgba(255,107,107,0.15)",
    "violet": "#9b7bff", "cyan": "#3cc8e6",
    "input": "#10172a", "selection": "#2b4f8f",
}

LIGHT = {
    "bg": "#f3f5fa", "sidebar": "#e9edf5", "panel": "#ffffff", "panel2": "#f5f7fc",
    "panel3": "#edf1f8", "line": "#dbe1ec", "line2": "#c9d2e2",
    "text": "#172033", "muted": "#5a6680", "faint": "#8b95a8",
    "accent": "#2f6fec", "accent_hover": "#4a82f0", "accent_soft": "rgba(47,111,236,0.12)",
    "ok": "#139a63", "ok_soft": "rgba(19,154,99,0.12)",
    "warn": "#c47f00", "warn_soft": "rgba(196,127,0,0.12)",
    "err": "#d63c3c", "err_soft": "rgba(214,60,60,0.12)",
    "violet": "#6f4fe0", "cyan": "#0b93b3",
    "input": "#ffffff", "selection": "#cfe0ff",
}

T = dict(DARK)  # active tokens, updated by apply()


def status_color(status: str) -> str:
    return {
        "completed": T["ok"], "running": T["accent"], "starting": T["accent"], "queued": T["violet"],
        "completed_with_errors": T["warn"], "failed": T["err"], "interrupted": T["err"],
        "cancelled": T["muted"], "skipped": T["faint"], "pending": T["faint"], "created": T["faint"],
    }.get(status or "", T["muted"])


def stylesheet(t: dict) -> str:
    return f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 10pt; color: {t['text']}; }}
QMainWindow, QWidget#Root {{ background: {t['bg']}; }}
QWidget {{ background: transparent; }}
QToolTip {{ background: {t['panel3']}; color: {t['text']}; border: 1px solid {t['line2']}; padding: 6px; border-radius: 6px; }}

/* ---------- sidebar ---------- */
QFrame#Sidebar {{ background: {t['sidebar']}; border-right: 1px solid {t['line']}; }}
QLabel#AppTitle {{ font-size: 13pt; font-weight: 700; }}
QLabel#AppSub {{ color: {t['muted']}; font-size: 8.5pt; }}
QToolButton#NavButton {{ text-align: left; padding: 9px 12px; border-radius: 8px; border: none;
    color: {t['muted']}; font-weight: 600; }}
QToolButton#NavButton:hover {{ background: {t['panel2']}; color: {t['text']}; }}
QToolButton#NavButton:checked {{ background: {t['accent_soft']}; color: {t['text']}; }}
QLabel#EnvStatus {{ color: {t['muted']}; font-size: 8.5pt; }}

/* ---------- typography ---------- */
QLabel#H1 {{ font-size: 17pt; font-weight: 700; }}
QLabel#H2 {{ font-size: 12.5pt; font-weight: 650; }}
QLabel#H3 {{ font-size: 10.5pt; font-weight: 650; }}
QLabel#Muted, QLabel[muted="true"] {{ color: {t['muted']}; }}
QLabel#Faint {{ color: {t['faint']}; font-size: 9pt; }}
QLabel#Mono, QPlainTextEdit#Mono, QTextEdit#Mono {{ font-family: "Cascadia Mono", Consolas, monospace; font-size: 9pt; }}
QLabel#StatValue {{ font-size: 16pt; font-weight: 700; }}
QLabel#StatLabel {{ color: {t['muted']}; font-size: 8pt; font-weight: 600; letter-spacing: 0.5px; }}
QLabel#Hint {{ color: {t['warn']}; background: {t['warn_soft']}; border-radius: 8px; padding: 8px 10px; }}
QLabel#Info {{ color: {t['text']}; background: {t['accent_soft']}; border-radius: 8px; padding: 8px 10px; }}
QLabel#ErrorBox {{ color: {t['err']}; background: {t['err_soft']}; border-radius: 8px; padding: 8px 10px; }}

/* ---------- containers ---------- */
QFrame#Card {{ background: {t['panel']}; border: 1px solid {t['line']}; border-radius: 12px; }}
QFrame#Card[selected="true"] {{ border: 2px solid {t['accent']}; background: {t['panel2']}; }}
QFrame#Card[hover="true"] {{ border: 1px solid {t['line2']}; }}
QFrame#SubCard {{ background: {t['panel2']}; border: 1px solid {t['line']}; border-radius: 10px; }}
QFrame#DropZone {{ background: {t['panel']}; border: 2px dashed {t['line2']}; border-radius: 14px; }}
QFrame#DropZone[active="true"] {{ border-color: {t['accent']}; background: {t['accent_soft']}; }}
QFrame#Divider {{ background: {t['line']}; max-height: 1px; min-height: 1px; }}
QFrame#Footer {{ background: {t['panel']}; border-top: 1px solid {t['line']}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

/* ---------- inputs ---------- */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateTimeEdit {{
    background: {t['input']}; border: 1px solid {t['line2']}; border-radius: 8px; padding: 6px 9px;
    selection-background-color: {t['selection']}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid {t['accent']}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: {t['faint']}; }}
QLineEdit[invalid="true"] {{ border: 1px solid {t['err']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {t['panel2']}; border: 1px solid {t['line2']};
    selection-background-color: {t['selection']}; outline: none; padding: 4px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 16px; border: none; }}

QCheckBox, QRadioButton {{ spacing: 8px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; }}
QCheckBox::indicator {{ border: 1px solid {t['line2']}; border-radius: 4px; background: {t['input']}; }}
QCheckBox::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']};
    image: url(:/check.svg); }}
QRadioButton::indicator {{ border: 1px solid {t['line2']}; border-radius: 8px; background: {t['input']}; }}
QRadioButton::indicator:checked {{ background: {t['accent']}; border: 4px solid {t['input']}; outline: 1px solid {t['accent']}; }}

/* ---------- buttons ---------- */
QPushButton {{ background: {t['panel3']}; border: 1px solid {t['line2']}; border-radius: 8px;
    padding: 7px 14px; font-weight: 600; }}
QPushButton:hover {{ background: {t['line2']}; }}
QPushButton:disabled {{ color: {t['faint']}; background: {t['panel2']}; }}
QPushButton#Primary {{ background: {t['accent']}; border: 1px solid {t['accent']}; color: white; }}
QPushButton#Primary:hover {{ background: {t['accent_hover']}; }}
QPushButton#Primary:disabled {{ background: {t['panel3']}; border-color: {t['line2']}; color: {t['faint']}; }}
QPushButton#Danger {{ background: {t['err_soft']}; border: 1px solid {t['err']}; color: {t['err']}; }}
QPushButton#Danger:hover {{ background: {t['err']}; color: white; }}
QPushButton#Ghost {{ background: transparent; border: 1px solid transparent; color: {t['muted']}; }}
QPushButton#Ghost:hover {{ background: {t['panel2']}; color: {t['text']}; }}
QPushButton#Chip {{ background: {t['panel2']}; border: 1px solid {t['line2']}; border-radius: 12px;
    padding: 3px 10px; font-weight: 500; font-size: 9pt; color: {t['muted']}; }}
QPushButton#Chip:hover {{ color: {t['text']}; border-color: {t['accent']}; }}
QPushButton#Chip:checked {{ background: {t['accent_soft']}; border-color: {t['accent']}; color: {t['text']}; }}
QToolButton {{ border: none; border-radius: 6px; padding: 4px; }}
QToolButton:hover {{ background: {t['panel3']}; }}

/* ---------- progress ---------- */
QProgressBar {{ background: {t['panel3']}; border: none; border-radius: 5px; height: 10px; text-align: center;
    color: transparent; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {t['accent']}, stop:1 {t['cyan']});
    border-radius: 5px; }}
QProgressBar#Thin {{ max-height: 6px; min-height: 6px; border-radius: 3px; }}
QProgressBar#Thin::chunk {{ border-radius: 3px; }}

/* ---------- lists / tables ---------- */
QListWidget, QTreeWidget, QTableWidget, QTableView, QTreeView {{ background: {t['panel']}; border: 1px solid {t['line']};
    border-radius: 10px; alternate-background-color: {t['panel2']}; outline: none; }}
QListWidget::item, QTreeWidget::item {{ padding: 4px; border-radius: 6px; }}
QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected, QTableView::item:selected {{
    background: {t['accent_soft']}; color: {t['text']}; }}
QListWidget#JobList {{ background: transparent; border: none; }}
QListWidget#JobList::item {{ padding: 0px; margin: 0 0 8px 0; border: none; }}
QListWidget#JobList::item:selected {{ background: transparent; }}
QHeaderView::section {{ background: {t['panel2']}; color: {t['muted']}; border: none;
    border-bottom: 1px solid {t['line']}; padding: 6px 8px; font-weight: 600; font-size: 8.5pt; }}
QTableCornerButton::section {{ background: {t['panel2']}; border: none; }}

QTabWidget::pane {{ border: 1px solid {t['line']}; border-radius: 10px; top: -1px; background: {t['panel']}; }}
QTabBar::tab {{ background: transparent; color: {t['muted']}; padding: 8px 14px; border: none;
    border-bottom: 2px solid transparent; font-weight: 600; }}
QTabBar::tab:selected {{ color: {t['text']}; border-bottom: 2px solid {t['accent']}; }}
QTabBar::tab:hover {{ color: {t['text']}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['line2']}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t['faint']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t['line2']}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QMenu {{ background: {t['panel2']}; border: 1px solid {t['line2']}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {t['accent_soft']}; }}
QSplitter::handle {{ background: {t['line']}; }}
QGroupBox {{ border: 1px solid {t['line']}; border-radius: 10px; margin-top: 14px; padding-top: 10px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px; color: {t['muted']}; }}
QMessageBox {{ background: {t['panel']}; }}
QDialog {{ background: {t['bg']}; }}
"""


def apply(app, mode: str = "dark") -> None:
    from PySide6.QtGui import QColor, QPalette

    T.clear()
    T.update(LIGHT if mode == "light" else DARK)
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(T["bg"]))
    pal.setColor(QPalette.WindowText, QColor(T["text"]))
    pal.setColor(QPalette.Base, QColor(T["input"]))
    pal.setColor(QPalette.AlternateBase, QColor(T["panel2"]))
    pal.setColor(QPalette.Text, QColor(T["text"]))
    pal.setColor(QPalette.Button, QColor(T["panel3"]))
    pal.setColor(QPalette.ButtonText, QColor(T["text"]))
    pal.setColor(QPalette.Highlight, QColor(T["selection"]))
    pal.setColor(QPalette.HighlightedText, QColor(T["text"]))
    pal.setColor(QPalette.PlaceholderText, QColor(T["faint"]))
    pal.setColor(QPalette.ToolTipBase, QColor(T["panel3"]))
    pal.setColor(QPalette.ToolTipText, QColor(T["text"]))
    app.setPalette(pal)
    from studio import core
    from . import icons
    check = icons.write_check_svg(core.app_data_dir())
    app.setStyleSheet(stylesheet(T).replace(":/check.svg", check))
