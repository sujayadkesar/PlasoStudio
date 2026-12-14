"""Wizard steps 4 and 5: timeline outputs/analysis and extra integrations."""
from __future__ import annotations

import os

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QCompleter, QDateTimeEdit,
                               QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                               QLineEdit, QMenu, QPlainTextEdit, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from studio import commands, options

from .widgets import (Card, Checklist, PathPicker, Pill, button, form_grid, form_row, label)

FILTER_EXAMPLES = [
    ("Windows event log records", "data_type is 'windows:evtx:record'"),
    ("Security log only", "data_type is 'windows:evtx:record' and source_name contains 'Security-Auditing'"),
    ("Logons (4624/4625)", "data_type is 'windows:evtx:record' and (event_identifier == 4624 or event_identifier == 4625)"),
    ("Program execution (Prefetch)", "data_type is 'windows:prefetch:execution'"),
    ("Registry events", "data_type contains 'windows:registry'"),
    ("Browser history", "data_type contains 'history'"),
    ("File system timestamps", "data_type is 'fs:stat'"),
    ("Tagged events", "tag contains 'application_execution'"),
    ("Text in event strings", "strings contains 'mimikatz'"),
    ("Path contains", "filename contains 'Temp'"),
    ("Linux syslog", "data_type is 'syslog:line'"),
]

ANALYSIS_TEXT = {
    "tagging": ("Tagging", "Labels events using rules (bundled Windows/Linux/macOS rules or your own)."),
    "sessionize": ("Sessionize", "Groups events into activity sessions separated by idle gaps."),
    "browser_search": ("Browser searches", "Extracts search terms typed into search engines."),
    "chrome_extension": ("Chrome extensions", "Resolves Chrome extension IDs to names (needs Internet)."),
    "unique_domains_visited": ("Unique domains", "Lists every domain visited in browser history."),
    "nsrlsvr": ("NSRL lookup", "Flags known-good files using an nsrlsvr server (needs hashing)."),
    "bloom": ("Bloom hash lookup", "Flags files whose hash is in a bloom filter database (needs hashing)."),
    "virustotal": ("VirusTotal", "Looks up file hashes on VirusTotal (needs hashing and an API key)."),
}


class ViewDialog(QDialog):
    """Create or edit a filtered timeline."""

    def __init__(self, parent, view: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle("Filtered timeline")
        self.setMinimumWidth(640)
        v = view or {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.addWidget(label("Filtered timeline", "H2"))
        lay.addWidget(label("An extra psort export restricted by date range and/or an event filter. "
                            "Optionally keep surrounding context with time slicing.", "Muted", wrap=True))
        g = form_grid()
        self.name = QLineEdit(v.get("name", ""))
        self.name.setPlaceholderText("e.g. Incident window")
        form_row(g, 0, "Name *", self.name)
        self.use_start = QCheckBox("From")
        self.start = QDateTimeEdit()
        self.start.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.start.setCalendarPopup(True)
        self.use_end = QCheckBox("To")
        self.end = QDateTimeEdit()
        self.end.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.end.setCalendarPopup(True)
        now = QDateTime.currentDateTimeUtc()
        self._set_dt(self.use_start, self.start, v.get("start"), now.addDays(-7))
        self._set_dt(self.use_end, self.end, v.get("end"), now)
        row = QHBoxLayout()
        row.addWidget(self.use_start)
        row.addWidget(self.start)
        row.addSpacing(12)
        row.addWidget(self.use_end)
        row.addWidget(self.end)
        row.addStretch(1)
        form_row(g, 1, "Date range (UTC)", row)
        self.filter = QPlainTextEdit(v.get("filter", ""))
        self.filter.setFixedHeight(70)
        self.filter.setPlaceholderText("Optional plaso event filter, e.g. data_type is 'windows:evtx:record'")
        frow = QVBoxLayout()
        frow.addWidget(self.filter)
        ex = button("Insert example…", "Ghost", "filter")
        menu = QMenu(ex)
        for title, expr in FILTER_EXAMPLES:
            a = menu.addAction(title)
            a.triggered.connect(lambda _=False, e=expr: self.filter.setPlainText(e))
        ex.setMenu(menu)
        frow.addWidget(ex, 0, Qt.AlignLeft)
        form_row(g, 2, "Event filter", frow)
        self.slicer = QCheckBox("Context around each match (--slicer)")
        self.slicer.setChecked(bool(v.get("slicer")))
        self.slice_size = QSpinBox()
        self.slice_size.setRange(1, 100000)
        self.slice_size.setValue(int(v.get("slice_size") or 5))
        self.slice_size.setSuffix(" events / minutes")
        srow = QHBoxLayout()
        srow.addWidget(self.slicer)
        srow.addWidget(label("Size"))
        srow.addWidget(self.slice_size)
        srow.addStretch(1)
        form_row(g, 3, "Context", srow)
        self.use_slice = QCheckBox("Time slice around")
        self.slice_at = QDateTimeEdit()
        self.slice_at.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.slice_at.setCalendarPopup(True)
        self._set_dt(self.use_slice, self.slice_at, (v.get("slice") or "").replace("+00:00", ""), now)
        sl = QHBoxLayout()
        sl.addWidget(self.use_slice)
        sl.addWidget(self.slice_at)
        sl.addWidget(label("± size minutes", "Faint"))
        sl.addStretch(1)
        form_row(g, 4, "Pivot time", sl)
        self.fmt = QComboBox()
        for k, meta in options.OUTPUT_FORMATS.items():
            if meta["ext"]:
                self.fmt.addItem(meta["label"], k)
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(v.get("format") or "dynamic")))
        form_row(g, 5, "Format", self.fmt)
        lay.addLayout(g)
        self.err = label("", "ErrorBox", wrap=True)
        self.err.hide()
        lay.addWidget(self.err)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    @staticmethod
    def _set_dt(check, edit, value, default):
        if value:
            dt = QDateTime.fromString(value[:19], "yyyy-MM-ddTHH:mm:ss")
            if dt.isValid():
                edit.setDateTime(dt)
                check.setChecked(True)
                edit.setEnabled(True)
                check.toggled.connect(edit.setEnabled)
                return
        edit.setDateTime(default)
        check.setChecked(False)
        edit.setEnabled(False)
        check.toggled.connect(edit.setEnabled)

    def _ok(self):
        if not self.name.text().strip():
            self.err.setText("Give the view a name.")
            self.err.show()
            return
        if not (self.use_start.isChecked() or self.use_end.isChecked() or self.filter.toPlainText().strip()
                or self.use_slice.isChecked()):
            self.err.setText("Set a date range, a filter or a pivot time.")
            self.err.show()
            return
        self.accept()

    def value(self) -> dict:
        fmt_dt = "yyyy-MM-ddTHH:mm:ss"
        return {
            "name": self.name.text().strip(),
            "start": self.start.dateTime().toString(fmt_dt) if self.use_start.isChecked() else "",
            "end": self.end.dateTime().toString(fmt_dt) if self.use_end.isChecked() else "",
            "filter": " ".join(self.filter.toPlainText().split()),
            "slicer": self.slicer.isChecked(),
            "slice": (self.slice_at.dateTime().toString(fmt_dt) + "+00:00") if self.use_slice.isChecked() else "",
            "slice_size": self.slice_size.value(),
            "format": self.fmt.currentData(),
        }


