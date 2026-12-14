"""Shared plumbing: paths, settings, JSON files, naming templates, helpers."""
from __future__ import annotations

import copy
import datetime as _dt
import getpass
import json
import os
import re
import socket
import subprocess
import sys
import time
import uuid

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(PACKAGE_DIR)
HELPERS_DIR = os.path.join(PACKAGE_DIR, "helpers")
LAUNCH_PY = os.path.join(HELPERS_DIR, "launch.py")
SCAN_PY = os.path.join(HELPERS_DIR, "scan_helper.py")
CATALOG_PY = os.path.join(HELPERS_DIR, "catalog_helper.py")
ENTRY_PY = os.path.join(ROOT_DIR, "plaso_studio.py")

IS_WINDOWS = os.name == "nt"

# Built with PyInstaller: there is no python.exe. Helper scripts run inside the
# console "engine" executable that sits next to the GUI executable.
FROZEN = bool(getattr(sys, "frozen", False))
ENGINE_NAME = "plaso-engine.exe" if IS_WINDOWS else "plaso-engine"
ENGINE_EXE = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), ENGINE_NAME) if FROZEN else ""
_HELPER_NAMES = {"launch.py": "launch", "scan_helper.py": "scan", "catalog_helper.py": "catalog"}
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0


def app_data_dir() -> str:
    override = os.environ.get("PLASO_STUDIO_HOME")
    if override:
        os.makedirs(override, exist_ok=True)
        return override
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "PlasoStudio")
    os.makedirs(path, exist_ok=True)
    return path


# --------------------------------------------------------------------------- JSON


def read_json(path: str, default=None, retries: int = 5):
    for attempt in range(retries):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return default
        except (ValueError, PermissionError, OSError):
            if attempt == retries - 1:
                return default
            time.sleep(0.03)
    return default


def write_json_atomic(path: str, data, indent: int | None = 2) -> None:
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=indent, default=str)
    for _ in range(50):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.02)
    # Last resort: write in place.
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=indent, default=str)
    try:
        os.remove(tmp)
    except OSError:
        pass


def tail_lines(path: str, max_bytes: int = 65536) -> list[str]:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            data = f.read()
    except OSError:
        return []
    lines = data.decode("utf-8", "replace").splitlines()
    if size > max_bytes and lines:
        lines = lines[1:]
    return lines


# ----------------------------------------------------------------------- settings

DEFAULT_SETTINGS = {
    "plaso_python": "",            # empty = the interpreter running Plaso Studio
    "output_root": os.path.join(os.path.expanduser("~"), "PlasoCases"),
    "examiner": "",
    "naming": {
        "job_folder": "{case}_{datetime}",
        "evidence_folder": "{seq}_{evidence}",
        "file_prefix": "{case}_{evidence}",
    },
    "default_profile": "auto",
    "default_workers": 0,
    "temporary_directory": "",
    "hayabusa_path": "",
    "timeline_explorer_path": "",
    "timesketch": {"host": "", "username": "", "sketch_id": "", "sketch_name": ""},
    "open_folder_when_done": False,
    "notify_when_done": True,
}


def _deep_merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def settings_path() -> str:
    return os.path.join(app_data_dir(), "settings.json")


def load_settings() -> dict:
    return _deep_merge(DEFAULT_SETTINGS, read_json(settings_path(), {}) or {})


def save_settings(settings: dict) -> None:
    write_json_atomic(settings_path(), settings)


def plaso_python(settings: dict | None = None) -> str:
    if FROZEN:
        return ENGINE_EXE
    settings = settings or load_settings()
    configured = (settings.get("plaso_python") or "").strip()
    if configured and os.path.isfile(configured):
        return configured
    exe = sys.executable
    # pythonw.exe has no console streams; children should use python.exe.
    if exe.lower().endswith("pythonw.exe"):
        candidate = exe[:-len("pythonw.exe")] + "python.exe"
        if os.path.isfile(candidate):
            return candidate
    return exe


def python_launch(python: str) -> tuple[str, dict]:
    """Return (real interpreter, extra env) for starting `python` as a child process.

    On Windows a virtual environment's python.exe is a redirector that starts the
    base interpreter and ties it to itself with a job object. Killing or detaching
    the redirector kills the real process, and process-tree tracking sees the wrong
    PID. Like multiprocessing does (bpo-35797), start the base interpreter directly
    and point it at the venv with __PYVENV_LAUNCHER__.
    """
    if not IS_WINDOWS:
        return python, {}
    scripts_dir = os.path.dirname(os.path.abspath(python))
    cfg = os.path.join(os.path.dirname(scripts_dir), "pyvenv.cfg")
    if not os.path.isfile(cfg):
        return python, {}
    values = {}
    try:
        with open(cfg, "r", encoding="utf-8") as f:
            for line in f:
                if "=" in line:
                    k, v = line.split("=", 1)
                    values[k.strip().lower()] = v.strip()
    except OSError:
        return python, {}
    base = values.get("executable")
    if not base or not os.path.isfile(base):
        home = values.get("home")
        base = os.path.join(home, "python.exe") if home else None
    if not base or not os.path.isfile(base):
        return python, {}
    return base, {"__PYVENV_LAUNCHER__": os.path.abspath(python)}


