"""Tools page: inspect/compare storage files, re-export, file export only, raw plaso console."""
from __future__ import annotations

import json
import os
import shlex

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt
from PySide6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QHeaderView, QLineEdit, QMessageBox,
                               QPlainTextEdit, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout,
                               QWidget)

from studio import core, jobs, options

from .widgets import (Card, PathPicker, StatTile, button, form_grid, form_row, label, run_async,
                      scroll_wrap)

PLASO_FILTER = "plaso storage (*.plaso);;All files (*)"


def _pinfo_json(path: str) -> dict:
    code, out, err = core.run_helper([core.LAUNCH_PY, "pinfo", "--output_format", "json",
                                      "--sections", "events,warnings,reports,sessions", path], timeout=600)
    if code != 0:
        raise RuntimeError((err or out).strip()[-800:] or f"pinfo exit {code}")
    return json.loads(out)


def _pinfo_text(path: str, compare: str | None = None) -> str:
    args = [core.LAUNCH_PY, "pinfo", "-v"]
    if compare:
        args += ["--compare", compare]
    args.append(path)
    code, out, err = core.run_helper(args, timeout=900)
    text = out.strip()
    if err.strip():
        text += "\n\n" + err.strip()[-4000:]
    return text or f"pinfo exit {code}"


class InspectTab(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        c = Card("Inspect a storage file", "What is inside a .plaso file: event counts per parser and data "
                 "type, tags, warnings, sessions and the command lines that created it.", "database")
        row = QHBoxLayout()
        self.path = PathPicker("open_file", "Select a .plaso file", PLASO_FILTER)
        row.addWidget(self.path, 1)
        self.go = button("Inspect", "Primary", "search")
        self.go.clicked.connect(self.run)
        row.addWidget(self.go)
        self.reexp = button("Re-export…", None, "timeline", "Open in New Run to create new timelines from it")
        self.reexp.clicked.connect(self.reexport)
        row.addWidget(self.reexp)
        c.add(row)
        self.status = label("", "Muted")
        c.add(self.status)
        tiles = QHBoxLayout()
        self.t_events = StatTile("Events", "-", "", "layers")
        self.t_parsers = StatTile("Parsers with events", "-", "", "cpu")
        self.t_types = StatTile("Data types", "-", "", "list")
        self.t_warn = StatTile("Warnings", "-", "", "alert")
        for t in (self.t_events, self.t_parsers, self.t_types, self.t_warn):
            tiles.addWidget(t, 1)
        c.add(tiles)
        self.tables = QTabWidget()
        self.t_parser_tbl = self._table(["Parser", "Events"])
        self.t_type_tbl = self._table(["Data type", "Events"])
        self.t_tag_tbl = self._table(["Tag", "Events"])
        self.t_warn_tbl = self._table(["Parser", "Warnings"])
        self.tables.addTab(self.t_parser_tbl, "Parsers")
        self.tables.addTab(self.t_type_tbl, "Data types")
        self.tables.addTab(self.t_tag_tbl, "Tags")
        self.tables.addTab(self.t_warn_tbl, "Warnings")
        self.raw = QPlainTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setObjectName("Mono")
        self.raw.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.tables.addTab(self.raw, "Full report (pinfo -v)")
        self.tables.setMinimumHeight(380)
        c.add(self.tables)
        v.addWidget(c)

        c = Card("Compare two storage files", "pinfo --compare: shows differences in event counts, e.g. "
                 "before and after a re-run with other parsers.", "layers")
        g = form_grid()
        self.cmp_a = PathPicker("open_file", "First .plaso", PLASO_FILTER)
        self.cmp_b = PathPicker("open_file", "Second .plaso", PLASO_FILTER)
        form_row(g, 0, "Storage file A", self.cmp_a)
        form_row(g, 1, "Storage file B", self.cmp_b)
        c.add(g)
        b = button("Compare", None, "layers")
        b.clicked.connect(self.compare)
        c.add(b)
        self.cmp_out = QPlainTextEdit()
        self.cmp_out.setReadOnly(True)
        self.cmp_out.setObjectName("Mono")
        self.cmp_out.setMinimumHeight(180)
        self.cmp_out.setLineWrapMode(QPlainTextEdit.NoWrap)
        c.add(self.cmp_out)
        v.addWidget(c)
        v.addStretch(1)

    @staticmethod
    def _table(headers):
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.setSortingEnabled(True)
        return t

    @staticmethod
    def _fill(table, counter: dict | None):
        table.setSortingEnabled(False)
        items = sorted(((k, v) for k, v in (counter or {}).items() if k != "total"), key=lambda kv: -int(kv[1] or 0))
        table.setRowCount(len(items))
        for r, (k, v) in enumerate(items):
            table.setItem(r, 0, QTableWidgetItem(str(k)))
            it = QTableWidgetItem()
            it.setData(Qt.DisplayRole, int(v or 0))
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            table.setItem(r, 1, it)
        table.setSortingEnabled(True)

    def run(self):
        p = self.path.text()
        if not os.path.isfile(p):
            self.status.setText("Choose an existing .plaso file.")
            return
        self.go.setEnabled(False)
        self.status.setText("Reading storage file…")
        run_async(_pinfo_json, p, on_done=self._done, on_error=self._fail)
        run_async(_pinfo_text, p, on_done=lambda t: self.raw.setPlainText(t),
                  on_error=lambda m: self.raw.setPlainText(m))

    def _done(self, res):
        self.go.setEnabled(True)
        sc = res.get("storage_counters") or {}
        parsers = sc.get("parsers") or {}
        types = sc.get("data_types") or {}
        warns = sc.get("warnings_by_parser") or {}
        self.t_events.set(core.human_count(parsers.get("total")), "")
        self.t_parsers.set(str(len([k for k in parsers if k != "total"])), "")
        self.t_types.set(str(len([k for k in types if k != "total"])), "")
        self.t_warn.set(core.human_count(sum(int(v or 0) for k, v in warns.items() if k != "total")), "")
        self._fill(self.t_parser_tbl, parsers)
        self._fill(self.t_type_tbl, types)
        self._fill(self.t_tag_tbl, sc.get("event_labels"))
        self._fill(self.t_warn_tbl, warns)
        self.status.setText(f"{os.path.basename(self.path.text())}: "
                            f"{core.human_bytes(os.path.getsize(self.path.text()))}")

    def _fail(self, msg):
        self.go.setEnabled(True)
        self.status.setText("Could not read the storage file: " + msg.splitlines()[0][:300])

    def reexport(self):
        p = self.path.text()
        if not os.path.isfile(p):
            self.status.setText("Choose an existing .plaso file first.")
            return
        self.ctx.prefill_evidence.emit([p])
        self.ctx.navigate.emit("new")

    def compare(self):
        a, b = self.cmp_a.text(), self.cmp_b.text()
        if not (os.path.isfile(a) and os.path.isfile(b)):
            self.cmp_out.setPlainText("Choose two existing .plaso files.")
            return
        self.cmp_out.setPlainText("Comparing…")
        run_async(_pinfo_text, a, b, on_done=self.cmp_out.setPlainText, on_error=self.cmp_out.setPlainText)


class ExportTab(QWidget):
    """image_export only: pull files out of an image without building a timeline."""

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        c = Card("Export files only", "Runs image_export as a background job - no timeline. Good for quickly "
                 "pulling event logs, registry hives, executables or documents out of an image.", "download")
        g = form_grid()
        self.case = QLineEdit()
        self.case.setPlaceholderText("Case ID")
        form_row(g, 0, "Case ID *", self.case)
        self.src = PathPicker("open_file", "Disk image or folder", "All files (*)")
        form_row(g, 1, "Source *", self.src)
        self.out = PathPicker("folder", "Output folder")
        form_row(g, 2, "Output folder *", self.out)
        self.preset = QComboBox()
        self.preset.addItem("Custom", None)
        self.preset.addItem("Windows event logs", {"extensions": "evtx"})
        self.preset.addItem("Registry hives", {"names": "NTUSER.DAT,UsrClass.dat,SAM,SECURITY,SOFTWARE,SYSTEM,Amcache.hve"})
        self.preset.addItem("Executables and scripts", {"extensions": "exe,dll,sys,ps1,bat,cmd,vbs,js,hta,msi"})
        self.preset.addItem("Office documents and PDFs", {"extensions": "doc,docx,xls,xlsx,ppt,pptx,pdf,rtf"})
        self.preset.addItem("Prefetch and LNK", {"extensions": "pf,lnk"})
        self.preset.addItem("Browser databases", {"names": "History,places.sqlite,WebCacheV01.dat,Cookies"})
        self.preset.currentIndexChanged.connect(self._preset)
        form_row(g, 3, "Preset", self.preset)
        self.ext = QLineEdit()
        self.ext.setPlaceholderText("Extensions, e.g. evtx,lnk")
        form_row(g, 4, "Extensions", self.ext)
        self.names = QLineEdit()
        self.names.setPlaceholderText("File names, e.g. NTUSER.DAT")
        form_row(g, 5, "Names", self.names)
        self.sigs = QLineEdit()
        self.sigs.setPlaceholderText("Signatures, e.g. exe_mz,pdf")
        form_row(g, 6, "Signatures", self.sigs)
        self.arts = QLineEdit()
        self.arts.setPlaceholderText("Artifact definition names, comma separated, e.g. WindowsEventLogs")
        form_row(g, 7, "Artifacts", self.arts)
        c.add(g)
        b = button("Start export job", "Primary", "play")
        b.clicked.connect(self.start)
        c.add(b)
        self.err = label("", "ErrorBox", wrap=True)
        self.err.hide()
        c.add(self.err)
        v.addWidget(c)
        v.addStretch(1)

    def showEvent(self, e):
        if not self.out.text():
            self.out.setText(self.ctx.settings.get("output_root") or "")
        super().showEvent(e)

    def _preset(self, _i):
        d = self.preset.currentData() or {}
        if d:
            self.ext.setText(d.get("extensions", ""))
            self.names.setText(d.get("names", ""))

    def start(self):
        errs = []
        if not self.case.text().strip():
            errs.append("Enter a Case ID.")
        src = self.src.text()
        if not src or not os.path.exists(src):
            errs.append("Choose an existing source.")
        if not self.out.text():
            errs.append("Choose an output folder.")
        if not (self.ext.text().strip() or self.names.text().strip() or self.sigs.text().strip()
                or self.arts.text().strip()):
            errs.append("Choose at least one filter.")
        if errs:
            self.err.setText("\n".join(errs))
            self.err.show()
            return
        self.err.hide()
        opts = options.defaults()
        opts["mode"] = "export_only"
        opts["extras"]["image_export"] = dict(opts["extras"]["image_export"], enabled=True,
                                              extensions=self.ext.text().strip(), names=self.names.text().strip(),
                                              signatures=self.sigs.text().strip(),
                                              artifact_filters=[a.strip() for a in self.arts.text().split(",")
                                                                if a.strip()])
        opts["extras"]["hash_evidence"] = False
        ev = {"path": os.path.normpath(src), "name": core.sanitize_component(core.evidence_display_name(src)),
              "kind": jobs.classify_path(src), "partitions": "all", "volumes": "all", "vss": "none"}
        settings = dict(self.ctx.settings, output_root=self.out.text())
        try:
            job_dir = jobs.create_job(case={"case_id": self.case.text().strip(),
                                            "examiner": self.ctx.settings.get("examiner", ""),
                                            "description": "File export"},
                                      evidence=[ev], opts=opts, profile_id="export",
                                      profile_name="File export", settings=settings)
            jobs.launch_runner(job_dir, {})
        except Exception as exc:
            QMessageBox.critical(self, "Could not start", str(exc))
            return
        self.ctx.jobs_changed.emit()
        self.ctx.open_job.emit(job_dir)


class ConsoleTab(QWidget):
    """Run any plaso tool with any arguments - full access to every option."""

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.proc: QProcess | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        c = Card("plaso console", "Run any plaso tool with arbitrary arguments, using the same interpreter as "
                 "Plaso Studio. Use --help to list every option.", "terminal")
        row = QHBoxLayout()
        self.tool = QComboBox()
        self.tool.addItems(["log2timeline", "psort", "pinfo", "image_export", "psteal"])
        row.addWidget(self.tool)
        self.args = QLineEdit()
        self.args.setPlaceholderText('e.g. --help    or    --info    or    -o list')
        self.args.returnPressed.connect(self.run)
        row.addWidget(self.args, 1)
        self.cwd = PathPicker("folder", "Working folder")
        self.cwd.setMaximumWidth(330)
        row.addWidget(self.cwd)
        self.b_run = button("Run", "Primary", "play")
        self.b_run.clicked.connect(self.run)
        row.addWidget(self.b_run)
        self.b_stop = button("Stop", "Danger", "stop")
        self.b_stop.clicked.connect(self.stop)
        self.b_stop.setEnabled(False)
        row.addWidget(self.b_stop)
        c.add(row)
        quick = QHBoxLayout()
        for text, tool, args in (("Parsers & plugins", "log2timeline", "--info"),
                                 ("Output formats", "psort", "-o list"),
                                 ("Analysis plugins", "psort", "--analysis list"),
                                 ("Time zones", "log2timeline", "-z list"),
                                 ("Hashers", "log2timeline", "--hashers list"),
                                 ("Signatures", "image_export", "--signatures list")):
            b = button(text, "Ghost")
            b.clicked.connect(lambda _=False, t=tool, a=args: self._quick(t, a))
            quick.addWidget(b)
        quick.addStretch(1)
        c.add(quick)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setObjectName("Mono")
        self.out.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.out.setMinimumHeight(420)
        c.add(self.out)
        v.addWidget(c)

    def _quick(self, tool, args):
        self.tool.setCurrentText(tool)
        self.args.setText(args)
        self.run()

    def run(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            return
        try:
            argv = shlex.split(self.args.text(), posix=False)
        except ValueError as exc:
            self.out.setPlainText(f"Cannot parse arguments: {exc}")
            return
        argv = [a[1:-1] if len(a) > 1 and a[0] == a[-1] == '"' else a for a in argv]
        cmd, venv_env = core.script_cmd(core.LAUNCH_PY, [self.tool.currentText()] + argv,
                                        core.plaso_python(self.ctx.settings))
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUNBUFFERED", "1")
        for k, val in venv_env.items():
            env.insert(k, val)
        tool = self.tool.currentText()
        self.proc = QProcess(self)
        self.proc.setProcessEnvironment(env)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        if self.cwd.text() and os.path.isdir(self.cwd.text()):
            self.proc.setWorkingDirectory(self.cwd.text())
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._finished)
        self.out.setPlainText(f"> {tool} {self.args.text()}\n")
        self.proc.start(cmd[0], cmd[1:])
        self.b_run.setEnabled(False)
        self.b_stop.setEnabled(True)

    def _read(self):
        data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        self.out.moveCursor(self.out.textCursor().MoveOperation.End)
        self.out.insertPlainText(data)
        self.out.moveCursor(self.out.textCursor().MoveOperation.End)

    def _finished(self, code, _status):
        self.out.appendPlainText(f"\n[exit code {code}]")
        self.b_run.setEnabled(True)
        self.b_stop.setEnabled(False)

    def stop(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            try:
                import psutil
                p = psutil.Process(int(self.proc.processId()))
                for ch in p.children(recursive=True):
                    ch.kill()
            except Exception:
                pass
            self.proc.kill()


class ToolsPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 28, 18)
        lay.setSpacing(10)
        lay.addWidget(label("Tools", "H1"))
        lay.addWidget(label("Work with existing storage files, export files without a timeline, or run plaso "
                            "directly.", "Muted"))
        tabs = QTabWidget()
        for w, name in ((InspectTab(ctx), "Inspect && compare"), (ExportTab(ctx), "Export files"),
                        (ConsoleTab(ctx), "plaso console")):
            holder = QWidget()
            hl = QVBoxLayout(holder)
            hl.setContentsMargins(14, 14, 14, 14)
            hl.addWidget(w)
            tabs.addTab(scroll_wrap(holder), name)
        lay.addWidget(tabs, 1)
