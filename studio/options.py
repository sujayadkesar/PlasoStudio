"""Option model: defaults for every plaso setting the app exposes, plus profiles."""
from __future__ import annotations

import copy
import os

from . import core

# ------------------------------------------------------------- extraction (l2t)
EXTRACTION_DEFAULTS = {
    "parsers": "",                     # empty: plaso picks presets for the detected OS
    "artifact_filters": [],
    "artifact_filters_file": "",
    "filter_file": "",
    "artifact_definitions": "",
    "custom_artifact_definitions": "",
    "data_location": "",
    "yara_rules": "",
    "hashers": "default",              # "default" | "none" | "all" | "md5,sha256"
    "hasher_file_size_limit": 0,
    "archives": "none",                # "none" | "all" | "zip,tar"
    "extract_winreg_binary": False,
    "skip_compressed_streams": False,
    "no_extract_winevt_resources": False,
    "preferred_year": 0,
    "timezone": "",                    # empty: detect from source, else UTC
    "codepage": "",
    "language": "",
    "vss_default": "none",             # applied to evidence that has snapshots
    "workers": 0,                      # 0: CPUs - 1
    "worker_memory_limit_gb": 0.0,     # 0: plaso default (2 GiB)
    "worker_timeout_min": 0.0,         # 0: plaso default (15 min)
    "single_process": False,
    "queue_size": 0,
    "buffer_size": 0,
    "temporary_directory": "",
    "vfs_back_end": "auto",
    "sector_size": 0,
    "debug": False,
    "status_interval": 1.0,
    "extra_args": "",
}

# ------------------------------------------------------------ post-processing
OUTPUT_FORMATS = {
    "dynamic":       {"ext": "csv",   "label": "CSV (dynamic)", "hint": "Best for Timeline Explorer / Excel"},
    "l2tcsv":        {"ext": "csv",   "label": "L2T CSV (legacy 17 columns)", "hint": "Classic log2timeline CSV"},
    "xlsx":          {"ext": "xlsx",  "label": "Excel workbook", "hint": "Max ~1M rows per sheet"},
    "json_line":     {"ext": "jsonl", "label": "JSON Lines", "hint": "One event per line; SIEM / scripting"},
    "json":          {"ext": "json",  "label": "JSON", "hint": "Single JSON document"},
    "tln":           {"ext": "tln",   "label": "TLN (5 fields)", "hint": "Harlan Carvey TLN"},
    "l2ttln":        {"ext": "tln",   "label": "L2T TLN (7 fields)", "hint": "Extended TLN"},
    "kml":           {"ext": "kml",   "label": "KML (geo events)", "hint": "Events that carry coordinates"},
    "rawpy":         {"ext": "txt",   "label": "Raw Python dump", "hint": "Every attribute; debugging"},
    "opensearch":    {"ext": None,    "label": "OpenSearch", "hint": "Index into an OpenSearch server"},
    "opensearch_ts": {"ext": None,    "label": "OpenSearch for Timesketch", "hint": "Index for Timesketch"},
}

POSTPROCESS_DEFAULTS = {
    "outputs": ["dynamic"],
    "output_time_zone": "UTC",
    "fields": "",
    "additional_fields": "",
    "custom_fields": "",
    "dynamic_time": False,
    "include_all": False,              # keep duplicates
    "output_fallback_hostname": False,
    "output_fallback_path": False,
    "language": "",
    "custom_formatter_definitions": "",
    "event_filter": "",                # applied to the main outputs
    "worker_memory_limit_gb": 0.0,
    "extra_args": "",
    "analysis": {
        "tagging": {"enabled": False, "tagging_file": "tag_windows.txt"},
        "sessionize": {"enabled": False, "maximum_pause": 10},
        "browser_search": {"enabled": False},
        "chrome_extension": {"enabled": False},
        "unique_domains_visited": {"enabled": False},
        "nsrlsvr": {"enabled": False, "host": "localhost", "port": 9120, "hash": "md5", "label": "nsrl_present"},
        "bloom": {"enabled": False, "file": "", "hash": "sha1", "label": "bloom_present"},
        "virustotal": {"enabled": False, "hash": "sha256", "free_rate_limit": True},
    },
    "opensearch": {"server": "127.0.0.1", "port": 9200, "index_name": "", "user": "",
                   "use_ssl": False, "ca_certificates_file_path": "", "url_prefix": "",
                   "mappings": "", "flush_interval": 0, "timeline_identifier": ""},
    # Extra filtered timelines (each is an additional psort run).
    "views": [],  # {"name", "filter", "start", "end", "slice", "slice_size", "slicer", "format"}
}

