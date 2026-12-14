"""Turn a job specification into an ordered list of executable steps.

A step is a plain dict (JSON serialisable) so it can be stored in the job
state file and shown in the GUI:

    {"id", "title", "kind", "tool", "argv", "display", "secret_args",
     "status_file", "log", "outputs", "cwd", "requires"}

kind: "hash" | "plaso" | "pinfo" | "exe" | "internal"
"""
from __future__ import annotations

import os
import shlex

from . import core, options

PLASO_TOOLS = ("log2timeline", "psort", "pinfo", "image_export", "timesketch_importer")


def _split_extra(text: str) -> list[str]:
    text = (text or "").strip()
    if not text:
        return []
    try:
        return shlex.split(text, posix=False)
    except ValueError:
        return text.split()


def _csv(value) -> str:
    if isinstance(value, (list, tuple)):
        return ",".join(str(v).strip() for v in value if str(v).strip())
    return str(value or "").strip()


def display_command(tool: str, args: list[str], secret_args: list[str] | None = None) -> str:
    """Human readable command with secrets masked."""
    shown = [tool]
    if secret_args:
        hide = False
        for a in secret_args:
            if hide:
                shown.append(a.split(":", 1)[0] + ":********" if ":" in a else "********")
                hide = False
            else:
                shown.append(a)
                hide = True
    shown.extend(args)
    return " ".join(_quote(a) for a in shown)


def _quote(a: str) -> str:
    a = str(a)
    if not a or any(c in a for c in ' \t"&|<>^'):
        return '"' + a.replace('"', '\\"') + '"'
    return a


def evidence_paths(ev_dir: str, prefix: str) -> dict:
    p = {
        "root": ev_dir,
        "plaso_dir": os.path.join(ev_dir, "plaso"),
        "timelines": os.path.join(ev_dir, "timelines"),
        "reports": os.path.join(ev_dir, "reports"),
        "logs": os.path.join(ev_dir, "logs"),
        "status": os.path.join(ev_dir, "status"),
        "export": os.path.join(ev_dir, "export"),
        "hayabusa": os.path.join(ev_dir, "hayabusa"),
    }
    p["storage"] = os.path.join(p["plaso_dir"], f"{prefix}.plaso")
    return p


def resolve_parsers(expr: str, catalog: dict | None) -> str:
    expr = (expr or "").strip()
    if expr == "*":
        names = [p["name"] for p in (catalog or {}).get("parsers", [])]
        return ",".join(names)
    return expr


# ----------------------------------------------------------------- extraction


