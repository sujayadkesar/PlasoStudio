"""Plaso Studio entry point.

    plaso_studio.py                 start the GUI
    plaso_studio.py --self-test     check plaso + helpers, build the catalog cache
    plaso_studio.py --run-job DIR   run a job headless (used by the GUI in the background)
    plaso_studio.py --helper NAME   run a helper (launch | scan | catalog) - used by the
                                    frozen build, where there is no python.exe
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _self_test() -> int:
    from studio import jobs
    res = jobs.self_test()
    print(f"Python      : {res.get('python')} ({res.get('python_path')})")
    print(f"plaso       : {res.get('plaso_version')} (tested with {res.get('tested_version')})")
    print(f"Formats     : {res.get('format_modules', 0)} native format libraries loaded, "
          f"Timesketch importer {'available' if res.get('timesketch') else 'missing'}")
    for p in res.get("problems") or []:
        print(f"PROBLEM     : {p}")
    cat, err = jobs.load_catalog(refresh=True)
    if cat:
        print(f"Catalog     : {len(cat.get('parsers', []))} parsers, {len(cat.get('presets', []))} presets, "
              f"{len(cat.get('outputs', []))} output formats, {len(cat.get('analysis', []))} analysis plugins, "
              f"{len(cat.get('artifacts', {}).get('definitions', []))} artifact definitions")
        for e in cat.get("errors") or []:
            print(f"Catalog note: {e}")
    else:
        print(f"Catalog     : FAILED ({err})")
    try:
        import PySide6  # noqa: F401
        print(f"PySide6     : {PySide6.__version__}")
    except ImportError:
        print("PySide6     : not installed (GUI unavailable)")
    ok = res.get("ok") and bool(cat)
    print("RESULT      : " + ("OK" if ok else "FAILED"))
    return 0 if ok else 1


def _helper(name: str, rest: list[str]) -> int:
    if name == "launch":
        from studio.helpers import launch
        sys.argv = ["launch.py"] + rest
        return launch.main()
    if name == "scan":
        import json
        import traceback
        from studio.helpers import scan_helper
        try:
            return scan_helper.main(["scan_helper.py"] + rest)
        except Exception as exc:  # never crash without JSON
            sys.stdout.write(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}",
                                         "trace": traceback.format_exc()}))
            return 1
    if name == "catalog":
        from studio.helpers import catalog_helper
        return catalog_helper.main()
    sys.stderr.write(f"unknown helper: {name}\n")
    return 2


def main() -> int:
    args = sys.argv[1:]
    if args[:1] == ["--helper"] and len(args) >= 2:
        return _helper(args[1], args[2:])
    if args[:1] == ["--self-test"]:
        return _self_test()
    if args[:1] == ["--run-job"] and len(args) >= 2:
        from studio import runner
        return runner.main(args[1])
    from studio.ui.app import run_gui
    return run_gui()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
