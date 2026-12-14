"""Job service: catalog cache, evidence scanning, job creation/launch/cancel/status."""
from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
import subprocess
import sys
import time

from . import APP_VERSION, TESTED_PLASO_VERSION, core, options

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None


# -------------------------------------------------------------------- catalog


def catalog_path() -> str:
    return os.path.join(core.app_data_dir(), "catalog.json")


def load_catalog(refresh: bool = False, python: str | None = None) -> tuple[dict | None, str]:
    """Return (catalog, error). Cached on disk; rebuilt when the interpreter changes."""
    python = python or core.plaso_python()
    cached = core.read_json(catalog_path(), None)
    if cached and not refresh and cached.get("_python") == python and cached.get("parsers"):
        return cached, ""
    code, out, err = core.run_helper([core.CATALOG_PY], timeout=180, python=python)
    if code != 0:
        return cached, (err.strip().splitlines() or [f"exit {code}"])[-1]
    try:
        cat = json.loads(out)
    except ValueError:
        return cached, "catalog helper returned invalid JSON"
    cat["_python"] = python
    cat["_built"] = core.utc_now_iso()
    core.write_json_atomic(catalog_path(), cat, indent=None)
    return cat, ""


def self_test(python: str | None = None) -> dict:
    python = python or core.plaso_python()
    code, out, err = core.run_helper([core.LAUNCH_PY, "--self-test"], timeout=120, python=python)
    try:
        res = json.loads(out)
    except ValueError:
        res = {"ok": False, "problems": [err.strip()[-500:] or f"exit {code}"]}
    res["python_path"] = python
    res["tested_version"] = TESTED_PLASO_VERSION
    res["version_matches"] = res.get("plaso_version") == TESTED_PLASO_VERSION
    return res


# -------------------------------------------------------------------- scanning


def classify_path(path: str) -> str:
    if path.startswith("\\\\.\\"):
        return "device"
    if os.path.isdir(path):
        return "directory"
    return "file"


def scan_evidence(path: str, credentials: list | None = None, timeout: float = 600) -> dict:
    env = {"PLASO_STUDIO_CREDENTIALS": json.dumps(credentials or [])}
    code, out, err = core.run_helper([core.SCAN_PY, path], env_extra=env, timeout=timeout)
    try:
        res = json.loads(out)
    except ValueError:
        return {"ok": False, "error": (err.strip().splitlines() or [f"scanner exit code {code}"])[-1]}
    if res.get("ok"):
        st = res.get("source_type") or ""
        if "image" in st:
            res["kind"] = "image"
        elif "device" in st:
            res["kind"] = "device"
        elif "directory" in st:
            res["kind"] = "directory"
        else:
            res["kind"] = "file"
        res["hints"] = triage_hints(path, res)
    return res


def triage_hints(path: str, scan: dict) -> list[str]:
    hints = []
    if scan.get("kind") == "directory":
        try:
            entries = os.listdir(path)
        except OSError:
            entries = []
        lowered = {e.lower(): e for e in entries}
        if "windows" not in lowered:
            # KAPE / Velociraptor style: <out>\C\Windows or <out>\C%3A\Windows
            for e in entries:
                sub = os.path.join(path, e)
                if os.path.isdir(sub) and (len(e) == 1 or e.upper().startswith(("C%3A", "C:"))) \
                        and os.path.isdir(os.path.join(sub, "Windows")):
                    hints.append(f"Looks like a triage collection. For best OS detection select the drive "
                                 f"root folder: {sub}")
                    break
    if scan.get("encrypted") and any(e.get("locked") for e in scan["encrypted"]):
        hints.append("Encrypted volume found - enter a password or recovery key, then re-scan.")
    if scan.get("snapshots"):
        hints.append(f"{len(scan['snapshots'])} Volume Shadow Copies found - choose which to process.")
    if scan.get("kind") == "device":
        hints.append("Physical devices require running Plaso Studio as Administrator.")
    if any(e.get("type") == "CS" for e in scan.get("encrypted") or []) or any(
            v.get("system") == "CS" for v in scan.get("volumes") or []):
        hints.append("Core Storage volume (FileVault on macOS 10.7-10.12): this plaso version cannot extract "
                     "from Core Storage even when unlocked. Decrypt or export the HFS+ volume with another "
                     "tool first, then add that image.")
    return hints