def build_log2timeline(ev: dict, ext: dict, paths: dict, step_id: str, catalog: dict | None):
    args: list[str] = []
    parsers = resolve_parsers(ext.get("parsers", ""), catalog)
    if parsers:
        args += ["--parsers", parsers]
    if ext.get("artifact_filters"):
        args += ["--artifact_filters", _csv(ext["artifact_filters"])]
    for flag, key in (("--artifact_filters_file", "artifact_filters_file"),
                      ("--file_filter", "filter_file"),
                      ("--artifact_definitions", "artifact_definitions"),
                      ("--custom_artifact_definitions", "custom_artifact_definitions"),
                      ("--data", "data_location"),
                      ("--yara_rules", "yara_rules"),
                      ("--codepage", "codepage"),
                      ("--language", "language"),
                      ("--temporary_directory", "temporary_directory")):
        val = str(ext.get(key) or "").strip()
        if val:
            args += [flag, val]
    hashers = str(ext.get("hashers") or "default").strip()
    if hashers and hashers != "default":
        args += ["--hashers", hashers]
    if int(ext.get("hasher_file_size_limit") or 0) > 0:
        args += ["--hasher_file_size_limit", str(int(ext["hasher_file_size_limit"]))]
    args += ["--archives", str(ext.get("archives") or "none")]
    for flag, key in (("--extract_winreg_binary", "extract_winreg_binary"),
                      ("--skip_compressed_streams", "skip_compressed_streams"),
                      ("--no_extract_winevt_resources", "no_extract_winevt_resources"),
                      ("--single_process", "single_process"),
                      ("--debug", "debug")):
        if ext.get(key):
            args.append(flag)
    if int(ext.get("preferred_year") or 0) > 0:
        args += ["--preferred_year", str(int(ext["preferred_year"]))]
    tz = ev.get("timezone") or ext.get("timezone")
    if tz:
        args += ["--timezone", tz]

    # Volume selection - only meaningful for storage media images / devices.
    if ev.get("kind") in ("image", "device"):
        args += ["--partitions", ev.get("partitions") or "all"]
        args += ["--volumes", ev.get("volumes") or "all"]
        vss = ev.get("vss") or ext.get("vss_default") or "none"
        args += ["--vss_stores", vss]
        if ev.get("vss_only") and vss != "none":
            args.append("--vss_only")
        if int(ext.get("sector_size") or 0) > 0:
            args += ["--sector_size", str(int(ext["sector_size"]))]

    if int(ext.get("workers") or 0) > 0 and not ext.get("single_process"):
        args += ["--workers", str(int(ext["workers"]))]
    if float(ext.get("worker_memory_limit_gb") or 0) > 0:
        args += ["--worker_memory_limit", str(int(float(ext["worker_memory_limit_gb"]) * 1024 ** 3))]
    if float(ext.get("worker_timeout_min") or 0) > 0:
        args += ["--worker_timeout", str(float(ext["worker_timeout_min"]))]
    if int(ext.get("queue_size") or 0) > 0:
        args += ["--queue_size", str(int(ext["queue_size"]))]
    if int(ext.get("buffer_size") or 0) > 0:
        args += ["--buffer_size", str(int(ext["buffer_size"]))]
    vfs = ext.get("vfs_back_end") or "auto"
    if vfs != "auto":
        args += ["--vfs_back_end", vfs]

    status_file = os.path.join(paths["status"], f"{step_id}.json")
    log = os.path.join(paths["logs"], f"{step_id}.log")
    args += ["--status_view", "file", "--status_view_file", status_file,
             "--status_view_interval", str(ext.get("status_interval") or 1.0),
             "--unattended", "--logfile", log]
    args += _split_extra(ext.get("extra_args"))
    args += ["--storage_file", paths["storage"], ev["path"]]

    secret = []
    for ctype, cdata in ev.get("_credentials", []) or []:
        secret += ["--credential", f"{ctype}:{cdata}"]
    return {"tool": "log2timeline", "args": args, "secret_args": secret,
            "status_file": status_file, "log": log, "outputs": [paths["storage"]]}


# --------------------------------------------------------------------- psort


def _psort_common(pp: dict, paths: dict, step_id: str) -> tuple[list[str], str, str]:
    status_file = os.path.join(paths["status"], f"{step_id}.json")
    log = os.path.join(paths["logs"], f"{step_id}.log")
    args = ["--status_view", "file", "--status_view_file", status_file,
            "--status_view_interval", "1", "--unattended", "--logfile", log]
    if float(pp.get("worker_memory_limit_gb") or 0) > 0:
        args += ["--worker_memory_limit", str(int(float(pp["worker_memory_limit_gb"]) * 1024 ** 3))]
    return args, status_file, log


def analysis_plugins(pp: dict) -> list[str]:
    return [name for name, cfg in (pp.get("analysis") or {}).items() if cfg.get("enabled")]


def build_psort_analysis(pp: dict, paths: dict, step_id: str, data_dir: str | None, secrets: dict):
    plugins = analysis_plugins(pp)
    args, status_file, log = _psort_common(pp, paths, step_id)
    args += ["--analysis", ",".join(plugins)]
    a = pp.get("analysis") or {}
    secret = []
    if "tagging" in plugins:
        tf = a["tagging"].get("tagging_file") or "tag_windows.txt"
        if not os.path.isabs(tf) and data_dir:
            tf = os.path.join(data_dir, tf)
        args += ["--tagging-file", tf]
    if "sessionize" in plugins:
        args += ["--maximum-pause", str(int(a["sessionize"].get("maximum_pause") or 10))]
    if "nsrlsvr" in plugins:
        c = a["nsrlsvr"]
        args += ["--nsrlsvr-host", str(c.get("host") or "localhost"),
                 "--nsrlsvr-port", str(int(c.get("port") or 9120)),
                 "--nsrlsvr-hash", str(c.get("hash") or "md5"),
                 "--nsrlsvr-label", str(c.get("label") or "nsrl_present")]
    if "bloom" in plugins:
        c = a["bloom"]
        if c.get("file"):
            args += ["--bloom-file", c["file"]]
        args += ["--bloom-hash", str(c.get("hash") or "sha1"),
                 "--bloom-label", str(c.get("label") or "bloom_present")]
    if "virustotal" in plugins:
        c = a["virustotal"]
        args += ["--virustotal-hash", str(c.get("hash") or "sha256")]
        if c.get("free_rate_limit", True):
            args.append("--virustotal-free-rate-limit")
        if secrets.get("virustotal_api_key"):
            secret += ["--virustotal-api-key", secrets["virustotal_api_key"]]
    args += ["-o", "null", paths["storage"]]
    return {"tool": "psort", "args": args, "secret_args": secret,
            "status_file": status_file, "log": log, "outputs": []}


