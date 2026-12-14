"""Collect the license texts of everything bundled into Plaso Studio and write THIRD-PARTY-NOTICES.md.

Usage:
    python packaging/collect_licenses.py --app DIST_APP_DIR --notices THIRD-PARTY-NOTICES.md

Run with the build virtual environment's interpreter, after PyInstaller. It walks the same
dependency closure as plaso_studio.spec, adds the libraries PyInstaller hooks bring in
(PySide6/Qt), the Python runtime and the PyInstaller bootloader, copies every license, notice
and copying file it finds into DIST_APP_DIR/licenses/<component>/ and writes the notices file.
"""
import argparse
import datetime
import os
import re
import shutil
import sys
from importlib import metadata as md

ROOTS = ["plaso", "timesketch-import-client", "psutil", "PySide6-Essentials", "shiboken6", "packaging"]
SKIP = {"pyinstaller", "pyinstaller-hooks-contrib", "pip", "setuptools", "wheel", "altgraph", "pefile",
        "pywin32-ctypes", "pyside6", "pyside6-addons"}
LICENSE_FILE = re.compile(r"(^|/)(licen[cs]e|copying|notice|authors|acknowledg|third.party|[^/]*\.txt$)", re.I)


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def closure(roots):
    seen, todo = {}, [norm(r) for r in roots]
    while todo:
        name = todo.pop()
        if name in seen or name in SKIP:
            continue
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            continue
        seen[name] = dist
        for req in dist.requires or []:
            if "extra ==" in req:
                continue
            todo.append(norm(re.split(r"[ ;<>=!~\[(]", req.strip(), maxsplit=1)[0]))
    return seen


def license_name(dist):
    meta = dist.metadata
    expr = (meta.get("License-Expression") or "").strip()
    if expr:
        return expr
    raw = (meta.get("License") or "").strip()
    if raw and len(raw) < 80 and "\n" not in raw:
        return raw
    classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    return "; ".join(classifiers) or "see license files"


def source_url(dist):
    meta = dist.metadata
    urls = {}
    for entry in meta.get_all("Project-URL") or []:
        if "," in entry:
            label, url = entry.split(",", 1)
            urls[label.strip().lower()] = url.strip()
    for key in ("source", "source code", "repository", "code", "homepage", "home"):
        if key in urls:
            return urls[key]
    return (meta.get("Home-page") or "").strip() or f"https://pypi.org/project/{meta['Name']}/"


