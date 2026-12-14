"""Launch a plaso (or Timesketch importer) CLI tool inside this Python process.

Usage:
    python launch.py TOOL [tool arguments ...]

TOOL is one of: log2timeline, psort, pinfo, image_export, timesketch_importer.

What this adds on top of the stock tools:

* Rich progress: "--status_view file" normally writes a single line of task
  counters. Here the file becomes a JSON document with the complete plaso
  ProcessingStatus (per worker state, current file, memory, events, tasks,
  errors), written atomically, plus a compact history line per update in
  "<status file>.history.jsonl" for rate charts.
* Secrets: arguments listed in the environment variable
  PLASO_STUDIO_SECRET_ARGS (a JSON list) are appended to the argument list in
  memory only. They do not appear in the process list, and plaso's recorded
  command line (stored in the .plaso session) is masked.
"""
import importlib
import json
import os
import sys
import time

TOOLS = ("log2timeline", "psort", "pinfo", "image_export", "psteal", "timesketch_importer")
SECRET_FLAGS = {"--credential", "--virustotal-api-key", "--virustotal_api_key",
                "--opensearch-password", "--opensearch_password", "-p", "--password", "--pwd"}


def _masked_argv(argv):
    masked = []
    hide_next = False
    for arg in argv:
        if hide_next:
            if ":" in arg and not arg.startswith("http"):
                masked.append(arg.split(":", 1)[0] + ":********")
            else:
                masked.append("********")
            hide_next = False
            continue
        if "=" in arg and arg.split("=", 1)[0] in SECRET_FLAGS:
            masked.append(arg.split("=", 1)[0] + "=********")
            continue
        masked.append(arg)
        if arg in SECRET_FLAGS:
            hide_next = True
    return masked


def _proc(p):
    if p is None:
        return None
    return {
        "id": p.identifier, "pid": p.pid, "status": p.status,
        "file": p.display_name or "", "mem": p.used_memory or 0,
        "events": p.number_of_produced_events or 0,
        "event_data": p.number_of_produced_event_data or 0,
        "sources": p.number_of_produced_sources or 0,
        "consumed_sources": p.number_of_consumed_sources or 0,
        "consumed_events": p.number_of_consumed_events or 0,
        "consumed_event_data": p.number_of_consumed_event_data or 0,
        "tags": p.number_of_produced_event_tags or 0,
        "reports": p.number_of_produced_reports or 0,
    }


def _atomic_write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    for _ in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # a reader has the file open (Windows)
            time.sleep(0.02)