def _format_args(fmt: str, pp: dict) -> list[str]:
    args = []
    if fmt in ("dynamic", "l2tcsv") and pp.get("output_time_zone"):
        args += ["--output_time_zone", pp["output_time_zone"]]
    if fmt == "dynamic":
        if pp.get("fields"):
            args += ["--fields", _csv(pp["fields"])]
        if pp.get("dynamic_time"):
            args.append("--dynamic_time")
    if fmt in ("dynamic", "xlsx", "opensearch", "opensearch_ts"):
        if pp.get("additional_fields"):
            args += ["--additional_fields", _csv(pp["additional_fields"])]
        if pp.get("custom_fields"):
            args += ["--custom_fields", _csv(pp["custom_fields"])]
    if pp.get("include_all"):
        args.append("--include_all")
    if pp.get("output_fallback_hostname"):
        args.append("--output_fallback_hostname")
    if pp.get("output_fallback_path"):
        args.append("--output_fallback_path")
    if pp.get("language"):
        args += ["--language", pp["language"]]
    if pp.get("custom_formatter_definitions"):
        args += ["--custom_formatter_definitions", pp["custom_formatter_definitions"]]
    return args


def build_psort_output(fmt: str, pp: dict, paths: dict, prefix: str, step_id: str,
                       secrets: dict, event_filter: str = "", out_name: str | None = None,
                       slice_args: list[str] | None = None, index_suffix: str = ""):
    args, status_file, log = _psort_common(pp, paths, step_id)
    args += ["-o", fmt]
    args += _format_args(fmt, pp)
    secret = []
    outputs = []
    if fmt in ("opensearch", "opensearch_ts"):
        o = pp.get("opensearch") or {}
        args += ["--server", str(o.get("server") or "127.0.0.1"), "--port", str(int(o.get("port") or 9200))]
        index = (o.get("index_name") or f"{prefix}{index_suffix}").lower()
        args += ["--index_name", core.sanitize_component(index).replace(" ", "_")]
        if o.get("user"):
            args += ["--opensearch-user", o["user"]]
        if secrets.get("opensearch_password"):
            secret += ["--opensearch-password", secrets["opensearch_password"]]
        if o.get("use_ssl"):
            args.append("--use_ssl")
        if o.get("ca_certificates_file_path"):
            args += ["--ca_certificates_file_path", o["ca_certificates_file_path"]]
        if o.get("url_prefix"):
            args += ["--opensearch-url-prefix", o["url_prefix"]]
        if o.get("mappings"):
            args += ["--opensearch-mappings", o["mappings"]]
        if int(o.get("flush_interval") or 0) > 0:
            args += ["--flush_interval", str(int(o["flush_interval"]))]
        if fmt == "opensearch_ts" and o.get("timeline_identifier"):
            args += ["--timeline_identifier", str(o["timeline_identifier"])]
    else:
        ext = options.OUTPUT_FORMATS.get(fmt, {}).get("ext") or "txt"
        name = out_name or f"{prefix}_{fmt}"
        out_file = os.path.join(paths["timelines"], f"{name}.{ext}")
        args += ["-w", out_file]
        outputs.append(out_file)
    args += _split_extra(pp.get("extra_args"))
    if slice_args:
        args += slice_args
    args.append(paths["storage"])
    if event_filter:
        args.append(event_filter)
    return {"tool": "psort", "args": args, "secret_args": secret,
            "status_file": status_file, "log": log, "outputs": outputs}


def view_filter(view: dict) -> str:
    parts = []
    if view.get("start"):
        parts.append(f"date >= DATETIME('{view['start']}')")
    if view.get("end"):
        parts.append(f"date <= DATETIME('{view['end']}')")
    if (view.get("filter") or "").strip():
        f = view["filter"].strip()
        parts.append(f"({f})" if parts else f)
    return " and ".join(parts)


def view_slice_args(view: dict) -> list[str]:
    args = []
    if view.get("slice"):
        args += ["--slice", view["slice"]]
    if view.get("slicer"):
        args.append("--slicer")
    if (view.get("slice") or view.get("slicer")) and int(view.get("slice_size") or 0) > 0:
        args += ["--slice_size", str(int(view["slice_size"]))]
    return args