def license_files(dist):
    out = []
    for f in dist.files or []:
        path = str(f).replace("\\", "/")
        if ".dist-info/" not in path:
            continue
        inner = path.split(".dist-info/", 1)[1]
        if inner in ("RECORD", "WHEEL", "INSTALLER", "REQUESTED", "METADATA", "top_level.txt",
                     "entry_points.txt", "DELVEWHEEL", "direct_url.json") or inner.endswith(".json"):
            continue
        if inner.startswith("licenses/") or LICENSE_FILE.search(inner):
            out.append((f, inner[len("licenses/"):] if inner.startswith("licenses/") else inner))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True, help="the PyInstaller app folder (dist/PlasoStudio)")
    ap.add_argument("--notices", required=True, help="where to write THIRD-PARTY-NOTICES.md")
    args = ap.parse_args()

    lic_root = os.path.join(args.app, "licenses")
    shutil.rmtree(lic_root, ignore_errors=True)
    os.makedirs(lic_root)

    apache_text = None
    rows, missing = [], []
    for _key, dist in sorted(closure(ROOTS).items(), key=lambda kv: kv[1].metadata["Name"].lower()):
        name = dist.metadata["Name"]
        target = os.path.join(lic_root, name)
        copied = 0
        for f, rel in license_files(dist):
            src = dist.locate_file(f)
            if not os.path.isfile(src):
                continue
            dst = os.path.join(target, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            copied += 1
            if apache_text is None and name == "plaso" and rel.upper().startswith("LICENSE"):
                apache_text = src
        rows.append((name, dist.version, license_name(dist), source_url(dist), copied))
        if not copied:
            missing.append(name)

    # Packages that ship no license file in their wheel: record the declared license.
    for name in missing:
        target = os.path.join(lic_root, name)
        os.makedirs(target, exist_ok=True)
        lic = next(r[2] for r in rows if r[0] == name)
        if apache_text and "apache" in lic.lower():
            shutil.copyfile(apache_text, os.path.join(target, "LICENSE"))
        with open(os.path.join(target, "README.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"{name} ships no license file in its wheel. Its package metadata declares: {lic}\n"
                     f"Source: {next(r[3] for r in rows if r[0] == name)}\n")

    # The Python runtime (python313.dll and its bundled OpenSSL, libffi, SQLite, zlib, ...).
    py_lic = os.path.join(sys.base_prefix, "LICENSE.txt")
    if os.path.isfile(py_lic):
        os.makedirs(os.path.join(lic_root, "Python"), exist_ok=True)
        shutil.copyfile(py_lic, os.path.join(lic_root, "Python", "LICENSE.txt"))
    rows.append(("Python", sys.version.split()[0], "PSF-2.0 (includes OpenSSL, libffi, SQLite, zlib, bzip2, xz notices)",
                 "https://www.python.org/", 1 if os.path.isfile(py_lic) else 0))

    # The PyInstaller bootloader that starts the bundled app.
    try:
        pyi = md.distribution("pyinstaller")
        for f, rel in license_files(pyi):
            dst = os.path.join(lic_root, "PyInstaller", *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(pyi.locate_file(f), dst)
        rows.append(("PyInstaller (bootloader)", pyi.version, "GPL-2.0-or-later with the PyInstaller bootloader exception",
                     "https://github.com/pyinstaller/pyinstaller", 1))
    except md.PackageNotFoundError:
        pass

    write_notices(args.notices, rows)
    shutil.copyfile(args.notices, os.path.join(args.app, "THIRD-PARTY-NOTICES.md"))
    print(f"licenses: {len(rows)} components, {sum(1 for r in rows if r[4])} with license files copied, "
          f"{len(missing)} recorded from metadata only")


def write_notices(path, rows):
    lgpl = sorted(r[0] for r in rows if "LGPL" in r[2])
    lines = [
        "# Third-party notices",
        "",
        "Plaso Studio is a graphical front end for [plaso](https://github.com/log2timeline/plaso). The",
        "standalone `PlasoStudio.exe` bundles plaso, its libraries and a Python runtime so that it runs on a",
        "machine with nothing installed. **All of the forensic processing is done by these projects;** Plaso",
        "Studio only drives them. Their authors deserve the credit, and their licenses apply to them.",
        "",
        "Every component is redistributed **unmodified**. The full license texts are inside the app, in the",
        "`licenses` folder next to `PlasoStudio.exe` (in the portable zip, or in the folder the single exe",
        "unpacks itself to), and each component's source code is available from the link in the table.",
        "",
        "## Notes on specific licenses",
        "",
        f"- **LGPL-3.0** — {len(lgpl)} components, including the libyal format libraries (libewf, libvshadow,",
        "  libbde, libfsntfs, ...) by Joachim Metz, Qt for Python (PySide6, shiboken6) and talloc inside",
        "  pytsk3. They are used as separate, dynamically loaded modules (`.pyd` / `.dll` files in the app's",
        "  `_internal` folder). You may replace any of them with your own build of the same library; the",
        "  portable zip makes this easy. Their source is published at the links below.",
        "- **The Sleuth Kit** (inside pytsk3) is under the Common Public License 1.0 and the IBM Public License",
        "  1.0. Source: <https://github.com/sleuthkit/sleuthkit>.",
        "- **certifi** is under the Mozilla Public License 2.0. Source: <https://github.com/certifi/python-certifi>.",
        "- **PyInstaller**'s bootloader is GPL-2.0 with an exception that allows distributing applications",
        "  built with it under any license.",
        "- **Apache-2.0** components (plaso, dfvfs, dfwinreg, dfdatetime, artifacts, ...) include their",
        "  `NOTICE` / `AUTHORS` / `ACKNOWLEDGEMENTS` files where the project ships them.",
        "",
        "## Components",
        "",
        "| Component | Version | License | Source |",
        "|---|---|---|---|",
    ]
    for name, version, lic, url, _copied in rows:
        lines.append(f"| {name} | {version} | {lic.replace('|', '/')} | <{url}> |")
    lines += ["", f"_Generated by `packaging/collect_licenses.py` on {datetime.date.today().isoformat()} "
                  "from the installed package metadata of the build._", ""]
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


if __name__ == "__main__":
    main()
