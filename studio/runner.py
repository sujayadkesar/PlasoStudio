"""Headless job runner.

A job lives in a folder that contains:

    job.json        the specification written by the GUI (never contains secrets)
    state.json      live state, rewritten atomically after every change
    runner.log      what the runner did, with timestamps
    cancel.request  created by the GUI to ask the runner to stop
    <evidence>/     one folder per evidence item (plaso/, timelines/, reports/, logs/ ...)

The runner is started as its own process ("plaso_studio.py --run-job DIR"), so
closing the GUI never stops processing. Only one job processes at a time; other
jobs wait in the "queued" state for the machine-wide lock. Secrets (volume
credentials, API keys, passwords) arrive through the PLASO_STUDIO_JOB_SECRETS
environment variable and are only ever handed to child processes the same way.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback

from . import APP_VERSION, commands, core, report

try:
    import psutil
except ImportError:  # pragma: no cover - psutil ships with plaso
    psutil = None

TERMINAL = {"completed", "completed_with_errors", "failed", "cancelled"}



_PLASO_HINTS = (
    ("no mediator to determine how it should be unlocked",
     "Encrypted volume is still locked: the password or recovery key is missing or wrong. "
     "Re-scan the evidence, unlock it on the Evidence page and run again."),
    ("Unable to unlock", "Unable to unlock the encrypted volume with the supplied credential."),
    ("Unable to scan source", "plaso could not recognise this evidence (unsupported or damaged image)."),
    ("Badly formatted credential", "A volume credential is empty or badly formatted. Re-enter it on the Evidence page."),
    ("No supported file system found", "No supported file system found in this evidence."),
)


def _plaso_failure(tool: str, code, log_path: str | None, storage: str | None = None) -> str:
    """A readable failure message: the last plaso [ERROR] line, with a plain-language hint if known."""
    error = ""
    # The plaso log holds runtime errors; argument errors only reach the console capture next to it.
    sources = [log_path] if log_path else []
    if log_path and log_path.endswith(".log"):
        sources.append(log_path[:-4] + ".console.txt")
    for path in sources:
        try:
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as fh:
                fh.seek(max(0, os.path.getsize(path) - 65536))
                tail = fh.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        for line in reversed(tail):
            if "[ERROR]" in line or "[CRITICAL]" in line:
                error = line.split(">", 1)[-1].strip() if ">" in line else line.strip()
            elif line.startswith("ERROR:"):
                error = line[6:].strip()
            if error:
                break
        if error:
            break
    for needle, hint in _PLASO_HINTS:
        if needle.lower() in error.lower():
            return hint
    msg = f"{tool} exit code {code}"
    if storage is not None and not os.path.isfile(storage):
        msg += " (no storage file)"
    return msg + (f": {error[:240]}" if error else "")


class Cancelled(Exception):
    pass


class JobRunner:
    @classmethod
    def preview(cls, spec: dict, job_dir: str, secrets: dict | None = None) -> dict:
        """Build the step plan for a spec without touching the disk."""
        r = cls.__new__(cls)
        r.job_dir = job_dir
        r.spec = spec
        r.secrets = secrets or {}
        r.python = core.plaso_python() if core.FROZEN else (spec.get("plaso_python") or core.plaso_python())
        r.catalog = core.read_json(os.path.join(core.app_data_dir(), "catalog.json"), None)
        r.state = {}
        r._secret_args = {}
        r._mutex = threading.RLock()
        r.build_plan()
        return r.state

    def __init__(self, job_dir: str, secrets: dict | None = None):
        self.job_dir = os.path.abspath(job_dir)
        self.spec = core.read_json(os.path.join(self.job_dir, "job.json"))
        if not self.spec:
            raise SystemExit(f"job.json missing or unreadable in {self.job_dir}")
        self.secrets = secrets or {}
        self.state_path = os.path.join(self.job_dir, "state.json")
        self.cancel_path = os.path.join(self.job_dir, "cancel.request")
        self.log_path = os.path.join(self.job_dir, "runner.log")
        self.python = core.plaso_python() if core.FROZEN else (self.spec.get("plaso_python") or core.plaso_python())
        self.catalog = core.read_json(os.path.join(core.app_data_dir(), "catalog.json"), None)
        self.state: dict = {}
        self._secret_args: dict[str, list[str]] = {}
        self._lock_path = os.path.join(core.app_data_dir(), "runner.lock")
        self._have_lock = False
        self._last_write = 0.0
        self._proc = None
        self._mutex = threading.RLock()

    # ------------------------------------------------------------------ utils
    def log(self, msg: str, level: str = "INFO") -> None:
        line = f"{core.utc_now_iso()} [{level}] {msg}"
        with self._mutex:
            try:
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                pass
            if level in ("WARN", "ERROR"):
                msgs = self.state.setdefault("messages", [])
                msgs.append({"ts": core.utc_now_iso(), "level": level, "text": msg[:1000]})
                del msgs[:-200]

    def save(self, force: bool = True) -> None:
        now = time.time()
        if not force and now - self._last_write < 1.0:
            return
        with self._mutex:
            self.state["heartbeat"] = now
            snapshot = json.loads(json.dumps(self.state, default=str))
        core.write_json_atomic(self.state_path, snapshot)
        self._last_write = now

    def cancelled(self) -> bool:
        return os.path.exists(self.cancel_path)

    def check_cancel(self) -> None:
        if self.cancelled():
            raise Cancelled()

    # ------------------------------------------------------------------- lock
    def _lock_owner_alive(self) -> bool:
        data = core.read_json(self._lock_path, None)
        if not data:
            return False
        pid = data.get("pid")
        if not pid or pid == os.getpid():
            return False
        if psutil is None:
            return True
        try:
            p = psutil.Process(pid)
            return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
        except psutil.Error:
            return False

    def acquire_lock(self) -> None:
        announced = False
        while True:
            self.check_cancel()
            try:
                fd = os.open(self._lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump({"pid": os.getpid(), "job_dir": self.job_dir,
                               "since": core.utc_now_iso()}, f)
                self._have_lock = True
                return
            except FileExistsError:
                if not self._lock_owner_alive():
                    try:
                        os.remove(self._lock_path)
                    except OSError:
                        time.sleep(0.5)
                    continue
            if not announced:
                owner = (core.read_json(self._lock_path, {}) or {}).get("job_dir", "another job")
                self.state["status"] = "queued"
                self.state["waiting_for"] = owner
                self.log(f"Queued: waiting for {owner} to finish")
                announced = True
                self.save()
            self.save(force=False)
            time.sleep(2)

    def release_lock(self) -> None:
        if self._have_lock:
            try:
                data = core.read_json(self._lock_path, {}) or {}
                if data.get("pid") == os.getpid():
                    os.remove(self._lock_path)
            except OSError:
                pass
            self._have_lock = False

    # ------------------------------------------------------------------- plan
    def build_plan(self) -> None:
        spec = self.spec
        case = spec.get("case", {})
        naming = spec.get("naming", {})
        ext = spec.get("extraction", {})
        pp = spec.get("postprocess", {})
        extras = spec.get("extras", {})
        data_dir = (self.catalog or {}).get("data_dir")
        when = None
        evidence_states = []
        creds = self.secrets.get("credentials", {}) or {}
        used_dirs = set()
        for i, ev in enumerate(spec.get("evidence", []), start=1):
            ev = dict(ev)
            ev["_credentials"] = creds.get(str(i - 1)) or creds.get(i - 1) or []
            vals = core.naming_values(case, ev.get("name") or core.evidence_display_name(ev["path"]),
                                      i, spec.get("profile_id", ""), when)
            if spec.get("run_utc"):
                vals.update({k: spec["run_utc"][k] for k in ("date", "time", "datetime")
                             if k in spec["run_utc"]})
            folder = core.render_template(naming.get("evidence_folder") or "{seq}_{evidence}", vals)
            base_folder = folder
            n = 2
            while folder.lower() in used_dirs:
                folder = f"{base_folder}_{n}"
                n += 1
            used_dirs.add(folder.lower())
            prefix = core.render_template(naming.get("file_prefix") or "{case}_{evidence}", vals)
            prefix = prefix.replace(os.sep, "_")
            ev_dir = os.path.join(self.job_dir, folder)
            paths = commands.evidence_paths(ev_dir, prefix)
            steps = []

            def add(step_id, title, kind, built=None, **extra):
                st = {"id": step_id, "title": title, "kind": kind, "status": "pending",
                      "started": None, "finished": None, "exit_code": None, "message": ""}
                if built:
                    secret = built.pop("secret_args", []) or []
                    if secret:
                        self._secret_args[f"{i}:{step_id}"] = secret
                    st.update(built)
                    st["has_secrets"] = bool(secret)
                    tool = built.get("tool")
                    st["display"] = commands.display_command(
                        tool, built["args"], secret)
                st.update(extra)
                steps.append(st)

            export_only = spec.get("mode") == "export_only"
            is_storage = ev.get("kind") == "storage"
            if extras.get("hash_evidence") and ev.get("kind") in ("image", "file", "storage"):
                add("hash", "Hash evidence (MD5 + SHA-256)", "hash", outputs=[os.path.join(paths["reports"], "evidence_hashes.json")])
            if export_only:
                ie = dict(extras.get("image_export") or {}, enabled=True)
                add("image_export", "Export files (image_export)", "plaso",
                    commands.build_image_export(ev, ie, ext, paths, "image_export"), weight=90)
                if extras.get("report", True):
                    add("report", "Case report and manifest", "internal",
                        outputs=[os.path.join(ev_dir, "report.html"), os.path.join(ev_dir, "manifest.json")])
                evidence_states.append({
                    "index": i, "name": ev.get("name") or core.evidence_display_name(ev["path"]),
                    "path": ev["path"], "kind": ev.get("kind"), "dir": ev_dir, "prefix": prefix,
                    "paths": paths, "status": "pending", "steps": steps, "scan": ev.get("scan"),
                    "started": None, "finished": None})
                continue
            if is_storage:
                if ev.get("work_on_copy", True):
                    add("extract", "Copy storage file (original left untouched)", "copy",
                        outputs=[paths["storage"]], source=ev["path"], weight=10)
                else:
                    paths["storage"] = ev["path"]
                    add("extract", "Use existing storage file", "copy", outputs=[ev["path"]],
                        source=ev["path"], in_place=True)
            else:
                add("extract", "Extract events (log2timeline)", "plaso",
                    commands.build_log2timeline(ev, ext, paths, "extract", self.catalog), weight=70)
            add("counters", "Storage summary (pinfo)", "pinfo",
                commands.build_pinfo(paths, "counters"), requires="extract")
            if extras.get("pinfo", True):
                add("pinfo", "Detailed storage report (pinfo -v)", "pinfo",
                    commands.build_pinfo_text(paths, "pinfo"), requires="extract")
            if commands.analysis_plugins(pp):
                add("analysis", "Analysis plugins: " + ", ".join(commands.analysis_plugins(pp)), "plaso",
                    commands.build_psort_analysis(pp, paths, "analysis", data_dir, self.secrets),
                    requires="extract", weight=10)
            for fmt in pp.get("outputs") or []:
                sid = f"out_{fmt}"
                add(sid, f"Timeline: {fmt}", "plaso",
                    commands.build_psort_output(fmt, pp, paths, prefix, sid, self.secrets,
                                                event_filter=pp.get("event_filter", "")),
                    requires="extract", weight=10)
            for vi, view in enumerate(pp.get("views") or [], start=1):
                vname = core.sanitize_component(view.get("name") or f"view{vi}").replace(" ", "_")
                sid = f"view_{vi}"
                fmt = view.get("format") or "dynamic"
                add(sid, f"Filtered timeline: {view.get('name') or vname}", "plaso",
                    commands.build_psort_output(fmt, pp, paths, prefix, sid, self.secrets,
                                                event_filter=commands.view_filter(view),
                                                out_name=f"{prefix}_{vname}",
                                                slice_args=commands.view_slice_args(view),
                                                index_suffix=f"_{vname}"),
                    requires="extract", weight=5)
            ie = extras.get("image_export") or {}
            if ie.get("enabled") and not is_storage:
                add("image_export", "Export files (image_export)", "plaso",
                    commands.build_image_export(ev, ie, ext, paths, "image_export"), weight=10)
            hb = extras.get("hayabusa") or {}
            if hb.get("enabled") and not is_storage:
                exe = spec.get("hayabusa_path") or ""
                exe_ok = bool(exe and os.path.isfile(exe))
                skip_reason = ""
                evtx_dir = os.path.join(paths["export"], "evtx")
                if not exe_ok:
                    skip_reason = "Hayabusa executable not configured (Settings > Integrations)"
                elif ev.get("kind") == "directory":
                    evtx_dir = ev["path"]
                elif ev.get("kind") == "file":
                    if ev["path"].lower().endswith(".evtx"):
                        evtx_dir = os.path.dirname(ev["path"])
                    else:
                        skip_reason = "Evidence is a single non-EVTX file"
                else:
                    add("evtx_export", "Export event logs for Hayabusa", "plaso",
                        commands.build_image_export(ev, {}, ext, paths, "evtx_export",
                                                    out_dir=evtx_dir, extensions_override="evtx"),
                        weight=5)
                add("hayabusa", "Hayabusa Sigma detections", "exe",
                    commands.build_hayabusa(exe or "hayabusa.exe", evtx_dir, hb, paths, prefix, "hayabusa"),
                    weight=5, skip_reason=skip_reason, requires="evtx_export")
            ts = extras.get("timesketch") or {}
            if ts.get("enabled"):
                tl_name = core.render_template(ts.get("timeline_name") or "{case}_{evidence}", vals)
                add("timesketch", "Upload to Timesketch", "plaso",
                    commands.build_timesketch(ts, paths, tl_name.replace(os.sep, "_"), "timesketch",
                                              self.secrets),
                    requires="extract", weight=5)
            if extras.get("report", True):
                add("report", "Case report and manifest", "internal",
                    outputs=[os.path.join(ev_dir, "report.html"), os.path.join(ev_dir, "manifest.json")])
            evidence_states.append({
                "index": i, "name": ev.get("name") or core.evidence_display_name(ev["path"]),
                "path": ev["path"], "kind": ev.get("kind"), "dir": ev_dir, "prefix": prefix,
                "paths": paths, "status": "pending", "steps": steps, "scan": ev.get("scan"),
                "started": None, "finished": None, "expected_sources": None,
            })
        self.state.update({
            "job_id": spec.get("id"), "app_version": APP_VERSION, "status": "running",
            "runner_pid": os.getpid(), "started": core.utc_now_iso(), "finished": None,
            "evidence": evidence_states, "current": None,
        })

    # -------------------------------------------------------------- execution
    def run(self) -> int:
        self.state = core.read_json(self.state_path, {}) or {}
        self.state.update({"status": "starting", "runner_pid": os.getpid(), "messages": []})
        self.save()
        code = 0
        try:
            if os.path.exists(self.cancel_path):
                os.remove(self.cancel_path)
            self.log(f"Runner {APP_VERSION} started (pid {os.getpid()}) for {self.job_dir}")
            self.acquire_lock()
            self.state.pop("waiting_for", None)
            self.build_plan()
            self.save()
            self.log(f"Plan: {len(self.state['evidence'])} evidence item(s), "
                     f"{sum(len(e['steps']) for e in self.state['evidence'])} steps")
            for ev in self.state["evidence"]:
                self.run_evidence(ev)
            statuses = [e["status"] for e in self.state["evidence"]]
            if all(s == "completed" for s in statuses):
                self.state["status"] = "completed"
            elif any(s in ("completed", "completed_with_errors") for s in statuses):
                self.state["status"] = "completed_with_errors"
            else:
                self.state["status"] = "failed"
                code = 1
        except Cancelled:
            self.state["status"] = "cancelled"
            self.log("Job cancelled by user", "WARN")
            for ev in self.state.get("evidence", []):
                for st in ev["steps"]:
                    if st["status"] in ("pending", "running"):
                        st["status"] = "cancelled"
                if ev["status"] in ("pending", "running"):
                    ev["status"] = "cancelled"
            code = 2
        except Exception as exc:
            self.state["status"] = "failed"
            self.log(f"Runner crashed: {exc}\n{traceback.format_exc()}", "ERROR")
            code = 1
        finally:
            self.state["finished"] = core.utc_now_iso()
            self.state["current"] = None
            try:
                report.write_job_index(self.job_dir, self.spec, self.state)
            except Exception as exc:
                self.log(f"Could not write job index: {exc}", "WARN")
            self.save()
            self.release_lock()
            self.log(f"Runner finished with status {self.state.get('status')}")
        return code

    def run_evidence(self, ev: dict) -> None:
        ev["status"] = "running"
        ev["started"] = core.utc_now_iso()
        for sub in ("plaso_dir", "timelines", "reports", "logs", "status"):
            os.makedirs(ev["paths"][sub], exist_ok=True)
        self.log(f"=== Evidence {ev['index']}: {ev['path']} -> {ev['dir']}")
        self.save()
        failed_steps = set()
        for idx, st in enumerate(ev["steps"]):
            self.check_cancel()
            self.state["current"] = {"evidence": ev["index"] - 1, "step": idx}
            req = st.get("requires")
            if req and req in failed_steps:
                st["status"] = "skipped"
                st["message"] = f"Skipped because '{req}' failed"
                self.save()
                continue
            st["status"] = "running"
            st["started"] = core.utc_now_iso()
            st["_t0"] = time.time()
            self.save()
            self.log(f"[{ev['name']}] {st['title']} started")
            try:
                ok, message = self.run_step(ev, st)
            except Cancelled:
                st["status"] = "cancelled"
                st["finished"] = core.utc_now_iso()
                raise
            except Exception as exc:
                ok, message = False, f"{type(exc).__name__}: {exc}"
                self.log(traceback.format_exc(), "ERROR")
            st["finished"] = core.utc_now_iso()
            st["duration"] = round(time.time() - st.pop("_t0", time.time()), 1)
            if ok is None:
                st["status"] = "skipped"
            else:
                st["status"] = "completed" if ok else "failed"
            st["message"] = message or st.get("message", "")
            if st["status"] == "failed":
                failed_steps.add(st["id"])
                self.log(f"[{ev['name']}] {st['title']} FAILED: {st['message']}", "ERROR")
            elif st["status"] == "skipped":
                self.log(f"[{ev['name']}] {st['title']} skipped: {st['message']}", "WARN")
            else:
                self.log(f"[{ev['name']}] {st['title']} completed in {core.human_duration(st['duration'])}")
            self.save()
        statuses = [s["status"] for s in ev["steps"]]
        if "extract" in failed_steps:
            ev["status"] = "failed"
        elif "failed" in statuses:
            ev["status"] = "completed_with_errors"
        else:
            ev["status"] = "completed"
        ev["finished"] = core.utc_now_iso()
        self.save()

    def run_step(self, ev: dict, st: dict):
        kind = st["kind"]
        if kind == "hash":
            return self.step_hash(ev, st)
        if kind == "copy":
            return self.step_copy(ev, st)
        if kind == "internal":
            return self.step_report(ev, st)
        if kind == "exe":
            if st.get("skip_reason"):
                return None, st["skip_reason"]
            evtx_dir = st["args"][st["args"].index("-d") + 1]
            if not os.path.isdir(evtx_dir) or not _count_files(evtx_dir, ".evtx"):
                return None, "No .evtx event logs found in the evidence"
            os.makedirs(os.path.dirname(st["outputs"][0]), exist_ok=True)
            code = self.exec([st["exe"]] + st["args"], st, ev)
            return code == 0, f"exit code {code}"
        # plaso tools (via launch.py)
        if st["id"] == "extract":
            self.prepare_extract(ev, st)
        if st.get("tool") == "psort" and st["id"] != "analysis":
            if not os.path.isfile(ev["paths"]["storage"]):
                return False, "Storage file missing"
        if st.get("tool") in ("image_export",):
            out_dir = st["outputs"][0]
            if os.path.isdir(out_dir) and os.listdir(out_dir):
                # image_export refuses an existing non-empty folder
                out_dir = out_dir + "_" + time.strftime("%H%M%S")
                st["args"][st["args"].index("-w") + 1] = out_dir
                st["outputs"] = [out_dir]
        argv, self._venv_env = core.script_cmd(core.LAUNCH_PY, [st["tool"]] + st["args"], self.python)
        secret = self._secret_args.get(f"{ev['index']}:{st['id']}")
        code = self.exec(argv, st, ev, secret_args=secret, stdout_to=st.get("stdout_to"))
        if st["id"] == "extract":
            storage = ev["paths"]["storage"]
            if code == 0 and os.path.isfile(storage) and os.path.getsize(storage) > 0:
                return True, f"{core.human_bytes(os.path.getsize(storage))} storage file"
            return False, _plaso_failure("log2timeline", code, st.get("log"), storage)
        if st["id"] == "counters" and code == 0:
            counters = core.read_json(st["stdout_to"], {}) or {}
            total = ((counters.get("storage_counters") or {}).get("parsers") or {}).get("total")
            ev["event_total"] = total
            for other in ev["steps"]:
                if other.get("tool") == "psort":
                    other["expected_events"] = total
            return True, f"{core.human_count(total)} events"
        if code == 0:
            outs = [o for o in st.get("outputs", []) if os.path.exists(o)]
            parts = []
            for o in outs:
                if os.path.isfile(o):
                    parts.append(f"{os.path.basename(o)} ({core.human_bytes(os.path.getsize(o))})")
                elif os.path.isdir(o):
                    parts.append(f"{_count_files(o):,} file(s) exported")
            if st.get("tool") == "image_export" and not outs:
                parts.append("no matching files")
            if st.get("tool") == "timesketch_importer":
                parts.append(st.get("last_output", "")[:200])
            return True, ", ".join(p for p in parts if p)
        if st.get("tool") in ("psort", "pinfo", "image_export", "psteal") and st.get("log"):
            return False, _plaso_failure(st["tool"], code, st.get("log"))
        return False, f"exit code {code}" + (f": {st.get('last_output', '')[:200]}" if st.get("last_output") else "")

    def prepare_extract(self, ev: dict, st: dict) -> None:
        """Count files for directory sources so the GUI can show real progress."""
        if ev.get("kind") != "directory":
            return
        total, t0 = 0, time.time()
        for _root, _dirs, files in os.walk(ev["path"]):
            total += len(files)
            if time.time() - t0 > 30 or total > 3_000_000:
                total = None
                break
            if total % 5000 == 0:
                self.check_cancel()
        st["expected_sources"] = total
        self.save()

    # ------------------------------------------------------------- processes
    def exec(self, argv: list[str], st: dict, ev: dict, secret_args=None, stdout_to=None) -> int:
        env = os.environ.copy()
        env.pop("PLASO_STUDIO_JOB_SECRETS", None)
        env.pop("__PYVENV_LAUNCHER__", None)
        if argv[0] != st.get("exe"):
            env.update(getattr(self, "_venv_env", {}) or {})
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        if secret_args:
            env["PLASO_STUDIO_SECRET_ARGS"] = json.dumps(secret_args)
        console = os.path.join(ev["paths"]["logs"], f"{st['id']}.console.txt")
        st["console"] = console
        cwd = st.get("cwd") or ev["dir"]
        self.log(f"exec: {st.get('display') or ' '.join(argv)}")
        out_fh = open(stdout_to, "wb") if stdout_to else None
        try:
            proc = subprocess.Popen(
                argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                stdout=out_fh or subprocess.PIPE,
                stderr=subprocess.PIPE if out_fh else subprocess.STDOUT,
                creationflags=core.CREATE_NO_WINDOW)
        except OSError as exc:
            if out_fh:
                out_fh.close()
            raise RuntimeError(f"Could not start {argv[0]}: {exc}")
        self._proc = proc
        with self._mutex:
            st["pid"] = proc.pid
            st["last_output"] = ""
        self.save()
        stream = proc.stderr if out_fh else proc.stdout
        reader = threading.Thread(target=self._pump, args=(stream, console, st), daemon=True)
        reader.start()
        try:
            while proc.poll() is None:
                if self.cancelled():
                    self.log(f"Cancelling {st['title']} (pid {proc.pid})", "WARN")
                    self.kill_tree(proc.pid)
                    raise Cancelled()
                self.save(force=False)
                time.sleep(0.3)
        finally:
            reader.join(timeout=5)
            if out_fh:
                out_fh.close()
            self._proc = None
        st.pop("pid", None)
        return proc.returncode

    def _pump(self, stream, console_path: str, st: dict) -> None:
        tail = []
        try:
            with open(console_path, "a", encoding="utf-8") as out:
                for raw in iter(stream.readline, b""):
                    line = raw.decode("utf-8", "replace").rstrip("\r\n")
                    out.write(line + "\n")
                    out.flush()
                    if line.strip():
                        tail.append(line)
                        del tail[:-40]
                        with self._mutex:
                            st["last_output"] = line[-300:]
                        if re.search(r"\b(ERROR|CRITICAL|Traceback)\b", line):
                            self.log(f"[{st['id']}] {line.strip()[:400]}", "WARN")
        except Exception:
            pass

    def kill_tree(self, pid: int) -> None:
        if psutil is None:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                           creationflags=core.CREATE_NO_WINDOW)
            return
        try:
            parent = psutil.Process(pid)
            children = parent.children(recursive=True)
        except psutil.Error:
            return
        for p in children + [parent]:
            try:
                p.terminate()
            except psutil.Error:
                pass
        _gone, alive = psutil.wait_procs(children + [parent], timeout=10)
        for p in alive:
            try:
                p.kill()
            except psutil.Error:
                pass

    # ------------------------------------------------------------- internal
    def step_hash(self, ev: dict, st: dict):
        files = evidence_segments(ev["path"])
        total = sum(os.path.getsize(f) for f in files)
        st["progress"] = {"done": 0, "total": total, "unit": "bytes"}
        results = []
        done = 0
        last = 0.0
        for path in files:
            md5, sha = hashlib.md5(), hashlib.sha256()
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(8 * 1024 * 1024)
                    if not chunk:
                        break
                    md5.update(chunk)
                    sha.update(chunk)
                    done += len(chunk)
                    if time.time() - last > 0.5:
                        st["progress"]["done"] = done
                        self.check_cancel()
                        self.save(force=False)
                        last = time.time()
            results.append({"file": path, "size": os.path.getsize(path),
                            "md5": md5.hexdigest(), "sha256": sha.hexdigest()})
        st["progress"]["done"] = total
        out = st["outputs"][0]
        core.write_json_atomic(out, {"computed": core.utc_now_iso(), "files": results})
        ev["hashes"] = results
        return True, f"{len(results)} file(s), {core.human_bytes(total)}"

    def step_copy(self, ev: dict, st: dict):
        src = st["source"]
        if not os.path.isfile(src):
            return False, f"Storage file not found: {src}"
        if st.get("in_place"):
            return True, "Working on the original file (analysis tags are written into it)"
        dst = ev["paths"]["storage"]
        total = os.path.getsize(src)
        st["progress"] = {"done": 0, "total": total, "unit": "bytes"}
        done, last = 0, 0.0
        with open(src, "rb") as fi, open(dst, "wb") as fo:
            while True:
                chunk = fi.read(8 * 1024 * 1024)
                if not chunk:
                    break
                fo.write(chunk)
                done += len(chunk)
                if time.time() - last > 0.5:
                    st["progress"]["done"] = done
                    self.check_cancel()
                    self.save(force=False)
                    last = time.time()
        st["progress"]["done"] = total
        return True, f"Copied {core.human_bytes(total)}"

    def step_report(self, ev: dict, st: dict):
        extras = self.spec.get("extras", {})
        # The report describes itself as done; on failure the runner overwrites this.
        st["status"] = "completed"
        st["message"] = "report.html, manifest.json"
        st["duration"] = 0.0
        manifest = report.build_manifest(self.spec, ev, hash_outputs=extras.get("hash_outputs", True),
                                         cancel_check=self.check_cancel)
        core.write_json_atomic(os.path.join(ev["dir"], "manifest.json"), manifest)
        report.write_evidence_report(ev["dir"], self.spec, ev, manifest)
        return True, "report.html, manifest.json"


def _count_files(folder: str, suffix: str = "") -> int:
    n = 0
    for _root, _dirs, files in os.walk(folder):
        if suffix:
            n += sum(1 for f in files if f.lower().endswith(suffix))
        else:
            n += sum(1 for f in files if f != "hashes.json")
    return n


_SEGMENT_PATTERNS = [
    (re.compile(r"^(.*)\.(e|ex|s|l|lx)(\d{2})$", re.I), "{stem}.{kind}??"),
    (re.compile(r"^(.*)\.(\d{3})$"), "{stem}.[0-9][0-9][0-9]"),
]


def evidence_segments(path: str) -> list[str]:
    """All segment files of a split image (E01/E02..., .001/.002 ...), else [path]."""
    for rx, pattern in _SEGMENT_PATTERNS:
        m = rx.match(path)
        if m:
            stem = m.group(1)
            if len(m.groups()) == 3:
                kind = m.group(2)
                found = sorted(glob.glob(glob.escape(stem) + "." + kind[0] + "*"))
                found = [f for f in found if rx.match(f)]
            else:
                found = sorted(glob.glob(glob.escape(stem) + ".[0-9][0-9][0-9]"))
            if found:
                return found
    return [path]


def main(job_dir: str) -> int:
    secrets = {}
    raw = os.environ.pop("PLASO_STUDIO_JOB_SECRETS", None)
    if raw:
        try:
            secrets = json.loads(raw)
        except ValueError:
            secrets = {}
    runner = JobRunner(job_dir, secrets)
    return runner.run()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
