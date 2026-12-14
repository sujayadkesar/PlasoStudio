"""Fail if any bundled binary imports a DLL that is neither bundled nor part of every Windows install.

Usage: python check_dlls.py <dist\\PlasoStudio>
"""
import os
import sys

import pefile

# DLLs present on every supported Windows 10/11 x64 installation.
WINDOWS = {
    "kernel32.dll", "kernelbase.dll", "user32.dll", "gdi32.dll", "gdi32full.dll", "advapi32.dll",
    "shell32.dll", "ole32.dll", "oleaut32.dll", "ws2_32.dll", "msvcrt.dll", "ntdll.dll", "rpcrt4.dll",
    "crypt32.dll", "bcrypt.dll", "ncrypt.dll", "secur32.dll", "shlwapi.dll", "comdlg32.dll", "comctl32.dll",
    "version.dll", "winmm.dll", "imm32.dll", "dwmapi.dll", "uxtheme.dll", "setupapi.dll", "iphlpapi.dll",
    "netapi32.dll", "userenv.dll", "wtsapi32.dll", "mpr.dll", "dnsapi.dll", "winspool.drv", "d3d9.dll",
    "d3d11.dll", "d3d12.dll", "dxgi.dll", "dwrite.dll", "d2d1.dll", "opengl32.dll", "glu32.dll",
    "mswsock.dll", "psapi.dll", "powrprof.dll", "pdh.dll", "authz.dll", "wintrust.dll", "cfgmgr32.dll",
    "dbghelp.dll", "winhttp.dll", "wininet.dll", "urlmon.dll", "shcore.dll", "propsys.dll", "hid.dll",
    "dcomp.dll", "msimg32.dll", "usp10.dll", "normaliz.dll", "wldap32.dll", "credui.dll", "sspicli.dll",
    "api-ms-win-core-synch-l1-2-0.dll", "oleacc.dll", "msctf.dll", "netutils.dll", "srvcli.dll",
    "wevtapi.dll", "dbgeng.dll", "fwpuclnt.dll", "rstrtmgr.dll", "virtdisk.dll", "cabinet.dll",
    "dhcpcsvc.dll", "mfplat.dll", "mf.dll", "mfreadwrite.dll", "evr.dll", "wsock32.dll", "winusb.dll",
    "nsi.dll", "magnification.dll", "wer.dll", "ntdsapi.dll", "rasapi32.dll", "wlanapi.dll", "dxva2.dll",
    "bcryptprimitives.dll", "icuuc.dll", "icuin.dll", "icu.dll", "imagehlp.dll", "mscms.dll",
    "uiautomationcore.dll", "avrt.dll", "ksuser.dll", "mmdevapi.dll", "msacm32.dll", "comsvcs.dll", "dinput8.dll", "xinput1_4.dll",
}


def main(root: str) -> int:
    bundled = {}
    for d, _dirs, files in os.walk(root):
        for f in files:
            if f.lower().endswith((".dll", ".pyd", ".exe")):
                bundled.setdefault(f.lower(), os.path.join(d, f))
    missing = {}
    for name, path in bundled.items():
        try:
            pe = pefile.PE(path, fast_load=True)
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        except Exception:
            continue
        for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
            dep = entry.dll.decode(errors="replace").lower()
            if dep in bundled or dep in WINDOWS or dep.startswith(("api-ms-win-", "ext-ms-")):
                continue
            missing.setdefault(dep, []).append(os.path.relpath(path, root))
        pe.close()
    print(f"checked {len(bundled)} binaries")
    for dep, users in sorted(missing.items()):
        print(f"MISSING {dep}  <- {', '.join(users[:4])}{' …' if len(users) > 4 else ''}")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