# ------------------------------------------------------------------- others


def build_pinfo(paths: dict, step_id: str):
    out_json = os.path.join(paths["reports"], "storage_counters.json")
    return {"tool": "pinfo", "args": ["--output_format", "json", "--sections", "events,warnings,reports",
                                      paths["storage"]],
            "secret_args": [], "status_file": None,
            "log": os.path.join(paths["logs"], f"{step_id}.log"),
            "stdout_to": out_json, "outputs": [out_json]}


def build_pinfo_text(paths: dict, step_id: str):
    out_txt = os.path.join(paths["reports"], "pinfo.txt")
    return {"tool": "pinfo", "args": ["-v", paths["storage"]], "secret_args": [], "status_file": None,
            "log": os.path.join(paths["logs"], f"{step_id}.log"), "stdout_to": out_txt,
            "outputs": [out_txt]}


def build_image_export(ev: dict, ie: dict, ext: dict, paths: dict, step_id: str,
                       out_dir: str | None = None, extensions_override: str | None = None):
    out_dir = out_dir or paths["export"]
    args = []
    if extensions_override:
        args += ["--extensions", extensions_override]
    else:
        if ie.get("artifact_filters"):
            args += ["--artifact_filters", _csv(ie["artifact_filters"])]
        if (ie.get("extensions") or "").strip():
            args += ["--extensions", _csv(ie["extensions"])]
        if (ie.get("names") or "").strip():
            args += ["--names", _csv(ie["names"])]
        if (ie.get("signatures") or "").strip():
            args += ["--signatures", _csv(ie["signatures"])]
        for df in ie.get("date_filters") or []:
            if df:
                args += ["--date-filter", df]
        if ie.get("filter_file"):
            args += ["--file_filter", ie["filter_file"]]
        if ie.get("include_duplicates"):
            args.append("--include_duplicates")
        if ie.get("no_hashes"):
            args.append("--no_hashes")
    if ext.get("custom_artifact_definitions"):
        args += ["--custom_artifact_definitions", ext["custom_artifact_definitions"]]
    if ev.get("kind") in ("image", "device"):
        args += ["--partitions", ev.get("partitions") or "all", "--volumes", ev.get("volumes") or "all",
                 "--vss_stores", ev.get("vss") or ext.get("vss_default") or "none"]
    log = os.path.join(paths["logs"], f"{step_id}.log")
    args += ["--unattended", "--logfile", log, "-w", out_dir, ev["path"]]
    secret = []
    for ctype, cdata in ev.get("_credentials", []) or []:
        secret += ["--credential", f"{ctype}:{cdata}"]
    return {"tool": "image_export", "args": args, "secret_args": secret, "status_file": None,
            "log": log, "outputs": [out_dir]}


def build_hayabusa(exe: str, evtx_dir: str, hb: dict, paths: dict, prefix: str, step_id: str):
    out_csv = os.path.join(paths["hayabusa"], f"{prefix}_hayabusa.csv")
    args = ["csv-timeline", "-d", evtx_dir, "-o", out_csv, "--no-wizard", "--quiet", "--clobber"]
    if hb.get("profile"):
        args += ["-p", hb["profile"]]
    if hb.get("min_level"):
        args += ["-m", hb["min_level"]]
    if hb.get("utc", True):
        args.append("--UTC")
    args += _split_extra(hb.get("extra_args"))
    return {"tool": "hayabusa", "exe": exe, "args": args, "secret_args": [], "status_file": None,
            "cwd": os.path.dirname(exe), "log": os.path.join(paths["logs"], f"{step_id}.log"),
            "outputs": [out_csv]}


def build_timesketch(ts: dict, paths: dict, timeline_name: str, step_id: str, secrets: dict):
    args = ["--host", ts.get("host") or ""]
    if ts.get("username"):
        args += ["--username", ts["username"]]
    if str(ts.get("sketch_id") or "").strip():
        args += ["--sketch_id", str(ts["sketch_id"]).strip()]
    elif (ts.get("sketch_name") or "").strip():
        args += ["--sketch_name", ts["sketch_name"].strip(), "--sketch_strategy", "newest"]
    args += ["--timeline_name", timeline_name]
    if not ts.get("wait"):
        args.append("--quick")
    args.append(paths["storage"])
    secret = ["--password", secrets["timesketch_password"]] if secrets.get("timesketch_password") else []
    return {"tool": "timesketch_importer", "args": args, "secret_args": secret, "status_file": None,
            "log": os.path.join(paths["logs"], f"{step_id}.log"), "outputs": []}