class OutputsPage(QWidget):
    title = "Outputs"

    def __init__(self, model, ctx):
        super().__init__()
        self.model, self.ctx = model, ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        c = Card("Timeline formats", "Each selected format is a separate psort export from the same .plaso file.", "timeline")
        grid = QGridLayout()
        grid.setSpacing(10)
        self.fmt_checks = {}
        for i, (k, meta) in enumerate(options.OUTPUT_FORMATS.items()):
            box = QFrame()
            box.setObjectName("SubCard")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 10, 12, 10)
            bl.setSpacing(2)
            cb = QCheckBox(meta["label"])
            cb.setStyleSheet("QCheckBox { font-weight: 600; }")
            bl.addWidget(cb)
            bl.addWidget(label(meta["hint"], "Faint", wrap=True))
            grid.addWidget(box, i // 3, i % 3)
            self.fmt_checks[k] = cb
            cb.toggled.connect(self._formats_changed)
        c.add(grid)
        lay.addWidget(c)

        c = Card("Output options", "Apply to all timeline exports.", "settings")
        g = form_grid()
        self.out_tz = QComboBox()
        self.out_tz.setEditable(True)
        self.out_tz.setInsertPolicy(QComboBox.NoInsert)
        form_row(g, 0, "Output time zone", self.out_tz, "CSV formats only. UTC is strongly recommended for reporting.")
        self.fields = QLineEdit()
        self.fields.setPlaceholderText("Default: datetime,timestamp_desc,source,source_long,message,parser,display_name,tag")
        form_row(g, 1, "Fields (dynamic CSV)", self.fields)
        self.add_fields = QLineEdit()
        self.add_fields.setPlaceholderText("e.g. hostname,username,inode,md5_hash,sha256_hash,yara_match")
        form_row(g, 2, "Additional fields", self.add_fields)
        self.custom_fields = QLineEdit()
        self.custom_fields.setPlaceholderText("name:value pairs, e.g. case:IR-014,host:WS01")
        form_row(g, 3, "Custom fields", self.custom_fields)
        row = QHBoxLayout()
        self.include_all = QCheckBox("Keep duplicate events")
        self.dynamic_time = QCheckBox("Dynamic time precision")
        self.fb_host = QCheckBox("Fallback hostname")
        self.fb_path = QCheckBox("Fallback path")
        for w in (self.include_all, self.dynamic_time, self.fb_host, self.fb_path):
            row.addWidget(w)
        row.addStretch(1)
        form_row(g, 4, "Behaviour", row)
        self.lang = QComboBox()
        form_row(g, 5, "Message language", self.lang)
        self.formatters = PathPicker("open_file", "Custom formatter definitions (.yaml)")
        form_row(g, 6, "Custom formatters", self.formatters)
        frow = QHBoxLayout()
        self.main_filter = QLineEdit()
        self.main_filter.setPlaceholderText("Optional: restrict ALL exports with an event filter")
        frow.addWidget(self.main_filter, 1)
        ex = button("Examples", "Ghost", "filter")
        menu = QMenu(ex)
        for title, expr in FILTER_EXAMPLES:
            a = menu.addAction(title)
            a.triggered.connect(lambda _=False, e=expr: self.main_filter.setText(e))
        ex.setMenu(menu)
        frow.addWidget(ex)
        form_row(g, 7, "Global event filter", frow)
        self.psort_mem = QSpinBox()
        self.psort_mem.setRange(0, 512)
        self.psort_mem.setSuffix(" GB")
        self.psort_mem.setSpecialValueText("Default")
        form_row(g, 8, "psort memory limit", self.psort_mem)
        self.psort_extra = QLineEdit()
        self.psort_extra.setPlaceholderText("Any additional psort arguments")
        form_row(g, 9, "Extra psort arguments", self.psort_extra)
        c.add(g)
        lay.addWidget(c)

        self.os_card = Card("OpenSearch target", "Used by the OpenSearch outputs.", "database")
        g = form_grid()
        self.os_server = QLineEdit()
        form_row(g, 0, "Server", self.os_server)
        self.os_port = QSpinBox()
        self.os_port.setRange(1, 65535)
        form_row(g, 1, "Port", self.os_port)
        self.os_index = QLineEdit()
        self.os_index.setPlaceholderText("Default: <case>_<evidence> in lower case")
        form_row(g, 2, "Index name", self.os_index)
        self.os_user = QLineEdit()
        form_row(g, 3, "User", self.os_user)
        self.os_pass = QLineEdit()
        self.os_pass.setEchoMode(QLineEdit.Password)
        self.os_pass.setPlaceholderText("Kept in memory only")
        form_row(g, 4, "Password", self.os_pass)
        self.os_ssl = QCheckBox("Use TLS")
        form_row(g, 5, "", self.os_ssl)
        self.os_ca = PathPicker("open_file", "CA certificates file")
        form_row(g, 6, "CA certificates", self.os_ca)
        self.os_prefix = QLineEdit()
        form_row(g, 7, "URL prefix", self.os_prefix)
        self.os_tl = QLineEdit()
        form_row(g, 8, "Timesketch timeline id", self.os_tl, "opensearch_ts only")
        self.os_card.add(g)
        lay.addWidget(self.os_card)

        c = Card("Analysis plugins", "Run once on the storage file before exports; results appear as tags "
                 "and analysis reports.", "activity")
        self.an = {}
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, key in enumerate(ANALYSIS_TEXT):
            box, widgets = self._analysis_box(key)
            grid.addWidget(box, i // 2, i % 2)
            self.an[key] = widgets
        c.add(grid)
        lay.addWidget(c)

        c = Card("Filtered timelines", "Extra focused exports - incident window, logons, execution, pivot "
                 "around a time…", "filter")
        self.views = QTableWidget(0, 4)
        self.views.setHorizontalHeaderLabels(["Name", "Range / pivot", "Filter", "Format"])
        self.views.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.views.verticalHeader().setVisible(False)
        self.views.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.views.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.views.setMinimumHeight(130)
        self.views.doubleClicked.connect(lambda _: self.edit_view())
        c.add(self.views)
        row = QHBoxLayout()
        b = button("Add filtered timeline…", None, "plus")
        b.clicked.connect(self.add_view)
        row.addWidget(b)
        b = button("Edit", "Ghost")
        b.clicked.connect(self.edit_view)
        row.addWidget(b)
        b = button("Remove", "Ghost", "trash")
        b.clicked.connect(self.remove_view)
        row.addWidget(b)
        row.addStretch(1)
        c.add(row)
        lay.addWidget(c)
        lay.addStretch(1)
        self.ctx.catalog_ready.connect(self.fill_catalog)
        self.fill_catalog()

    # --------------------------------------------------------------- pieces
    def _analysis_box(self, key):
        title, desc = ANALYSIS_TEXT[key]
        box = QFrame()
        box.setObjectName("SubCard")
        v = QVBoxLayout(box)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)
        cb = QCheckBox(title)
        cb.setStyleSheet("QCheckBox { font-weight: 600; }")
        v.addWidget(cb)
        v.addWidget(label(desc, "Faint", wrap=True))
        w = {"enabled": cb}
        opts = QWidget()
        g = QGridLayout(opts)
        g.setContentsMargins(0, 4, 0, 0)
        g.setSpacing(6)
        if key == "tagging":
            combo = QComboBox()
            combo.addItem("Windows rules (tag_windows.txt)", "tag_windows.txt")
            combo.addItem("Linux rules (tag_linux.txt)", "tag_linux.txt")
            combo.addItem("macOS rules (tag_macos.txt)", "tag_macos.txt")
            combo.addItem("Custom file…", "custom")
            pick = PathPicker("open_file", "Custom tagging file", "Text (*.txt);;All files (*)")
            g.addWidget(combo, 0, 0)
            g.addWidget(pick, 1, 0)
            combo.currentIndexChanged.connect(lambda _: pick.setVisible(combo.currentData() == "custom"))
            pick.setVisible(False)
            w.update(file_combo=combo, file_pick=pick)
        elif key == "sessionize":
            sp = QSpinBox()
            sp.setRange(1, 10000)
            sp.setSuffix(" min idle gap")
            g.addWidget(sp, 0, 0)
            w["maximum_pause"] = sp
        elif key == "nsrlsvr":
            host, port, hsh, lbl = QLineEdit(), QSpinBox(), QComboBox(), QLineEdit()
            port.setRange(1, 65535)
            hsh.addItems(["md5", "sha1"])
            for r, (n, wd) in enumerate((("Host", host), ("Port", port), ("Hash", hsh), ("Label", lbl))):
                g.addWidget(label(n, "Faint"), r, 0)
                g.addWidget(wd, r, 1)
            w.update(host=host, port=port, hash=hsh, label=lbl)
        elif key == "bloom":
            f, hsh, lbl = PathPicker("open_file", "hashlookup-full.bloom"), QComboBox(), QLineEdit()
            hsh.addItems(["sha1", "md5", "sha256"])
            for r, (n, wd) in enumerate((("File", f), ("Hash", hsh), ("Label", lbl))):
                g.addWidget(label(n, "Faint"), r, 0)
                g.addWidget(wd, r, 1)
            w.update(file=f, hash=hsh, label=lbl)
        elif key == "virustotal":
            k, hsh, free = QLineEdit(), QComboBox(), QCheckBox("Free API rate limit (4/min)")
            k.setEchoMode(QLineEdit.Password)
            k.setPlaceholderText("API key - kept in memory only")
            hsh.addItems(["sha256", "sha1", "md5"])
            for r, (n, wd) in enumerate((("API key", k), ("Hash", hsh))):
                g.addWidget(label(n, "Faint"), r, 0)
                g.addWidget(wd, r, 1)
            g.addWidget(free, 2, 1)
            w.update(api_key=k, hash=hsh, free_rate_limit=free)
        v.addWidget(opts)
        opts.setVisible(False)
        cb.toggled.connect(opts.setVisible)
        w["opts"] = opts
        return box, w

    def _formats_changed(self):
        os_on = self.fmt_checks["opensearch"].isChecked() or self.fmt_checks["opensearch_ts"].isChecked()
        self.os_card.setVisible(os_on)

    def fill_catalog(self):
        cur = self.out_tz.currentText() or "UTC"
        self.out_tz.clear()
        self.out_tz.addItems(self.ctx.timezones())
        self.out_tz.completer().setFilterMode(Qt.MatchContains)
        self.out_tz.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.out_tz.setCurrentText(cur)
        self.lang.clear()
        self.lang.addItem("Auto", "")
        for l_ in self.ctx.cat("languages", []):
            self.lang.addItem(f"{l_['tag']} - {l_['description']}", l_["tag"])
        enabled = {o["name"]: o.get("enabled", True) for o in self.ctx.cat("outputs", [])}
        for k, cb in self.fmt_checks.items():
            if enabled and not enabled.get(k, False):
                cb.setEnabled(False)
                cb.setToolTip("Not available in this plaso installation")
        self.load()

    # ----------------------------------------------------------------- views
    def _render_views(self):
        views = self.model.opts["postprocess"].get("views") or []
        self.views.setRowCount(len(views))
        for r, v in enumerate(views):
            rng = " → ".join(x for x in (v.get("start", ""), v.get("end", "")) if x) or (
                f"pivot {v['slice']}" if v.get("slice") else "all time")
            vals = [v.get("name", ""), rng, commands.view_filter({"filter": v.get("filter")}) or "-",
                    options.OUTPUT_FORMATS.get(v.get("format") or "dynamic", {}).get("label", "")]
            for c, val in enumerate(vals):
                self.views.setItem(r, c, QTableWidgetItem(val))
        self.views.resizeColumnToContents(0)
        self.views.resizeColumnToContents(1)

    def add_view(self):
        d = ViewDialog(self)
        if d.exec():
            self.model.opts["postprocess"].setdefault("views", []).append(d.value())
            self._render_views()

    def edit_view(self):
        r = self.views.currentRow()
        views = self.model.opts["postprocess"].get("views") or []
        if 0 <= r < len(views):
            d = ViewDialog(self, views[r])
            if d.exec():
                views[r] = d.value()
                self._render_views()

    def remove_view(self):
        r = self.views.currentRow()
        views = self.model.opts["postprocess"].get("views") or []
        if 0 <= r < len(views):
            views.pop(r)
            self._render_views()

    # ------------------------------------------------------------ wizard API
    def load(self):
        p = self.model.opts["postprocess"]
        for k, cb in self.fmt_checks.items():
            cb.setChecked(k in (p.get("outputs") or []))
        self._formats_changed()
        self.out_tz.setCurrentText(p.get("output_time_zone") or "UTC")
        self.fields.setText(p.get("fields", ""))
        self.add_fields.setText(p.get("additional_fields", ""))
        self.custom_fields.setText(p.get("custom_fields", ""))
        self.include_all.setChecked(bool(p.get("include_all")))
        self.dynamic_time.setChecked(bool(p.get("dynamic_time")))
        self.fb_host.setChecked(bool(p.get("output_fallback_hostname")))
        self.fb_path.setChecked(bool(p.get("output_fallback_path")))
        self.lang.setCurrentIndex(max(0, self.lang.findData(p.get("language") or "")))
        self.formatters.setText(p.get("custom_formatter_definitions", ""))
        self.main_filter.setText(p.get("event_filter", ""))
        self.psort_mem.setValue(int(p.get("worker_memory_limit_gb") or 0))
        self.psort_extra.setText(p.get("extra_args", ""))
        o = p.get("opensearch") or {}
        self.os_server.setText(o.get("server", ""))
        self.os_port.setValue(int(o.get("port") or 9200))
        self.os_index.setText(o.get("index_name", ""))
        self.os_user.setText(o.get("user", ""))
        self.os_pass.setText(self.model.secrets.get("opensearch_password", ""))
        self.os_ssl.setChecked(bool(o.get("use_ssl")))
        self.os_ca.setText(o.get("ca_certificates_file_path", ""))
        self.os_prefix.setText(o.get("url_prefix", ""))
        self.os_tl.setText(str(o.get("timeline_identifier", "")))
        a = p.get("analysis") or {}
        for key, w in self.an.items():
            cfg = a.get(key) or {}
            w["enabled"].setChecked(bool(cfg.get("enabled")))
            w["opts"].setVisible(bool(cfg.get("enabled")))
            if key == "tagging":
                tf = cfg.get("tagging_file") or "tag_windows.txt"
                idx = w["file_combo"].findData(tf)
                if idx < 0:
                    w["file_combo"].setCurrentIndex(3)
                    w["file_pick"].setText(tf)
                else:
                    w["file_combo"].setCurrentIndex(idx)
            elif key == "sessionize":
                w["maximum_pause"].setValue(int(cfg.get("maximum_pause") or 10))
            elif key == "nsrlsvr":
                w["host"].setText(cfg.get("host", "localhost"))
                w["port"].setValue(int(cfg.get("port") or 9120))
                w["hash"].setCurrentText(cfg.get("hash", "md5"))
                w["label"].setText(cfg.get("label", "nsrl_present"))
            elif key == "bloom":
                w["file"].setText(cfg.get("file", ""))
                w["hash"].setCurrentText(cfg.get("hash", "sha1"))
                w["label"].setText(cfg.get("label", "bloom_present"))
            elif key == "virustotal":
                w["api_key"].setText(self.model.secrets.get("virustotal_api_key", ""))
                w["hash"].setCurrentText(cfg.get("hash", "sha256"))
                w["free_rate_limit"].setChecked(cfg.get("free_rate_limit", True))
        self._render_views()

    def store(self):
        p = self.model.opts["postprocess"]
        p["outputs"] = [k for k, cb in self.fmt_checks.items() if cb.isChecked()]
        p["output_time_zone"] = self.out_tz.currentText().strip() or "UTC"
        p["fields"] = self.fields.text().strip()
        p["additional_fields"] = self.add_fields.text().strip()
        p["custom_fields"] = self.custom_fields.text().strip()
        p["include_all"] = self.include_all.isChecked()
        p["dynamic_time"] = self.dynamic_time.isChecked()
        p["output_fallback_hostname"] = self.fb_host.isChecked()
        p["output_fallback_path"] = self.fb_path.isChecked()
        p["language"] = self.lang.currentData() or ""
        p["custom_formatter_definitions"] = self.formatters.text()
        p["event_filter"] = " ".join(self.main_filter.text().split())
        p["worker_memory_limit_gb"] = self.psort_mem.value()
        p["extra_args"] = self.psort_extra.text().strip()
        p["opensearch"] = {"server": self.os_server.text().strip() or "127.0.0.1", "port": self.os_port.value(),
                           "index_name": self.os_index.text().strip(), "user": self.os_user.text().strip(),
                           "use_ssl": self.os_ssl.isChecked(), "ca_certificates_file_path": self.os_ca.text(),
                           "url_prefix": self.os_prefix.text().strip(), "mappings": "", "flush_interval": 0,
                           "timeline_identifier": self.os_tl.text().strip()}
        self.model.secrets["opensearch_password"] = self.os_pass.text()
        a = p.setdefault("analysis", {})
        for key, w in self.an.items():
            cfg = a.setdefault(key, {})
            cfg["enabled"] = w["enabled"].isChecked()
            if key == "tagging":
                d = w["file_combo"].currentData()
                cfg["tagging_file"] = w["file_pick"].text() if d == "custom" else d
            elif key == "sessionize":
                cfg["maximum_pause"] = w["maximum_pause"].value()
            elif key == "nsrlsvr":
                cfg.update(host=w["host"].text().strip() or "localhost", port=w["port"].value(),
                           hash=w["hash"].currentText(), label=w["label"].text().strip() or "nsrl_present")
            elif key == "bloom":
                cfg.update(file=w["file"].text(), hash=w["hash"].currentText(),
                           label=w["label"].text().strip() or "bloom_present")
            elif key == "virustotal":
                cfg.update(hash=w["hash"].currentText(), free_rate_limit=w["free_rate_limit"].isChecked())
                self.model.secrets["virustotal_api_key"] = w["api_key"].text().strip()

    def validate(self) -> list[str]:
        errs = []
        self.store()
        p = self.model.opts["postprocess"]
        if not p["outputs"] and not p.get("views"):
            errs.append("Select at least one timeline format (or add a filtered timeline).")
        a = p["analysis"]
        if a["tagging"]["enabled"] and a["tagging"]["tagging_file"] not in ("tag_windows.txt", "tag_linux.txt",
                                                                             "tag_macos.txt"):
            if not os.path.isfile(a["tagging"]["tagging_file"] or ""):
                errs.append("Tagging: choose an existing custom tagging file.")
        if a["virustotal"]["enabled"] and not self.model.secrets.get("virustotal_api_key"):
            errs.append("VirusTotal: enter an API key.")
        if a["bloom"]["enabled"] and not os.path.isfile(a["bloom"].get("file") or ""):
            errs.append("Bloom: choose the bloom database file.")
        hashers = self.model.opts["extraction"].get("hashers")
        if (a["nsrlsvr"]["enabled"] or a["bloom"]["enabled"] or a["virustotal"]["enabled"]) and hashers == "none":
            errs.append("Hash lookups need hashing enabled (Processing > Hashing & archives).")
        return errs


class ExtrasPage(QWidget):
    title = "Extras"

    def __init__(self, model, ctx):
        super().__init__()
        self.model, self.ctx = model, ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        c = Card("Integrity & reporting", "Chain-of-custody friendly outputs.", "shield")
        self.hash_ev = QCheckBox("Hash evidence files before processing (MD5 + SHA-256, all segments)")
        self.hash_out = QCheckBox("Record SHA-256 of every output file in manifest.json")
        self.report = QCheckBox("Generate HTML case report and manifest per evidence item")
        self.pinfo = QCheckBox("Save detailed storage report (pinfo -v)")
        for w in (self.hash_ev, self.hash_out, self.report, self.pinfo):
            c.add(w)
        lay.addWidget(c)

        c = Card("Export files (image_export)", "Copy files out of the evidence by artifact, extension, name, "
                 "signature or date. Exports land in <evidence>\\export with a hashes.json.", "download")
        self.ie_on = QCheckBox("Export files")
        self.ie_on.setStyleSheet("QCheckBox { font-weight: 600; }")
        c.add(self.ie_on)
        self.ie_box = QWidget()
        v = QVBoxLayout(self.ie_box)
        v.setContentsMargins(0, 0, 0, 0)
        self.ie_art = Checklist(height=170, placeholder="Search artifact definitions…")
        v.addWidget(label("Artifact filters", "H3"))
        v.addWidget(self.ie_art)
        g = form_grid()
        self.ie_ext = QLineEdit()
        self.ie_ext.setPlaceholderText("e.g. exe,dll,ps1,evtx,lnk")
        form_row(g, 0, "Extensions", self.ie_ext)
        self.ie_names = QLineEdit()
        self.ie_names.setPlaceholderText("e.g. NTUSER.DAT,SAM,SYSTEM")
        form_row(g, 1, "File names", self.ie_names)
        self.ie_sig = QLineEdit()
        self.ie_sig.setPlaceholderText("e.g. exe_mz,pdf,zip  (image_export --signatures list)")
        form_row(g, 2, "Signatures", self.ie_sig)
        self.ie_dates = QPlainTextEdit()
        self.ie_dates.setFixedHeight(56)
        self.ie_dates.setPlaceholderText("One per line: TIME_VALUE,START,END  e.g. mtime,2024-01-01 00:00:00,2024-02-01 00:00:00")
        form_row(g, 3, "Date filters", self.ie_dates)
        self.ie_ff = PathPicker("open_file", "Path filter file")
        form_row(g, 4, "Filter file", self.ie_ff)
        row = QHBoxLayout()
        self.ie_dups = QCheckBox("Include duplicates")
        self.ie_nohash = QCheckBox("Skip hashes.json")
        row.addWidget(self.ie_dups)
        row.addWidget(self.ie_nohash)
        row.addStretch(1)
        form_row(g, 5, "", row)
        v.addLayout(g)
        c.add(self.ie_box)
        self.ie_on.toggled.connect(self.ie_box.setVisible)
        lay.addWidget(c)

        c = Card("Hayabusa (Sigma detections)", "Fast event-log threat hunting alongside the plaso timeline. "
                 "Event logs are exported from images automatically.", "zap")
        top = QHBoxLayout()
        self.hb_on = QCheckBox("Run Hayabusa csv-timeline")
        self.hb_on.setStyleSheet("QCheckBox { font-weight: 600; }")
        top.addWidget(self.hb_on)
        top.addStretch(1)
        self.hb_state = Pill("", "pending")
        top.addWidget(self.hb_state)
        cfg = button("Configure…", "Ghost", "settings")
        cfg.clicked.connect(lambda: self.ctx.navigate.emit("settings"))
        top.addWidget(cfg)
        c.add(top)
        self.hb_box = QWidget()
        g = form_grid()
        self.hb_box.setLayout(g)
        self.hb_profile = QComboBox()
        self.hb_profile.addItems(["minimal", "standard", "verbose", "all-field-info", "all-field-info-verbose",
                                  "super-verbose", "timesketch-minimal", "timesketch-verbose"])
        form_row(g, 0, "Output profile", self.hb_profile)
        self.hb_level = QComboBox()
        self.hb_level.addItems(["informational", "low", "medium", "high", "critical"])
        form_row(g, 1, "Minimum level", self.hb_level)
        self.hb_utc = QCheckBox("Timestamps in UTC")
        form_row(g, 2, "", self.hb_utc)
        self.hb_extra = QLineEdit()
        self.hb_extra.setPlaceholderText("Additional csv-timeline arguments")
        form_row(g, 3, "Extra arguments", self.hb_extra)
        c.add(self.hb_box)
        self.hb_on.toggled.connect(self.hb_box.setVisible)
        lay.addWidget(c)

        c = Card("Timesketch upload", "Upload each .plaso file to a Timesketch server for collaborative analysis.",
                 "cloud")
        top = QHBoxLayout()
        self.ts_on = QCheckBox("Upload to Timesketch")
        self.ts_on.setStyleSheet("QCheckBox { font-weight: 600; }")
        top.addWidget(self.ts_on)
        top.addStretch(1)
        self.ts_state = Pill("", "pending")
        top.addWidget(self.ts_state)
        c.add(top)
        self.ts_box = QWidget()
        g = form_grid()
        self.ts_box.setLayout(g)
        self.ts_host = QLineEdit()
        self.ts_host.setPlaceholderText("https://timesketch.example.org")
        form_row(g, 0, "Server URL", self.ts_host)
        self.ts_user = QLineEdit()
        form_row(g, 1, "Username", self.ts_user)
        self.ts_pass = QLineEdit()
        self.ts_pass.setEchoMode(QLineEdit.Password)
        self.ts_pass.setPlaceholderText("Kept in memory only")
        form_row(g, 2, "Password", self.ts_pass)
        self.ts_sid = QLineEdit()
        self.ts_sid.setPlaceholderText("Existing sketch ID (optional)")
        form_row(g, 3, "Sketch ID", self.ts_sid)
        self.ts_sname = QLineEdit()
        self.ts_sname.setPlaceholderText("Or a sketch name (reused if it exists, else created)")
        form_row(g, 4, "Sketch name", self.ts_sname)
        self.ts_tl = QLineEdit()
        form_row(g, 5, "Timeline name", self.ts_tl, "Tokens allowed, e.g. {case}_{evidence}")
        self.ts_wait = QCheckBox("Wait until Timesketch finished indexing")
        form_row(g, 6, "", self.ts_wait)
        c.add(self.ts_box)
        self.ts_on.toggled.connect(self.ts_box.setVisible)
        lay.addWidget(c)
        lay.addStretch(1)
        self.ctx.catalog_ready.connect(self.fill_catalog)
        self.ctx.settings_changed.connect(self.refresh_states)
        self.fill_catalog()

    def fill_catalog(self):
        arts = self.ctx.cat("artifacts", {}) or {}
        self.ie_art.set_items([(a["name"], a["name"], a.get("description", ""))
                               for a in arts.get("definitions", [])] if isinstance(arts, dict) else [])
        self.load()

    def refresh_states(self):
        hp = self.ctx.settings.get("hayabusa_path") or ""
        ok = bool(hp and os.path.isfile(hp))
        self.hb_state.set("Configured" if ok else "Not configured", "completed" if ok else "completed_with_errors")
        tsok = self.ctx.timesketch_available
        self.ts_state.set("Importer installed" if tsok else "Importer missing", "completed" if tsok else "failed")

    def load(self):
        x = self.model.opts["extras"]
        self.hash_ev.setChecked(bool(x.get("hash_evidence")))
        self.hash_out.setChecked(bool(x.get("hash_outputs", True)))
        self.report.setChecked(bool(x.get("report", True)))
        self.pinfo.setChecked(bool(x.get("pinfo", True)))
        ie = x.get("image_export") or {}
        self.ie_on.setChecked(bool(ie.get("enabled")))
        self.ie_box.setVisible(bool(ie.get("enabled")))
        self.ie_art.set_checked(ie.get("artifact_filters") or [])
        self.ie_ext.setText(ie.get("extensions", ""))
        self.ie_names.setText(ie.get("names", ""))
        self.ie_sig.setText(ie.get("signatures", ""))
        self.ie_dates.setPlainText("\n".join(ie.get("date_filters") or []))
        self.ie_ff.setText(ie.get("filter_file", ""))
        self.ie_dups.setChecked(bool(ie.get("include_duplicates")))
        self.ie_nohash.setChecked(bool(ie.get("no_hashes")))
        hb = x.get("hayabusa") or {}
        self.hb_on.setChecked(bool(hb.get("enabled")))
        self.hb_box.setVisible(bool(hb.get("enabled")))
        self.hb_profile.setCurrentText(hb.get("profile") or "standard")
        self.hb_level.setCurrentText(hb.get("min_level") or "informational")
        self.hb_utc.setChecked(hb.get("utc", True))
        self.hb_extra.setText(hb.get("extra_args", ""))
        ts = x.get("timesketch") or {}
        self.ts_on.setChecked(bool(ts.get("enabled")))
        self.ts_box.setVisible(bool(ts.get("enabled")))
        self.ts_host.setText(ts.get("host", ""))
        self.ts_user.setText(ts.get("username", ""))
        self.ts_pass.setText(self.model.secrets.get("timesketch_password", ""))
        self.ts_sid.setText(str(ts.get("sketch_id", "")))
        self.ts_sname.setText(ts.get("sketch_name", ""))
        self.ts_tl.setText(ts.get("timeline_name") or "{case}_{evidence}")
        self.ts_wait.setChecked(bool(ts.get("wait")))
        self.refresh_states()

    def store(self):
        x = self.model.opts["extras"]
        x["hash_evidence"] = self.hash_ev.isChecked()
        x["hash_outputs"] = self.hash_out.isChecked()
        x["report"] = self.report.isChecked()
        x["pinfo"] = self.pinfo.isChecked()
        x["image_export"] = {
            "enabled": self.ie_on.isChecked(), "artifact_filters": self.ie_art.checked(),
            "extensions": self.ie_ext.text().strip(), "names": self.ie_names.text().strip(),
            "signatures": self.ie_sig.text().strip(),
            "date_filters": [ln.strip() for ln in self.ie_dates.toPlainText().splitlines() if ln.strip()],
            "filter_file": self.ie_ff.text(), "include_duplicates": self.ie_dups.isChecked(),
            "no_hashes": self.ie_nohash.isChecked()}
        x["hayabusa"] = {"enabled": self.hb_on.isChecked(), "profile": self.hb_profile.currentText(),
                         "min_level": self.hb_level.currentText(), "utc": self.hb_utc.isChecked(),
                         "extra_args": self.hb_extra.text().strip()}
        x["timesketch"] = {"enabled": self.ts_on.isChecked(), "host": self.ts_host.text().strip(),
                           "username": self.ts_user.text().strip(), "sketch_id": self.ts_sid.text().strip(),
                           "sketch_name": self.ts_sname.text().strip(),
                           "timeline_name": self.ts_tl.text().strip() or "{case}_{evidence}",
                           "wait": self.ts_wait.isChecked()}
        self.model.secrets["timesketch_password"] = self.ts_pass.text()

    def validate(self) -> list[str]:
        self.store()
        errs = []
        x = self.model.opts["extras"]
        ie = x["image_export"]
        if ie["enabled"] and not (ie["artifact_filters"] or ie["extensions"] or ie["names"] or ie["signatures"]
                                  or ie["date_filters"] or ie["filter_file"]):
            errs.append("File export: choose at least one filter (artifact, extension, name, signature, date or filter file).")
        if x["timesketch"]["enabled"]:
            if not x["timesketch"]["host"]:
                errs.append("Timesketch: enter the server URL.")
            if not self.ctx.timesketch_available:
                errs.append("Timesketch: the importer is not installed (run setup.ps1).")
        return errs
