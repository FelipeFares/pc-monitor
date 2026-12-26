"""Nome de verdade do jogo a partir do programa (sora_2nd.exe -> Trails in the Sky 2nd Chapter).

Usa o que as lojas já guardam no PC: os appmanifest_*.acf do Steam e os *.item da Epic. Nos emuladores, usa o
jogo que está aberto dentro deles. Nada vai à internet.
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


# ---------------------------------------------------------------- emuladores
# Lichii e Eden são da mesma família: mostram "... | Nome do jogo (64-bit) | 1.1.1 | ..." no título da janela
# e escrevem "Booting game: ID | Nome do jogo (64-bit) | versão" no registro (log/eden_log*.txt).
EMULADORES = {"lichii": "lichii", "eden": "eden"}      # programa -> pasta de dados em %APPDATA%
_TITULO = re.compile(r"\|\s*([^|]+?)\s*\((?:32|64)-bit\)")
_REGISTRO = re.compile(rb"Booting game: [0-9A-Fa-f]{16} \| ([^|\r\n]+?) \((?:32|64)-bit\) \|[^\n]*\n")


def janelas_do_processo(pid):
    """Títulos das janelas visíveis do processo."""
    u = ctypes.WinDLL("user32")
    TIPO = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    u.EnumWindows.argtypes = [TIPO, wt.LPARAM]
    u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    u.IsWindowVisible.argtypes = [wt.HWND]
    u.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    achados = []

    def ver(h, _):
        dono = wt.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(dono))
        if dono.value == pid and u.IsWindowVisible(h):
            buf = ctypes.create_unicode_buffer(512)
            if u.GetWindowTextW(h, buf, 512):
                achados.append(buf.value)
        return True

    u.EnumWindows(TIPO(ver), 0)
    return achados


class Emuladores:
    """Nome do jogo aberto dentro do emulador, ou None (menu, homebrew sem nome, programa que não é emulador)."""

    def __init__(self, dados=None, caminho=caminho_do_processo, janelas=janelas_do_processo):
        self.dados = dados or os.environ.get("APPDATA", "")
        self.caminho, self.janelas = caminho, janelas
        self.lido = (None, None, 0)     # pid, arquivo e até onde já leu
        self.do_log = None

    def jogo(self, app, pid):
        pasta = EMULADORES.get((app or "").lower())
        if not pasta or not pid:
            return None
        for t in self.janelas(pid):
            m = _TITULO.search(t)
            if m:
                return self._valido(m.group(1))
        return self._valido(self._registro(pasta, pid))

    @staticmethod
    def _valido(nome):
        return None if not nome or nome.lower() == "main" else nome     # "main": homebrew sem nome

    def _registro(self, pasta, pid):
        portatil = os.path.join(os.path.dirname(self.caminho(pid) or ""), "user")
        raiz = portatil if os.path.isdir(portatil) else os.path.join(self.dados, pasta)
        arqs = [a for a in glob.glob(os.path.join(glob.escape(raiz), "log", "eden_log*.txt")) if ".old" not in a]
        try:
            arq = max(arqs, key=os.path.getmtime, default=None)
            if not arq:
                return None
            de = self.lido[2] if self.lido[:2] == (pid, arq) else 0
            with open(arq, "rb") as f:
                if f.seek(0, os.SEEK_END) < de:
                    de = 0
                if de == 0:
                    self.do_log = None
                f.seek(de)
                novo = f.read()
        except OSError:
            return self.do_log if self.lido[0] == pid else None
        achados = _REGISTRO.findall(novo)
        if achados:
            self.do_log = achados[-1].decode("utf-8", "replace")
        self.lido = (pid, arq, de + novo.rfind(b"\n") + 1)      # linha pela metade: lê de novo na próxima
        return self.do_log
