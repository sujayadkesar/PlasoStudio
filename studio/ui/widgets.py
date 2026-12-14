"""Reusable widgets."""
from __future__ import annotations

import traceback

from PySide6.QtCore import (QObject, QPointF, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer,
                            Signal)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

from . import icons
from .theme import T, status_color

# ----------------------------------------------------------------- async tasks


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Task(QRunnable):
    def __init__(self, fn, args, kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals = _Signals()
        self.setAutoDelete(True)

    def run(self):
        try:
            res = self.fn(*self.args, **self.kwargs)
        except Exception as exc:  # report to the GUI thread
            self.signals.failed.emit(f"{exc}\n{traceback.format_exc()}")
            return
        self.signals.done.emit(res)


_keep = set()


def run_async(fn, *args, on_done=None, on_error=None, **kwargs):
    """Run fn in the thread pool; callbacks are delivered on the GUI thread."""
    task = _Task(fn, args, kwargs)
    holder = task.signals
    _keep.add(holder)

    def _finish(res):
        _keep.discard(holder)
        if on_done:
            on_done(res)

    def _fail(msg):
        _keep.discard(holder)
        if on_error:
            on_error(msg)

    holder.done.connect(_finish)
    holder.failed.connect(_fail)
    QThreadPool.globalInstance().start(task)


# ---------------------------------------------------------------- primitives


def label(text: str = "", obj: str | None = None, wrap: bool = False, selectable: bool = False) -> QLabel:
    lb = QLabel(text)
    if obj:
        lb.setObjectName(obj)
    lb.setWordWrap(wrap)
    if selectable:
        lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def hline() -> QFrame:
    f = QFrame()
    f.setObjectName("Divider")
    return f


def button(text: str, kind: str | None = None, icon_name: str | None = None, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    if icon_name:
        color = "#ffffff" if kind == "Primary" else (T["err"] if kind == "Danger" else T["text"])
        b.setIcon(icons.icon(icon_name, color, 16))
        b.setIconSize(QSize(16, 16))
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def tool_button(icon_name: str, tip: str, color: str | None = None) -> QToolButton:
    b = QToolButton()
    b.setIcon(icons.icon(icon_name, color or T["muted"], 16))
    b.setIconSize(QSize(16, 16))
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


class Card(QFrame):
    def __init__(self, title: str = "", subtitle: str = "", icon_name: str | None = None,
                 margins: int = 18, spacing: int = 12, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(margins, margins, margins, margins)
        self.body.setSpacing(spacing)
        self.header = None
        if title:
            head = QHBoxLayout()
            head.setSpacing(10)
            if icon_name:
                ic = QLabel()
                ic.setPixmap(icons.pixmap(icon_name, T["accent"], 20))
                head.addWidget(ic, 0, Qt.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(label(title, "H2"))
            if subtitle:
                col.addWidget(label(subtitle, "Muted", wrap=True))
            head.addLayout(col, 1)
            self.header = head
            self.body.addLayout(head)

    def add(self, w):
        if isinstance(w, QWidget):
            self.body.addWidget(w)
        else:
            self.body.addLayout(w)
        return w


class Pill(QLabel):
    def __init__(self, text: str = "", status: str = "pending"):
        super().__init__()
        self.set(text, status)

    def set(self, text: str, status: str):
        c = QColor(status_color(status))
        bg = f"rgba({c.red()},{c.green()},{c.blue()},0.16)"
        self.setText(text)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet(f"QLabel {{ color: {c.name()}; background: {bg}; border-radius: 10px;"
                           f" padding: 0px 10px; font-weight: 700; font-size: 8.5pt; }}")
        f = QFont(self.font())
        f.setPointSizeF(8.5)
        f.setBold(True)
        self.setFixedHeight(QFontMetrics(f).height() + 8)


class StatTile(QFrame):
    def __init__(self, caption: str, value: str = "-", sub: str = "", icon_name: str | None = None):
        super().__init__()
        self.setObjectName("SubCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(6)
        if icon_name:
            ic = QLabel()
            ic.setPixmap(icons.pixmap(icon_name, T["muted"], 14))
            top.addWidget(ic)
        self.caption = label(caption.upper(), "StatLabel")
        top.addWidget(self.caption)
        top.addStretch(1)
        lay.addLayout(top)
        self.value = label(value, "StatValue")
        lay.addWidget(self.value)
        self.sub = label(sub, "Faint")
        lay.addWidget(self.sub)
        self.setMinimumWidth(130)

    def set(self, value: str, sub: str | None = None):
        self.value.setText(value)
        if sub is not None:
            self.sub.setText(sub)


class Sparkline(QWidget):
    """Area chart of a numeric series (e.g. events per second)."""

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.title = title
        self.values: list[float] = []
        self.unit = "/s"
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_values(self, values: list[float]):
        self.values = list(values)[-240:]
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(T["line"]), 1))
        p.setBrush(QColor(T["panel2"]))
        p.drawRoundedRect(r, 10, 10)
        p.setPen(QColor(T["muted"]))
        f = QFont(self.font())
        f.setPointSizeF(8.5)
        f.setBold(True)
        p.setFont(f)
        p.drawText(r.adjusted(12, 8, -12, 0), Qt.AlignLeft | Qt.AlignTop, self.title.upper())
        vals = self.values
        peak = max(vals) if vals else 0
        cur = vals[-1] if vals else 0
        p.setPen(QColor(T["text"]))
        p.drawText(r.adjusted(12, 8, -12, 0), Qt.AlignRight | Qt.AlignTop,
                   f"now {cur:,.0f}{self.unit}   peak {peak:,.0f}{self.unit}")
        plot = r.adjusted(12, 30, -12, -10)
        # grid
        p.setPen(QPen(QColor(T["line"]), 1, Qt.DotLine))
        for i in range(1, 4):
            y = plot.top() + plot.height() * i / 4
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
        if len(vals) < 2 or peak <= 0:
            p.setPen(QColor(T["faint"]))
            p.drawText(plot, Qt.AlignCenter, "waiting for data…")
            return
        n = len(vals)
        pts = [QPointF(plot.left() + plot.width() * i / (n - 1),
                       plot.bottom() - plot.height() * (v / peak) * 0.92) for i, v in enumerate(vals)]
        path = QPainterPath(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        area = QPainterPath(path)
        area.lineTo(QPointF(pts[-1].x(), plot.bottom()))
        area.lineTo(QPointF(pts[0].x(), plot.bottom()))
        area.closeSubpath()
        g = QLinearGradient(0, plot.top(), 0, plot.bottom())
        c = QColor(T["accent"])
        c.setAlpha(110)
        g.setColorAt(0, c)
        c.setAlpha(5)
        g.setColorAt(1, c)
        p.fillPath(area, g)
        p.setPen(QPen(QColor(T["accent"]), 2))
        p.drawPath(path)
        p.setBrush(QColor(T["accent"]))
        p.drawEllipse(pts[-1], 3, 3)


class Spinner(QWidget):
    def __init__(self, size: int = 16, color: str | None = None):
        super().__init__()
        self.setFixedSize(size, size)
        self.color = color
        self.angle = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(40)

    def _tick(self):
        self.angle = (self.angle + 12) % 360
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QPen(QColor(T["line2"]), 2))
        p.drawEllipse(r)
        p.setPen(QPen(QColor(self.color or T["accent"]), 2.2, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(r, -self.angle * 16, 100 * 16)


class StatusIcon(QWidget):
    """Step status glyph; animates while running."""

    def __init__(self, status: str = "pending", size: int = 18):
        super().__init__()
        self.setFixedSize(size, size)
        self.status = status
        self.angle = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.set(status)

    def set(self, status: str):
        self.status = status
        if status == "running":
            if not self.timer.isActive():
                self.timer.start(40)
        else:
            self.timer.stop()
        self.update()

    def _tick(self):
        self.angle = (self.angle + 12) % 360
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.status
        if s == "running":
            r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
            p.setPen(QPen(QColor(T["line2"]), 2))
            p.drawEllipse(r)
            p.setPen(QPen(QColor(T["accent"]), 2.4, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r, -self.angle * 16, 110 * 16)
            return
        name = {"completed": "check-circle", "failed": "x-circle", "skipped": "skip",
                "cancelled": "x-circle", "queued": "clock"}.get(s, "circle")
        pm = icons.pixmap(name, status_color(s), self.width())
        p.drawPixmap(0, 0, pm)


# ------------------------------------------------------------------- inputs


class PathPicker(QWidget):
    """Line edit + browse button. mode: open_file | save_file | folder."""

    changed = Signal(str)

    def __init__(self, mode: str = "open_file", placeholder: str = "", file_filter: str = "All files (*)",
                 caption: str = "Select"):
        super().__init__()
        self.mode, self.file_filter, self.caption = mode, file_filter, caption
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.textChanged.connect(self.changed.emit)
        lay.addWidget(self.edit, 1)
        b = button("Browse…", icon_name="folder-open")
        b.clicked.connect(self.browse)
        lay.addWidget(b)

    def browse(self):
        start = self.edit.text().strip()
        if self.mode == "folder":
            path = QFileDialog.getExistingDirectory(self, self.caption, start)
        elif self.mode == "save_file":
            path, _ = QFileDialog.getSaveFileName(self, self.caption, start, self.file_filter)
        else:
            path, _ = QFileDialog.getOpenFileName(self, self.caption, start, self.file_filter)
        if path:
            self.edit.setText(path.replace("/", "\\"))

    def text(self) -> str:
        return self.edit.text().strip()

    def setText(self, t: str):
        self.edit.setText(t or "")


class Collapsible(QWidget):
    def __init__(self, title: str, subtitle: str = "", expanded: bool = False, icon_name: str | None = None):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.frame = QFrame()
        self.frame.setObjectName("Card")
        fl = QVBoxLayout(self.frame)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(0)
        self.head = QPushButton()
        self.head.setObjectName("Ghost")
        self.head.setCursor(Qt.PointingHandCursor)
        self.head.setStyleSheet("QPushButton { text-align: left; padding: 14px 16px; border-radius: 12px; }")
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(16, 10, 16, 10)
        self.chev = QLabel()
        hl.addWidget(self.chev)
        if icon_name:
            ic = QLabel()
            ic.setPixmap(icons.pixmap(icon_name, T["accent"], 18))
            hl.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.title_lbl = label(title, "H3")
        col.addWidget(self.title_lbl)
        self.sub = label(subtitle, "Faint")
        col.addWidget(self.sub)
        hl.addLayout(col, 1)
        self.summary = label("", "Muted")
        hl.addWidget(self.summary)
        self.head.setMinimumHeight(58)
        fl.addWidget(self.head)
        self.content = QWidget()
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(18, 4, 18, 18)
        self.body.setSpacing(10)
        fl.addWidget(self.content)
        outer.addWidget(self.frame)
        self.head.clicked.connect(self.toggle)
        self.set_expanded(expanded)

    def set_expanded(self, on: bool):
        self.content.setVisible(on)
        self.chev.setPixmap(icons.pixmap("chevron-down" if on else "chevron-right", T["muted"], 16))

    def toggle(self):
        self.set_expanded(not self.content.isVisible())

    def set_summary(self, text: str):
        self.summary.setText(text)


class Checklist(QWidget):
    """Searchable list of checkable items: items = [(key, title, tooltip)]."""

    changed = Signal()

    def __init__(self, items=None, height: int = 260, placeholder: str = "Search…"):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(placeholder)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        top.addWidget(self.search, 1)
        self.only_checked = QCheckBox("Selected only")
        self.only_checked.toggled.connect(lambda _: self._filter(self.search.text()))
        top.addWidget(self.only_checked)
        b_none = button("Clear", "Ghost")
        b_none.clicked.connect(lambda: self.set_checked([]))
        top.addWidget(b_none)
        lay.addLayout(top)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.NoSelection)
        self.list.setMinimumHeight(height)
        self.list.itemChanged.connect(self._changed)
        lay.addWidget(self.list)
        self.count = label("", "Faint")
        lay.addWidget(self.count)
        self._block = False
        if items:
            self.set_items(items)

    def set_items(self, items):
        self._block = True
        checked = set(self.checked())
        self.list.clear()
        for key, title, tip in items:
            it = QListWidgetItem(title)
            it.setData(Qt.UserRole, key)
            it.setToolTip(tip or "")
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if key in checked else Qt.Unchecked)
            self.list.addItem(it)
        self._block = False
        self._update_count()

    def checked(self) -> list[str]:
        out = []
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.checkState() == Qt.Checked:
                out.append(it.data(Qt.UserRole))
        return out

    def set_checked(self, keys):
        keys = set(keys or [])
        self._block = True
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setCheckState(Qt.Checked if it.data(Qt.UserRole) in keys else Qt.Unchecked)
        self._block = False
        self._update_count()
        self.changed.emit()

    def _changed(self, _it):
        if not self._block:
            self._update_count()
            self.changed.emit()

    def _update_count(self):
        self.count.setText(f"{len(self.checked())} selected of {self.list.count()}")

    def _filter(self, text: str):
        text = (text or "").lower()
        only = self.only_checked.isChecked()
        for i in range(self.list.count()):
            it = self.list.item(i)
            hay = (it.text() + " " + it.toolTip()).lower()
            hide = (text and text not in hay) or (only and it.checkState() != Qt.Checked)
            it.setHidden(bool(hide))


class ChipRow(QWidget):
    """Clickable token chips that insert text into a line edit (wraps onto several rows)."""

    def __init__(self, tokens: dict, target_getter, per_row: int = 6):
        super().__init__()
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setHorizontalSpacing(6)
        lay.setVerticalSpacing(6)
        for i, (tok, desc) in enumerate(tokens.items()):
            b = QPushButton("{" + tok + "}")
            b.setObjectName("Chip")
            b.setToolTip(desc)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, t=tok: self._insert(t, target_getter))
            lay.addWidget(b, i // per_row, i % per_row)
        lay.setColumnStretch(per_row, 1)

    @staticmethod
    def _insert(tok, target_getter):
        edit = target_getter()
        if edit is not None:
            edit.insert("{" + tok + "}")
            edit.setFocus()


class Stepper(QWidget):
    """Horizontal wizard step indicator."""

    clicked = Signal(int)

    def __init__(self, steps: list[str]):
        super().__init__()
        self.steps = steps
        self.current = 0
        self.reached = 0
        self.errors: set[int] = set()
        self.setMinimumHeight(64)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

    def set_current(self, i: int):
        self.current = i
        self.reached = max(self.reached, i)
        self.update()

    def _centers(self):
        n = len(self.steps)
        w = self.width()
        margin = 60
        return [margin + (w - 2 * margin) * i / max(1, n - 1) for i in range(n)]

    def mousePressEvent(self, e):
        xs = self._centers()
        for i, x in enumerate(xs):
            if abs(e.position().x() - x) < 50 and i <= self.reached:
                self.clicked.emit(i)
                return

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        xs = self._centers()
        y = 22
        for i in range(len(xs) - 1):
            done = i < self.reached
            p.setPen(QPen(QColor(T["accent"] if done else T["line2"]), 2))
            p.drawLine(QPointF(xs[i] + 16, y), QPointF(xs[i + 1] - 16, y))
        f = QFont(self.font())
        for i, (x, name) in enumerate(zip(xs, self.steps)):
            r = QRectF(x - 14, y - 14, 28, 28)
            if i == self.current:
                p.setPen(QPen(QColor(T["accent"]), 2))
                p.setBrush(QColor(T["accent"]))
            elif i < self.reached or (i <= self.reached and i != self.current):
                p.setPen(QPen(QColor(T["accent"]), 2))
                p.setBrush(QColor(T["accent_soft"]) if "rgba" not in T["accent_soft"] else QColor(T["panel2"]))
            else:
                p.setPen(QPen(QColor(T["line2"]), 2))
                p.setBrush(QColor(T["panel"]))
            if i in self.errors:
                p.setPen(QPen(QColor(T["err"]), 2))
            p.drawEllipse(r)
            f.setBold(True)
            f.setPointSizeF(9)
            p.setFont(f)
            if i < self.current and i not in self.errors:
                p.drawPixmap(int(x - 8), int(y - 8), icons.pixmap("check", T["accent"], 16))
            else:
                p.setPen(QColor("#ffffff" if i == self.current else (T["muted"])))
                p.drawText(r, Qt.AlignCenter, str(i + 1))
            f.setBold(i == self.current)
            f.setPointSizeF(9)
            p.setFont(f)
            p.setPen(QColor(T["text"] if i <= self.reached else T["faint"]))
            p.drawText(QRectF(x - 60, y + 18, 120, 20), Qt.AlignHCenter | Qt.AlignTop, name)


def scroll_wrap(widget: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sa.setWidget(widget)
    return sa


def form_grid() -> QGridLayout:
    g = QGridLayout()
    g.setHorizontalSpacing(14)
    g.setVerticalSpacing(10)
    g.setColumnStretch(1, 1)
    return g


def form_row(grid: QGridLayout, row: int, caption: str, widget, hint: str = "", col: int = 0):
    lb = label(caption)
    lb.setMinimumWidth(150)
    grid.addWidget(lb, row, col * 2, Qt.AlignTop | Qt.AlignLeft)
    if isinstance(widget, QWidget):
        if hint:
            box = QWidget()
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(3)
            v.addWidget(widget)
            v.addWidget(label(hint, "Faint", wrap=True))
            grid.addWidget(box, row, col * 2 + 1)
        else:
            grid.addWidget(widget, row, col * 2 + 1)
    else:
        grid.addLayout(widget, row, col * 2 + 1)
    return lb