EXTRAS_DEFAULTS = {
    "hash_evidence": False,
    "pinfo": True,
    "report": True,
    "hash_outputs": True,
    "image_export": {"enabled": False, "artifact_filters": [], "extensions": "", "names": "",
                     "signatures": "", "date_filters": [], "filter_file": "",
                     "include_duplicates": False, "no_hashes": False},
    "hayabusa": {"enabled": False, "profile": "standard", "min_level": "informational",
                 "utc": True, "extra_args": ""},
    "timesketch": {"enabled": False, "host": "", "username": "", "sketch_id": "",
                   "sketch_name": "", "timeline_name": "{case}_{evidence}", "wait": False},
}

# Bundled tagging files and the profiles that use them.
TAG_FILES = {"windows": "tag_windows.txt", "linux": "tag_linux.txt", "macos": "tag_macos.txt"}

TRIAGE_ARTIFACTS = [
    "TriageExecution", "TriagePersistence", "TriageSystemLogs", "TriageInteractiveActivity",
    "TriageWebBrowserHistory", "TriageNetwork", "TriageExternalMedia",
    "TriageUserConfiguration", "TriageSystemConfiguration", "TriageHistoryFiles",
    "TriageSecurityAgents",
]

# ------------------------------------------------------------------- profiles
# Each profile overrides parts of the defaults. "accent" is used for the card.
BUILTIN_PROFILES = [
    {"id": "auto", "name": "Auto-detect", "badge": "Recommended",
     "summary": "Plaso detects the operating system and applies the matching parser presets.",
     "speed": 3, "depth": 3,
     "extraction": {}, "postprocess": {"analysis": {"tagging": {"enabled": True, "tagging_file": "tag_windows.txt"}}}},
    {"id": "triage_windows", "name": "Quick triage", "badge": "Fastest",
     "summary": "Only high-value artifacts (execution, persistence, logs, browser, USB, network) "
                "selected through the forensic artifacts triage groups.",
     "speed": 5, "depth": 2,
     "extraction": {"artifact_filters": TRIAGE_ARTIFACTS, "parsers": "win7"},
     "postprocess": {"analysis": {"tagging": {"enabled": True, "tagging_file": "tag_windows.txt"}}}},
    {"id": "windows_standard", "name": "Windows standard", "badge": "",
     "summary": "win7 preset (registry, event logs, prefetch, LNK, jump lists, browsers, SRUM...) "
                "with SHA-256 hashing.",
     "speed": 3, "depth": 4,
     "extraction": {"parsers": "win7", "hashers": "sha256"},
     "postprocess": {"analysis": {"tagging": {"enabled": True, "tagging_file": "tag_windows.txt"}}}},
    {"id": "windows_deep", "name": "Windows deep", "badge": "Slowest",
     "summary": "win7_slow preset (adds $MFT and all ESE databases), all shadow copies, "
                "MD5 + SHA-256 hashing.",
     "speed": 1, "depth": 5,
     "extraction": {"parsers": "win7_slow", "hashers": "md5,sha256", "vss_default": "all"},
     "postprocess": {"analysis": {"tagging": {"enabled": True, "tagging_file": "tag_windows.txt"},
                                  "browser_search": {"enabled": True}}}},
    {"id": "evtx", "name": "Event logs only", "badge": "",
     "summary": "Windows XML event logs (winevtx) only - minutes instead of hours.",
     "speed": 5, "depth": 1,
     "extraction": {"parsers": "winevtx,winevt"},
     "postprocess": {"analysis": {"tagging": {"enabled": True, "tagging_file": "tag_windows.txt"}}}},
    {"id": "webhist", "name": "Browser history", "badge": "",
     "summary": "Chrome, Edge, Firefox, Internet Explorer, Safari and Opera history and caches.",
     "speed": 4, "depth": 1,
     "extraction": {"parsers": "webhist"},
     "postprocess": {"analysis": {"browser_search": {"enabled": True},
                                  "unique_domains_visited": {"enabled": True}}}},
    {"id": "linux", "name": "Linux", "badge": "",
     "summary": "linux preset: syslog, journal, auth, shell history, dpkg/apt, utmp, docker.",
     "speed": 3, "depth": 4,
     "extraction": {"parsers": "linux"},
     "postprocess": {"analysis": {"tagging": {"enabled": True, "tagging_file": "tag_linux.txt"}}}},
    {"id": "macos", "name": "macOS", "badge": "",
     "summary": "macos preset: unified logs, FSEvents, plists, KnowledgeC, quarantine, keychain.",
     "speed": 3, "depth": 4,
     "extraction": {"parsers": "macos"},
     "postprocess": {"analysis": {"tagging": {"enabled": True, "tagging_file": "tag_macos.txt"}}}},
    {"id": "mobile", "name": "Android / iOS", "badge": "",
     "summary": "android and ios presets: SMS, calls, app usage, iMessage, power log, screen time.",
     "speed": 4, "depth": 3,
     "extraction": {"parsers": "android,ios"}, "postprocess": {}},
    {"id": "mactime", "name": "Bodyfile (mactime)", "badge": "",
     "summary": "Parse a TSK/fls bodyfile into a timeline.",
     "speed": 5, "depth": 1,
     "extraction": {"parsers": "mactime"}, "postprocess": {}},
    {"id": "kitchen_sink", "name": "Everything", "badge": "Kitchen sink",
     "summary": "Every parser and plugin, archives opened, all shadow copies. Very slow; maximum coverage.",
     "speed": 1, "depth": 5,
     "extraction": {"parsers": "*", "archives": "all", "vss_default": "all", "hashers": "md5,sha256"},
     "postprocess": {"analysis": {"tagging": {"enabled": True, "tagging_file": "tag_windows.txt"},
                                  "browser_search": {"enabled": True}}}},
]


