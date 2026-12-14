# PyInstaller spec for Plaso Studio.
#
# Produces dist\PlasoStudio\ containing:
#   PlasoStudio.exe   the GUI (windowed)
#   plaso-engine.exe  console engine: runs log2timeline/psort/pinfo/image_export/psteal,
#                     the evidence scanner, the catalog builder and background jobs
#   _internal\        Python runtime, plaso, dfvfs, libyal modules, Qt, data files
#
# plaso loads parsers, plugins, output modules and analysis plugins dynamically
# and reads YAML/text data files at run time, so the whole dependency tree of
# plaso (and the Timesketch importer) is collected explicitly instead of relying
# on import analysis alone.
import importlib.metadata as md
import os
import re

from PyInstaller.utils.hooks import collect_all, copy_metadata

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
ROOTS = ["plaso", "timesketch-import-client", "psutil"]
SKIP_DISTS = {"pyinstaller", "pyinstaller-hooks-contrib", "pip", "setuptools", "wheel", "pyside6",
              "pyside6-essentials", "pyside6-addons", "shiboken6", "altgraph", "pefile-pyinstaller",
              "packaging"}
# Large libraries with good PyInstaller hooks: let the hooks decide what they need.
HOOKED = {"numpy", "pandas", "pyarrow"}


def _norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def dependency_closure(roots):
    seen, todo = set(), [_norm(r) for r in roots]
    while todo:
        name = todo.pop()
        if name in seen or name in SKIP_DISTS:
            continue
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            continue
        seen.add(name)
        for req in dist.requires or []:
            if "extra ==" in req:
                continue
            m = re.match(r"\s*([A-Za-z0-9_.\-]+)", req)
            if m:
                todo.append(_norm(m.group(1)))
    return sorted(seen)


def top_level_modules(dist_name):
    dist = md.distribution(dist_name)
    names = set()
    txt = dist.read_text("top_level.txt")
    if txt:
        names.update(n.strip() for n in txt.split() if n.strip())
    for f in dist.files or []:
        parts = f.parts
        if not parts or parts[0].endswith((".dist-info", ".data")) or parts[0] in ("..", "bin", "Scripts"):
            continue
        first = parts[0]
        if first.endswith(".py"):
            names.add(first[:-3])
        elif first.endswith(".pyd") or first.endswith(".so"):
            names.add(first.split(".")[0])
        elif len(parts) > 1 and not first.startswith("__"):
            names.add(first)
    return sorted(n for n in names if n and not n.startswith("_") and n.isidentifier())


datas, binaries, hiddenimports = [], [], []
dists = dependency_closure(ROOTS)
print("Plaso Studio: bundling", len(dists), "distributions")
for dist in dists:
    try:
        datas += copy_metadata(dist)
    except Exception:
        pass
    for mod in top_level_modules(dist):
        if mod in ("tests", "test", "docs", "examples", "utils") or mod in HOOKED:
            continue
        try:
            d, b, h = collect_all(mod, exclude_datas=["**/tests/**", "**/test/**"])
        except Exception as exc:  # a module that cannot be imported on this platform
            print("  skip", mod, exc)
            continue
        datas += d
        binaries += b
        hiddenimports += h

# Our own helpers are imported by name at run time.
hiddenimports += ["studio.helpers.launch", "studio.helpers.scan_helper", "studio.helpers.catalog_helper",
                  "studio.runner", "studio.ui.app", "PySide6.QtSvg"]

a = Analysis(
    [os.path.join(ROOT, "plaso_studio.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "IPython", "jupyter", "notebook", "pytest",
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
              "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtCharts",
              "PySide6.QtDataVisualization", "PySide6.QtPdf"],
    noarchive=False,
)
pyz = PYZ(a.pure)

icon = os.path.join(SPECPATH, "build", "PlasoStudio.ico")
icon = icon if os.path.isfile(icon) else None

gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PlasoStudio", console=False,
          icon=icon, upx=False, version=os.path.join(SPECPATH, "build", "version_info.txt"))
engine = EXE(pyz, a.scripts, [], exclude_binaries=True, name="plaso-engine", console=True,
             icon=icon, upx=False, version=os.path.join(SPECPATH, "build", "version_info.txt"))
coll = COLLECT(gui, engine, a.binaries, a.datas, strip=False, upx=False, name="PlasoStudio")
