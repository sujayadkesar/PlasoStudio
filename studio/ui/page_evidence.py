"""Wizard step 2: evidence selection and scanning."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLineEdit,
                               QMenu, QRadioButton, QVBoxLayout, QWidget)

from studio import core, jobs

from . import icons
from .theme import T
from .widgets import Card, Pill, Spinner, button, label, run_async, tool_button

IMAGE_FILTER = ("Evidence (*.E01 *.Ex01 *.L01 *.Lx01 *.s01 *.dd *.raw *.img *.001 *.bin *.vmdk *.vhd *.vhdx "
                "*.qcow *.qcow2 *.dmg *.iso *.aff4 *.evtx *.plaso *.body *.txt *.log);;Plaso storage (*.plaso);;"
                "All files (*)")
KIND_ICON = {"image": "disk", "device": "disk", "directory": "folder", "file": "file", "storage": "database"}
KIND_TEXT = {"image": "Disk image", "device": "Device", "directory": "Folder", "file": "File",
             "storage": "Plaso storage"}


class EvidenceCard(QFrame):
    removed = Signal(object)
    changed = Signal()

    def __init__(self, ev: dict):
        super().__init__()
        self.ev = ev
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(10)
        self.icon = label()
        top.addWidget(self.icon)
        self.name = QLineEdit(ev.get("name", ""))
        self.name.setToolTip("Evidence name, used in folder and file names")
        self.name.setMaximumWidth(280)
        self.name.textChanged.connect(self._name_changed)
        top.addWidget(self.name)
        self.kind_pill = Pill("", "pending")
        top.addWidget(self.kind_pill)
        self.size_lbl = label("", "Muted")
        top.addWidget(self.size_lbl)
        top.addStretch(1)
        self.spinner = Spinner(16)
        top.addWidget(self.spinner)
        self.status_pill = Pill("Scanning…", "running")
        top.addWidget(self.status_pill)
        rescan = tool_button("refresh", "Re-scan")
        rescan.clicked.connect(lambda: self.scan())
        top.addWidget(rescan)
        rm = tool_button("trash", "Remove", T["err"])
        rm.clicked.connect(lambda: self.removed.emit(self))
        top.addWidget(rm)
        lay.addLayout(top)

        self.path_lbl = label(ev["path"], "Faint", selectable=True)
        self.path_lbl.setObjectName("Mono")
        lay.addWidget(self.path_lbl)
        self.summary = label("", "Muted", wrap=True)
        lay.addWidget(self.summary)
        self.hints = QVBoxLayout()
        self.hints.setSpacing(6)
        lay.addLayout(self.hints)
        self.opts = QVBoxLayout()
        self.opts.setSpacing(8)
        lay.addLayout(self.opts)
        self.refresh_header()

    # ------------------------------------------------------------- display
    def refresh_header(self):
        kind = self.ev.get("kind") or jobs.classify_path(self.ev["path"])
        self.icon.setPixmap(icons.pixmap(KIND_ICON.get(kind, "file"), T["accent"], 22))
        fmt = (self.ev.get("scan") or {}).get("format")
        self.kind_pill.set(KIND_TEXT.get(kind, kind) + (f" · {fmt}" if fmt and fmt not in ("OS",) else ""), "queued")
        size = (self.ev.get("scan") or {}).get("size")
        if size is None and os.path.isfile(self.ev["path"]):
            size = os.path.getsize(self.ev["path"])
        self.size_lbl.setText(core.human_bytes(size) if size else "")

    def _name_changed(self, t):
        self.ev["name"] = core.sanitize_component(t or core.evidence_display_name(self.ev["path"]))
        self.changed.emit()

    def set_status(self, status: str, text: str):
        self.ev["status"] = status
        self.spinner.setVisible(status == "scanning")
        mapping = {"scanning": "running", "ready": "completed", "locked": "completed_with_errors",
                   "error": "failed"}
        self.status_pill.set(text, mapping.get(status, "pending"))
        self.changed.emit()

    def _clear(self, layout):
        while layout.count():
            it = layout.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
            elif it.layout():
                self._clear(it.layout())

    # --------------------------------------------------------------- scan
    def scan(self):
        path = self.ev["path"]
        if path.lower().endswith(".plaso") and os.path.isfile(path):
            self.ev.update({"kind": "storage", "scan": {"source_type": "plaso storage",
                                                       "size": os.path.getsize(path)}})
            self.ev.setdefault("work_on_copy", True)
            self.refresh_header()
            self.set_status("ready", "Ready")
            self.build_options()
            return
        self.set_status("scanning", "Scanning…")
        creds = self.ev.get("_credentials") or []
        run_async(jobs.scan_evidence, path, creds, on_done=self._scanned,
                  on_error=lambda msg: self._scanned({"ok": False, "error": msg.splitlines()[0]}))

    def _scanned(self, res: dict):
        try:
            self.isVisible()
        except RuntimeError:  # card was removed while scanning
            return
        if not res.get("ok"):
            self.ev["error"] = res.get("error")
            self.set_status("error", "Cannot read")
            self.summary.setText(res.get("error") or "Unknown error")
            self.build_options()
            return
        self.ev["kind"] = res.get("kind")
        self.ev["scan"] = {k: res.get(k) for k in ("source_type", "format", "size", "partitions", "snapshots",
                                                   "volumes", "encrypted", "file_systems")}
        self.ev["hints"] = res.get("hints") or []
        self.ev.pop("error", None)
        locked = [e for e in res.get("encrypted") or [] if e.get("locked")]
        self.refresh_header()
        if locked:
            self.set_status("locked", "Needs credentials")
        else:
            self.set_status("ready", "Ready")
        self.build_options()

    # ------------------------------------------------------------- options
    def build_options(self):
        self._clear(self.hints)
        self._clear(self.opts)
        scan = self.ev.get("scan") or {}
        parts = []
        if self.ev.get("kind") == "storage":
            parts.append("Existing plaso storage file - extraction is skipped; analysis and timelines are produced from it.")
        if scan.get("file_systems"):
            fss = sorted({f["type"] for f in scan["file_systems"]})
            parts.append("File systems: " + ", ".join(fss))
        if scan.get("partitions"):
            parts.append(f"{len(scan['partitions'])} partition(s)")
        if scan.get("snapshots"):
            parts.append(f"{len(scan['snapshots'])} shadow copies")
        if scan.get("volumes"):
            parts.append(f"{len(scan['volumes'])} logical volume(s)")
        if scan.get("encrypted"):
            parts.append("Encrypted: " + ", ".join(e["type"] for e in scan["encrypted"]))
        if not self.ev.get("error"):
            self.summary.setText("   •   ".join(parts))
        for h in self.ev.get("hints") or []:
            self.hints.addWidget(label(h, "Hint", wrap=True))

        if self.ev.get("kind") == "storage":
            cb = QCheckBox("Work on a copy (recommended - analysis plugins write tags into the storage file)")
            cb.setChecked(self.ev.get("work_on_copy", True))
            cb.toggled.connect(lambda v: self.ev.__setitem__("work_on_copy", v))
            self.opts.addWidget(cb)

        if len(scan.get("partitions") or []) > 1:
            self.opts.addWidget(self._selector("Partitions", "partitions", scan["partitions"],
                                               lambda p: f"{p['id']}  {p.get('fs') or 'unknown'}  "
                                                         f"{core.human_bytes(p.get('size'))}"))
        if len(scan.get("volumes") or []) > 1:
            self.opts.addWidget(self._selector("Volumes", "volumes", scan["volumes"],
                                               lambda v: f"{v['id']}  {v.get('name') or ''}  {v.get('fs') or ''}"))
        if scan.get("snapshots"):
            self.opts.addWidget(self._vss_selector(scan["snapshots"]))
        enc = scan.get("encrypted") or []
        if enc:
            self.opts.addWidget(self._credentials(enc))

    def _selector(self, title, key, items, fmt):
        box = QFrame()
        box.setObjectName("SubCard")
        v = QVBoxLayout(box)
        v.setContentsMargins(12, 10, 12, 10)
        row = QHBoxLayout()
        row.addWidget(label(title, "H3"))
        r_all = QRadioButton("All")
        r_sel = QRadioButton("Selected:")
        row.addWidget(r_all)
        row.addWidget(r_sel)
        row.addStretch(1)
        v.addLayout(row)
        checks = []
        flow = QHBoxLayout()
        current = self.ev.get(key) or "all"
        chosen = set(current.split(",")) if current != "all" else set()
        for it in items:
            cb = QCheckBox(fmt(it))
            cb.setProperty("idx", str(it.get("index")))
            cb.setChecked(current == "all" or str(it.get("index")) in chosen)
            flow.addWidget(cb)
            checks.append(cb)
        flow.addStretch(1)
        v.addLayout(flow)

        def sync():
            if r_all.isChecked():
                self.ev[key] = "all"
                for c in checks:
                    c.setEnabled(False)
            else:
                for c in checks:
                    c.setEnabled(True)
                sel = [c.property("idx") for c in checks if c.isChecked()]
                self.ev[key] = ",".join(sel) if sel else "all"
            self.changed.emit()

        (r_all if current == "all" else r_sel).setChecked(True)
        r_all.toggled.connect(lambda _: sync())
        for c in checks:
            c.toggled.connect(lambda _: sync())
        sync()
        return box

    def _vss_selector(self, snaps):
        box = QFrame()
        box.setObjectName("SubCard")
        v = QVBoxLayout(box)
        v.setContentsMargins(12, 10, 12, 10)
        row = QHBoxLayout()
        row.addWidget(label("Volume Shadow Copies", "H3"))
        combo = QComboBox()
        combo.addItems(["Skip shadow copies", "All shadow copies", "Selected shadow copies"])
        row.addWidget(combo)
        only = QCheckBox("Only shadow copies (skip the live volume)")
        row.addWidget(only)
        row.addStretch(1)
        v.addLayout(row)
        checks = []
        grid = QVBoxLayout()
        for s in snaps:
            cb = QCheckBox(f"{s['id']}   created {s.get('created') or '?'}   {core.human_bytes(s.get('size'))}")
            cb.setProperty("idx", str(s.get("index")))
            grid.addWidget(cb)
            checks.append(cb)
        v.addLayout(grid)
        cur = self.ev.get("vss") or "none"
        if cur == "none":
            combo.setCurrentIndex(0)
        elif cur == "all":
            combo.setCurrentIndex(1)
        else:
            combo.setCurrentIndex(2)
            for c in checks:
                c.setChecked(c.property("idx") in cur.split(","))
        only.setChecked(bool(self.ev.get("vss_only")))

        def sync():
            i = combo.currentIndex()
            for c in checks:
                c.setVisible(i == 2)
            only.setEnabled(i != 0)
            if i == 0:
                self.ev["vss"] = "none"
            elif i == 1:
                self.ev["vss"] = "all"
            else:
                sel = [c.property("idx") for c in checks if c.isChecked()]
                self.ev["vss"] = ",".join(sel) if sel else "none"
            self.ev["vss_only"] = only.isChecked() and i != 0
            self.changed.emit()

        combo.currentIndexChanged.connect(lambda _: sync())
        only.toggled.connect(lambda _: sync())
        for c in checks:
            c.toggled.connect(lambda _: sync())
        sync()
        return box

    def _credentials(self, enc):
        box = QFrame()
        box.setObjectName("SubCard")
        v = QVBoxLayout(box)
        v.setContentsMargins(12, 10, 12, 10)
        locked = any(e.get("locked") for e in enc)
        head = QHBoxLayout()
        ic = label()
        ic.setPixmap(icons.pixmap("lock" if locked else "unlock", T["warn"] if locked else T["ok"], 16))
        head.addWidget(ic)
        names = {"BDE": "BitLocker", "FVDE": "FileVault", "CS": "FileVault (Core Storage)", "LUKSDE": "LUKS",
                 "APFS": "APFS encrypted volume"}
        kinds = list(dict.fromkeys(names.get(e["type"], e["type"]) for e in enc))
        head.addWidget(label("Encrypted volume - " + ", ".join(kinds), "H3"))
        head.addStretch(1)
        state = Pill("Locked" if locked else "Unlocked", "completed_with_errors" if locked else "completed")
        head.addWidget(state)
        v.addLayout(head)
        row = QHBoxLayout()
        ctype = QComboBox()
        plaso_types = ["password", "recovery_password", "startup_key", "key_data"]  # what log2timeline accepts
        types = [t for t in plaso_types if t in {t for e in enc for t in (e.get("credential_types") or [])}]
        types = types or plaso_types
        labels = {"password": "Password", "recovery_password": "Recovery key (48 digits)",
                  "startup_key": "Startup key file (.BEK)", "key_data": "Key data (hex)"}
        for t in types:
            ctype.addItem(labels.get(t, t), t)
        row.addWidget(ctype)
        secret = QLineEdit()
        secret.setEchoMode(QLineEdit.Password)
        secret.setPlaceholderText("Kept in memory only; never written to disk or shown in commands")
        row.addWidget(secret, 1)
        b = button("Unlock && re-scan", "Primary", "unlock")
        row.addWidget(b)
        v.addLayout(row)
        have = len(self.ev.get("_credentials") or [])
        if have:
            v.addWidget(label(f"{have} credential(s) supplied for this evidence.", "Faint"))

        def unlock():
            val = secret.text()
            if not val:
                return
            t = ctype.currentData()
            if t == "startup_key" and not os.path.isfile(val):
                path, _ = QFileDialog.getOpenFileName(self, "Startup key file", "", "BitLocker key (*.BEK);;All files (*)")
                if not path:
                    return
                val = path
            creds = [c for c in (self.ev.get("_credentials") or []) if c[0] != t]
            creds.append([t, val])
            self.ev["_credentials"] = creds
            self.scan()

        b.clicked.connect(unlock)
        secret.returnPressed.connect(unlock)
        return box


class EvidencePage(QWidget):
    title = "Evidence"

    def __init__(self, model, ctx):
        super().__init__()
        self.model, self.ctx = model, ctx
        self.cards: list[EvidenceCard] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        self.drop = QFrame()
        self.drop.setObjectName("DropZone")
        self.drop.setAcceptDrops(True)
        self.drop.dragEnterEvent = self._drag_enter
        self.drop.dragLeaveEvent = self._drag_leave
        self.drop.dropEvent = self._drop
        dl = QVBoxLayout(self.drop)
        dl.setContentsMargins(24, 26, 24, 26)
        dl.setSpacing(8)
        ic = label()
        ic.setPixmap(icons.pixmap("upload", T["accent"], 34))
        ic.setAlignment(Qt.AlignCenter)
        dl.addWidget(ic)
        t = label("Drop disk images, folders, files or .plaso storage here", "H2")
        t.setAlignment(Qt.AlignCenter)
        dl.addWidget(t)
        s = label("E01/Ex01, raw/dd, split .001, VMDK, VHD/VHDX, QCOW, DMG, ISO, KAPE/Velociraptor triage "
                  "folders, single logs, physical disks and existing .plaso files", "Muted", wrap=True)
        s.setAlignment(Qt.AlignCenter)
        dl.addWidget(s)
        row = QHBoxLayout()
        row.addStretch(1)
        b1 = button("Add image or file…", "Primary", "file")
        b1.clicked.connect(self.add_files)
        row.addWidget(b1)
        b2 = button("Add folder…", None, "folder")
        b2.clicked.connect(self.add_folder)
        row.addWidget(b2)
        self.b3 = button("Add disk / volume…", None, "disk")
        self.b3.clicked.connect(self.add_device)
        row.addWidget(self.b3)
        row.addStretch(1)
        dl.addLayout(row)
        lay.addWidget(self.drop)

        self.summary = label("", "Muted")
        lay.addWidget(self.summary)
        self.list_lay = QVBoxLayout()
        self.list_lay.setSpacing(10)
        lay.addLayout(self.list_lay)
        lay.addStretch(1)

    # -------------------------------------------------------------- adding
    def _drag_enter(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.drop.setProperty("active", True)
            self.drop.style().polish(self.drop)

    def _drag_leave(self, _e):
        self.drop.setProperty("active", False)
        self.drop.style().polish(self.drop)

    def _drop(self, e):
        self._drag_leave(e)
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        self.add_paths(paths)

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Select evidence", "", IMAGE_FILTER)
        self.add_paths(paths)

    def add_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Select evidence folder")
        if path:
            self.add_paths([path])

    def add_device(self):
        self.b3.setEnabled(False)
        run_async(jobs.list_physical_drives, on_done=self._show_devices,
                  on_error=lambda _m: self._show_devices([]))

    def _show_devices(self, drives):
        self.b3.setEnabled(True)
        menu = QMenu(self)
        if not jobs.is_admin():
            a = menu.addAction("Run Plaso Studio as Administrator to read devices")
            a.setEnabled(False)
            menu.addSeparator()
        for d in drives:
            act = menu.addAction(f"{d['label']}   {d['path']}   {core.human_bytes(d.get('size'))}")
            act.triggered.connect(lambda _=False, p=d["path"]: self.add_paths([p]))
        if not drives:
            menu.addAction("No devices found").setEnabled(False)
        menu.exec(self.b3.mapToGlobal(self.b3.rect().bottomLeft()))

    def add_paths(self, paths):
        existing = {os.path.normcase(e["path"]) for e in self.model.evidence}
        for p in paths:
            if not p:
                continue
            p = os.path.normpath(p) if not p.startswith("\\\\.\\") else p
            if os.path.normcase(p) in existing:
                continue
            name = core.sanitize_component(core.evidence_display_name(p))
            names = {e["name"].lower() for e in self.model.evidence}
            base, n = name, 2
            while name.lower() in names:
                name = f"{base}_{n}"
                n += 1
            ev = {"path": p, "name": name, "kind": jobs.classify_path(p), "status": "scanning",
                  "partitions": "all", "volumes": "all",
                  "vss": self.model.opts["extraction"].get("vss_default") or "none"}
            self.model.evidence.append(ev)
            self._add_card(ev, scan=True)
        self.update_summary()

    def _add_card(self, ev, scan=False):
        card = EvidenceCard(ev)
        card.removed.connect(self.remove_card)
        card.changed.connect(self.update_summary)
        self.cards.append(card)
        self.list_lay.addWidget(card)
        if scan:
            card.scan()
        else:
            card.set_status(ev.get("status") or "ready", "Ready" if ev.get("status") == "ready" else ev.get("status", ""))
            card.build_options()
        return card

    def remove_card(self, card):
        if card.ev in self.model.evidence:
            self.model.evidence.remove(card.ev)
        self.cards.remove(card)
        card.setParent(None)
        card.deleteLater()
        self.update_summary()

    def update_summary(self):
        evs = self.model.evidence
        if not evs:
            self.summary.setText("No evidence added yet.")
            return
        total = 0
        for e in evs:
            size = (e.get("scan") or {}).get("size")
            if size:
                total += size
        scanning = sum(1 for e in evs if e.get("status") == "scanning")
        locked = sum(1 for e in evs if e.get("status") == "locked")
        errors = sum(1 for e in evs if e.get("status") == "error")
        bits = [f"{len(evs)} evidence item(s)", f"{core.human_bytes(total)} total" if total else ""]
        if scanning:
            bits.append(f"{scanning} scanning")
        if locked:
            bits.append(f"{locked} need credentials")
        if errors:
            bits.append(f"{errors} unreadable")
        self.summary.setText("   •   ".join(b for b in bits if b))

    # ----------------------------------------------------------- wizard API
    def load(self):
        if [id(c.ev) for c in self.cards] != [id(e) for e in self.model.evidence]:
            for c in list(self.cards):
                c.setParent(None)
            self.cards = []
            for ev in self.model.evidence:
                self._add_card(ev, scan=ev.get("status") in (None, "scanning"))
        self.update_summary()

    def store(self):
        pass

    def validate(self) -> list[str]:
        errs = []
        evs = self.model.evidence
        if not evs:
            errs.append("Add at least one evidence item.")
        if any(e.get("status") == "scanning" for e in evs):
            errs.append("Wait for evidence scanning to finish.")
        for e in evs:
            if e.get("status") == "error":
                errs.append(f"'{e['name']}' cannot be read: {e.get('error')}")
            if e.get("status") == "locked":
                errs.append(f"'{e['name']}' has a locked encrypted volume - supply credentials or remove it.")
        return errs