def script_cmd(script: str, args: list[str], python: str | None = None) -> tuple[list[str], dict]:
    """argv + extra environment to run one of our scripts as a child process.

    Source checkout: the (venv) Python interpreter runs the script file.
    Frozen build: plaso-engine.exe runs the same code ("--helper NAME" or the
    entry point's own flags such as --run-job).
    """
    if FROZEN:
        if os.path.normcase(os.path.abspath(script)) == os.path.normcase(os.path.abspath(ENTRY_PY)):
            return [ENGINE_EXE] + list(args), {}
        name = _HELPER_NAMES[os.path.basename(script)]
        return [ENGINE_EXE, "--helper", name] + list(args), {}
    exe, env = python_launch(python or plaso_python())
    return [exe, script] + list(args), env


# ------------------------------------------------------------------- job registry


def jobs_registry_path() -> str:
    return os.path.join(app_data_dir(), "jobs.json")


def registered_jobs() -> list[str]:
    jobs = read_json(jobs_registry_path(), []) or []
    return [j for j in jobs if isinstance(j, str)]


def register_job(job_dir: str) -> None:
    jobs = registered_jobs()
    job_dir = os.path.abspath(job_dir)
    if job_dir not in jobs:
        jobs.insert(0, job_dir)
    write_json_atomic(jobs_registry_path(), jobs[:500])


def unregister_job(job_dir: str) -> None:
    jobs = [j for j in registered_jobs() if os.path.abspath(j) != os.path.abspath(job_dir)]
    write_json_atomic(jobs_registry_path(), jobs)


# ------------------------------------------------------------------------- naming

_INVALID = re.compile(r'[<>:"|?*\x00-\x1f]')
TOKENS = {
    "case": "Case identifier",
    "examiner": "Examiner name",
    "evidence": "Evidence name (file name without extension)",
    "seq": "Evidence sequence number (01, 02 ...)",
    "profile": "Processing profile",
    "date": "Run date YYYYMMDD (UTC)",
    "time": "Run time HHMMSS (UTC)",
    "datetime": "Run date-time YYYYMMDDTHHMMSSZ",
    "computer": "This computer's name",
    "user": "Windows user name",
}


def sanitize_component(text: str, fallback: str = "untitled") -> str:
    text = _INVALID.sub("_", str(text)).strip().strip(".")
    text = re.sub(r"\s+", " ", text)
    return text[:120] or fallback


def render_template(template: str, values: dict) -> str:
    """Render a naming template; '\\' or '/' create sub folders."""
    def repl(m):
        key = m.group(1)
        return str(values.get(key, m.group(0)))
    rendered = re.sub(r"\{(\w+)\}", repl, template or "")
    parts = re.split(r"[\\/]+", rendered)
    parts = [sanitize_component(p) for p in parts if p.strip()]
    return os.path.join(*parts) if parts else "untitled"


def naming_values(case: dict, evidence_name: str = "", seq: int = 1, profile: str = "",
                  when: _dt.datetime | None = None) -> dict:
    when = when or _dt.datetime.now(_dt.timezone.utc)
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return {
        "case": case.get("case_id") or "CASE",
        "examiner": case.get("examiner") or user,
        "evidence": evidence_name or "evidence",
        "seq": f"{seq:02d}",
        "profile": profile or "custom",
        "date": when.strftime("%Y%m%d"),
        "time": when.strftime("%H%M%S"),
        "datetime": when.strftime("%Y%m%dT%H%M%SZ"),
        "computer": socket.gethostname(),
        "user": user,
    }


def evidence_display_name(path: str) -> str:
    p = path.rstrip("\\/")
    if p.startswith("\\\\.\\"):
        return p[4:].replace(":", "") or "device"
    base = os.path.basename(p) or p.replace(":", "")
    if os.path.isdir(path):
        return base
    stem, ext = os.path.splitext(base)
    # disk.E01 / disk.001 / disk.raw -> disk
    return stem or base


def new_job_id() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]


def utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# -------------------------------------------------------------------- formatting


def human_bytes(n) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "-"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def human_duration(seconds) -> str:
    try:
        s = int(seconds)
    except (TypeError, ValueError):
        return "-"
    if s < 0:
        s = 0
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:d}:{s:02d}"


def human_count(n) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "-"
    return f"{n:,}"


# --------------------------------------------------------------------- processes


def run_helper(args: list[str], env_extra: dict | None = None, timeout: float = 300,
               python: str | None = None) -> tuple[int, str, str]:
    """Run a helper script with the plaso interpreter; returns (code, stdout, stderr)."""
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PLASO_STUDIO_CREDENTIALS", None)
    env.pop("PLASO_STUDIO_SECRET_ARGS", None)
    if env_extra:
        env.update(env_extra)
    cmd, venv_env = script_cmd(args[0], args[1:], python)
    env.update(venv_env)
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, env=env,
                              stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return 124, "", f"Timed out after {timeout:.0f}s"
    except OSError as exc:
        return 127, "", str(exc)
    return (proc.returncode, proc.stdout.decode("utf-8", "replace"),
            proc.stderr.decode("utf-8", "replace"))


def open_path(path: str) -> None:
    if not path:
        return
    if IS_WINDOWS:
        os.startfile(path)  # noqa: S606 - opening user files/folders is the intent
    else:
        subprocess.Popen(["xdg-open", path])