def defaults() -> dict:
    return {"extraction": copy.deepcopy(EXTRACTION_DEFAULTS),
            "postprocess": copy.deepcopy(POSTPROCESS_DEFAULTS),
            "extras": copy.deepcopy(EXTRAS_DEFAULTS)}


def _merge(base, extra):
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = copy.deepcopy(v)
    return base


def user_profiles_path() -> str:
    return os.path.join(core.app_data_dir(), "profiles.json")


def user_profiles() -> list[dict]:
    data = core.read_json(user_profiles_path(), []) or []
    return [p for p in data if isinstance(p, dict) and p.get("id")]


def save_user_profile(profile: dict) -> None:
    profiles = [p for p in user_profiles() if p["id"] != profile["id"]]
    profiles.append(profile)
    core.write_json_atomic(user_profiles_path(), profiles)


def delete_user_profile(profile_id: str) -> None:
    core.write_json_atomic(user_profiles_path(), [p for p in user_profiles() if p["id"] != profile_id])


def all_profiles() -> list[dict]:
    return BUILTIN_PROFILES + [dict(p, user=True) for p in user_profiles()]


def profile_by_id(profile_id: str) -> dict | None:
    for p in all_profiles():
        if p["id"] == profile_id:
            return p
    return None


def apply_profile(profile_id: str) -> dict:
    """Defaults with the profile's overrides applied."""
    opts = defaults()
    p = profile_by_id(profile_id)
    if p:
        _merge(opts["extraction"], p.get("extraction"))
        _merge(opts["postprocess"], p.get("postprocess"))
        _merge(opts["extras"], p.get("extras"))
    return opts
