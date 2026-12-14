"""Wizard step 3: processing profile and every log2timeline option."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QCompleter, QDoubleSpinBox, QFrame, QGridLayout,
                               QHBoxLayout, QInputDialog, QLineEdit, QRadioButton, QSpinBox,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from studio import options

from .theme import T
from .widgets import (Card, Checklist, Collapsible, PathPicker, Pill, button, form_grid, form_row,
                      label)


def _meter(value: int, color: str) -> str:
    return "".join(f"<span style='color:{color if i < value else T['line2']}'>●</span>" for i in range(5))


class ProfileCard(QFrame):
    clicked = Signal(str)

    def __init__(self, p: dict):
        super().__init__()
        self.pid = p["id"]
        self.setObjectName("Card")
        self.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.addWidget(label(p["name"], "H3"))
        top.addStretch(1)
        if p.get("badge"):
            top.addWidget(Pill(p["badge"], "queued" if p["badge"] != "Recommended" else "completed"))
        if p.get("user"):
            top.addWidget(Pill("Custom", "pending"))
        lay.addLayout(top)
        s = label(p.get("summary", ""), "Muted", wrap=True)
        s.setMinimumHeight(48)
        s.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay.addWidget(s, 1)
        m = label(f"<span style='color:{T['faint']}'>Speed</span> {_meter(p.get('speed', 3), T['ok'])}"
                  f"&nbsp;&nbsp;&nbsp;<span style='color:{T['faint']}'>Depth</span> {_meter(p.get('depth', 3), T['accent'])}")
        m.setTextFormat(Qt.RichText)
        lay.addWidget(m)
        self.setMinimumHeight(140)

    def set_selected(self, on: bool):
        self.setProperty("selected", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, _e):
        self.clicked.emit(self.pid)


class ProcessingPage(QWidget):
    title = "Processing"

    def __init__(self, model, ctx):
        super().__init__()
        self.model, self.ctx = model, ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        head = QHBoxLayout()
        head.addWidget(label("Processing profile", "H2"))
        head.addStretch(1)
        save = button("Save as profile…", "Ghost", "save")
        save.clicked.connect(self.save_profile)
        head.addWidget(save)
        lay.addLayout(head)
        lay.addWidget(label("A profile fills in the options below. Fine-tune anything afterwards; "
                            "the Review step shows the exact commands.", "Muted", wrap=True))
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        lay.addLayout(self.grid)
        self.cards: list[ProfileCard] = []

        # ---------------- parsers
        self.sec_parsers = Collapsible("Parsers & presets", "Which plaso parsers and plugins run", icon_name="layers")
        b = self.sec_parsers.body
        mode = QHBoxLayout()
        self.p_auto = QRadioButton("Auto-detect by operating system")
        self.p_custom = QRadioButton("Choose presets / parsers / plugins")
        mode.addWidget(self.p_auto)
        mode.addWidget(self.p_custom)
        mode.addStretch(1)
        b.addLayout(mode)
        self.p_search = QLineEdit()
        self.p_search.setPlaceholderText("Search parsers and plugins… (e.g. prefetch, chrome, winreg/userassist)")
        self.p_search.setClearButtonEnabled(True)
        b.addWidget(self.p_search)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Name", "Description"])
        self.tree.setColumnWidth(0, 300)
        self.tree.setMinimumHeight(320)
        b.addWidget(self.tree)
        g = form_grid()
        self.p_exclude = QLineEdit()
        self.p_exclude.setPlaceholderText("e.g. filestat, winreg/bagmru")
        form_row(g, 0, "Exclude", self.p_exclude, "Comma separated parsers/plugins to exclude (prefixed with ! automatically)")
        self.p_expr = QLineEdit()
        form_row(g, 1, "Resulting --parsers", self.p_expr, "Edit directly for full control. Empty = auto-detect.")
        b.addLayout(g)
        self.p_auto.toggled.connect(self._parser_mode)
        self.p_search.textChanged.connect(self._filter_tree)
        self.tree.itemChanged.connect(self._tree_changed)
        self.p_exclude.textChanged.connect(self._rebuild_expr)
        self._tree_block = False
        lay.addWidget(self.sec_parsers)

        # ---------------- artifact filters
        self.sec_art = Collapsible("Targeted collection", "Process only files described by forensic artifact "
                                   "definitions, a filter file or YARA rules", icon_name="target")
        self.art_list = Checklist(height=230, placeholder="Search artifact definitions (e.g. EventLogs, Prefetch, Triage)…")
        self.sec_art.body.addWidget(label("Artifact filters (--artifact_filters)", "H3"))
        self.sec_art.body.addWidget(self.art_list)
        g = form_grid()
        self.art_file = PathPicker("open_file", "Text file with one artifact name per line")
        form_row(g, 0, "Artifact filters file", self.art_file)
        self.filter_file = PathPicker("open_file", "YAML or text path filter file", "Filter files (*.yaml *.yml *.txt);;All files (*)")
        form_row(g, 1, "Path filter file (-f)", self.filter_file)
        self.yara = PathPicker("open_file", "YARA rules file", "YARA (*.yar *.yara);;All files (*)")
        form_row(g, 2, "YARA rules", self.yara, "Matches appear in the yara_match field")
        self.custom_art = PathPicker("open_file", "Custom artifact definitions (.yaml) file")
        form_row(g, 3, "Custom artifacts", self.custom_art)
        self.art_defs = PathPicker("folder", "Replace bundled artifact definitions (folder)")
        form_row(g, 4, "Artifact definitions", self.art_defs)
        self.data_loc = PathPicker("folder", "Alternative plaso data folder")
        form_row(g, 5, "Data location", self.data_loc)
        self.sec_art.body.addLayout(g)
        self.art_list.changed.connect(self._update_summaries)
        lay.addWidget(self.sec_art)

        # ---------------- hashing & archives
        self.sec_hash = Collapsible("Hashing & archives", "File hashes, entropy and archive/container recursion",
                                    icon_name="hash")
        g = form_grid()
        self.h_mode = QComboBox()
        self.h_mode.addItems(["Plaso default", "None", "Selected"])
        form_row(g, 0, "Hashers", self.h_mode)
        hrow = QHBoxLayout()
        self.h_checks = {}
        for name in ("md5", "sha1", "sha256", "entropy"):
            cb = QCheckBox(name)
            hrow.addWidget(cb)
            self.h_checks[name] = cb
        hrow.addStretch(1)
        form_row(g, 1, "", hrow)
        self.h_limit = QSpinBox()
        self.h_limit.setRange(0, 1024 * 1024)
        self.h_limit.setSuffix(" MB")
        self.h_limit.setSpecialValueText("No limit")
        form_row(g, 2, "Skip hashing above", self.h_limit)
        arow = QHBoxLayout()
        self.a_checks = {}
        for name, desc in (("zip", "ZIP"), ("tar", "TAR"), ("iso9660", "ISO"), ("vhdi", "VHD/VHDX"), ("modi", "DMG")):
            cb = QCheckBox(desc)
            cb.setToolTip(f"Process files inside {desc} archives/images found in the evidence (slower)")
            arow.addWidget(cb)
            self.a_checks[name] = cb
        arow.addStretch(1)
        form_row(g, 3, "Open archives", arow, "Recurse into containers found inside the evidence. Slower.")
        self.skip_compressed = QCheckBox("Skip content of compressed streams (syslog.gz, .bz2 …)")
        form_row(g, 4, "", self.skip_compressed)
        self.sec_hash.body.addLayout(g)
        self.h_mode.currentIndexChanged.connect(self._hash_mode)
        lay.addWidget(self.sec_hash)

        # ---------------- time & language
        self.sec_time = Collapsible("Time zone & language", "How timestamps without zone information are read",
                                    icon_name="clock")
        g = form_grid()
        self.tz = QComboBox()
        self.tz.setEditable(True)
        self.tz.setInsertPolicy(QComboBox.NoInsert)
        form_row(g, 0, "Source time zone", self.tz, "Auto = detected from the evidence, else UTC")
        self.year = QSpinBox()
        self.year.setRange(0, 2100)
        self.year.setSpecialValueText("Auto")
        form_row(g, 1, "Preferred year", self.year, "For formats without a year (e.g. syslog)")
        self.codepage = QLineEdit()
        self.codepage.setPlaceholderText("e.g. cp1252 (default: auto)")
        form_row(g, 2, "Codepage", self.codepage)
        self.lang = QComboBox()
        self.lang.setEditable(True)
        form_row(g, 3, "Language", self.lang, "For Windows EventLog message strings")
        self.sec_time.body.addLayout(g)
        lay.addWidget(self.sec_time)

        # ---------------- windows / volumes
        self.sec_win = Collapsible("Volumes & Windows specifics", "Shadow copies, registry, event log resources",
                                   icon_name="disk")
        g = form_grid()
        self.vss_default = QComboBox()
        self.vss_default.addItems(["none", "all"])
        form_row(g, 0, "Shadow copies default", self.vss_default, "Applied to evidence that contains VSS (overridable per evidence)")
        self.winreg_bin = QCheckBox("Extract binary registry values (slower)")
        form_row(g, 1, "", self.winreg_bin)
        self.no_winevt = QCheckBox("Do not extract Windows EventLog message resources")
        form_row(g, 2, "", self.no_winevt)
        self.vfs = QComboBox()
        self.vfs.addItems(["auto", "fsntfs", "tsk", "fsext", "fsfat", "fshfs", "vsgpt"])
        form_row(g, 3, "File system back end", self.vfs)
        self.sector = QSpinBox()
        self.sector.setRange(0, 65536)
        self.sector.setSpecialValueText("Auto")
        form_row(g, 4, "Sector size", self.sector)
        self.sec_win.body.addLayout(g)
        lay.addWidget(self.sec_win)

        # ---------------- performance
        cpus = os.cpu_count() or 2
        self.sec_perf = Collapsible("Performance", f"This machine: {cpus} logical CPUs", icon_name="cpu")
        g = form_grid()
        self.workers = QSpinBox()
        self.workers.setRange(0, 128)
        self.workers.setSpecialValueText(f"Auto ({max(1, cpus - 1)} workers)")
        form_row(g, 0, "Worker processes", self.workers)
        self.mem = QDoubleSpinBox()
        self.mem.setRange(0, 512)
        self.mem.setDecimals(1)
        self.mem.setSuffix(" GB")
        self.mem.setSpecialValueText("Default (2 GB)")
        form_row(g, 1, "Memory per worker", self.mem, "Workers above the limit are restarted by plaso")
        self.timeout = QDoubleSpinBox()
        self.timeout.setRange(0, 1440)
        self.timeout.setSuffix(" min")
        self.timeout.setSpecialValueText("Default (15 min)")
        form_row(g, 2, "Worker timeout", self.timeout)
        self.single = QCheckBox("Single process mode (debugging; much slower)")
        form_row(g, 3, "", self.single)
        self.queue = QSpinBox()
        self.queue.setRange(0, 10_000_000)
        self.queue.setSpecialValueText("Default")
        form_row(g, 4, "Queue size", self.queue)
        self.buffer = QSpinBox()
        self.buffer.setRange(0, 1_000_000_000)
        self.buffer.setSpecialValueText("Default")
        form_row(g, 5, "Buffer size", self.buffer)
        self.tmpdir = PathPicker("folder", "Default system temp")
        form_row(g, 6, "Temporary directory", self.tmpdir, "Put it on a fast SSD with free space")
        self.debug = QCheckBox("Debug logging")
        form_row(g, 7, "", self.debug)
        self.extra = QLineEdit()
        self.extra.setPlaceholderText("Any additional log2timeline arguments")
        form_row(g, 8, "Extra arguments", self.extra)
        self.sec_perf.body.addLayout(g)
        lay.addWidget(self.sec_perf)
        lay.addStretch(1)

        self.ctx.catalog_ready.connect(self.fill_catalog)
        self.fill_profiles()
        self.fill_catalog()

    # -------------------------------------------------------------- profiles
    def fill_profiles(self):
        for c in self.cards:
            c.setParent(None)
        self.cards = []
        for i, p in enumerate(options.all_profiles()):
            card = ProfileCard(p)
            card.clicked.connect(self.select_profile)
            self.grid.addWidget(card, i // 3, i % 3)
            self.cards.append(card)
        self._mark_profile()

    def _mark_profile(self):
        for c in self.cards:
            c.set_selected(c.pid == self.model.profile_id)

    def select_profile(self, pid: str):
        self.store()
        self.model.apply_profile(pid)
        self._mark_profile()
        self.load()

    def save_profile(self):
        name, ok = QInputDialog.getText(self, "Save profile", "Profile name:")
        if not ok or not name.strip():
            return
        self.store()
        pid = "user_" + "".join(ch for ch in name.lower() if ch.isalnum())[:30]
        pp = self.model.opts["postprocess"]
        options.save_user_profile({
            "id": pid, "name": name.strip(), "badge": "", "summary": "Saved custom profile",
            "speed": 3, "depth": 3, "extraction": self.model.opts["extraction"],
            "postprocess": {"analysis": pp["analysis"], "outputs": pp["outputs"]},
            "extras": {}})
        self.model.profile_id = pid
        self.fill_profiles()

    # --------------------------------------------------------------- catalog
    def fill_catalog(self):
        cat = self.ctx.catalog or {}
        self._tree_block = True
        self.tree.clear()
        presets = QTreeWidgetItem(["Presets", "Named groups of parsers"])
        presets.setFlags(presets.flags() & ~Qt.ItemIsUserCheckable)
        for p in cat.get("presets", []):
            it = QTreeWidgetItem([p["name"], ", ".join(p.get("parsers", []))[:200]])
            it.setData(0, Qt.UserRole, p["name"])
            it.setToolTip(1, ", ".join(p.get("parsers", [])))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Unchecked)
            presets.addChild(it)
        parsers = QTreeWidgetItem(["Parsers", "Individual parsers and their plugins"])
        for p in cat.get("parsers", []):
            it = QTreeWidgetItem([p["name"], p.get("description", "")])
            it.setData(0, Qt.UserRole, p["name"])
            it.setToolTip(1, p.get("description", ""))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
            it.setCheckState(0, Qt.Unchecked)
            for pl in p.get("plugins", []):
                c = QTreeWidgetItem([pl["name"], pl.get("description", "")])
                c.setData(0, Qt.UserRole, pl["name"])
                c.setToolTip(1, pl.get("description", ""))
                c.setFlags(c.flags() | Qt.ItemIsUserCheckable)
                c.setCheckState(0, Qt.Unchecked)
                it.addChild(c)
            parsers.addChild(it)
        self.tree.addTopLevelItem(presets)
        self.tree.addTopLevelItem(parsers)
        presets.setExpanded(True)
        self._tree_block = False
        arts = cat.get("artifacts", {}).get("definitions", [])
        self.art_list.set_items([(a["name"], ("▣ " if a.get("group") else "") + a["name"],
                                  a.get("description", "") + (" [group]" if a.get("group") else ""))
                                 for a in arts])
        tz = self.tz.currentText()
        self.tz.clear()
        self.tz.addItem("Auto")
        self.tz.addItems(self.ctx.timezones())
        self.tz.completer().setFilterMode(Qt.MatchContains)
        self.tz.completer().setCompletionMode(QCompleter.PopupCompletion)
        if tz:
            self.tz.setCurrentText(tz)
        self.lang.clear()
        self.lang.addItem("Auto", "")
        for l_ in cat.get("languages", []):
            self.lang.addItem(f"{l_['tag']} - {l_['description']}", l_["tag"])
        self.load()

    # -------------------------------------------------------- parser tree
    def _parser_mode(self):
        custom = self.p_custom.isChecked()
        for w in (self.tree, self.p_search, self.p_exclude):
            w.setEnabled(custom)
        if not custom:
            self.p_expr.setText("")
        else:
            self._rebuild_expr()
        self._update_summaries()

    def _filter_tree(self, text):
        text = text.lower().strip()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                it = top.child(j)
                child_match = False
                for k in range(it.childCount()):
                    c = it.child(k)
                    m = not text or text in c.text(0).lower() or text in c.text(1).lower()
                    c.setHidden(not m)
                    child_match |= m and bool(text)
                m = not text or text in it.text(0).lower() or text in it.text(1).lower() or child_match
                it.setHidden(not m)
                if text and child_match:
                    it.setExpanded(True)

    def _tree_changed(self, _item, _col):
        if not self._tree_block:
            self._rebuild_expr()

    def _rebuild_expr(self):
        if not self.p_custom.isChecked():
            return
        parts = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                it = top.child(j)
                st = it.checkState(0)
                if st == Qt.Checked:
                    parts.append(it.data(0, Qt.UserRole))
                elif st == Qt.PartiallyChecked:
                    for k in range(it.childCount()):
                        c = it.child(k)
                        if c.checkState(0) == Qt.Checked:
                            parts.append(c.data(0, Qt.UserRole))
        for ex in self.p_exclude.text().split(","):
            ex = ex.strip().lstrip("!")
            if ex:
                parts.append("!" + ex)
        self.p_expr.setText(",".join(parts))
        self._update_summaries()

    def _apply_expr_to_tree(self, expr: str):
        tokens = [t.strip() for t in (expr or "").split(",") if t.strip()]
        include = {t.lower() for t in tokens if not t.startswith("!")}
        exclude = [t[1:] for t in tokens if t.startswith("!")]
        self._tree_block = True
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                it = top.child(j)
                name = (it.data(0, Qt.UserRole) or "").lower()
                if it.childCount():
                    any_child = False
                    for k in range(it.childCount()):
                        c = it.child(k)
                        on = name in include or (c.data(0, Qt.UserRole) or "").lower() in include
                        c.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
                        any_child |= on
                    if name in include:
                        it.setCheckState(0, Qt.Checked)
                else:
                    it.setCheckState(0, Qt.Checked if name in include else Qt.Unchecked)
        self._tree_block = False
        self.p_exclude.blockSignals(True)
        self.p_exclude.setText(", ".join(exclude))
        self.p_exclude.blockSignals(False)

    def _hash_mode(self):
        sel = self.h_mode.currentIndex() == 2
        for cb in self.h_checks.values():
            cb.setEnabled(sel)

    def _update_summaries(self):
        expr = self.p_expr.text().strip()
        self.sec_parsers.set_summary(expr[:60] + ("…" if len(expr) > 60 else "") if expr else "Auto-detect")
        n = len(self.art_list.checked())
        self.sec_art.set_summary(f"{n} artifact filter(s)" if n else "All files")

    # ------------------------------------------------------------ wizard API
    def load(self):
        e = self.model.opts["extraction"]
        self._mark_profile()
        expr = e.get("parsers") or ""
        if expr == "*":
            expr = ",".join(p["name"] for p in self.ctx.cat("parsers", []))
        self.p_custom.setChecked(bool(expr))
        self.p_auto.setChecked(not expr)
        self._apply_expr_to_tree(expr)
        self.p_expr.setText(expr)
        self._parser_mode()
        self.p_expr.setText(expr)
        self.art_list.set_checked(e.get("artifact_filters") or [])
        self.art_file.setText(e.get("artifact_filters_file", ""))
        self.filter_file.setText(e.get("filter_file", ""))
        self.yara.setText(e.get("yara_rules", ""))
        self.custom_art.setText(e.get("custom_artifact_definitions", ""))
        self.art_defs.setText(e.get("artifact_definitions", ""))
        self.data_loc.setText(e.get("data_location", ""))
        h = e.get("hashers") or "default"
        self.h_mode.setCurrentIndex(0 if h == "default" else 1 if h == "none" else 2)
        chosen = set(h.split(",")) if h not in ("default", "none", "all") else (
            set(self.h_checks) if h == "all" else set())
        for n, cb in self.h_checks.items():
            cb.setChecked(n in chosen)
        self._hash_mode()
        self.h_limit.setValue(int((e.get("hasher_file_size_limit") or 0) / (1024 * 1024)))
        arch = e.get("archives") or "none"
        for n, cb in self.a_checks.items():
            cb.setChecked(arch == "all" or n in arch.split(","))
        self.skip_compressed.setChecked(bool(e.get("skip_compressed_streams")))
        self.tz.setCurrentText(e.get("timezone") or "Auto")
        self.year.setValue(int(e.get("preferred_year") or 0))
        self.codepage.setText(e.get("codepage", ""))
        idx = self.lang.findData(e.get("language") or "")
        self.lang.setCurrentIndex(max(0, idx))
        self.vss_default.setCurrentText(e.get("vss_default") or "none")
        self.winreg_bin.setChecked(bool(e.get("extract_winreg_binary")))
        self.no_winevt.setChecked(bool(e.get("no_extract_winevt_resources")))
        self.vfs.setCurrentText(e.get("vfs_back_end") or "auto")
        self.sector.setValue(int(e.get("sector_size") or 0))
        self.workers.setValue(int(e.get("workers") or 0))
        self.mem.setValue(float(e.get("worker_memory_limit_gb") or 0))
        self.timeout.setValue(float(e.get("worker_timeout_min") or 0))
        self.single.setChecked(bool(e.get("single_process")))
        self.queue.setValue(int(e.get("queue_size") or 0))
        self.buffer.setValue(int(e.get("buffer_size") or 0))
        self.tmpdir.setText(e.get("temporary_directory", ""))
        self.debug.setChecked(bool(e.get("debug")))
        self.extra.setText(e.get("extra_args", ""))
        self._update_summaries()

    def store(self):
        e = self.model.opts["extraction"]
        e["parsers"] = self.p_expr.text().strip() if self.p_custom.isChecked() else ""
        e["artifact_filters"] = self.art_list.checked()
        e["artifact_filters_file"] = self.art_file.text()
        e["filter_file"] = self.filter_file.text()
        e["yara_rules"] = self.yara.text()
        e["custom_artifact_definitions"] = self.custom_art.text()
        e["artifact_definitions"] = self.art_defs.text()
        e["data_location"] = self.data_loc.text()
        hm = self.h_mode.currentIndex()
        if hm == 0:
            e["hashers"] = "default"
        elif hm == 1:
            e["hashers"] = "none"
        else:
            sel = [n for n, cb in self.h_checks.items() if cb.isChecked()]
            e["hashers"] = ",".join(sel) if sel else "none"
        e["hasher_file_size_limit"] = self.h_limit.value() * 1024 * 1024
        arch = [n for n, cb in self.a_checks.items() if cb.isChecked()]
        e["archives"] = ",".join(arch) if arch else "none"
        e["skip_compressed_streams"] = self.skip_compressed.isChecked()
        tz = self.tz.currentText().strip()
        e["timezone"] = "" if tz in ("", "Auto") else tz
        e["preferred_year"] = self.year.value()
        e["codepage"] = self.codepage.text().strip()
        e["language"] = self.lang.currentData() or ""
        e["vss_default"] = self.vss_default.currentText()
        e["extract_winreg_binary"] = self.winreg_bin.isChecked()
        e["no_extract_winevt_resources"] = self.no_winevt.isChecked()
        e["vfs_back_end"] = self.vfs.currentText()
        e["sector_size"] = self.sector.value()
        e["workers"] = self.workers.value()
        e["worker_memory_limit_gb"] = self.mem.value()
        e["worker_timeout_min"] = self.timeout.value()
        e["single_process"] = self.single.isChecked()
        e["queue_size"] = self.queue.value()
        e["buffer_size"] = self.buffer.value()
        e["temporary_directory"] = self.tmpdir.text()
        e["debug"] = self.debug.isChecked()
        e["extra_args"] = self.extra.text().strip()

    def validate(self) -> list[str]:
        errs = []
        tz = self.tz.currentText().strip()
        if tz and tz != "Auto" and self.ctx.catalog and tz not in self.ctx.timezones():
            errs.append(f"Unknown time zone '{tz}'.")
        for picker, what in ((self.yara, "YARA rules"), (self.filter_file, "Filter file"),
                             (self.custom_art, "Custom artifacts"), (self.art_file, "Artifact filters file")):
            if picker.text() and not os.path.isfile(picker.text()):
                errs.append(f"{what} file not found: {picker.text()}")
        if self.p_custom.isChecked() and not self.p_expr.text().strip():
            errs.append("Select at least one preset, parser or plugin (or switch to auto-detect).")
        return errs
