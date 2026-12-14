"""Print a JSON catalog of everything plaso offers (runs in the plaso Python).

Each section is collected independently, so one failure does not hide the rest.
"""
import json
import os
import sys


def _safe(fn, errors, name, default):
    try:
        return fn()
    except Exception as exc:  # keep going; report what failed
        errors.append(f"{name}: {type(exc).__name__}: {exc}")
        return default


def main():
    errors = []
    cat = {}
    import plaso
    cat["plaso_version"] = plaso.__version__
    cat["python"] = sys.version.split()[0]
    plaso_dir = os.path.dirname(plaso.__file__)
    data_dir = os.path.join(plaso_dir, "data")
    cat["data_dir"] = data_dir

    def parsers():
        from plaso import parsers as _p  # noqa: F401  (registers parsers)
        from plaso.parsers import manager
        out = []
        with_plugins = set(manager.ParsersManager.GetNamesOfParsersWithPlugins())
        for name, desc in sorted(manager.ParsersManager.GetParsersInformation()):
            entry = {"name": name, "description": desc, "plugins": []}
            if name in with_plugins:
                for pname, pdesc in sorted(manager.ParsersManager.GetParserPluginsInformation(
                        parser_filter_expression=name)):
                    short = pname.split("/", 1)[-1]
                    entry["plugins"].append({"name": f"{name}/{short}", "description": pdesc})
            out.append(entry)
        return out

    def presets():
        from plaso.parsers import presets as presets_module
        pm = presets_module.ParserPresetsManager()
        pm.ReadFromFile(os.path.join(data_dir, "presets.yaml"))
        out = []
        for name in sorted(pm.GetNames()):
            p = pm.GetPresetByName(name)
            oss = []
            for os_def in getattr(p, "operating_systems", []) or []:
                oss.append(" ".join(str(v) for v in (getattr(os_def, "family", None),
                                                     getattr(os_def, "product", None)) if v))
            out.append({"name": name, "description": getattr(p, "description", "") or "",
                        "parsers": list(getattr(p, "parsers", []) or []),
                        "operating_systems": oss,
                        "deprecated": bool(getattr(p, "deprecated", False))})
        return out

    def outputs():
        from plaso import output as _o  # noqa: F401
        from plaso.output import manager
        out = []
        for name, cls in sorted(manager.OutputManager.GetOutputClasses()):
            out.append({"name": name, "description": getattr(cls, "DESCRIPTION", ""), "enabled": True})
        for name, cls in sorted(manager.OutputManager.GetDisabledOutputClasses()):
            out.append({"name": name, "description": getattr(cls, "DESCRIPTION", ""), "enabled": False})
        return out

    def analysis():
        from plaso import analysis as _a  # noqa: F401
        from plaso.analysis import manager
        return [{"name": n, "description": d, "type": t}
                for n, d, t in sorted(manager.AnalysisPluginManager.GetAllPluginInformation())]

    def hashers():
        from plaso.analyzers.hashers import manager
        return [{"name": n, "description": d}
                for n, d in sorted(manager.HashersManager.GetHashersInformation())]

    def archives():
        from plaso.cli import extraction_tool
        return [{"name": n, "description": d}
                for n, d in sorted(extraction_tool.ExtractionTool._SUPPORTED_ARCHIVE_TYPES.items())]

    def languages():
        from plaso.helpers import language_tags
        return [{"tag": t, "description": d}
                for t, d in language_tags.LanguageTagHelper.GetLanguages()]

    def timezones():
        import pytz
        return list(pytz.all_timezones)

    def artifacts():
        import artifacts as art
        from artifacts import reader, registry
        path = os.path.join(os.path.dirname(art.__file__), "data")
        reg = registry.ArtifactDefinitionsRegistry()
        reg.ReadFromDirectory(reader.YamlArtifactsReader(), path)
        out = []
        for d in reg.GetDefinitions():
            out.append({"name": d.name, "description": (d.description or "").strip().split("\n")[0],
                        "os": list(getattr(d, "supported_os", []) or []),
                        "group": any(getattr(s, "type_indicator", "") == "ARTIFACT_GROUP"
                                     for s in d.sources)})
        out.sort(key=lambda x: x["name"].lower())
        return {"path": path, "definitions": out}

    def data_files():
        files = sorted(os.listdir(data_dir))
        return {"tag_files": [f for f in files if f.startswith("tag_")],
                "filter_files": [f for f in files if f.startswith("filter_")]}

    cat["parsers"] = _safe(parsers, errors, "parsers", [])
    cat["presets"] = _safe(presets, errors, "presets", [])
    cat["outputs"] = _safe(outputs, errors, "outputs", [])
    cat["analysis"] = _safe(analysis, errors, "analysis", [])
    cat["hashers"] = _safe(hashers, errors, "hashers", [])
    cat["archives"] = _safe(archives, errors, "archives", [])
    cat["languages"] = _safe(languages, errors, "languages", [])
    cat["timezones"] = _safe(timezones, errors, "timezones", ["UTC"])
    cat["artifacts"] = _safe(artifacts, errors, "artifacts", {"path": None, "definitions": []})
    cat["data_files"] = _safe(data_files, errors, "data_files", {"tag_files": [], "filter_files": []})
    cat["errors"] = errors
    sys.stdout.write(json.dumps(cat))
    return 0


if __name__ == "__main__":
    sys.exit(main())
