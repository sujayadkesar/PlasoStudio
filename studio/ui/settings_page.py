"""Settings page."""
from __future__ import annotations

import os

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QListWidget, QSpinBox,
                               QVBoxLayout, QWidget)

from studio import APP_VERSION, TESTED_PLASO_VERSION, core, jobs, options

from .widgets import Card, PathPicker, Pill, button, form_grid, form_row, label, run_async, scroll_wrap

HAYABUSA_URL = "https://github.com/Yamato-Security/hayabusa/releases"
TLE_URL = "https://ericzimmerman.github.io/"


def _open_licenses():
    """Open the bundled license folder (standalone build) or the notices file (source checkout)."""
    import sys
    here = os.path.dirname(os.path.abspath(sys.executable if core.FROZEN else __file__))
    for path in (os.path.join(here, "licenses"),
                 os.path.join(here, "THIRD-PARTY-NOTICES.md"),
                 os.path.normpath(os.path.join(here, "..", "..", "THIRD-PARTY-NOTICES.md"))):
        if os.path.exists(path):
            core.open_path(path)
            return
    QDesktopServices.openUrl(QUrl("https://github.com/sujayadkesar/PlasoStudio/blob/main/THIRD-PARTY-NOTICES.md"))


class SettingsPage(QWidget):
    def __init__(self, ctx, recheck):
        super().__init__()
        self.ctx = ctx
        self.recheck = recheck
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 18)
        outer.setSpacing(10)
        outer.addWidget(label("Settings", "H1"))
        outer.addWidget(label("Defaults for new runs, integrations and the plaso environment.", "Muted"))
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 6, 8, 0)
        lay.setSpacing(14)

        # environment
        c = Card("plaso environment", "Plaso Studio runs plaso from this Python interpreter.", "cpu")
        top = QHBoxLayout()
        self.env_pill = Pill("Checking…", "running")
        top.addWidget(self.env_pill)
        self.env_lbl = label("", "Muted", wrap=True)
        top.addWidget(self.env_lbl, 1)
        c.add(top)
        g = form_grid()
        self.py = PathPicker("open_file", "Default: the interpreter running Plaso Studio", "python.exe (python.exe)")
        py_lbl = form_row(g, 0, "Python interpreter", self.py, "Leave empty to use the bundled .venv")
        c.add(g)
        if core.FROZEN:  # the standalone build carries its own plaso engine
            py_lbl.hide()
            self.py.parentWidget().hide()
        row = QHBoxLayout()
        b = button("Run self-test", None, "check-circle")
        b.clicked.connect(self.self_test)
        row.addWidget(b)
        self.b_cat = button("Rebuild catalog", None, "refresh", "Re-read parsers, presets and plugins from plaso")
        self.b_cat.clicked.connect(self.rebuild_catalog)
        row.addWidget(self.b_cat)
        row.addStretch(1)
        self.cat_lbl = label("", "Faint")
        row.addWidget(self.cat_lbl)
        c.add(row)
        lay.addWidget(c)

        # defaults
        c = Card("Defaults for new runs", "", "settings")
        g = form_grid()
        self.out_root = PathPicker("folder", "Where case folders are created")
        form_row(g, 0, "Output folder", self.out_root)
        self.examiner = QLineEdit()
        form_row(g, 1, "Examiner", self.examiner)
        self.profile = QComboBox()
        form_row(g, 2, "Default profile", self.profile)
        self.workers = QSpinBox()
        self.workers.setRange(0, 128)
        self.workers.setSpecialValueText("Automatic")
        form_row(g, 3, "Worker processes", self.workers)
        self.tmp = PathPicker("folder", "Default: system temp")
        form_row(g, 4, "Temporary directory", self.tmp, "A fast SSD with free space speeds up extraction")
        self.n_job = QLineEdit()
        form_row(g, 5, "Run folder template", self.n_job)
        self.n_ev = QLineEdit()
        form_row(g, 6, "Evidence folder template", self.n_ev)
        self.n_file = QLineEdit()
        form_row(g, 7, "File prefix template", self.n_file,
                 "Tokens: " + ", ".join("{" + k + "}" for k in core.TOKENS))
        c.add(g)
        lay.addWidget(c)

        # integrations
        c = Card("Integrations", "Optional tools that run alongside plaso.", "zap")
        g = form_grid()
        self.hayabusa = PathPicker("open_file", "hayabusa-x.y.z-win-x64.exe", "Executables (*.exe);;All files (*)")
        form_row(g, 0, "Hayabusa executable", self.hayabusa)
        link = button("Get Hayabusa", "Ghost", "external")
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(HAYABUSA_URL)))
        g.addWidget(link, 0, 2)
        self.tle = PathPicker("open_file", "TimelineExplorer.exe", "Executables (*.exe);;All files (*)")
        form_row(g, 1, "Timeline Explorer", self.tle, "Opens CSV/XLSX timelines from the Results tab")
        link = button("Get Timeline Explorer", "Ghost", "external")
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(TLE_URL)))
        g.addWidget(link, 1, 2)
        self.ts_host = QLineEdit()
        self.ts_host.setPlaceholderText("https://timesketch.example.org")
        form_row(g, 2, "Timesketch server", self.ts_host)
        self.ts_user = QLineEdit()
        form_row(g, 3, "Timesketch user", self.ts_user)
        self.ts_sid = QLineEdit()
        form_row(g, 4, "Default sketch ID", self.ts_sid)
        self.ts_sname = QLineEdit()
        form_row(g, 5, "Default sketch name", self.ts_sname)
        self.ts_state = label("", "Faint")
        form_row(g, 6, "", self.ts_state)
        c.add(g)
        lay.addWidget(c)

        # behaviour
        c = Card("Behaviour", "", "activity")
        self.notify = QCheckBox("Show a notification when a job finishes")
        self.open_done = QCheckBox("Open the run folder when a job finishes")
        c.add(self.notify)
        c.add(self.open_done)
        row = QHBoxLayout()
        row.addWidget(label("Theme"))
        self.theme = QComboBox()
        self.theme.addItem("Dark", "dark")
        self.theme.addItem("Light", "light")
        row.addWidget(self.theme)
        row.addWidget(label("(applies after restart)", "Faint"))
        row.addStretch(1)
        c.add(row)
        lay.addWidget(c)

        # profiles
        c = Card("Saved profiles", "Profiles you saved from the Processing step.", "layers")
        self.profiles = QListWidget()
        self.profiles.setMaximumHeight(140)
        c.add(self.profiles)
        b = button("Delete selected profile", "Ghost", "trash")
        b.clicked.connect(self.delete_profile)
        c.add(b)
        lay.addWidget(c)

        # about
        c = Card("About", "", "info")
        c.add(label(f"Plaso Studio {APP_VERSION}  •  tested with plaso {TESTED_PLASO_VERSION}", None))
        c.add(label("Plaso Studio is only a front end for plaso (log2timeline). All extraction, parsing, analysis "
                    "and output is done by plaso and the libraries it uses (dfVFS, libyal, The Sleuth Kit, "
                    "ForensicArtifacts and others); the credit belongs to their authors. Plaso Studio's own code "
                    "is Apache-2.0; every bundled component keeps its own license.", "Faint", wrap=True))
        row = QHBoxLayout()
        b = button("plaso on GitHub", "Ghost", "external")
        b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://github.com/log2timeline/plaso")))
        row.addWidget(b)
        b = button("Third-party licenses", "Ghost", "folder-open")
        b.clicked.connect(_open_licenses)
        row.addWidget(b)
        b = button("Plaso Studio on GitHub", "Ghost", "external")
        b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://github.com/sujayadkesar/PlasoStudio")))
        row.addWidget(b)
        row.addStretch(1)
        c.add(row)
        row = QHBoxLayout()
        row.addWidget(label(f"Settings and job registry: {core.app_data_dir()}", "Faint", selectable=True), 1)
        b = button("Open", "Ghost", "folder-open")
        b.clicked.connect(lambda: core.open_path(core.app_data_dir()))
        row.addWidget(b)
        c.add(row)
        lay.addWidget(c)
        lay.addStretch(1)
        outer.addWidget(scroll_wrap(body), 1)

        foot = QHBoxLayout()
        self.saved = label("", "Muted")
        foot.addWidget(self.saved, 1)
        b = button("Revert", "Ghost")
        b.clicked.connect(self.load)
        foot.addWidget(b)
        b = button("Save settings", "Primary", "save")
        b.clicked.connect(self.save)
        foot.addWidget(b)
        outer.addLayout(foot)

        ctx.environment_checked.connect(self.show_env)
        ctx.catalog_ready.connect(self.show_catalog)
        self.load()

    # --------------------------------------------------------------- loading
    def load(self):
        s = self.ctx.settings
        self.py.setText(s.get("plaso_python", ""))
        self.out_root.setText(s.get("output_root", ""))
        self.examiner.setText(s.get("examiner", ""))
        self.profile.clear()
        for p in options.all_profiles():
            self.profile.addItem(p["name"], p["id"])
        self.profile.setCurrentIndex(max(0, self.profile.findData(s.get("default_profile") or "auto")))
        self.workers.setValue(int(s.get("default_workers") or 0))
        self.tmp.setText(s.get("temporary_directory", ""))
        n = s.get("naming") or core.DEFAULT_SETTINGS["naming"]
        self.n_job.setText(n.get("job_folder", ""))
        self.n_ev.setText(n.get("evidence_folder", ""))
        self.n_file.setText(n.get("file_prefix", ""))
        self.hayabusa.setText(s.get("hayabusa_path", ""))
        self.tle.setText(s.get("timeline_explorer_path", ""))
        ts = s.get("timesketch") or {}
        self.ts_host.setText(ts.get("host", ""))
        self.ts_user.setText(ts.get("username", ""))
        self.ts_sid.setText(str(ts.get("sketch_id", "")))
        self.ts_sname.setText(ts.get("sketch_name", ""))
        self.notify.setChecked(bool(s.get("notify_when_done", True)))
        self.open_done.setChecked(bool(s.get("open_folder_when_done")))
        self.theme.setCurrentIndex(max(0, self.theme.findData(s.get("theme") or "dark")))
        self.profiles.clear()
        for p in options.user_profiles():
            self.profiles.addItem(f"{p['name']}  ({p['id']})")
            self.profiles.item(self.profiles.count() - 1).setData(256, p["id"])
        self.saved.setText("")
        self.show_catalog()
        if self.ctx.env:
            self.show_env(self.ctx.env)

    def save(self):
        s = self.ctx.settings
        errs = []
        py = self.py.text()
        if py and not os.path.isfile(py):
            errs.append("Python interpreter not found.")
        hb = self.hayabusa.text()
        if hb and not os.path.isfile(hb):
            errs.append("Hayabusa executable not found.")
        tle = self.tle.text()
        if tle and not os.path.isfile(tle):
            errs.append("Timeline Explorer not found.")
        if errs:
            self.saved.setText("Not saved: " + " ".join(errs))
            return
        py_changed = py != s.get("plaso_python", "")
        s.update({
            "plaso_python": py, "output_root": self.out_root.text(), "examiner": self.examiner.text().strip(),
            "default_profile": self.profile.currentData() or "auto", "default_workers": self.workers.value(),
            "temporary_directory": self.tmp.text(),
            "naming": {"job_folder": self.n_job.text().strip() or "{case}_{datetime}",
                       "evidence_folder": self.n_ev.text().strip() or "{seq}_{evidence}",
                       "file_prefix": self.n_file.text().strip() or "{case}_{evidence}"},
            "hayabusa_path": hb, "timeline_explorer_path": tle,
            "timesketch": {"host": self.ts_host.text().strip(), "username": self.ts_user.text().strip(),
                           "sketch_id": self.ts_sid.text().strip(), "sketch_name": self.ts_sname.text().strip()},
            "notify_when_done": self.notify.isChecked(), "open_folder_when_done": self.open_done.isChecked(),
            "theme": self.theme.currentData(),
        })
        self.ctx.save_settings()
        self.saved.setText("Saved. New runs use these defaults.")
        if py_changed:
            self.self_test()

    # ----------------------------------------------------------- environment
    def self_test(self):
        self.env_pill.set("Checking…", "running")
        self.env_lbl.setText("Running plaso self-test…")
        self.recheck()

    def show_env(self, env: dict):
        if env.get("ok"):
            match = env.get("version_matches")
            self.env_pill.set("Ready" if match else "Ready (untested version)",
                              "completed" if match else "completed_with_errors")
            txt = f"plaso {env.get('plaso_version')} on Python {env.get('python')}  -  {env.get('python_path')}"
            if not match:
                txt += f"\nPlaso Studio was tested with plaso {TESTED_PLASO_VERSION}; other versions usually work."
            self.env_lbl.setText(txt)
        else:
            self.env_pill.set("Problem", "failed")
            self.env_lbl.setText("; ".join(env.get("problems") or ["plaso could not be loaded"]))
        self.ts_state.setText("Timesketch importer: " + ("installed" if env.get("timesketch") else
                                                         "not installed"))

    def show_catalog(self):
        cat = self.ctx.catalog or {}
        if cat:
            self.cat_lbl.setText(f"Catalog: {len(cat.get('parsers', []))} parsers, {len(cat.get('presets', []))} "
                                 f"presets, {len(cat.get('outputs', []))} outputs, "
                                 f"{len(cat.get('analysis', []))} analysis plugins, "
                                 f"{len((cat.get('artifacts') or {}).get('definitions', []))} artifacts")
        else:
            self.cat_lbl.setText("Catalog not built yet")

    def rebuild_catalog(self):
        self.b_cat.setEnabled(False)
        self.cat_lbl.setText("Rebuilding catalog (about 10 s)…")

        def done(res):
            cat, err = res
            self.b_cat.setEnabled(True)
            if cat:
                self.ctx.catalog = cat
                self.ctx.catalog_ready.emit()
            if err:
                self.cat_lbl.setText("Catalog error: " + err)

        run_async(jobs.load_catalog, True, core.plaso_python(self.ctx.settings), on_done=done,
                  on_error=lambda m: (self.b_cat.setEnabled(True), self.cat_lbl.setText(m.splitlines()[0])))

    def delete_profile(self):
        it = self.profiles.currentItem()
        if not it:
            return
        options.delete_user_profile(it.data(256))
        self.load()