# --------------------------------------------------------------------- jobs


def plan_job_dir(output_root: str, naming: dict, case: dict, profile_id: str, when=None) -> str:
    vals = core.naming_values(case, "", 1, profile_id, when)
    return os.path.join(output_root, core.render_template(naming.get("job_folder") or "{case}_{datetime}", vals))


def preview_layout(output_root: str, naming: dict, case: dict, evidence: list[dict], profile_id: str) -> list[str]:
    when = _dt.datetime.now(_dt.timezone.utc)
    job_dir = plan_job_dir(output_root, naming, case, profile_id, when)
    lines = [job_dir + os.sep]
    for i, ev in enumerate(evidence or [{"name": "evidence", "path": "evidence.E01"}], start=1):
        vals = core.naming_values(case, ev.get("name") or core.evidence_display_name(ev["path"]), i, profile_id, when)
        folder = core.render_template(naming.get("evidence_folder") or "{seq}_{evidence}", vals)
        prefix = core.render_template(naming.get("file_prefix") or "{case}_{evidence}", vals).replace(os.sep, "_")
        lines.append(f"  {folder}{os.sep}")
        lines.append(f"    plaso{os.sep}{prefix}.plaso")
        lines.append(f"    timelines{os.sep}{prefix}_dynamic.csv")
        lines.append(f"    reports{os.sep}  logs{os.sep}  report.html  manifest.json")
    return lines


def build_spec(*, case: dict, evidence: list[dict], opts: dict, profile_id: str, profile_name: str,
               settings: dict, when=None) -> dict:
    """The job specification (job.json content) - never contains secrets."""
    when = when or _dt.datetime.now(_dt.timezone.utc)
    naming = settings.get("naming") or core.DEFAULT_SETTINGS["naming"]
    clean_evidence = []
    for ev in evidence:
        ev = {k: v for k, v in ev.items() if not k.startswith("_") and k not in ("credentials", "status", "error")}
        clean_evidence.append(ev)
    return {
        "id": core.new_job_id(),
        "created": core.utc_now_iso(),
        "app_version": APP_VERSION,
        "run_utc": {"date": when.strftime("%Y%m%d"), "time": when.strftime("%H%M%S"),
                    "datetime": when.strftime("%Y%m%dT%H%M%SZ")},
        "case": case,
        "naming": naming,
        "profile_id": profile_id,
        "profile_name": profile_name,
        "plaso_python": core.plaso_python(settings),
        "hayabusa_path": settings.get("hayabusa_path") or "",
        "evidence": clean_evidence,
        "extraction": opts["extraction"],
        "postprocess": opts["postprocess"],
        "extras": opts["extras"],
        **({"mode": opts["mode"]} if opts.get("mode") else {}),
    }


def create_job(*, case: dict, evidence: list[dict], opts: dict, profile_id: str, profile_name: str,
               settings: dict) -> str:
    """Write job.json in a fresh folder and return the folder path."""
    when = _dt.datetime.now(_dt.timezone.utc)
    output_root = settings.get("output_root") or os.path.join(os.path.expanduser("~"), "PlasoCases")
    naming = settings.get("naming") or core.DEFAULT_SETTINGS["naming"]
    job_dir = plan_job_dir(output_root, naming, case, profile_id, when)
    base, n = job_dir, 2
    while os.path.exists(job_dir):
        job_dir = f"{base}_{n}"
        n += 1
    os.makedirs(job_dir)
    spec = build_spec(case=case, evidence=evidence, opts=opts, profile_id=profile_id,
                      profile_name=profile_name, settings=settings, when=when)
    core.write_json_atomic(os.path.join(job_dir, "job.json"), spec)
    core.write_json_atomic(os.path.join(job_dir, "state.json"),
                           {"status": "created", "job_id": spec["id"], "evidence": []})
    core.register_job(job_dir)
    return job_dir


