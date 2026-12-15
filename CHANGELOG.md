# Changelog

## Unreleased

### Build
- **GitHub Actions:** every push and pull request builds `PlasoStudio.exe` on Windows and tests it end to end. Pushing a `v*` tag builds, tests and publishes the release with `PlasoStudio.exe`, `PlasoStudio-portable.zip` and `SHA256SUMS.txt`.
- **Reproducible builds:** `packaging/constraints.txt` pins every bundled package to the tested versions, so CI and local builds bundle the same libraries.
- **`build.ps1 -Test`** unpacks the single-file exe and runs `tests/smoke_test.py` on it: the frozen self-test, evidence scans, and a full job (hashing, log2timeline, pinfo, tagging, CSV/XLSX/JSON-lines timelines, a filtered timeline, image_export and the case report) with only Windows on the PATH.
- **`PlasoStudio.exe --unpack-only`** unpacks the app without a window and without starting it (exit code 0 = ready). Used by the tests; also handy for preparing a machine in advance.

## 1.0.0

First public release.

- Point-and-click front end for plaso 20261027: case and naming templates, evidence pre-scan (partitions, APFS/LVM volumes, VSS, BitLocker / encrypted APFS / LUKS unlock), processing profiles and every log2timeline option, every psort output format and analysis plugin, filtered timelines, evidence hashing, image_export, an HTML case report and manifest, and optional Hayabusa and Timesketch.
- Jobs run in a separate process with live progress, queueing and cancel.
- One standalone `PlasoStudio.exe` with plaso and all its libraries inside; also as `PlasoStudio-portable.zip`.
- All bundled third-party licenses are shipped in the app's `licenses` folder and listed in `THIRD-PARTY-NOTICES.md`.
- Known limit: FileVault on Core Storage (macOS 10.7–10.12) cannot be extracted by plaso itself; Plaso Studio detects it and says so.