def _install_status_patch():
    from plaso.cli import status_view

    def dump(self, ps, phase):
        if not ps:
            return
        try:
            t = ps.tasks_status
            e = ps.events_status
            workers = [_proc(w) for w in ps.workers_status]
            foreman = _proc(ps.foreman_status)
            now = time.time()
            rec = {
                "ts": now, "phase": phase, "start": ps.start_time,
                "elapsed": now - ps.start_time, "aborted": bool(ps.aborted),
                "errors": len(ps.error_path_specs or []),
                "tasks": None if not t else {
                    "queued": t.number_of_queued_tasks,
                    "processing": t.number_of_tasks_processing,
                    "merging": t.number_of_tasks_pending_merge,
                    "abandoned": t.number_of_abandoned_tasks,
                    "total": t.total_number_of_tasks},
                "events": None if not e else {
                    "filtered": e.number_of_filtered_events,
                    "time_slice": e.number_of_events_from_time_slice,
                    "duplicates": e.number_of_duplicate_events,
                    "macb_grouped": e.number_of_macb_grouped_events,
                    "total": e.total_number_of_events},
                "foreman": foreman,
                "workers": workers,
            }
            _atomic_write(self._status_file, json.dumps(rec))
            hist = {
                "ts": round(now, 2),
                "ev": (foreman or {}).get("events", 0),
                "ed": (foreman or {}).get("event_data", 0),
                "src": (foreman or {}).get("sources", 0),
                "ce": (foreman or {}).get("consumed_events", 0),
                "mem": sum(w.get("mem", 0) for w in workers) + (foreman or {}).get("mem", 0),
                "tq": (t.number_of_queued_tasks if t else 0),
                "tt": (t.total_number_of_tasks if t else 0),
            }
            with open(self._status_file + ".history.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(hist) + "\n")
        except Exception as exc:  # progress must never break processing
            sys.stderr.write(f"[plaso-studio] status write failed: {exc}\n")

    status_view.StatusView._PrintExtractionStatusUpdateFile = lambda s, ps: dump(s, ps, "extraction")
    status_view.StatusView._PrintAnalysisStatusUpdateFile = lambda s, ps: dump(s, ps, "analysis")


def _install_cmdline_mask():
    try:
        from plaso.cli import tools as cli_tools
    except Exception:
        return
    original = cli_tools.CLITool.GetCommandLineArguments

    def masked(self):
        saved = sys.argv
        try:
            sys.argv = _masked_argv(saved)
            return original(self)
        finally:
            sys.argv = saved

    cli_tools.CLITool.GetCommandLineArguments = masked


FORMAT_MODULES = (
    "pytsk3", "pyewf", "pysmraw", "pyqcow", "pyvhdi", "pyvmdk", "pyphdi", "pymodi", "pysmdev",
    "pyvshadow", "pybde", "pyfvde", "pyluksde", "pyvslvm", "pyvsapm", "pyvsgpt",
    "pyfsapfs", "pyfsext", "pyfsfat", "pyfshfs", "pyfsntfs", "pyfsxfs",
    "pyesedb", "pyevt", "pyevtx", "pyfwsi", "pylnk", "pymsiecf", "pyolecf", "pyregf", "pyscca",
    "pycreg", "pyfwnt", "pysigscan", "pyfcrypto", "pycaes", "yara", "lz4", "zstd",
)


def self_test():
    """Verify the plaso internals this launcher relies on still exist."""
    problems = []
    try:
        from plaso.cli import status_view
        for name in ("_PrintExtractionStatusUpdateFile", "_PrintAnalysisStatusUpdateFile"):
            if not hasattr(status_view.StatusView, name):
                problems.append(f"plaso.cli.status_view.StatusView.{name} missing")
        from plaso.engine import processing_status as pst
        for attr in ("tasks_status", "events_status", "foreman_status", "error_path_specs"):
            if not hasattr(pst.ProcessingStatus(), attr):
                problems.append(f"ProcessingStatus.{attr} missing")
        from plaso.cli import tools as cli_tools
        if not hasattr(cli_tools.CLITool, "GetCommandLineArguments"):
            problems.append("CLITool.GetCommandLineArguments missing")
        import plaso
        version = plaso.__version__
    except Exception as exc:
        problems.append(f"import failed: {exc}")
        version = None
    # Every native format library must load: a missing DLL here means evidence of
    # that type silently produces nothing.
    import importlib
    loaded = 0
    for mod in FORMAT_MODULES:
        try:
            importlib.import_module(mod)
            loaded += 1
        except Exception as exc:
            problems.append(f"{mod}: {type(exc).__name__}: {exc}")
    try:
        import tools.timesketch_importer  # noqa: F401
        import six  # noqa: F401
        timesketch = True
    except Exception:
        timesketch = False
    print(json.dumps({"ok": not problems, "plaso_version": version, "problems": problems,
                      "python": sys.version.split()[0], "timesketch": timesketch,
                      "format_modules": loaded}))
    return 0 if not problems else 1


# dfvfs registers a path specification type only when its module is imported, and some releases
# leave a module out of dfvfs/path/__init__.py (20260924 misses luksde_path_spec). plaso then
# extracts from such a volume but psort/pinfo cannot read the events back ("Path specification
# type: LUKSDE not set"). Importing every path spec module up front avoids that.
_PATH_SPEC_MODULES = ("luksde_path_spec",)


def _register_path_specs():
    try:
        import pkgutil
        import dfvfs.path
        names = {m.name for m in pkgutil.iter_modules(dfvfs.path.__path__) if m.name.endswith("_path_spec")}
    except Exception:
        names = set()
    for name in sorted(names | set(_PATH_SPEC_MODULES)):
        try:
            importlib.import_module(f"dfvfs.path.{name}")
        except Exception:
            pass


def main():
    if len(sys.argv) < 2:
        sys.stderr.write("usage: launch.py TOOL [args]\n")
        return 2
    tool = sys.argv[1]
    if tool == "--self-test":
        return self_test()
    if tool not in TOOLS:
        sys.stderr.write(f"unknown tool: {tool}\n")
        return 2

    secret = os.environ.pop("PLASO_STUDIO_SECRET_ARGS", None)
    extra = []
    if secret:
        try:
            extra = [str(a) for a in json.loads(secret)]
        except ValueError:
            sys.stderr.write("[plaso-studio] ignoring malformed secret arguments\n")
    sys.argv = [tool] + sys.argv[2:]
    if extra:
        # Secrets go before positional arguments: insert right after the tool name.
        sys.argv = [sys.argv[0]] + extra + sys.argv[1:]

    if tool == "timesketch_importer":
        from tools.timesketch_importer import main as ts_main
        result = ts_main()
        return result if isinstance(result, int) else 0

    _register_path_specs()
    _install_status_patch()
    _install_cmdline_mask()
    if tool == "log2timeline":
        from plaso.scripts.log2timeline import Main
    elif tool == "psort":
        from plaso.scripts.psort import Main
    elif tool == "pinfo":
        from plaso.scripts.pinfo import Main
    elif tool == "psteal":
        from plaso.scripts.psteal import Main
    else:
        from plaso.scripts.image_export import Main
    return Main()


if __name__ == "__main__":
    # Needed on Windows: plaso starts worker processes with multiprocessing.
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