def launch_runner(job_dir: str, secrets: dict | None = None) -> int:
    """Start the runner as an independent background process; returns its pid."""
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    if secrets:
        env["PLASO_STUDIO_JOB_SECRETS"] = json.dumps(secrets)
    argv, venv_env = core.script_cmd(core.ENTRY_PY, ["--run-job", job_dir])
    env.update(venv_env)
    console = open(os.path.join(job_dir, "runner.console.txt"), "ab")
    flags = 0
    if core.IS_WINDOWS:
        flags = (core.CREATE_NO_WINDOW | 0x00000200  # CREATE_NEW_PROCESS_GROUP
                 | 0x00000008)                         # DETACHED_PROCESS
    kwargs = dict(cwd=job_dir, env=env, stdin=subprocess.DEVNULL, stdout=console,
                  stderr=subprocess.STDOUT, close_fds=True)
    try:
        # Break away from any job object so closing the GUI never kills processing.
        proc = subprocess.Popen(argv, creationflags=flags | 0x01000000, **kwargs)
    except OSError:
        proc = subprocess.Popen(argv, creationflags=flags, **kwargs)
    finally:
        console.close()
    st = core.read_json(os.path.join(job_dir, "state.json"), {}) or {}
    st.update({"status": "starting", "runner_pid": proc.pid, "launched": core.utc_now_iso(),
               "heartbeat": time.time()})
    core.write_json_atomic(os.path.join(job_dir, "state.json"), st)
    return proc.pid


def request_cancel(job_dir: str) -> None:
    with open(os.path.join(job_dir, "cancel.request"), "w", encoding="utf-8") as f:
        f.write(core.utc_now_iso())


def pid_alive(pid) -> bool:
    if not pid:
        return False
    if psutil is None:
        return True
    try:
        p = psutil.Process(int(pid))
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except (psutil.Error, ValueError):
        return False


def job_status(job_dir: str) -> dict:
    """state.json plus derived fields; detects runners that died."""
    spec = core.read_json(os.path.join(job_dir, "job.json"), {}) or {}
    state = core.read_json(os.path.join(job_dir, "state.json"), {}) or {}
    status = state.get("status", "unknown")
    if status in ("starting", "running", "queued"):
        hb = state.get("heartbeat") or 0
        if not pid_alive(state.get("runner_pid")) and time.time() - hb > 10:
            status = "interrupted"
    state["effective_status"] = status
    state["spec"] = spec
    state["job_dir"] = job_dir
    return state


def is_active(status: str) -> bool:
    return status in ("starting", "running", "queued")


def delete_job_files(job_dir: str) -> None:
    core.unregister_job(job_dir)
    shutil.rmtree(job_dir, ignore_errors=True)


def read_step_status(step: dict) -> dict | None:
    sf = step.get("status_file")
    if not sf:
        return None
    return core.read_json(sf, None, retries=2)


def read_step_history(step: dict, max_points: int = 600) -> list[dict]:
    sf = step.get("status_file")
    if not sf:
        return []
    out = []
    for line in core.tail_lines(sf + ".history.jsonl", 120000)[-max_points:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def disk_free(path: str) -> int | None:
    probe = path
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        return shutil.disk_usage(probe).free
    except OSError:
        return None


def is_admin() -> bool:
    if not core.IS_WINDOWS:
        return os.geteuid() == 0 if hasattr(os, "geteuid") else False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def list_physical_drives() -> list[dict]:
    """Physical disks and logical volumes for live acquisition targets."""
    drives = []
    if not core.IS_WINDOWS:
        return drives
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_DiskDrive | Select-Object DeviceID,Model,Size | ConvertTo-Json"],
            capture_output=True, timeout=20, creationflags=core.CREATE_NO_WINDOW).stdout
        data = json.loads(out.decode("utf-8", "replace") or "[]")
        if isinstance(data, dict):
            data = [data]
        for d in data:
            drives.append({"path": d.get("DeviceID"), "label": f"{d.get('Model') or 'Disk'}",
                           "size": d.get("Size")})
    except Exception:
        pass
    if psutil is not None:
        for part in psutil.disk_partitions(all=False):
            letter = part.device.rstrip("\\")
            if len(letter) == 2 and letter.endswith(":"):
                try:
                    size = psutil.disk_usage(part.mountpoint).total
                except Exception:
                    size = None
                drives.append({"path": f"\\\\.\\{letter}", "label": f"Volume {letter} ({part.fstype})",
                               "size": size})
    return drives
