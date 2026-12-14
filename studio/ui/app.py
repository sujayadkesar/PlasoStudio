"""Main window and application start-up."""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QMainWindow, QSizePolicy, QStackedWidget,
                               QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget)

from studio import APP_NAME, APP_VERSION, core, jobs

from . import icons, theme
from .context import AppContext, RunModel
from .dashboard import JobsPage
from .settings_page import SettingsPage
from .theme import T
from .tools import ToolsPage
from .widgets import Pill, label, run_async
from .wizard import Wizard

NAV = [("new", "New run", "plus"), ("jobs", "Jobs", "activity"), ("tools", "Tools", "tools"),
       ("settings", "Settings", "settings")]


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.setWindowIcon(icons.icon("logo", T["accent"], 64))
        self.resize(1440, 920)
        self.setMinimumSize(1120, 720)
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(220)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 18, 14, 14)
        sl.setSpacing(4)
        brand = QHBoxLayout()
        logo = label()
        logo.setPixmap(icons.pixmap("logo", T["accent"], 30))
        brand.addWidget(logo)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label(APP_NAME, "AppTitle"))
        col.addWidget(label("plaso timeline workbench", "AppSub"))
        brand.addLayout(col, 1)
        sl.addLayout(brand)
        sl.addSpacing(18)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons = {}
        for key, text, ic in NAV:
            b = QToolButton()
            b.setObjectName("NavButton")
            b.setText("  " + text)
            b.setIcon(icons.icon(ic, T["muted"], 18, active_color=T["text"]))
            b.setIconSize(QSize(18, 18))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setMinimumHeight(40)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.show_page(k))
            self.nav_group.addButton(b)
            sl.addWidget(b)
            self.nav_buttons[key] = b
        sl.addStretch(1)
        self.running_pill = Pill("", "running")
        self.running_pill.hide()
        sl.addWidget(self.running_pill, 0, Qt.AlignLeft)
        sl.addSpacing(6)
        self.env_pill = Pill("Checking plaso…", "running")
        sl.addWidget(self.env_pill, 0, Qt.AlignLeft)
        self.env_lbl = label("", "EnvStatus", wrap=True)
        sl.addWidget(self.env_lbl)
        lay.addWidget(side)

        self.stack = QStackedWidget()
        self.model = RunModel(ctx)
        self.pages = {
            "new": Wizard(self.model, ctx),
            "jobs": JobsPage(ctx),
            "tools": ToolsPage(ctx),
            "settings": SettingsPage(ctx, self.check_environment),
        }
        for p in self.pages.values():
            self.stack.addWidget(p)
        lay.addWidget(self.stack, 1)

        ctx.navigate.connect(self.show_page)
        ctx.environment_checked.connect(self.show_env)
        jobs_page: JobsPage = self.pages["jobs"]
        jobs_page.active_count.connect(self.show_running)
        jobs_page.job_finished.connect(self.job_finished)

        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.windowIcon(), self)
            self.tray.setToolTip(APP_NAME)
            self.tray.messageClicked.connect(self._raise)
            self.tray.show()

        has_jobs = bool(core.registered_jobs())
        self.show_page("jobs" if has_jobs and any(
            jobs.is_active(jobs.job_status(d)["effective_status"]) for d in core.registered_jobs()) else "new")
        self.check_environment()

    # -------------------------------------------------------------- navigation
    def show_page(self, key: str):
        if key not in self.pages:
            return
        self.stack.setCurrentWidget(self.pages[key])
        self.nav_buttons[key].setChecked(True)

    def show_running(self, n: int):
        self.running_pill.setVisible(n > 0)
        self.running_pill.set(f"{n} job{'s' if n != 1 else ''} running", "running")
        self.nav_buttons["jobs"].setText("  Jobs" + (f"  ({n})" if n else ""))

    # ------------------------------------------------------------- environment
    def check_environment(self):
        self.env_pill.set("Checking plaso…", "running")
        python = core.plaso_python(self.ctx.settings)

        def work():
            env = jobs.self_test(python)
            cat, err = jobs.load_catalog(False, python)
            return env, cat, err

        run_async(work, on_done=self._env_done,
                  on_error=lambda m: self._env_done(({"ok": False, "problems": [m.splitlines()[0]]}, None, "")))

    def _env_done(self, res):
        env, cat, err = res
        self.ctx.env = env
        self.ctx.timesketch_available = bool(env.get("timesketch"))
        if cat:
            self.ctx.catalog = cat
            self.ctx.catalog_ready.emit()
        if err:
            env.setdefault("problems", []).append("catalog: " + err)
        self.ctx.environment_checked.emit(env)

    def show_env(self, env: dict):
        if env.get("ok"):
            self.env_pill.set("plaso ready", "completed")
            self.env_lbl.setText(f"plaso {env.get('plaso_version')}  •  Python {env.get('python')}")
        else:
            self.env_pill.set("plaso problem", "failed")
            self.env_lbl.setText("See Settings")

    # ------------------------------------------------------------- finishing
    def job_finished(self, job_dir: str, status: str):
        spec = core.read_json(os.path.join(job_dir, "job.json"), {}) or {}
        case = (spec.get("case") or {}).get("case_id") or os.path.basename(job_dir)
        text = {"completed": "finished successfully", "completed_with_errors": "finished with some errors",
                "failed": "failed", "cancelled": "was cancelled", "interrupted": "stopped unexpectedly"}.get(
            status, status)
        if self.tray and self.ctx.settings.get("notify_when_done", True):
            icon = QSystemTrayIcon.Information if status == "completed" else QSystemTrayIcon.Warning
            self.tray.showMessage(APP_NAME, f"{case} {text}", icon, 8000)
        if status in ("completed", "completed_with_errors") and self.ctx.settings.get("open_folder_when_done"):
            core.open_path(job_dir)
        QApplication.alert(self, 0)

    def _raise(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.show_page("jobs")


def run_gui() -> int:
    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("PlasoStudio")
    if core.IS_WINDOWS:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PlasoStudio.App")
        except Exception:
            pass
    ctx = AppContext()
    theme.apply(app, ctx.settings.get("theme") or "dark")
    app.setWindowIcon(icons.icon("logo", T["accent"], 64))
    win = MainWindow(ctx)
    win.show()
    return app.exec()
