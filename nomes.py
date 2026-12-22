"""Nome de verdade do jogo a partir do programa (sora_2nd.exe -> Trails in the Sky 2nd Chapter).

Usa o que as lojas já guardam no PC: os appmanifest_*.acf do Steam e os *.item da Epic. Nada vai à internet.
"""

import ctypes
import ctypes.wintypes as wt
import glob
import json
import os
import re

EPIC = os.path.join(os.environ.get("PROGRAMDATA", ""), "Epic", "EpicGamesLauncher", "Data", "Manifests")


def caminho_do_processo(pid):
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = wt.HANDLE
    k.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    k.CloseHandle.argtypes = [wt.HANDLE]
    h = k.OpenProcess(0x1000, False, pid or 0)      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        tam = wt.DWORD(1024)
        buf = ctypes.create_unicode_buffer(tam.value)
        return buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(tam)) else None
    finally:
        k.CloseHandle(h)


def _ler(arq):
    try:
        with open(arq, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def do_caminho(caminho, epic=EPIC):
    c = os.path.normpath(caminho or "")
    m = re.match(r"(.*\\steamapps)\\common\\([^\\]+)\\", c, re.I)
    if m:
        for arq in glob.glob(os.path.join(glob.escape(m.group(1)), "appmanifest_*.acf")):
            t = _ler(arq)
            pasta, nome = (re.search(rf'"{k}"\s+"([^"]*)"', t) for k in ("installdir", "name"))
            if pasta and nome and pasta.group(1).lower() == m.group(2).lower():
                return nome.group(1).strip() or None
        return None
    for arq in glob.glob(os.path.join(glob.escape(epic), "*.item")):
        try:
            d = json.loads(_ler(arq))
            raiz = os.path.normpath(d["InstallLocation"]).lower() + "\\"
        except (ValueError, KeyError, TypeError):
            continue
        if c.lower().startswith(raiz):
            return d.get("DisplayName") or None
    return None
