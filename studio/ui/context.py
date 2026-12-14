"""Application context shared by all pages."""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import QObject, Signal

from studio import core, jobs, options


class AppContext(QObject):
    catalog_ready = Signal()
    environment_checked = Signal(dict)
    settings_changed = Signal()
    open_job = Signal(str)          # job_dir
    jobs_changed = Signal()
    navigate = Signal(str)          # page key
    prefill_evidence = Signal(list)  # list of paths for the New Run wizard

    def __init__(self):
        super().__init__()
        self.settings = core.load_settings()
        self.catalog: dict | None = core.read_json(jobs.catalog_path(), None)
        self.env: dict = {}
        self.timesketch_available = False

    def save_settings(self):
        core.save_settings(self.settings)
        self.settings_changed.emit()

    def cat(self, key, default=None):
        return (self.catalog or {}).get(key, default if default is not None else [])

    def timezones(self) -> list[str]:
        tz = self.cat("timezones", [])
        return tz or ["UTC"]


class RunModel:
    """Everything the user picks in the New Run wizard."""

    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.reset()

    def reset(self):
        s = self.ctx.settings
        self.case = {"case_id": "", "examiner": s.get("examiner", ""), "description": ""}
        self.output_root = s.get("output_root") or os.path.join(os.path.expanduser("~"), "PlasoCases")
        self.naming = copy.deepcopy(s.get("naming") or core.DEFAULT_SETTINGS["naming"])
        self.evidence: list[dict] = []
        self.profile_id = s.get("default_profile") or "auto"
        self.opts = options.apply_profile(self.profile_id)
        if int(s.get("default_workers") or 0) > 0:
            self.opts["extraction"]["workers"] = int(s["default_workers"])
        if s.get("temporary_directory"):
            self.opts["extraction"]["temporary_directory"] = s["temporary_directory"]
        ts = s.get("timesketch") or {}
        for k in ("host", "username", "sketch_id", "sketch_name"):
            if ts.get(k):
                self.opts["extras"]["timesketch"][k] = ts[k]
        self.secrets = {"virustotal_api_key": "", "timesketch_password": "", "opensearch_password": ""}

    def apply_profile(self, profile_id: str):
        self.profile_id = profile_id
        new = options.apply_profile(profile_id)
        keep_outputs = self.opts["postprocess"].get("outputs")
        keep_views = self.opts["postprocess"].get("views")
        workers = self.opts["extraction"].get("workers")
        tmp = self.opts["extraction"].get("temporary_directory")
        self.opts["extraction"] = new["extraction"]
        self.opts["extraction"]["workers"] = workers
        self.opts["extraction"]["temporary_directory"] = tmp
        self.opts["postprocess"]["analysis"] = new["postprocess"]["analysis"]
        if keep_outputs:
            self.opts["postprocess"]["outputs"] = keep_outputs
        self.opts["postprocess"]["views"] = keep_views or []

    def profile_name(self) -> str:
        p = options.profile_by_id(self.profile_id)
        return p["name"] if p else self.profile_id

    def job_secrets(self) -> dict:
        creds = {}
        for i, ev in enumerate(self.evidence):
            if ev.get("_credentials"):
                creds[str(i)] = ev["_credentials"]
        out = {"credentials": creds}
        for k, v in self.secrets.items():
            if v:
                out[k] = v
        return out

    def evidence_for_job(self) -> list[dict]:
        out = []
        for ev in self.evidence:
            e = {k: v for k, v in ev.items() if not k.startswith("_") and k not in ("status", "error")}
            e["has_credentials"] = bool(ev.get("_credentials"))
            out.append(e)
        return out
