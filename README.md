<div align="center">

# Plaso Studio

**A point-and-click Windows front end for [plaso (log2timeline)](https://github.com/log2timeline/plaso).**
Select the evidence, press Start, get the timeline.

[![Build](https://github.com/sujayadkesar/PlasoStudio/actions/workflows/build.yml/badge.svg)](https://github.com/sujayadkesar/PlasoStudio/actions/workflows/build.yml)
[![Release](https://img.shields.io/github/v/release/sujayadkesar/PlasoStudio)](https://github.com/sujayadkesar/PlasoStudio/releases/latest)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

[Download the latest release](https://github.com/sujayadkesar/PlasoStudio/releases/latest) ·
[What it does](#what-it-does) · [Credits](#credits-all-the-real-work-is-plaso) · [Licenses](#licenses)

![Plaso Studio](docs/screenshot.png)

</div>

> [!IMPORTANT]
> **Plaso Studio is only a wrapper. All of the forensic work is done by [plaso](https://github.com/log2timeline/plaso)
> and the libraries it is built on.** Parsing, extraction, analysis and every output format come from plaso;
> this project just runs plaso's own tools for you in the right order and shows their progress. There is
> nothing new or innovative in the forensics here, and Plaso Studio is not affiliated with or endorsed by the
> plaso project. If plaso is useful to you, please star and support
> [log2timeline/plaso](https://github.com/log2timeline/plaso).

## Why this exists

plaso is excellent, but running it by hand on every new piece of evidence was slow going for me:

- typing long `log2timeline` command lines with the right parsers, partitions, VSS and credential options;
- keeping an eye on the console to see when extraction had finished;
- then running `pinfo`, the `psort` analysis plugins and a separate `psort` export for every output format;
- and keeping the case folders, file names and logs consistent across runs.

Plaso Studio puts all of that behind one window. You choose the evidence and options once, and it runs
log2timeline → pinfo → psort (analysis) → psort (one export per format) and any extras one after another, in
the background, with live progress. It also ships as **one standalone exe** with plaso and everything it needs
inside, so it runs on a freshly installed Windows machine without installing Python or plaso.

## Download and run

1. Download **`PlasoStudio.exe`** from the [latest release](https://github.com/sujayadkesar/PlasoStudio/releases/latest).
2. Double-click it. No installation, no Python and no admin rights are needed.
   - The first start unpacks the app once into `%LOCALAPPDATA%\PlasoStudio\runtime\` (about a minute, with a
     progress window). Later starts are instant.
   - To read physical disks or live volumes, right-click → **Run as administrator**.
   - If an unpacked copy ever gets damaged, run `PlasoStudio.exe --repair`.
3. **Prefer a plain folder?** Download `PlasoStudio-portable.zip`, unzip it anywhere (for example a USB stick)
   and run `PlasoStudio.exe` inside. If you downloaded the zip, right-click it → **Properties → Unblock**
   before extracting.

The exe is **not code-signed**, so Windows SmartScreen may say "Windows protected your PC" on first start:
choose **More info → Run anyway**. Verify your download against `SHA256SUMS.txt` from the release:

```powershell
Get-FileHash .\PlasoStudio.exe -Algorithm SHA256
```

Requirements: Windows 10 or 11, 64-bit. About 400 MB of free disk space for the unpacked app, plus room for
your case output.

## What it does

### 1. Case
Case ID, examiner, description, output folder and naming templates, with a live preview of the folder layout.
The default is `<Output>\<Case>_<UTC time>\<seq>_<Evidence>\…`, and a run never overwrites an earlier one.

### 2. Evidence
Drag and drop, or add with the buttons. Every item is pre-scanned with dfvfs, so you can see what is inside
before processing.

- Disk images: E01/Ex01, raw/dd and split images, VMDK, VHD/VHDX, QCOW, DMG, ISO
- Folders (KAPE or Velociraptor triage output, mounted volumes) and single files
- Physical disks (as administrator)
- Existing `.plaso` storage files, to re-export them without re-processing

You can choose partitions, APFS and LVM volumes and Volume Shadow Copies, and unlock BitLocker, encrypted APFS
and LUKS volumes with a password or recovery key.

### 3. Processing
Pick a profile (Auto, Quick triage, Windows standard or deep, Event logs, Browser, Linux, macOS, Mobile,
Everything) or set every log2timeline option yourself: parsers and plugins from a tree of every installed
one, artifact filters (731 definitions), filter files, YARA rules, hashing, archives, time zone, language,
workers, memory limits and temp folder.

### 4. Outputs
- Every psort output format: dynamic CSV, l2tcsv, l2ttln, TLN, XLSX, JSON, JSON lines, KML, OpenSearch and
  OpenSearch-for-Timesketch
- psort analysis plugins: tagging, sessionize, browser searches, Chrome extensions, unique domains, NSRL,
  bloom and VirusTotal
- Extra filtered timelines, for example an incident window, logons only, or a pivot time with context

### 5. Extras
Evidence hashing (MD5 + SHA-256), an HTML case report and manifest with SHA-256 for every output, file export
with image_export, optional [Hayabusa](https://github.com/Yamato-Security/hayabusa) Sigma detections (bring
your own hayabusa.exe) and optional Timesketch upload.

### 6. Review and run
Preflight checks (plaso health, writable output, disk space, admin rights, locked volumes, integrations), the
full execution plan and every command line, which you can copy or export as a `.ps1`. Then **Start
processing**.

The **Jobs** page shows overall and per-step progress, live plaso statistics (events, events per second,
files, tasks, memory, per-worker activity), the activity log, console output, problems and the results, with
a CSV preview and an "Open in Timeline Explorer" button. Processing runs in a separate process, so closing the
window does not stop it; several runs queue and run one at a time; Cancel stops the whole plaso process tree.

### Tools
- **Inspect & compare**: pinfo summaries, the full `pinfo -v` report and `pinfo --compare`
- **Export files**: image_export with presets for event logs, registry hives, executables, documents,
  prefetch/LNK and browser databases
- **plaso console**: run log2timeline, psort, pinfo, image_export or psteal with any arguments

### Output per evidence item

```
<seq>_<Evidence>\
  plaso\<prefix>.plaso      plaso storage file
  timelines\                one file per selected format and filtered timeline
  reports\                  storage_counters.json, pinfo.txt, evidence_hashes.json
  hayabusa\                 Sigma detections (if enabled)
  export\                   image_export output (if enabled)
  logs\                     log2timeline/psort logs and console output
  report.html, manifest.json
```

### Secrets
Volume passwords and recovery keys, the VirusTotal API key and Timesketch/OpenSearch passwords are kept in
memory only. They reach plaso through an environment variable and are masked everywhere else, including
`job.json`, the logs and the command line that plaso records inside the `.plaso` file.

## Tested formats

The standalone exe was tested end to end, on a machine with only Windows on the PATH, against the public
[dfvfs test images](https://github.com/log2timeline/dfvfs/tree/main/test_data) and locally made evidence:

| Works | Formats |
|---|---|
| ✅ | E01, raw, VHD, QCOW2 · MBR, GPT, LVM · NTFS, FAT, ext, HFS+, APFS, XFS · Volume Shadow Copies |
| ✅ | BitLocker, encrypted APFS and LUKS (with password) |
| ✅ | Triage folders, single EVTX / log files, existing `.plaso` files |
| ❌ | **FileVault on Core Storage** (macOS 10.7–10.12): plaso itself cannot extract from Core Storage. Plaso Studio detects it and tells you to decrypt the volume with another tool first. |

## Known limitations

- Windows 10/11 x64 only.
- The exe is unsigned (see the SmartScreen note above). Some antivirus products are suspicious of unsigned
  self-extracting programs; use the portable zip if yours blocks the exe.
- Hayabusa and Timeline Explorer are not bundled. Point Plaso Studio at them in **Settings** if you use them.
- It can only do what the bundled plaso version can do. For plaso's own issues and parser support, see the
  [plaso documentation](https://plaso.readthedocs.io/).

## Credits: all the real work is plaso

Plaso Studio stands entirely on the work of these projects and their authors:

- **[plaso / log2timeline](https://github.com/log2timeline/plaso)**: the super-timeline engine that does all
  of the extraction, parsing, analysis and output. Created by Kristinn Gudjonsson as log2timeline, rewritten
  in Python as plaso, and developed and maintained by Daniel White, Joachim Metz and
  [many contributors](https://github.com/log2timeline/plaso/blob/main/AUTHORS). Apache-2.0.
- **[dfVFS, dfWinReg, dfDateTime, dtFabric, acstore](https://github.com/log2timeline)**: the log2timeline
  project's libraries for reading storage media, Windows Registry, timestamps and storage. Apache-2.0.
- **[libyal](https://github.com/libyal)** by Joachim Metz: libewf, libvshadow, libbde, libfsapfs, libfsntfs,
  libevtx, libregf, libesedb and the other format libraries plaso uses to read images and artifacts.
  LGPL-3.0.
- **[The Sleuth Kit](https://github.com/sleuthkit/sleuthkit)** by Brian Carrier and contributors, through
  **[pytsk3](https://github.com/py4n6/pytsk)**: file system access.
- **[ForensicArtifacts](https://github.com/ForensicArtifacts/artifacts)**: the artifact definitions used for
  filtered extraction. Apache-2.0.
- **[YARA](https://github.com/VirusTotal/yara)** and yara-python, **[Timesketch](https://github.com/google/timesketch)**
  import client, **[Qt for Python (PySide6)](https://www.qt.io/qt-for-python)**,
  **[PyInstaller](https://pyinstaller.org/)** and the **[Python](https://www.python.org/)** runtime.
- Optional integrations: **[Hayabusa](https://github.com/Yamato-Security/hayabusa)** by Yamato Security and
  **[Timeline Explorer](https://ericzimmerman.github.io/)** by Eric Zimmerman.

Every bundled component, its version, license and source link is listed in
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

## Licenses

- **Plaso Studio's own code** (the GUI, job runner and build scripts in this repository) is released under the
  [Apache License 2.0](LICENSE), the same license as plaso.
- **plaso and every bundled library keep their own licenses.** They are redistributed unmodified. The
  standalone exe and the portable zip include all of their license texts in a `licenses` folder next to
  `PlasoStudio.exe`, together with `THIRD-PARTY-NOTICES.md`.
- The LGPL-3.0 libraries (the libyal libraries, Qt for Python, talloc) are loaded as separate `.pyd`/`.dll`
  files from the app's `_internal` folder, so you can replace them with your own builds; their sources are
  linked in the notices. The Sleuth Kit is under the CPL-1.0 and IBM Public License 1.0, certifi under
  MPL-2.0, and PyInstaller's bootloader under GPL-2.0 with its bootloader exception.

## Build it yourself

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1 -Test
```

The build machine needs Python 3.13 (the `py` launcher, or pass `-PythonExe <path\to\python.exe>`) and
Internet access for pip. The script:

1. creates `.venv` and installs the requirements, pinned to the tested versions in
   `packaging\constraints.txt`, plus PyInstaller;
2. self-tests the source tree;
3. freezes the app with `packaging\plaso_studio.spec` (a GUI exe and a console `plaso-engine.exe` that runs
   plaso's tools and multiprocessing workers);
4. self-tests the frozen plaso engine and checks that every bundled binary only needs DLLs that ship with
   Windows;
5. collects every third-party license into the app (`packaging\collect_licenses.py`);
6. wraps everything into `release\PlasoStudio.exe` with a small C# launcher, compiled with the .NET Framework
   compiler that ships with Windows, and writes `PlasoStudio-portable.zip` and `SHA256SUMS.txt`;
7. with `-Test`: unpacks the single-file exe (`PlasoStudio.exe --unpack-only`) and runs `tests\smoke_test.py`
   on it: the frozen self-test, evidence scans and a full plaso job, with only Windows on the PATH.

### Continuous integration and releases

GitHub Actions builds and tests the exe this way on every push and pull request
([build.yml](.github/workflows/build.yml)); the exe is attached to each run as an artifact. Pushing a version
tag that matches `APP_VERSION` in `studio/__init__.py` (for example `v1.1.0`) builds, tests and publishes the
GitHub release with the exe, the portable zip and checksums, using that version's section of
[CHANGELOG.md](CHANGELOG.md) as the release notes ([release.yml](.github/workflows/release.yml)).

### Run from source

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

Then double-click `PlasoStudio.bat`.

### Headless use
- `plaso_studio.py --run-job <job folder>` runs a saved job; `plaso_studio.py --self-test` checks the install.
- In the standalone build, use `plaso-engine.exe` (in the unpacked folder) in place of `plaso_studio.py`.
  `plaso-engine.exe --helper launch log2timeline <args>` runs any plaso tool directly; the same works for
  `psort`, `pinfo`, `image_export` and `psteal`.
- Settings and the job list live in `%APPDATA%\PlasoStudio`; set `PLASO_STUDIO_HOME` to use another folder.

## Disclaimer

Plaso Studio is provided "as is", without warranty of any kind (see [LICENSE](LICENSE)). Validate results
against plaso's own output and your organisation's procedures before relying on them in an investigation.
