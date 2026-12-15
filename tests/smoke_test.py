"""End-to-end smoke test of a built Plaso Studio app folder.

    python tests/smoke_test.py --app <unpacked app folder> --work <empty scratch folder>

Runs the way a fresh machine would: the frozen plaso-engine.exe is started with only the Windows folders
on PATH and no Python variables. The test

1. runs the engine self-test (all native format libraries must load);
2. creates test evidence locally, with nothing downloaded: an exported Application event log, a shortcut,
   a synthetic syslog, and a 32 MiB MBR disk image with a FAT16 partition that holds the same files;
3. pre-scans the evidence with the frozen scanner;
4. runs a full job through the frozen runner: hashing, log2timeline, pinfo, tagging, dynamic CSV, XLSX and
   JSON-lines timelines, a filtered timeline, image_export and the case report, with an API key passed
   as a secret;
5. fails unless every step completed, every timeline has events, and the secret appears in no job file.

Exit code 0 = pass.
"""
import argparse
import datetime
import json
import os
import shutil
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
SECRET = "SMOKE-TEST-SECRET-7f3a"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def fresh_env(home):
    keep = ("SystemRoot", "windir", "SystemDrive", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
            "COMPUTERNAME", "USERNAME", "PROGRAMDATA", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS",
            "COMSPEC", "PATHEXT")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    root = os.environ.get("SystemRoot", r"C:\Windows")
    env["PATH"] = ";".join([os.path.join(root, "system32"), root, os.path.join(root, "System32", "Wbem")])
    env["PLASO_STUDIO_HOME"] = home
    return env


# ---------------------------------------------------------------- evidence
def make_evidence(out):
    tri = os.path.join(out, "triage")
    os.makedirs(tri)
    subprocess.run(["wevtutil", "epl", "Application", os.path.join(tri, "Application.evtx")],
                   check=False, capture_output=True)
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
          "$s.TargetPath='C:\\Windows\\System32\\notepad.exe';$s.Arguments='C:\\temp\\notes.txt';$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps % os.path.join(tri, "notepad.lnk")],
                   check=False, capture_output=True)
    now = datetime.datetime.now(datetime.timezone.utc)
    with open(os.path.join(tri, "syslog"), "w", newline="\n") as fh:
        for i in range(40):
            t = now - datetime.timedelta(minutes=40 - i)
            fh.write(f"{t.strftime('%b %d %H:%M:%S')} testhost sshd[{1000 + i}]: Accepted password for "
                     f"user{i % 3} from 192.0.2.{i + 1} port 22 ssh2\n")
    for name in os.listdir(tri):
        if os.path.getsize(os.path.join(tri, name)) == 0:
            os.remove(os.path.join(tri, name))
    files = {n: open(os.path.join(tri, n), "rb").read() for n in sorted(os.listdir(tri))}
    if "Application.evtx" not in files:
        raise SystemExit("could not export the Application event log with wevtutil")
    write_fat16_image(os.path.join(out, "fat16.raw"), files, now)
    print("evidence:", {n: len(b) for n, b in files.items()}, "+ fat16.raw")
    return tri, os.path.join(out, "fat16.raw")


