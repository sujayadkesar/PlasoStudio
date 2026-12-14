"""The New Run wizard: Case > Evidence > Processing > Outputs > Extras > Review."""
from __future__ import annotations

import os
import tempfile

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QFileDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                               QPlainTextEdit, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from studio import core, jobs, options
from studio.runner import JobRunner

from . import icons
from .page_case import CasePage
from .page_evidence import EvidencePage
from .page_outputs import ExtrasPage, OutputsPage
from .page_processing import ProcessingPage
from .theme import T, status_color
from .widgets import Card, StatTile, Stepper, button, label, scroll_wrap


class ReviewPage(QWidget):
    title = "Review"

    def __init__(self, model, ctx):
        super().__init__()
        self.model, self.ctx = model, ctx
        self.blocking: list[str] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.t_case = StatTile("Case", "-", "", "report")
        self.t_ev = StatTile("Evidence", "-", "", "disk")
        self.t_profile = StatTile("Profile", "-", "", "layers")
        self.t_steps = StatTile("Steps", "-", "", "list")
        for t in (self.t_case, self.t_ev, self.t_profile, self.t_steps):
            tiles.addWidget(t, 1)
        lay.addLayout(tiles)

        self.checks_card = Card("Preflight checks", "Problems are caught here, before anything runs.", "shield")
        self.checks_box = QVBoxLayout()
        self.checks_box.setSpacing(6)
        self.checks_card.add(self.checks_box)
        lay.addWidget(self.checks_card)

        c = Card("Execution plan", "Steps run in this order for each evidence item. A failing step only "
                 "skips the steps that depend on it.", "list")
        self.plan = QTreeWidget()
        self.plan.setHeaderLabels(["Step", "Tool", "Output"])
        self.plan.setColumnWidth(0, 330)
        self.plan.setColumnWidth(1, 120)
        self.plan.setMinimumHeight(240)
        self.plan.setRootIsDecorated(True)
        c.add(self.plan)
        lay.addWidget(c)

        c = Card("Commands", "Exactly what will be executed (secrets masked). Useful for documentation "
                 "and for re-running by hand.", "terminal")
        self.cmds = QPlainTextEdit()
        self.cmds.setReadOnly(True)
        self.cmds.setObjectName("Mono")
        self.cmds.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.cmds.setMinimumHeight(200)
        c.add(self.cmds)
        row = QHBoxLayout()
        b = button("Copy", "Ghost", "copy")
        b.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.cmds.toPlainText()))
        row.addWidget(b)
        b = button("Export as .ps1…", "Ghost", "save")
        b.clicked.connect(self.export_ps1)
        row.addWidget(b)
        row.addStretch(1)
        c.add(row)
        lay.addWidget(c)

        c = Card("Output layout", "", "folder")
        self.layout_lbl = label("", "Mono", selectable=True)
        self.layout_lbl.setStyleSheet("QLabel { padding: 10px; border-radius: 8px; }")
        c.add(self.layout_lbl)
        lay.addWidget(c)
        lay.addStretch(1)

    # ---------------------------------------------------------------- helpers
    def _settings_for_job(self) -> dict:
        s = dict(self.ctx.settings)
        s["output_root"] = self.model.output_root
        s["naming"] = self.model.naming
        return s

    def build_spec(self) -> dict:
        m = self.model
        return jobs.build_spec(case=m.case, evidence=m.evidence_for_job(), opts=m.opts, profile_id=m.profile_id,
                               profile_name=m.profile_name(), settings=self._settings_for_job())

    def _check(self, level: str, text: str):
        row = QHBoxLayout()
        row.setSpacing(8)
        ic = QLabel()
        name, color = {"ok": ("check-circle", status_color("completed")),
                       "warn": ("alert", status_color("completed_with_errors")),
                       "error": ("x-circle", status_color("failed")),
                       "info": ("info", T["accent"])}[level]
        ic.setPixmap(icons.pixmap(name, color, 16))
        row.addWidget(ic, 0, Qt.AlignTop)
        lb = label(text, None, wrap=True)
        row.addWidget(lb, 1)
        self.checks_box.addLayout(row)
        if level == "error":
            self.blocking.append(text)

    def _clear_checks(self):
        def clear(layout):
            while layout.count():
                it = layout.takeAt(0)
                if it.widget():
                    it.widget().deleteLater()
                elif it.layout():
                    clear(it.layout())
        clear(self.checks_box)
        self.blocking = []

    def preflight(self):
        m, ctx = self.model, self.ctx
        self._clear_checks()
        env = ctx.env or {}
        if env.get("ok"):
            self._check("ok", f"plaso {env.get('plaso_version', '')} is installed and working.")
        elif env:
            self._check("error", "plaso self-test failed - see Settings > plaso environment. "
                                 + (env.get("error") or "")[:200])
        else:
            self._check("info", "plaso self-test is still running…")
        root = m.output_root
        try:
            os.makedirs(root, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=root, prefix=".write_test_", delete=True):
                pass
            self._check("ok", f"Output folder is writable: {root}")
        except OSError as exc:
            self._check("error", f"Cannot write to the output folder {root}: {exc}")
        free = jobs.disk_free(root)
        total = sum(((e.get("scan") or {}).get("size") or 0) for e in m.evidence)
        if free is not None:
            need = max(int(total * 0.6), 2 * 1024 ** 3)
            if free < need:
                self._check("warn", f"Only {core.human_bytes(free)} free on the output drive. plaso storage plus "
                                    f"timelines can reach about half the evidence size ({core.human_bytes(total)}).")
            else:
                self._check("ok", f"{core.human_bytes(free)} free on the output drive "
                                  f"(evidence total {core.human_bytes(total)}).")
        tmp = m.opts["extraction"].get("temporary_directory")
        if tmp and not os.path.isdir(tmp):
            self._check("error", f"Temporary directory does not exist: {tmp}")
        if any(e.get("kind") == "device" for e in m.evidence) and not jobs.is_admin():
            self._check("error", "A physical device or live volume is selected - restart Plaso Studio as "
                                 "Administrator to read it.")
        for e in m.evidence:
            if not os.path.exists(e["path"]) and e.get("kind") != "device":
                self._check("error", f"Evidence no longer exists: {e['path']}")
            if e.get("status") == "locked":
                self._check("error", f"{e.get('name')}: encrypted volume is still locked.")
        x = m.opts["extras"]
        if x["hayabusa"].get("enabled"):
            hp = ctx.settings.get("hayabusa_path") or ""
            if hp and os.path.isfile(hp):
                self._check("ok", "Hayabusa is configured.")
            else:
                self._check("warn", "Hayabusa is enabled but not configured - that step will be skipped. "
                                    "Set the executable in Settings.")
        if x["timesketch"].get("enabled"):
            if ctx.timesketch_available:
                self._check("ok" if m.secrets.get("timesketch_password") else "warn",
                            "Timesketch upload to " + x["timesketch"].get("host", "") +
                            ("" if m.secrets.get("timesketch_password") else
                             " - no password entered; the importer may fail without one."))
            else:
                self._check("error", "Timesketch importer is not installed (run setup.ps1).")
        pp = m.opts["postprocess"]
        if ("opensearch" in pp["outputs"] or "opensearch_ts" in pp["outputs"]) and not pp["opensearch"].get("server"):
            self._check("error", "OpenSearch output selected without a server.")
        active = [d for d in core.registered_jobs() if jobs.is_active(jobs.job_status(d)["effective_status"])]
        if active:
            self._check("info", f"{len(active)} job(s) already running or queued - this run will wait its turn "
                                "and start automatically.")
        if m.opts["extraction"].get("hashers") not in ("none", "") and not any(
                e.get("kind") in ("image", "device") for e in m.evidence):
            pass
        if not self.blocking:
            self._check("ok", "Ready to start. Processing continues in the background even if you close "
                              "this window.")

    def load(self):
        m = self.model
        self.t_case.set(m.case.get("case_id") or "-", m.case.get("examiner") or "")
        total = sum(((e.get("scan") or {}).get("size") or 0) for e in m.evidence)
        self.t_ev.set(str(len(m.evidence)), core.human_bytes(total) if total else "")
        self.t_profile.set(m.profile_name(), "")
        self.preflight()
        spec = self.build_spec()
        try:
            plan = JobRunner.preview(spec, os.path.join(m.output_root, "<run folder>"), m.job_secrets())
        except Exception as exc:  # never let a preview problem block the UI
            plan = {"evidence": []}
            self._check("error", f"Could not build the execution plan: {exc}")
        self.plan.clear()
        lines = []
        nsteps = 0
        for ev in plan.get("evidence", []):
            top = QTreeWidgetItem([f"{ev['index']}. {ev['name']}", ev.get("kind") or "",
                                   os.path.relpath(ev["dir"], os.path.dirname(ev["dir"]))])
            top.setIcon(0, icons.icon("disk", T["accent"], 16))
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            self.plan.addTopLevelItem(top)
            lines.append(f"# ===== {ev['index']}. {ev['name']}  ({ev['path']})")
            for st in ev["steps"]:
                nsteps += 1
                outs = ", ".join(os.path.basename(o) for o in st.get("outputs") or [])
                it = QTreeWidgetItem([st["title"], st.get("tool") or st["kind"], outs])
                if st.get("skip_reason"):
                    it.setText(0, st["title"] + "  (will be skipped)")
                    it.setToolTip(0, st["skip_reason"])
                    it.setForeground(0, Qt.gray)
                top.addChild(it)
                lines.append(f"# {st['title']}")
                if st.get("display"):
                    lines.append(st["display"])
                elif st["kind"] == "hash":
                    lines.append(f"# (built in) MD5 + SHA-256 of {ev['path']}")
                elif st["kind"] == "copy":
                    lines.append(f"# (built in) copy {st.get('source')} -> {ev['paths']['storage']}")
                elif st["kind"] == "internal":
                    lines.append("# (built in) report.html + manifest.json")
                lines.append("")
            top.setExpanded(True)
        self.t_steps.set(str(nsteps), f"{len(m.opts['postprocess']['outputs'])} timeline format(s)")
        self.cmds.setPlainText("\n".join(lines))
        case = dict(m.case)
        self.layout_lbl.setText("\n".join(jobs.preview_layout(m.output_root, m.naming, case, m.evidence,
                                                              m.profile_id)))

    def store(self):
        pass

    def validate(self) -> list[str]:
        return list(self.blocking)

    def export_ps1(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export commands", os.path.join(
            self.model.output_root, f"{core.sanitize_component(self.model.case.get('case_id') or 'run')}_commands.ps1"),
            "PowerShell (*.ps1)")
        if not path:
            return
        header = ["# Plaso Studio - command plan", f"# Case: {self.model.case.get('case_id')}",
                  f"# Generated: {core.utc_now_iso()}",
                  "# Commands assume the plaso tools are on PATH (activate the Plaso Studio .venv first).",
                  "# <run folder> is created by Plaso Studio at start time. Secrets are masked as ********.", ""]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(header) + self.cmds.toPlainText())


