"""Case report (HTML) and manifest (JSON) generation. No third-party deps."""
from __future__ import annotations

import hashlib
import html
import os
import platform
import socket

from . import APP_NAME, APP_VERSION, core


def _sha256(path: str, cancel_check=None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        n = 0
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
            n += 1
            if cancel_check and n % 16 == 0:
                cancel_check()
    return h.hexdigest()


def _iter_output_files(ev: dict):
    seen = set()
    for st in ev["steps"]:
        for out in st.get("outputs") or []:
            if os.path.isdir(out):
                continue  # exported folders carry their own hashes.json
            if os.path.isfile(out) and out not in seen:
                seen.add(out)
                yield st["id"], out


def build_manifest(spec: dict, ev: dict, hash_outputs: bool = True, cancel_check=None) -> dict:
    catalog = core.read_json(os.path.join(core.app_data_dir(), "catalog.json"), {}) or {}
    counters = core.read_json(os.path.join(ev["paths"]["reports"], "storage_counters.json"), {}) or {}
    outputs = []
    for step_id, path in _iter_output_files(ev):
        if path.endswith(("manifest.json", "report.html")):
            continue
        rec = {"step": step_id, "file": os.path.relpath(path, ev["dir"]),
               "size": os.path.getsize(path)}
        if hash_outputs:
            try:
                rec["sha256"] = _sha256(path, cancel_check)
            except OSError as exc:
                rec["error"] = str(exc)
        outputs.append(rec)
    steps = []
    for st in ev["steps"]:
        steps.append({k: st.get(k) for k in ("id", "title", "status", "started", "finished",
                                              "duration", "exit_code", "message", "display")})
    return {
        "generated": core.utc_now_iso(),
        "application": {"name": APP_NAME, "version": APP_VERSION},
        "plaso_version": catalog.get("plaso_version"),
        "python": catalog.get("python"),
        "workstation": {"computer": socket.gethostname(), "os": platform.platform()},
        "job_id": spec.get("id"),
        "profile": spec.get("profile_name") or spec.get("profile_id"),
        "case": spec.get("case", {}),
        "evidence": {"path": ev["path"], "kind": ev.get("kind"), "name": ev["name"],
                     "hashes": ev.get("hashes"), "scan": _scan_summary(ev.get("scan"))},
        "event_total": ev.get("event_total"),
        "storage_counters": counters.get("storage_counters"),
        "steps": steps,
        "outputs": outputs,
    }


def _scan_summary(scan):
    if not scan:
        return None
    return {k: scan.get(k) for k in ("source_type", "format", "size", "partitions", "snapshots",
                                     "volumes", "encrypted", "file_systems")}


# ---------------------------------------------------------------------- HTML

CSS = """
:root{--bg:#0f1420;--panel:#161d2c;--panel2:#1c2537;--text:#e6ebf5;--muted:#93a0b8;--line:#28324a;
--accent:#4f8cff;--ok:#2ecc8f;--warn:#f5b041;--err:#ff6b6b}
@media (prefers-color-scheme: light){:root{--bg:#f4f6fb;--panel:#fff;--panel2:#f0f3fa;--text:#172033;
--muted:#5b6780;--line:#dde3ef;--accent:#2f6fec}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);
font:14px/1.5 "Segoe UI",system-ui,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:16px;margin:28px 0 10px;color:var(--text)}
.sub{color:var(--muted)}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-top:18px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.card .k{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.05em}
.card .v{font-size:22px;font-weight:600;margin-top:2px}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line);border-radius:12px;overflow:hidden}
th,td{text-align:left;padding:8px 12px;border-bottom:1px solid var(--line);vertical-align:top}
th{background:var(--panel2);font-weight:600;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
tr:last-child td{border-bottom:none}code,.mono{font-family:Consolas,"Cascadia Mono",monospace;font-size:12px;word-break:break-all}
.pill{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600}
.completed{background:rgba(46,204,143,.15);color:var(--ok)}.failed{background:rgba(255,107,107,.15);color:var(--err)}
.skipped,.cancelled,.pending{background:rgba(147,160,184,.15);color:var(--muted)}
.completed_with_errors{background:rgba(245,176,65,.15);color:var(--warn)}
.bar{height:8px;background:var(--panel2);border-radius:4px;overflow:hidden;min-width:120px}
.bar>span{display:block;height:100%;background:var(--accent)}
a{color:var(--accent)}details{margin-top:8px}summary{cursor:pointer;color:var(--muted)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media(max-width:800px){.grid2{grid-template-columns:1fr}}
"""


def _e(x) -> str:
    return html.escape("" if x is None else str(x))


def _pill(status: str) -> str:
    return f'<span class="pill {_e(status)}">{_e((status or "").replace("_", " "))}</span>'


def _bars(counter: dict | None, limit: int = 40) -> str:
    if not counter:
        return '<p class="sub">No data.</p>'
    items = [(k, v) for k, v in counter.items() if k != "total"]
    items.sort(key=lambda kv: -kv[1])
    top = items[0][1] if items else 1
    rows = "".join(
        f"<tr><td class='mono'>{_e(k)}</td><td style='width:45%'><div class='bar'>"
        f"<span style='width:{max(1, int(v * 100 / max(top, 1)))}%'></span></div></td>"
        f"<td style='text-align:right'>{v:,}</td></tr>" for k, v in items[:limit])
    more = f"<tr><td colspan=3 class='sub'>+ {len(items) - limit} more</td></tr>" if len(items) > limit else ""
    return f"<table><tr><th>Name</th><th></th><th style='text-align:right'>Events</th></tr>{rows}{more}</table>"


def write_evidence_report(ev_dir: str, spec: dict, ev: dict, manifest: dict) -> str:
    case = spec.get("case", {})
    sc = (manifest.get("storage_counters") or {})
    warnings_total = sum(v for k, v in (sc.get("warnings_by_parser") or {}).items() if k != "total")
    total_duration = sum(float(s.get("duration") or 0) for s in ev["steps"])
    storage = ev["paths"]["storage"]
    scan = ev.get("scan") or {}
    status = ev.get("status") or "completed"
    if status == "running":
        failed = any(s.get("status") == "failed" for s in ev["steps"])
        status = "completed_with_errors" if failed else "completed"

    cards = [
        ("Events", core.human_count(ev.get("event_total"))),
        ("Extraction warnings", core.human_count(warnings_total)),
        ("Processing time", core.human_duration(total_duration)),
        ("Storage file", core.human_bytes(os.path.getsize(storage)) if os.path.isfile(storage) else "-"),
        ("Evidence size", core.human_bytes(scan.get("size")) if scan.get("size") else "-"),
    ]
    cards_html = "".join(f"<div class='card'><div class='k'>{_e(k)}</div><div class='v'>{_e(v)}</div></div>"
                         for k, v in cards)

    ev_rows = [("Path", ev["path"]), ("Type", f"{scan.get('source_type') or ev.get('kind')}"
                                       + (f" / {scan.get('format')}" if scan.get("format") else ""))]
    if scan.get("partitions"):
        ev_rows.append(("Partitions", ", ".join(
            f"{p['id']} ({p.get('fs') or '?'}, {core.human_bytes(p.get('size'))})" for p in scan["partitions"])))
    if scan.get("volumes"):
        ev_rows.append(("Volumes", ", ".join(f"{v['id']} {v.get('name') or ''}" for v in scan["volumes"])))
    if scan.get("snapshots"):
        ev_rows.append(("Shadow copies", ", ".join(f"{s['id']} ({s.get('created') or '?'})" for s in scan["snapshots"])))
    if scan.get("encrypted"):
        ev_rows.append(("Encrypted", ", ".join(e["type"] for e in scan["encrypted"])))
    ev_html = "".join(f"<tr><th style='width:180px'>{_e(k)}</th><td class='mono'>{_e(v)}</td></tr>"
                      for k, v in ev_rows)

    hashes = ev.get("hashes") or []
    hash_html = ""
    if hashes:
        hash_html = "<h2>Evidence hashes</h2><table><tr><th>File</th><th>MD5</th><th>SHA-256</th></tr>" + "".join(
            f"<tr><td class='mono'>{_e(os.path.basename(h['file']))}</td><td class='mono'>{_e(h['md5'])}</td>"
            f"<td class='mono'>{_e(h['sha256'])}</td></tr>" for h in hashes) + "</table>"

    steps_html = "".join(
        f"<tr><td>{_e(s['title'])}</td><td>{_pill(s.get('status'))}</td>"
        f"<td>{_e(core.human_duration(s.get('duration')) if s.get('duration') is not None else '-')}</td>"
        f"<td>{_e(s.get('message'))}</td></tr>" for s in ev["steps"])

    outs = []
    for o in manifest.get("outputs", []):
        rel = o["file"].replace("\\", "/")
        outs.append(f"<tr><td><a href='{_e(rel)}'>{_e(rel)}</a></td><td>{_e(core.human_bytes(o['size']))}</td>"
                    f"<td class='mono'>{_e(o.get('sha256', ''))}</td></tr>")
    outs_html = "".join(outs) or "<tr><td colspan=3 class='sub'>No output files.</td></tr>"

    cmds = "".join(f"<tr><td>{_e(s['title'])}</td><td class='mono'>{_e(s.get('display'))}</td></tr>"
                   for s in ev["steps"] if s.get("display"))

    labels = sc.get("event_labels") or {}
    labels_html = _bars(labels, 60) if any(k != "total" for k in labels) else "<p class='sub'>No tags (enable the tagging analysis plugin).</p>"
    warn_html = _bars(sc.get("warnings_by_parser"), 30) if warnings_total else "<p class='sub'>No extraction warnings.</p>"

    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{_e(case.get('case_id'))} - {_e(ev['name'])}</title>
<style>{CSS}</style></head><body><div class="wrap">
<div class="sub">{_e(APP_NAME)} case report</div>
<h1>{_e(case.get('case_id') or 'Case')} &middot; {_e(ev['name'])} {_pill(status)}</h1>
<div class="sub">Examiner: {_e(case.get('examiner') or '-')} &nbsp;|&nbsp; Profile: {_e(spec.get('profile_name') or spec.get('profile_id'))}
&nbsp;|&nbsp; plaso {_e(manifest.get('plaso_version'))} &nbsp;|&nbsp; Generated {_e(manifest.get('generated'))}</div>
{f"<p>{_e(case.get('description'))}</p>" if case.get('description') else ""}
<div class="cards">{cards_html}</div>
<h2>Evidence</h2><table>{ev_html}</table>
{hash_html}
<h2>Processing steps</h2><table><tr><th>Step</th><th>Status</th><th>Duration</th><th>Result</th></tr>{steps_html}</table>
<h2>Output files</h2><table><tr><th>File</th><th>Size</th><th>SHA-256</th></tr>{outs_html}</table>
<div class="grid2"><div><h2>Events per parser</h2>{_bars(sc.get('parsers'))}</div>
<div><h2>Events per data type</h2>{_bars(sc.get('data_types'))}</div></div>
<div class="grid2"><div><h2>Event tags</h2>{labels_html}</div><div><h2>Warnings per parser</h2>{warn_html}</div></div>
<h2>Commands executed</h2><table><tr><th>Step</th><th>Command (secrets masked)</th></tr>{cmds}</table>
<p class="sub" style="margin-top:24px">Full plaso storage details: <a href="reports/pinfo.txt">reports/pinfo.txt</a>
&nbsp;|&nbsp; Logs: <a href="logs/">logs/</a> &nbsp;|&nbsp; Manifest: <a href="manifest.json">manifest.json</a></p>
</div></body></html>"""
    path = os.path.join(ev_dir, "report.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    return path


def write_job_index(job_dir: str, spec: dict, state: dict) -> str:
    case = spec.get("case", {})
    rows = []
    for ev in state.get("evidence", []):
        rel = os.path.relpath(ev["dir"], job_dir).replace("\\", "/")
        link = f"<a href='{_e(rel)}/report.html'>report</a>" if os.path.isfile(
            os.path.join(ev["dir"], "report.html")) else "-"
        rows.append(f"<tr><td>{ev['index']}</td><td>{_e(ev['name'])}</td><td class='mono'>{_e(ev['path'])}</td>"
                    f"<td>{_pill(ev.get('status'))}</td><td>{_e(core.human_count(ev.get('event_total')))}</td>"
                    f"<td>{link}</td></tr>")
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{_e(case.get('case_id'))} - job index</title>
<style>{CSS}</style></head><body><div class="wrap">
<div class="sub">{_e(APP_NAME)} {_e(APP_VERSION)}</div>
<h1>{_e(case.get('case_id') or 'Case')} {_pill(state.get('status'))}</h1>
<div class="sub">Examiner: {_e(case.get('examiner') or '-')} &nbsp;|&nbsp; Started {_e(state.get('started'))}
&nbsp;|&nbsp; Finished {_e(state.get('finished'))}</div>
{f"<p>{_e(case.get('description'))}</p>" if case.get('description') else ""}
<h2>Evidence</h2><table><tr><th>#</th><th>Name</th><th>Path</th><th>Status</th><th>Events</th><th>Report</th></tr>
{''.join(rows)}</table>
<p class="sub" style="margin-top:20px">Runner log: <a href="runner.log">runner.log</a></p>
</div></body></html>"""
    path = os.path.join(job_dir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    return path