def write_fat16_image(path, files, now):
    """A 32 MiB raw disk: MBR with one FAT16 partition at LBA 2048 holding `files` in its root folder."""
    ss, part_lba, size = 512, 2048, 32 * 1024 * 1024
    part_sectors = size // ss - part_lba
    spc, reserved, nfats, root_entries = 4, 4, 2, 512
    root_secs = root_entries * 32 // ss
    spf = (part_sectors // spc * 2 + ss - 1) // ss + 1
    data_start = reserved + nfats * spf + root_secs
    assert 4085 <= (part_sectors - data_start) // spc < 65525
    disk = bytearray(size)
    disk[446:462] = struct.pack("<B3sB3sII", 0, b"\xfe\xff\xff", 0x06, b"\xfe\xff\xff", part_lba, part_sectors)
    disk[510:512] = b"\x55\xaa"
    p0 = part_lba * ss
    bs = bytearray(ss)
    bs[0:11] = b"\xeb\x3c\x90MSDOS5.0"
    struct.pack_into("<HBHBHHBHHHII", bs, 11, ss, spc, reserved, nfats, root_entries, 0, 0xF8, spf, 63, 255,
                     part_lba, part_sectors)
    struct.pack_into("<BBBI11s8s", bs, 36, 0x80, 0, 0x29, 0x1234ABCD, b"EVIDENCE   ", b"FAT16   ")
    bs[510:512] = b"\x55\xaa"
    disk[p0:p0 + ss] = bs
    fat = bytearray(spf * ss)
    struct.pack_into("<HH", fat, 0, 0xFFF8, 0xFFFF)
    root = bytearray(root_secs * ss)
    struct.pack_into("<11sB", root, 0, b"EVIDENCE   ", 0x08)

    def dos(dt):
        return (dt.hour << 11) | (dt.minute << 5) | (dt.second // 2), ((dt.year - 1980) << 9) | (dt.month << 5) | dt.day

    cluster = 2
    for slot, (name, data) in enumerate(files.items(), start=1):
        count = max(1, -(-len(data) // (spc * ss)))
        for c in range(cluster, cluster + count):
            struct.pack_into("<H", fat, c * 2, 0xFFFF if c == cluster + count - 1 else c + 1)
        off = p0 + (data_start + (cluster - 2) * spc) * ss
        disk[off:off + len(data)] = data
        mt, md = dos(now - datetime.timedelta(days=slot))
        ct, cd = dos(now - datetime.timedelta(days=slot + 10))
        base, _, ext = name.upper().partition(".")
        short = (base[:8].ljust(8) + ext[:3].ljust(3)).encode("ascii")
        struct.pack_into("<11sBBBHHHHHHHI", root, slot * 32, short, 0x20, 0, 0, ct, cd, md, 0, mt, md, cluster,
                         len(data))
        cluster += count
    for k in range(nfats):
        o = p0 + (reserved + k * spf) * ss
        disk[o:o + len(fat)] = fat
    o = p0 + (reserved + nfats * spf) * ss
    disk[o:o + len(root)] = root
    with open(path, "wb") as fh:
        fh.write(disk)


# ---------------------------------------------------------------- test
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True, help="folder holding PlasoStudio.exe and plaso-engine.exe")
    ap.add_argument("--work", required=True, help="scratch folder (emptied first)")
    args = ap.parse_args()
    engine = os.path.join(args.app, "plaso-engine.exe")
    if not os.path.isfile(engine):
        raise SystemExit(f"not found: {engine}")
    shutil.rmtree(args.work, ignore_errors=True)
    home, cases, evid = (os.path.join(args.work, d) for d in ("home", "cases", "evidence"))
    for d in (home, cases, evid):
        os.makedirs(d)
    env = fresh_env(home)
    failures = []

    def engine_run(argv, timeout=900, extra=None):
        t0 = time.time()
        p = subprocess.run([engine] + argv, capture_output=True, env=dict(env, **(extra or {})), timeout=timeout,
                           cwd=args.work, creationflags=NO_WINDOW)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace"), time.time() - t0

    code, out, err, dt = engine_run(["--self-test"])
    print(f"[self-test] exit {code} in {dt:.0f}s\n{out.strip()}")
    if code != 0:
        raise SystemExit("self-test failed:\n" + err[-3000:])

    triage, image = make_evidence(evid)
    items = [(image, "image", "disk"), (triage, "directory", "triage")]
    scans = {}
    for path, _kind, label in items:
        code, out, err, dt = engine_run(["--helper", "scan", path], timeout=300)
        try:
            res = json.loads(out)
        except ValueError:
            res = {"ok": False, "error": err[-500:]}
        scans[path] = res
        print(f"[scan] {label}: ok={res.get('ok')} type={res.get('source_type')} "
              f"fs={[f['type'] for f in res.get('file_systems') or []]} ({dt:.0f}s)")
        if not res.get("ok"):
            failures.append(f"scan of {label}: {res.get('error')}")
    if not any(f["type"] == "FAT" for f in scans[image].get("file_systems") or []):
        failures.append("the FAT file system inside the disk image was not found")

    sys.path.insert(0, PROJECT)
    os.environ["PLASO_STUDIO_HOME"] = home
    from studio import jobs, options  # noqa: E402  (job files are written by the source tree)

    opts = options.apply_profile("auto")
    opts["postprocess"]["outputs"] = ["dynamic", "xlsx", "json_line"]
    opts["postprocess"]["views"] = [{"name": "Filesystem", "filter": "data_type is 'fs:stat'", "format": "dynamic"}]
    opts["extras"]["hash_evidence"] = True
    opts["extras"]["image_export"] = dict(opts["extras"]["image_export"], enabled=True, extensions="evtx,lnk")
    evidence = [{"path": path, "kind": kind, "name": label, "partitions": "all", "volumes": "all", "vss": "none",
                 "scan": {k: scans[path].get(k) for k in ("source_type", "format", "size")}}
                for path, kind, label in items]
    settings = {"output_root": cases, "naming": {"job_folder": "{case}_{datetime}",
                                                 "evidence_folder": "{seq}_{evidence}",
                                                 "file_prefix": "{case}_{evidence}"}}
    job_dir = jobs.create_job(case={"case_id": "SMOKE", "examiner": "ci"}, evidence=evidence, opts=opts,
                              profile_id="auto", profile_name="Auto-detect", settings=settings)
    t0 = time.time()
    proc = subprocess.Popen([engine, "--run-job", job_dir],
                            env=dict(env, PLASO_STUDIO_JOB_SECRETS=json.dumps({"virustotal_api_key": SECRET})),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    try:
        proc.wait(timeout=2400)
    except subprocess.TimeoutExpired:
        proc.kill()
        failures.append("the job did not finish within 40 minutes")
    state = json.load(open(os.path.join(job_dir, "state.json"), encoding="utf-8"))
    print(f"[job] {state['status']} in {time.time() - t0:.0f}s (runner exit {proc.returncode})")
    for ev in state["evidence"]:
        print(f"  {ev['name']}: {ev['status']}")
        for step in ev["steps"]:
            ok = step["status"] in ("completed", "skipped")
            print(f"    {step['status']:<10} {step['title']:<45} {step.get('message', '')[:70]}")
            if not ok:
                failures.append(f"{ev['name']}: step '{step['title']}' {step['status']}: {step.get('message', '')}")
        counters = os.path.join(ev["paths"]["reports"], "storage_counters.json")
        total = 0
        if os.path.isfile(counters):
            data = json.load(open(counters, encoding="utf-8"))
            total = ((data.get("storage_counters") or {}).get("parsers") or {}).get("total") or 0
        if not total:
            failures.append(f"{ev['name']}: no events were extracted")
        for name in os.listdir(ev["paths"]["timelines"]) if os.path.isdir(ev["paths"]["timelines"]) else []:
            if os.path.getsize(os.path.join(ev["paths"]["timelines"], name)) < 200:
                failures.append(f"{ev['name']}: timeline {name} is empty")
    if state["status"] != "completed":
        failures.append(f"job status is {state['status']}")
    for dirpath, _dirs, names in os.walk(job_dir):
        for name in names:
            with open(os.path.join(dirpath, name), "rb") as fh:
                if SECRET.encode() in fh.read():
                    failures.append(f"the secret was written to {os.path.relpath(os.path.join(dirpath, name), job_dir)}")

    if failures:
        print("\nFAILED:\n  " + "\n  ".join(failures))
        return 1
    print("\nPASSED: self-test, scans, and every step of the job completed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
