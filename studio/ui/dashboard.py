"""Jobs page: job list, live progress, logs and results."""
from __future__ import annotations

import csv
import datetime as _dt
import os
import subprocess
import time

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPlainTextEdit, QProgressBar, QSizePolicy, QSplitter, QStackedWidget, QTableWidget,
                               QTableWidgetItem, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from studio import core, jobs

from . import icons
from .theme import T
from .widgets import (Card, Pill, Sparkline, StatTile, StatusIcon, button, label, tool_button)

ROW_H = 50
TERMINAL = {"completed", "completed_with_errors", "failed", "cancelled", "interrupted"}
STATUS_TEXT = {
    "created": "Created", "starting": "Starting", "queued": "Queued", "running": "Running",
    "completed": "Completed", "completed_with_errors": "Completed with errors", "failed": "Failed",
    "cancelled": "Cancelled", "interrupted": "Interrupted", "pending": "Pending", "skipped": "Skipped",
    "unknown": "Unknown",
}


# --------------------------------------------------------------------- maths
def _ts(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        return _dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def step_fraction(st: dict, live: dict | None = None) -> float:
    s = st.get("status")
    if s in ("completed", "failed", "skipped", "cancelled"):
        return 1.0
    if s != "running":
        return 0.0
    pr = st.get("progress")
    if pr and pr.get("total"):
        return min(1.0, pr.get("done", 0) / pr["total"])
    if live:
        fm = live.get("foreman") or {}
        if st.get("tool") == "psort":
            exp = st.get("expected_events")
            if exp:
                return min(0.99, (fm.get("consumed_events") or 0) / exp)
        if st.get("id") == "extract":
            t = live.get("tasks") or {}
            total = t.get("total") or 0
            done = total - (t.get("queued") or 0) - (t.get("processing") or 0) - (t.get("merging") or 0)
            f_tasks = max(0.0, done / total) if total else 0.0
            exp = st.get("expected_sources")
            if exp:
                f_src = min(1.0, (fm.get("sources") or 0) / exp)
                return min(0.98, 0.5 * f_src + 0.5 * f_tasks)
            return min(0.95, 0.03 + 0.9 * f_tasks)
    return 0.03


def job_progress(state: dict, live: dict | None = None) -> float:
    total = done = 0.0
    cur = state.get("current") or {}
    for ei, ev in enumerate(state.get("evidence") or []):
        for si, st in enumerate(ev.get("steps") or []):
            w = float(st.get("weight") or 2)
            is_cur = cur.get("evidence") == ei and cur.get("step") == si
            total += w
            done += w * step_fraction(st, live if is_cur else None)
    if not total:
        return 0.0
    return done / total


def _tree_rss(pid) -> int:
    """Resident memory of a process and its children (plaso workers)."""
    if not pid:
        return 0
    try:
        import psutil
        p = psutil.Process(int(pid))
        total = 0
        for q in [p] + p.children(recursive=True):
            try:
                total += q.memory_info().rss
            except psutil.Error:
                pass
        return total
    except Exception:
        return 0


def current_step(state: dict):
    cur = state.get("current")
    evs = state.get("evidence") or []
    if not cur:
        return None, None
    try:
        ev = evs[cur["evidence"]]
        return ev, ev["steps"][cur["step"]]
    except (IndexError, KeyError, TypeError):
        return None, None


def elapsed_of(state: dict) -> float | None:
    t0 = _ts(state.get("started"))
    if not t0:
        return None
    t1 = _ts(state.get("finished")) or time.time()
    return max(0.0, t1 - t0)


# ------------------------------------------------------------------- widgets
class JobItem(QFrame):
    def __init__(self, job_dir: str):
        super().__init__()
        self.job_dir = job_dir
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(5)
        top = QHBoxLayout()
        self.title = label("", "H3")
        top.addWidget(self.title, 1)
        self.pill = Pill("", "pending")
        top.addWidget(self.pill)
        lay.addLayout(top)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.sub = label("", "Faint")
        self.sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self.sub)
        self.bar = QProgressBar()
        self.bar.setObjectName("Thin")
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)

    def set_selected(self, on: bool):
        self.setProperty("selected", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def update_from(self, state: dict):
        spec = state.get("spec") or {}
        case = (spec.get("case") or {}).get("case_id") or os.path.basename(self.job_dir)
        status = state.get("effective_status", "unknown")
        self.title.setText(case)
        n = len(spec.get("evidence") or [])
        created = (spec.get("created") or "")[:16].replace("T", " ")
        self.sub.setText(f"{n} evidence  •  {spec.get('profile_name') or ''}  •  {created} UTC")
        self.pill.set(STATUS_TEXT.get(status, status), status)
        frac = 1.0 if status in ("completed", "completed_with_errors") else job_progress(state)
        self.bar.setValue(int(frac * 1000))
        self.bar.setVisible(status not in ("created",))


class StepRow(QWidget):
    def __init__(self, st: dict):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(10)
        self.icon = StatusIcon(st.get("status", "pending"))
        lay.addWidget(self.icon, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.title = label(st.get("title", ""))
        col.addWidget(self.title)
        self.msg = label("", "Faint")
        self.msg.setMinimumWidth(10)
        self.msg.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        col.addWidget(self.msg)
        lay.addLayout(col, 1)
        self.dur = label("", "Faint")
        lay.addWidget(self.dur, 0, Qt.AlignTop)

    def update_from(self, st: dict, frac: float | None = None):
        s = st.get("status", "pending")
        self.icon.set(s)
        msg = st.get("message") or st.get("skip_reason") or ""
        if s == "running":
            msg = (f"{frac * 100:.0f}%  " if frac else "") + (st.get("last_output") or "")[:140]
        self.msg.setToolTip(msg)
        self.msg.setText(" ".join(msg.split()))
        self.msg.setVisible(bool(msg))
        if st.get("duration") is not None:
            self.dur.setText(core.human_duration(st["duration"]))
        elif s == "running" and st.get("started"):
            self.dur.setText(core.human_duration(time.time() - (_ts(st["started"]) or time.time())))
        else:
            self.dur.setText("")
        f = self.title.font()
        f.setBold(s == "running")
        self.title.setFont(f)


def _set_text_keep_scroll(edit: QPlainTextEdit, text: str):
    if edit.toPlainText() == text:
        return
    sb = edit.verticalScrollBar()
    at_bottom = sb.value() >= sb.maximum() - 4
    pos = sb.value()
    edit.setPlainText(text)
    sb.setValue(sb.maximum() if at_bottom else pos)


# -------------------------------------------------------------------- detail
class JobDetail(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.job_dir: str | None = None
        self.state: dict = {}
        self.step_rows: list[StepRow] = []
        self.selected_ev = 0
        self.selected_step: int | None = None
        self._plan_key = None
        self._results_key = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        tl = QHBoxLayout()
        self.title = label("", "H1")
        tl.addWidget(self.title)
        self.pill = Pill("", "pending")
        tl.addWidget(self.pill, 0, Qt.AlignVCenter)
        tl.addStretch(1)
        col.addLayout(tl)
        self.path_lbl = label("", "Faint", selectable=True)
        col.addWidget(self.path_lbl)
        head.addLayout(col, 1)
        self.b_folder = button("Open folder", None, "folder-open")
        self.b_folder.clicked.connect(lambda: self.job_dir and core.open_path(self.job_dir))
        head.addWidget(self.b_folder, 0, Qt.AlignTop)
        self.b_report = button("Report", None, "report")
        self.b_report.clicked.connect(self.open_report)
        head.addWidget(self.b_report, 0, Qt.AlignTop)
        self.b_cancel = button("Cancel", "Danger", "stop")
        self.b_cancel.clicked.connect(self.cancel)
        head.addWidget(self.b_cancel, 0, Qt.AlignTop)
        self.b_more = button("", "Ghost", "list", "More actions")
        menu = QMenu(self.b_more)
        menu.addAction("Run again (new folder, same settings)", self.run_again)
        menu.addAction("Copy folder path", lambda: self._copy(self.job_dir or ""))
        menu.addSeparator()
        menu.addAction("Remove from list", self.remove_from_list)
        menu.addAction("Delete job folder…", self.delete_job)
        self.b_more.setMenu(menu)
        head.addWidget(self.b_more, 0, Qt.AlignTop)
        lay.addLayout(head)

        # overall progress
        pc = Card(margins=16, spacing=8)
        row = QHBoxLayout()
        self.phase = label("", "H3")
        row.addWidget(self.phase, 1)
        self.pct = label("", "H2")
        row.addWidget(self.pct)
        pc.add(row)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        pc.add(self.bar)
        row = QHBoxLayout()
        self.prog_sub = label("", "Muted")
        row.addWidget(self.prog_sub, 1)
        self.elapsed_lbl = label("", "Muted")
        row.addWidget(self.elapsed_lbl)
        pc.add(row)
        lay.addWidget(pc)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        # steps column
        sc = Card("Steps", "", "list", margins=14, spacing=8)
        self.ev_combo = QComboBox()
        self.ev_combo.currentIndexChanged.connect(self._ev_changed)
        sc.add(self.ev_combo)
        self.steps = QListWidget()
        self.steps.setObjectName("JobList")
        self.steps.setSelectionMode(QAbstractItemView.SingleSelection)
        self.steps.currentRowChanged.connect(self._step_selected)
        sc.add(self.steps)
        sc.setMinimumWidth(270)
        sc.setMaximumWidth(380)
        split.addWidget(sc)

        # tabs
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_live(), icons.icon("activity", T["muted"], 16), "Live")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setObjectName("Mono")
        self.log.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.tabs.addTab(self._wrap(self.log), icons.icon("list", T["muted"], 16), "Activity")
        self.tabs.addTab(self._build_console(), icons.icon("terminal", T["muted"], 16), "Console")
        self.tabs.addTab(self._build_results(), icons.icon("timeline", T["muted"], 16), "Results")
        self.problems = QPlainTextEdit()
        self.problems.setReadOnly(True)
        self.problems.setObjectName("Mono")
        self.tabs.addTab(self._wrap(self.problems), icons.icon("alert", T["muted"], 16), "Problems")
        split.addWidget(self.tabs)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([300, 900])
        lay.addWidget(split, 1)

    @staticmethod
    def _wrap(w):
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(10, 10, 10, 10)
        v.addWidget(w)
        return box

    @staticmethod
    def _copy(text):
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(text)

    # ------------------------------------------------------------ live tab
    def _build_live(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)
        row = QHBoxLayout()
        self.live_title = label("", "H3")
        row.addWidget(self.live_title, 1)
        self.live_pct = label("", "Muted")
        row.addWidget(self.live_pct)
        v.addLayout(row)
        self.step_bar = QProgressBar()
        self.step_bar.setObjectName("Thin")
        self.step_bar.setRange(0, 1000)
        self.step_bar.setTextVisible(False)
        v.addWidget(self.step_bar)
        grid = QGridLayout()
        grid.setSpacing(8)
        self.tiles = {
            "elapsed": StatTile("Step time", "-", "", "clock"),
            "events": StatTile("Events", "-", "", "layers"),
            "rate": StatTile("Rate", "-", "events/s", "zap"),
            "sources": StatTile("Files", "-", "", "file"),
            "tasks": StatTile("Tasks", "-", "", "list"),
            "memory": StatTile("Memory", "-", "", "cpu"),
            "workers": StatTile("Workers", "-", "", "cpu"),
            "warnings": StatTile("Warnings", "-", "", "alert"),
        }
        for i, t in enumerate(self.tiles.values()):
            grid.addWidget(t, i // 4, i % 4)
        v.addLayout(grid)
        self.spark = Sparkline("Events per second")
        v.addWidget(self.spark)
        self.workers = QTableWidget(0, 7)
        self.workers.setHorizontalHeaderLabels(["Process", "PID", "Status", "Events", "Files", "Memory",
                                                "Current item"])
        self.workers.horizontalHeader().setSectionResizeMode(6, QHeaderView.Stretch)
        self.workers.verticalHeader().setVisible(False)
        self.workers.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.workers.setSelectionMode(QAbstractItemView.NoSelection)
        self.workers.setMinimumHeight(150)
        v.addWidget(self.workers, 1)
        self.live_hint = label("", "Info", wrap=True)
        v.addWidget(self.live_hint)
        return w

    def _build_console(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 10, 10, 10)
        row = QHBoxLayout()
        self.console_title = label("", "H3")
        row.addWidget(self.console_title, 1)
        b = button("Copy command", "Ghost", "copy")
        b.clicked.connect(lambda: self._copy(self.cmd.toPlainText()))
        row.addWidget(b)
        b = button("Open log", "Ghost", "external")
        b.clicked.connect(self.open_step_log)
        row.addWidget(b)
        v.addLayout(row)
        self.cmd = QPlainTextEdit()
        self.cmd.setReadOnly(True)
        self.cmd.setObjectName("Mono")
        self.cmd.setFixedHeight(64)
        v.addWidget(self.cmd)
        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setObjectName("Mono")
        self.console.setLineWrapMode(QPlainTextEdit.NoWrap)
        v.addWidget(self.console, 1)
        return w

    def _build_results(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(8)
        self.results = QTreeWidget()
        self.results.setHeaderLabels(["Output", "Size", "Location"])
        self.results.setColumnWidth(0, 360)
        self.results.setColumnWidth(1, 90)
        self.results.itemDoubleClicked.connect(lambda it, _c: self._open_result(it))
        self.results.currentItemChanged.connect(lambda cur, _p: self._preview(cur))
        v.addWidget(self.results, 2)
        row = QHBoxLayout()
        b = button("Open", None, "external")
        b.clicked.connect(lambda: self._open_result(self.results.currentItem()))
        row.addWidget(b)
        self.b_te = button("Timeline Explorer", None, "timeline")
        self.b_te.clicked.connect(lambda: self._open_result(self.results.currentItem(), te=True))
        row.addWidget(self.b_te)
        b = button("Show in folder", "Ghost", "folder-open")
        b.clicked.connect(self._show_in_folder)
        row.addWidget(b)
        row.addStretch(1)
        self.preview_lbl = label("", "Faint")
        row.addWidget(self.preview_lbl)
        v.addLayout(row)
        self.preview = QTableWidget(0, 0)
        self.preview.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.preview.verticalHeader().setVisible(False)
        self.preview.setMinimumHeight(160)
        v.addWidget(self.preview, 3)
        return w

    # ------------------------------------------------------------- loading
    def show_job(self, job_dir: str):
        if job_dir != self.job_dir:
            self.job_dir = job_dir
            self._plan_key = None
            self._results_key = None
            self.selected_ev = 0
            self.selected_step = None
            self.console.clear()
            self.log.clear()
            self.preview.clear()
            self.preview.setRowCount(0)
            self.preview.setColumnCount(0)
        self.refresh()

    def _ev_changed(self, i):
        if i >= 0:
            self.selected_ev = i
            self.selected_step = None
            self._plan_key = None
            self.refresh()

    def _step_selected(self, row):
        if row >= 0 and self.steps.hasFocus():
            self.selected_step = row
            self.tabs.setCurrentIndex(2)
            self.refresh()

    def refresh(self):
        if not self.job_dir:
            return
        state = jobs.job_status(self.job_dir)
        self.state = state
        spec = state.get("spec") or {}
        status = state.get("effective_status", "unknown")
        case = spec.get("case") or {}
        self.title.setText(f"{case.get('case_id') or os.path.basename(self.job_dir)}")
        self.pill.set(STATUS_TEXT.get(status, status), status)
        self.path_lbl.setText(self.job_dir)
        active = jobs.is_active(status) or status == "created"
        self.b_cancel.setVisible(active)
        self.b_report.setEnabled(os.path.isfile(os.path.join(self.job_dir, "index.html")))
        evs = state.get("evidence") or []

        # live status of the running step
        cur_ev, cur_st = current_step(state)
        live = jobs.read_step_status(cur_st) if cur_st and cur_st.get("status") == "running" else None
        frac = 1.0 if status in ("completed", "completed_with_errors") else job_progress(state, live)
        self.bar.setValue(int(frac * 1000))
        self.pct.setText(f"{frac * 100:.0f}%")
        el = elapsed_of(state)
        self.elapsed_lbl.setText(f"Elapsed {core.human_duration(el)}" if el else "")
        if status == "queued":
            self.phase.setText("Waiting for another job to finish")
            w = state.get("waiting_for")
            self.prog_sub.setText(f"Queued behind {w}" if w else "Starts automatically when the machine is free.")
        elif status in ("starting", "created"):
            self.phase.setText("Starting runner…")
            self.prog_sub.setText("Preparing the job")
        elif cur_st and status == "running":
            n_done = sum(1 for e in evs for s in e["steps"] if s["status"] not in ("pending", "running"))
            n_all = sum(len(e["steps"]) for e in evs)
            self.phase.setText(f"{cur_st['title']}")
            self.prog_sub.setText(f"Evidence {cur_ev['index']} of {len(evs)}: {cur_ev['name']}   •   "
                                  f"{n_done} of {n_all} steps done")
        else:
            self.phase.setText(STATUS_TEXT.get(status, status))
            counts = {}
            for e in evs:
                for s in e["steps"]:
                    counts[s["status"]] = counts.get(s["status"], 0) + 1
            bits = [f"{v} {STATUS_TEXT.get(k, k).lower()}" for k, v in counts.items()]
            if status == "interrupted":
                bits.insert(0, "The runner stopped unexpectedly (machine restart or crash). Use More > Run again")
            self.prog_sub.setText("   •   ".join(bits))

        # evidence selector + step list
        names = [f"{e['index']}. {e['name']}  ({STATUS_TEXT.get(e['status'], e['status'])})" for e in evs]
        if [self.ev_combo.itemText(i) for i in range(self.ev_combo.count())] != names:
            self.ev_combo.blockSignals(True)
            self.ev_combo.clear()
            self.ev_combo.addItems(names)
            if cur_ev is not None and self.selected_step is None:
                self.selected_ev = cur_ev["index"] - 1
            self.ev_combo.setCurrentIndex(min(self.selected_ev, max(0, len(names) - 1)))
            self.ev_combo.blockSignals(False)
        self.ev_combo.setVisible(len(evs) > 1)
        ev = evs[self.selected_ev] if 0 <= self.selected_ev < len(evs) else None
        key = (self.job_dir, self.selected_ev, tuple(s["id"] for s in ev["steps"]) if ev else ())
        if key != self._plan_key:
            self._plan_key = key
            self.steps.clear()
            self.step_rows = []
            for st in (ev["steps"] if ev else []):
                it = QListWidgetItem()
                row = StepRow(st)
                it.setSizeHint(QSize(0, ROW_H))
                self.steps.addItem(it)
                self.steps.setItemWidget(it, row)
                self.step_rows.append(row)
        if ev:
            for i, (row, st) in enumerate(zip(self.step_rows, ev["steps"])):
                is_cur = st is cur_st
                row.update_from(st, step_fraction(st, live if is_cur else None) if st["status"] == "running" else None)

        # which step do the console / live tabs show?
        focus_st = None
        if ev:
            if self.selected_step is not None and self.selected_step < len(ev["steps"]):
                focus_st = ev["steps"][self.selected_step]
            elif cur_st is not None and cur_ev is ev:
                focus_st = cur_st
            else:
                # finished: show the extraction statistics, the most informative step
                ext = [s for s in ev["steps"] if s.get("id") == "extract" and s.get("status_file")
                       and s.get("status") != "pending"]
                done = [s for s in ev["steps"] if s.get("status") != "pending"]
                focus_st = ext[0] if ext else (done[-1] if done else (ev["steps"][0] if ev["steps"] else None))
        self._update_live(focus_st, live if focus_st is cur_st else jobs.read_step_status(focus_st or {}), ev)
        self._update_console(focus_st)
        _set_text_keep_scroll(self.log, "\n".join(core.tail_lines(os.path.join(self.job_dir, "runner.log"),
                                                                   200000)))
        self._update_problems(state)
        self._update_results(state)

    def _update_live(self, st, live, ev):
        if not st:
            self.live_title.setText("No step selected")
            return
        running = st.get("status") == "running"
        frac = step_fraction(st, live)
        self.live_title.setText(f"{st['title']}  -  {STATUS_TEXT.get(st['status'], st['status'])}")
        self.step_bar.setValue(int(frac * 1000))
        self.live_pct.setText(f"{frac * 100:.0f}%" if running else (st.get("message") or "")[:80])
        hint = ""
        t = self.tiles
        started = _ts(st.get("started"))
        if st.get("duration") is not None:
            t["elapsed"].set(core.human_duration(st["duration"]), "finished")
        elif started:
            t["elapsed"].set(core.human_duration(time.time() - started), "running" if running else "")
        else:
            t["elapsed"].set("-", "")
        pr = st.get("progress")
        hist = jobs.read_step_history(st) if st.get("status_file") else []
        if live:
            fm = live.get("foreman") or {}
            workers = live.get("workers") or []
            is_psort = st.get("tool") == "psort"
            if is_psort:
                exp = st.get("expected_events")
                t["events"].set(core.human_count(fm.get("consumed_events")),
                                f"of {core.human_count(exp)}" if exp else "processed")
            else:
                t["events"].set(core.human_count(fm.get("events")),
                                f"{core.human_count(fm.get('event_data'))} event data")
            key = "ce" if is_psort else "ev"
            rates = []
            for a, b in zip(hist, hist[1:]):
                dt = (b.get("ts") or 0) - (a.get("ts") or 0)
                if dt > 0:
                    rates.append(max(0.0, ((b.get(key) or 0) - (a.get(key) or 0)) / dt))
            self.spark.set_values(rates)
            t["rate"].set(core.human_count(sum(rates[-5:]) / max(1, len(rates[-5:]))) if rates else "-", "events/s")
            exp_src = st.get("expected_sources")
            t["sources"].set(core.human_count(fm.get("sources")),
                             f"of ~{core.human_count(exp_src)} files" if exp_src else "path specs found")
            tasks = live.get("tasks") or {}
            if tasks:
                t["tasks"].set(core.human_count(tasks.get("total")),
                               f"{tasks.get('queued', 0)} queued, {tasks.get('processing', 0)} active, "
                               f"{tasks.get('merging', 0)} merging")
            else:
                t["tasks"].set("-", "")
            mem = sum(w.get("mem") or 0 for w in workers) + (fm.get("mem") or 0)
            if not mem:
                mem = _tree_rss(st.get("pid"))
            t["memory"].set(core.human_bytes(mem) if mem else "-", "all plaso processes" if mem else "not reported")
            t["workers"].set(str(len(workers)), "")
            t["warnings"].set(core.human_count(live.get("errors") or 0), "path specs with errors")
            self.workers.setRowCount(len(workers) + (1 if fm else 0))
            rows = ([("foreman", fm)] if fm else []) + [(w.get("id") or "worker", w) for w in workers]
            for r, (name, p) in enumerate(rows):
                vals = [name, str(p.get("pid") or ""), p.get("status") or "",
                        core.human_count(p.get("consumed_events") if is_psort else p.get("events")),
                        core.human_count(p.get("sources") or p.get("consumed_sources")),
                        core.human_bytes(p.get("mem")) if p.get("mem") else "-", p.get("file") or ""]
                for c, val in enumerate(vals):
                    it = self.workers.item(r, c)
                    if it is None:
                        self.workers.setItem(r, c, QTableWidgetItem(val))
                    elif it.text() != val:
                        it.setText(val)
            if not workers and st.get("id") == "extract":
                hint = "plaso is preprocessing the source (detecting OS, users, time zone). Workers appear shortly."
        else:
            for k in ("events", "rate", "sources", "tasks", "memory", "workers", "warnings"):
                t[k].set("-", "")
            self.workers.setRowCount(0)
            if pr and pr.get("total"):
                t["events"].set(core.human_bytes(pr.get("done")), f"of {core.human_bytes(pr['total'])}")
                self.spark.set_values([])
            elif hist:
                key = "ce" if st.get("tool") == "psort" else "ev"
                rates = []
                for a, b in zip(hist, hist[1:]):
                    dt = (b.get("ts") or 0) - (a.get("ts") or 0)
                    if dt > 0:
                        rates.append(max(0.0, ((b.get(key) or 0) - (a.get(key) or 0)) / dt))
                self.spark.set_values(rates)
                last = hist[-1]
                t["events"].set(core.human_count(last.get(key)), "")
                if rates:
                    t["rate"].set(core.human_count(sum(rates) / len(rates)), "average events/s")
                t["sources"].set(core.human_count(last.get("src")), "")
            else:
                self.spark.set_values([])
            if running and st.get("id") == "extract":
                hint = "Starting log2timeline - loading parsers and scanning the source. This takes ~20-40 s."
            elif running and st.get("kind") in ("pinfo", "exe", "internal"):
                hint = "Working… see the Console tab for output."
        if running and (self.state.get("effective_status") == "running") and st.get("last_output"):
            hint = hint or ""
        self.live_hint.setText(hint)
        self.live_hint.setVisible(bool(hint))

    def _update_console(self, st):
        if not st:
            return
        self.console_title.setText(st.get("title", ""))
        self.cmd.setPlainText(st.get("display") or "(built-in step)")
        path = st.get("console")
        if not path:
            ev = (self.state.get("evidence") or [None])[self.selected_ev] if self.state.get("evidence") else None
            if ev:
                cand = os.path.join(ev["paths"]["logs"], f"{st['id']}.console.txt")
                path = cand if os.path.isfile(cand) else None
        text = "\n".join(core.tail_lines(path, 200000)) if path else ""
        if not text and st.get("status") == "pending":
            text = "Not started yet."
        _set_text_keep_scroll(self.console, text)

    def open_step_log(self):
        evs = self.state.get("evidence") or []
        if 0 <= self.selected_ev < len(evs):
            core.open_path(evs[self.selected_ev]["paths"]["logs"])

    def _update_problems(self, state):
        lines = []
        for e in state.get("evidence") or []:
            for s in e["steps"]:
                if s["status"] == "failed":
                    lines.append(f"[FAILED] {e['name']} / {s['title']}: {s.get('message', '')}")
                elif s["status"] == "skipped":
                    lines.append(f"[SKIPPED] {e['name']} / {s['title']}: {s.get('message', '')}")
        for m in state.get("messages") or []:
            lines.append(f"{m.get('ts', '')} [{m.get('level')}] {m.get('text')}")
        n = sum(1 for ln in lines if ln.startswith("[FAILED]") or "[ERROR]" in ln)
        self.tabs.setTabText(4, f"Problems ({len(lines)})" if lines else "Problems")
        self.tabs.setTabIcon(4, icons.icon("alert", T["err"] if n else T["muted"], 16))
        _set_text_keep_scroll(self.problems, "\n".join(lines) if lines else "No problems reported.")

    # ------------------------------------------------------------- results
    def _update_results(self, state):
        evs = state.get("evidence") or []
        key = tuple((e["index"], tuple((s["id"], s["status"]) for s in e["steps"])) for e in evs)
        if key == self._results_key:
            return
        self._results_key = key
        self.results.clear()
        for e in evs:
            top = QTreeWidgetItem([f"{e['index']}. {e['name']}", "", e.get("dir", "")])
            top.setIcon(0, icons.icon("disk", T["accent"], 16))
            top.setData(0, Qt.UserRole, e.get("dir"))
            self.results.addTopLevelItem(top)
            seen = set()
            for s in e["steps"]:
                if s["status"] != "completed":
                    continue
                for o in s.get("outputs") or []:
                    if o in seen or not os.path.exists(o):
                        continue
                    seen.add(o)
                    if os.path.isdir(o):
                        size = "folder"
                        ic = "folder"
                    else:
                        size = core.human_bytes(os.path.getsize(o))
                        ic = "report" if o.endswith((".html", ".txt", ".json")) else (
                            "database" if o.endswith(".plaso") else "timeline")
                    it = QTreeWidgetItem([os.path.basename(o), size, os.path.dirname(o)])
                    it.setIcon(0, icons.icon(ic, T["muted"], 16))
                    it.setToolTip(0, s["title"])
                    it.setData(0, Qt.UserRole, o)
                    top.addChild(it)
            top.setExpanded(True)
        self.results.resizeColumnToContents(1)
        te = self.ctx.settings.get("timeline_explorer_path") or ""
        self.b_te.setVisible(bool(te and os.path.isfile(te)))

    def _open_result(self, it, te=False):
        if not it:
            return
        path = it.data(0, Qt.UserRole)
        if not path:
            return
        exe = self.ctx.settings.get("timeline_explorer_path") or ""
        if te and exe and os.path.isfile(exe) and path.lower().endswith((".csv", ".xlsx")):
            subprocess.Popen([exe, path], creationflags=core.CREATE_NO_WINDOW)
            return
        core.open_path(path)

    def _show_in_folder(self):
        it = self.results.currentItem()
        path = it.data(0, Qt.UserRole) if it else self.job_dir
        if path and os.path.isfile(path) and core.IS_WINDOWS:
            subprocess.Popen(["explorer", "/select,", path])
        elif path:
            core.open_path(path if os.path.isdir(path) else os.path.dirname(path))

    def _preview(self, it):
        self.preview.clear()
        self.preview.setRowCount(0)
        self.preview.setColumnCount(0)
        self.preview_lbl.setText("")
        if not it:
            return
        path = it.data(0, Qt.UserRole) or ""
        if not (os.path.isfile(path) and path.lower().endswith((".csv", ".txt", ".jsonl", ".tln"))):
            return
        rows = []
        try:
            with open(path, encoding="utf-8", errors="replace", newline="") as f:
                if path.lower().endswith(".csv"):
                    for i, r in enumerate(csv.reader(f)):
                        rows.append(r)
                        if i >= 300:
                            break
                else:
                    for i, line in enumerate(f):
                        rows.append([line.rstrip("\n")])
                        if i >= 300:
                            break
        except OSError as exc:
            self.preview_lbl.setText(str(exc))
            return
        if not rows:
            self.preview_lbl.setText("Empty file")
            return
        header = rows[0] if path.lower().endswith(".csv") else ["line"]
        body = rows[1:] if path.lower().endswith(".csv") else rows
        self.preview.setColumnCount(len(header))
        self.preview.setHorizontalHeaderLabels(header)
        self.preview.setRowCount(len(body))
        for r, vals in enumerate(body):
            for c, val in enumerate(vals[:len(header)]):
                self.preview.setItem(r, c, QTableWidgetItem(val[:500]))
        self.preview.resizeColumnsToContents()
        for c in range(self.preview.columnCount()):
            self.preview.setColumnWidth(c, min(self.preview.columnWidth(c), 420))
        self.preview_lbl.setText(f"Preview: first {len(body)} rows of {os.path.basename(path)}")

    # ------------------------------------------------------------- actions
    def open_report(self):
        idx = os.path.join(self.job_dir or "", "index.html")
        if os.path.isfile(idx):
            core.open_path(idx)

    def cancel(self):
        if not self.job_dir:
            return
        if QMessageBox.question(self, "Cancel job", "Stop this job? The running plaso process is terminated; "
                                "finished outputs are kept.") != QMessageBox.Yes:
            return
        st = jobs.job_status(self.job_dir)
        if st.get("effective_status") == "created":
            core.write_json_atomic(os.path.join(self.job_dir, "state.json"),
                                   {"status": "cancelled", "evidence": [], "finished": core.utc_now_iso()})
        else:
            jobs.request_cancel(self.job_dir)
        self.refresh()

    def run_again(self):
        spec = (self.state or {}).get("spec") or {}
        if not spec:
            return
        settings = dict(self.ctx.settings)
        settings["naming"] = spec.get("naming") or settings.get("naming")
        settings["output_root"] = self._output_root_of(spec) or settings.get("output_root")
        needs_secret = any(e.get("has_credentials") for e in spec.get("evidence", []))
        msg = "Start a new run with the same evidence and settings?"
        if needs_secret:
            msg += ("\n\nNote: volume credentials, API keys and passwords are never stored, so encrypted "
                    "volumes and authenticated uploads will need a fresh run from New Run.")
        if QMessageBox.question(self, "Run again", msg) != QMessageBox.Yes:
            return
        opts = {"extraction": spec["extraction"], "postprocess": spec["postprocess"], "extras": spec["extras"]}
        if spec.get("mode"):
            opts["mode"] = spec["mode"]
        try:
            job_dir = jobs.create_job(case=spec.get("case") or {}, evidence=spec.get("evidence") or [],
                                      opts=opts, profile_id=spec.get("profile_id", ""),
                                      profile_name=spec.get("profile_name", ""), settings=settings)
            jobs.launch_runner(job_dir, {})
        except Exception as exc:
            QMessageBox.critical(self, "Could not start", str(exc))
            return
        self.ctx.jobs_changed.emit()
        self.ctx.open_job.emit(job_dir)

    def _output_root_of(self, spec):
        """Walk up from the job folder as many levels as the run-folder template has parts."""
        tpl = (spec.get("naming") or {}).get("job_folder") or "{case}_{datetime}"
        depth = len([p for p in tpl.replace("/", "\\").split("\\") if p])
        root = self.job_dir
        for _ in range(depth):
            root = os.path.dirname(root)
        return root

    def remove_from_list(self):
        if not self.job_dir:
            return
        if jobs.is_active(self.state.get("effective_status", "")):
            QMessageBox.information(self, "Job running", "Cancel the job first.")
            return
        core.unregister_job(self.job_dir)
        self.job_dir = None
        self.ctx.jobs_changed.emit()

    def delete_job(self):
        if not self.job_dir:
            return
        if jobs.is_active(self.state.get("effective_status", "")):
            QMessageBox.information(self, "Job running", "Cancel the job first.")
            return
        r = QMessageBox.warning(
            self, "Delete job folder",
            f"Permanently delete this folder and everything in it?\n\n{self.job_dir}\n\n"
            "This removes the .plaso storage, timelines and reports and cannot be undone. "
            "The evidence itself is not touched.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        jobs.delete_job_files(self.job_dir)
        self.job_dir = None
        self.ctx.jobs_changed.emit()


# ---------------------------------------------------------------------- page
class JobsPage(QWidget):
    job_finished = Signal(str, str)  # job_dir, status
    active_count = Signal(int)

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.items: dict[str, tuple[QListWidgetItem, JobItem]] = {}
        self.last_status: dict[str, str] = {}
        self.current: str | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(18)

        left = QVBoxLayout()
        left.setSpacing(10)
        row = QHBoxLayout()
        row.addWidget(label("Jobs", "H1"), 1)
        b = tool_button("refresh", "Refresh")
        b.clicked.connect(self.refresh_list)
        row.addWidget(b)
        left.addLayout(row)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by case, evidence or status…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        left.addWidget(self.search)
        self.list = QListWidget()
        self.list.setObjectName("JobList")
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self._selected)
        left.addWidget(self.list, 1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(290)
        lay.addWidget(lw)

        self.stack = QStackedWidget()
        empty = QWidget()
        ev = QVBoxLayout(empty)
        ev.addStretch(1)
        ic = label()
        ic.setPixmap(icons.pixmap("timeline", T["faint"], 48))
        ic.setAlignment(Qt.AlignCenter)
        ev.addWidget(ic)
        t = label("No job selected", "H2")
        t.setAlignment(Qt.AlignCenter)
        ev.addWidget(t)
        s = label("Start a new run, or pick a job on the left to watch its progress and open its results.",
                  "Muted", wrap=True)
        s.setAlignment(Qt.AlignCenter)
        ev.addWidget(s)
        b = button("New run", "Primary", "plus")
        b.clicked.connect(lambda: ctx.navigate.emit("new"))
        ev.addWidget(b, 0, Qt.AlignCenter)
        ev.addStretch(2)
        self.stack.addWidget(empty)
        self.detail = JobDetail(ctx)
        self.stack.addWidget(self.detail)
        lay.addWidget(self.stack, 1)

        ctx.jobs_changed.connect(self.refresh_list)
        ctx.open_job.connect(self.select_job)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self._n = 0
        self.refresh_list()

    def _filter(self, text):
        text = text.lower()
        for d, (it, w) in self.items.items():
            hay = f"{w.title.text()} {w.sub.text()} {w.pill.text()} {d}".lower()
            it.setHidden(bool(text) and text not in hay)

    def refresh_list(self):
        dirs = [d for d in core.registered_jobs() if os.path.isdir(d)]
        states = []
        for d in dirs:
            try:
                states.append(jobs.job_status(d))
            except Exception:
                continue
        states.sort(key=lambda s: (s.get("spec") or {}).get("created") or "", reverse=True)
        order = [s["job_dir"] for s in states]
        if order != list(self.items.keys()):
            self.list.blockSignals(True)
            self.list.clear()
            self.items = {}
            for s in states:
                it = QListWidgetItem()
                w = JobItem(s["job_dir"])
                w.update_from(s)
                it.setSizeHint(QSize(0, w.sizeHint().height()))
                self.list.addItem(it)
                self.list.setItemWidget(it, w)
                self.items[s["job_dir"]] = (it, w)
            self.list.blockSignals(False)
        active = 0
        for s in states:
            d = s["job_dir"]
            st = s.get("effective_status", "unknown")
            self.items[d][1].update_from(s)
            prev = self.last_status.get(d)
            if prev is not None and jobs.is_active(prev) and st in TERMINAL:
                self.job_finished.emit(d, st)
            self.last_status[d] = st
            if jobs.is_active(st):
                active += 1
        self.active_count.emit(active)
        for d, (it, w) in self.items.items():
            w.set_selected(d == self.current)
        if self.current and self.current not in self.items:
            self.current = None
        if self.current is None or self.detail.job_dir is None:
            self.stack.setCurrentIndex(0 if not self.current else 1)
        self._filter(self.search.text())

    def tick(self):
        if not self.isVisible():
            self._n += 1
            if self._n % 3 == 0:  # still watch for finished jobs in the background
                self.refresh_list()
            return
        self._n += 1
        if self._n % 2 == 0:
            self.refresh_list()
        if self.current and self.detail.job_dir:
            try:
                self.detail.refresh()
            except Exception as exc:  # a half-written file must never kill the UI
                print("refresh failed:", exc)
        elif self.current is None:
            self.stack.setCurrentIndex(0)

    def _selected(self, cur, _prev):
        if cur is None:
            return
        for d, (it, _w) in self.items.items():
            if it is cur:
                self.select_job(d, from_list=True)
                break

    def select_job(self, job_dir: str, from_list: bool = False):
        if job_dir not in self.items:
            self.refresh_list()
        self.current = job_dir
        if not from_list and job_dir in self.items:
            self.list.blockSignals(True)
            self.list.setCurrentItem(self.items[job_dir][0])
            self.list.blockSignals(False)
        for d, (_it, w) in self.items.items():
            w.set_selected(d == job_dir)
        self.detail.show_job(job_dir)
        self.stack.setCurrentIndex(1)
        self.ctx.navigate.emit("jobs")