class Wizard(QWidget):
    def __init__(self, model, ctx):
        super().__init__()
        self.model, self.ctx = model, ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 28, 18)
        lay.setSpacing(10)
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label("New processing run", "H1"))
        self.sub = label("Pick the evidence, choose a profile and start. Everything else has sensible defaults.",
                         "Muted")
        col.addWidget(self.sub)
        head.addLayout(col, 1)
        b = button("Reset", "Ghost", "refresh", "Start over with defaults")
        b.clicked.connect(self.reset)
        head.addWidget(b, 0, Qt.AlignTop)
        lay.addLayout(head)

        self.pages = [CasePage(model), EvidencePage(model, ctx), ProcessingPage(model, ctx),
                      OutputsPage(model, ctx), ExtrasPage(model, ctx), ReviewPage(model, ctx)]
        self.stepper = Stepper([p.title for p in self.pages])
        self.stepper.clicked.connect(self.go)
        lay.addWidget(self.stepper)
        self.stack = QStackedWidget()
        for p in self.pages:
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(0, 0, 8, 0)
            hl.addWidget(p)
            self.stack.addWidget(scroll_wrap(holder))
        lay.addWidget(self.stack, 1)

        self.err = label("", "ErrorBox", wrap=True)
        self.err.hide()
        lay.addWidget(self.err)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.back = button("Back", None, "chevron-left")
        self.back.clicked.connect(lambda: self.go(self.index - 1))
        foot.addWidget(self.back)
        foot.addStretch(1)
        self.step_lbl = label("", "Faint")
        foot.addWidget(self.step_lbl)
        self.quick = button("Skip to review", "Ghost", "zap", "Use the defaults for the remaining steps")
        self.quick.clicked.connect(self.skip_to_review)
        foot.addWidget(self.quick)
        self.next = button("Next", "Primary", "chevron-right")
        self.next.setLayoutDirection(Qt.RightToLeft)
        self.next.clicked.connect(self.next_clicked)
        foot.addWidget(self.next)
        lay.addLayout(foot)
        self.index = 0
        ctx.prefill_evidence.connect(self.prefill)
        self.reset()

    # -------------------------------------------------------------- navigation
    def reset(self):
        self.model.reset()
        for p in self.pages[:-1]:
            p.load()
        self.stepper.reached = 0
        self.stepper.errors = set()
        self._show(0)

    def _show(self, i: int):
        self.index = i
        self.stack.setCurrentIndex(i)
        self.stack.currentWidget().verticalScrollBar().setValue(0)
        self.pages[i].load()
        self.stepper.set_current(i)
        last = i == len(self.pages) - 1
        self.back.setEnabled(i > 0)
        self.quick.setVisible(0 < i < len(self.pages) - 1)
        self.next.setText("Start processing" if last else "Next")
        self.next.setIcon(icons.icon("play" if last else "chevron-right", "#ffffff", 16))
        self.step_lbl.setText(f"Step {i + 1} of {len(self.pages)}")
        self.err.hide()

    def _validate(self, i: int) -> bool:
        errs = self.pages[i].validate()
        if errs:
            self.err.setText("\n".join("•  " + e for e in errs))
            self.err.show()
            self.stepper.errors.add(i)
            self.stepper.update()
            return False
        self.stepper.errors.discard(i)
        self.err.hide()
        return True

    def go(self, i: int):
        if i < 0 or i >= len(self.pages) or i == self.index:
            return
        self.pages[self.index].store()
        if i > self.index:
            for k in range(self.index, i):
                if k != self.index:
                    self.pages[k].load()
                if not self._validate(k):
                    if k != self.index:
                        self._show(k)
                        self._validate(k)
                    return
        self._show(i)

    def next_clicked(self):
        if self.index < len(self.pages) - 1:
            self.go(self.index + 1)
        else:
            self.start()

    def skip_to_review(self):
        self.go(len(self.pages) - 1)

    def prefill(self, paths: list):
        self.reset()
        self.pages[1].add_paths(paths)
        self._show(0)
        self.pages[0].case_id.setFocus()

    # ------------------------------------------------------------------ start
    def start(self):
        review = self.pages[-1]
        review.load()
        if not self._validate(len(self.pages) - 1):
            return
        for i, p in enumerate(self.pages[:-1]):
            p.load()
            if not self._validate(i):
                self._show(i)
                self._validate(i)
                return
        m = self.model
        try:
            job_dir = jobs.create_job(case=m.case, evidence=m.evidence_for_job(), opts=m.opts,
                                      profile_id=m.profile_id, profile_name=m.profile_name(),
                                      settings=review._settings_for_job())
            jobs.launch_runner(job_dir, m.job_secrets())
        except Exception as exc:
            QMessageBox.critical(self, "Could not start", f"The job could not be started:\n\n{exc}")
            return
        # Remember what the examiner used for next time.
        s = self.ctx.settings
        s["output_root"] = m.output_root
        if m.case.get("examiner"):
            s["examiner"] = m.case["examiner"]
        s["naming"] = m.naming
        self.ctx.save_settings()
        self.ctx.jobs_changed.emit()
        self.ctx.open_job.emit(job_dir)
        self.reset()
