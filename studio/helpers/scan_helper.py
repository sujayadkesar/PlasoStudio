"""Evidence scanner (runs inside the plaso Python environment).

Usage:
    python scan_helper.py SOURCE [--sector-size N]

Credentials are read from the environment variable PLASO_STUDIO_CREDENTIALS
(JSON list of ["type", "data"] pairs) so they never appear on a command line.

Prints a single JSON document describing the source: its type, container
format, a tree of volume systems / volumes / file systems, and flattened
lists of partitions, snapshots (VSS), logical volumes and encrypted volumes,
using the same identifiers plaso expects on its command line
(p1, p2 ... / vss1 ... / apfs1, lvm1 ...).
"""
import json
import os
import sys
import traceback


def _out(obj):
    sys.stdout.write(json.dumps(obj, default=str))
    sys.stdout.flush()


def main(argv):
    if len(argv) < 2:
        _out({"ok": False, "error": "usage: scan_helper.py SOURCE"})
        return 2
    source = argv[1]
    sector_size = None
    if "--sector-size" in argv:
        try:
            sector_size = int(argv[argv.index("--sector-size") + 1])
        except (IndexError, ValueError):
            sector_size = None

    try:
        creds = json.loads(os.environ.get("PLASO_STUDIO_CREDENTIALS", "[]") or "[]")
    except ValueError:
        creds = []

    try:
        from dfvfs.credentials import manager as credentials_manager
        from dfvfs.helpers import source_scanner
        from dfvfs.lib import definitions as d
        from dfvfs.lib import errors
        from dfvfs.path import factory as path_spec_factory
        from dfvfs.volume import factory as volume_system_factory
    except Exception as exc:  # pragma: no cover - environment problem
        _out({"ok": False, "error": f"dfvfs/plaso not importable: {exc}"})
        return 3

    if not source.startswith("\\\\.\\") and not os.path.exists(source):
        _out({"ok": False, "error": f"No such device, file or directory: {source}"})
        return 1

    scanner = source_scanner.SourceScanner()
    ctx = source_scanner.SourceScannerContext()
    try:
        ctx.OpenSourcePath(source)
    except Exception:
        ctx.AddScanNode(path_spec_factory.Factory.NewPathSpec(d.TYPE_INDICATOR_OS, location=source), None)
    warnings = []
    try:
        scanner.Scan(ctx)
    except (ValueError, errors.BackEndError) as exc:
        _out({"ok": False, "error": f"Unable to scan source: {exc}"})
        return 1

    # Try to unlock encrypted volumes with the supplied credentials.
    unlocked = []
    for _ in range(4):  # nested encryption is rare; a few passes are plenty
        progress = False
        for node in list(_iter_nodes(ctx.GetRootScanNode())):
            if not node.path_spec or not ctx.IsLockedScanNode(node.path_spec):
                continue
            for ctype, cdata in creds:
                try:
                    if scanner.Unlock(ctx, node.path_spec, ctype, cdata):
                        scanner.Scan(ctx, scan_path_spec=node.path_spec)
                        unlocked.append(node.type_indicator)
                        progress = True
                        break
                except Exception as exc:  # wrong credential type etc.
                    warnings.append(f"Unlock attempt {ctype} on {node.type_indicator} failed: {exc}")
        if not progress:
            break

    vs_types = {d.TYPE_INDICATOR_TSK_PARTITION, d.TYPE_INDICATOR_GPT, d.TYPE_INDICATOR_APFS_CONTAINER,
                d.TYPE_INDICATOR_LVM, d.TYPE_INDICATOR_VSHADOW}
    cs = getattr(d, "TYPE_INDICATOR_CS", None)
    if cs:
        vs_types.add(cs)
    encrypted_types = {getattr(d, n) for n in ("TYPE_INDICATOR_BDE", "TYPE_INDICATOR_FVDE",
                                                "TYPE_INDICATOR_LUKSDE", "TYPE_INDICATOR_CS")
                       if hasattr(d, n)}

    result = {
        "ok": True, "source": source, "source_type": ctx.source_type,
        "format": None, "size": None, "tree": None,
        "partitions": [], "snapshots": [], "volumes": [], "encrypted": [],
        "file_systems": [], "warnings": warnings,
    }
    try:
        if os.path.isfile(source):
            result["size"] = os.path.getsize(source)
    except OSError:
        pass

    volume_cache = {}

    def volume_info(vs_node, identifier):
        key = id(vs_node)
        if key not in volume_cache:
            vs = volume_system_factory.Factory.NewVolumeSystem(vs_node.type_indicator)
            try:
                vs.Open(vs_node.path_spec)
                volume_cache[key] = vs
            except Exception as exc:
                warnings.append(f"Cannot open volume system {vs_node.type_indicator}: {exc}")
                volume_cache[key] = None
        vs = volume_cache[key]
        info = {}
        if not vs:
            return info
        try:
            vol = vs.GetVolumeByIdentifier(identifier)
        except Exception:
            vol = None
        if not vol:
            return info
        try:
            info["size"] = sum(e.size for e in vol.extents)
            if vol.extents:
                info["offset"] = vol.extents[0].offset
        except Exception:
            pass
        try:
            for attr in vol.attributes:
                val = attr.value
                if hasattr(val, "CopyToDateTimeStringISO8601"):
                    val = val.CopyToDateTimeStringISO8601()
                elif isinstance(val, bytes):
                    val = val.decode("utf-8", "replace")
                elif attr.identifier == "creation_time" and isinstance(val, int) and val > 10**16:
                    # Windows FILETIME (100ns intervals since 1601-01-01).
                    import datetime
                    epoch = datetime.datetime(1601, 1, 1, tzinfo=datetime.timezone.utc)
                    val = (epoch + datetime.timedelta(microseconds=val // 10)).strftime(
                        "%Y-%m-%d %H:%M:%S UTC")
                info[attr.identifier] = val
        except Exception:
            pass
        return info

    def first_fs(node, depth=0):
        if depth > 6 or node is None:
            return None
        if node.IsFileSystem():
            return node.type_indicator
        for sub in node.sub_nodes:
            if sub.type_indicator == d.TYPE_INDICATOR_VSHADOW:
                continue
            found = first_fs(sub, depth + 1)
            if found:
                return found
        return None

    def build(node, parent_vs=None, context=""):
        ti = node.type_indicator
        loc = getattr(node.path_spec, "location", None) if node.path_spec else None
        entry = {"type": ti, "location": loc, "children": []}
        locked = bool(node.path_spec and ctx.IsLockedScanNode(node.path_spec))
        if locked:
            entry["locked"] = True
        # Encrypted APFS volumes are locked volume nodes inside the APFS container, not a separate
        # encryption layer, so any locked node counts as encrypted as well.
        if ti in encrypted_types or locked:
            cred_types = []
            try:
                c = credentials_manager.CredentialsManager.GetCredentials(node.path_spec)
                cred_types = sorted(c.CREDENTIALS) if c else []
            except Exception:
                pass
            etype = "APFS" if ti == d.TYPE_INDICATOR_APFS_CONTAINER else ti
            ectx = context or "/"
            if locked and ti == d.TYPE_INDICATOR_APFS_CONTAINER and loc and loc != "/":
                ectx = f"{ectx.rstrip('/')}/{loc.strip('/')}".lstrip("/") or "/"
            same = next((e for e in result["encrypted"] if e["type"] == etype and e["context"] == ectx), None)
            if same:  # e.g. Core Storage reports the volume system and its volume
                same["locked"] = same["locked"] or locked
                same["credential_types"] = sorted(set(same["credential_types"]) | set(cred_types))
            else:
                result["encrypted"].append({"type": etype, "context": ectx, "locked": locked,
                                            "credential_types": cred_types})
            if ti in encrypted_types:
                entry["role"] = "encrypted"
        if node.IsVolumeSystemRoot() or ti in vs_types and loc == "/":
            entry["role"] = "volume_system"
        elif node.IsFileSystem():
            entry["role"] = "file_system"
            result["file_systems"].append({"type": ti, "context": context or "/"})
        elif parent_vs is not None and loc and loc != "/":
            identifier = loc.strip("/")
            entry["role"] = "volume"
            entry["id"] = identifier
            info = volume_info(parent_vs, identifier)
            entry.update({k: v for k, v in info.items() if k in ("size", "offset", "name", "creation_time")})
            fs = first_fs(node)
            rec = {"id": identifier, "size": info.get("size"), "offset": info.get("offset"),
                   "name": info.get("name"), "fs": fs, "context": context}
            pti = parent_vs.type_indicator
            if pti in (d.TYPE_INDICATOR_TSK_PARTITION, d.TYPE_INDICATOR_GPT):
                result["partitions"].append(rec)
            elif pti == d.TYPE_INDICATOR_VSHADOW:
                rec["created"] = info.get("creation_time")
                result["snapshots"].append(rec)
            else:
                rec["system"] = pti
                result["volumes"].append(rec)
        is_vs = node.IsVolumeSystemRoot()
        for sub in node.sub_nodes:
            sub_ctx = context
            if entry.get("role") == "volume":
                sub_ctx = f"{context}/{entry['id']}" if context else entry["id"]
            entry["children"].append(build(sub, node if is_vs else None, sub_ctx))
        return entry

    root = ctx.GetRootScanNode()
    if root is not None:
        result["tree"] = build(root)
        # Container format: first non-OS node in the chain.
        n = root
        while n is not None:
            if n.type_indicator != d.TYPE_INDICATOR_OS:
                result["format"] = n.type_indicator
                break
            n = n.sub_nodes[0] if n.sub_nodes else None
    # Plaso numbers partitions/snapshots by their position starting at 1.
    for lst in (result["partitions"], result["snapshots"], result["volumes"]):
        for rec in lst:
            digits = "".join(ch for ch in rec["id"] if ch.isdigit())
            rec["index"] = int(digits) if digits else None
    result["unlocked"] = unlocked
    _out(result)
    return 0


def _iter_nodes(node):
    if node is None:
        return
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(n.sub_nodes)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Exception as exc:  # never crash without JSON
        _out({"ok": False, "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()})
        sys.exit(1)
