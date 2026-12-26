"""PC Monitor — servidor de telemetria para ver no tablet enquanto joga.

Só usa a biblioteca padrão do Python. Fontes de dados:
  * nvidia-smi (GPU: temperatura, uso, clocks, energia, ventoinha, VRAM)
  * contadores do Windows (PDH): uso e clock efetivo da CPU, rede, disco
  * HWiNFO64 com "Shared Memory Support" ligado (temperatura/energia da CPU,
    clocks por núcleo, ventoinhas da placa-mãe, SSDs, FPS se houver)

Uso:  python server.py [--port 8090]
"""

import argparse
import ctypes
import ctypes.wintypes as wt
import ipaddress
import json
import mmap
import os
import re
import socket
import struct
import subprocess
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler

import controles
import https_local
import nomes
from pin import Bloqueado, Pin, PinErrado
from ventoinhas import Ventoinhas
from sessoes import Sessoes

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(ROOT, "static")
INTERVAL = 1.0
LEITURA_MAX_S = 10        # leitura mais velha que isso não vale: melhor "sem leitura" do que número congelado
NOME_PC = socket.gethostname()

state_lock = threading.Lock()
state = {"ts": 0}


def seguro(nome, fn, padrao=None):
    """Uma fonte com erro fica sem leitura; as outras (e o painel) continuam."""
    try:
        return fn()
    except Exception as e:
        print(f"{nome}:", e)
        return padrao


def temperaturas():
    """(CPU, GPU) para a curva das ventoinhas; None quando a coleta parou."""
    with state_lock:
        if time.time() - state.get("ts", 0) > LEITURA_MAX_S:
            return None, None
        return (state.get("cpu") or {}).get("temp"), (state.get("gpu") or {}).get("temp")


# --------------------------------------------------------------------------- PDH
pdh = ctypes.WinDLL("pdh")
PDH_FMT_DOUBLE = 0x00000200
PDH_FMT_NOCAP100 = 0x00008000


class PDH_FMT_COUNTERVALUE(ctypes.Structure):
    _fields_ = [("CStatus", wt.DWORD), ("pad", wt.DWORD), ("doubleValue", ctypes.c_double)]


class PDH_FMT_COUNTERVALUE_ITEM_W(ctypes.Structure):
    _fields_ = [("szName", wt.LPWSTR), ("FmtValue", PDH_FMT_COUNTERVALUE)]


class Pdh:
    """Contadores do Windows pelo nome em inglês (funciona em qualquer idioma)."""

    def __init__(self):
        self.q = wt.HANDLE()
        pdh.PdhOpenQueryW(None, None, ctypes.byref(self.q))
        self.c = {}

    def add(self, key, path):
        h = wt.HANDLE()
        if pdh.PdhAddEnglishCounterW(self.q, path, None, ctypes.byref(h)) == 0:
            self.c[key] = h

    def collect(self):
        pdh.PdhCollectQueryData(self.q)

    def value(self, key):
        h = self.c.get(key)
        if h is None:
            return None
        v = PDH_FMT_COUNTERVALUE()
        if pdh.PdhGetFormattedCounterValue(h, PDH_FMT_DOUBLE | PDH_FMT_NOCAP100, None, ctypes.byref(v)) != 0:
            return None
        return v.doubleValue

    def array(self, key):
        h = self.c.get(key)
        if h is None:
            return {}
        size, count = wt.DWORD(0), wt.DWORD(0)
        pdh.PdhGetFormattedCounterArrayW(h, PDH_FMT_DOUBLE | PDH_FMT_NOCAP100, ctypes.byref(size), ctypes.byref(count), None)
        if not size.value:
            return {}
        buf = (ctypes.c_byte * size.value)()
        if pdh.PdhGetFormattedCounterArrayW(h, PDH_FMT_DOUBLE | PDH_FMT_NOCAP100, ctypes.byref(size), ctypes.byref(count), buf) != 0:
            return {}
        items = ctypes.cast(buf, ctypes.POINTER(PDH_FMT_COUNTERVALUE_ITEM_W))
        return {items[i].szName: items[i].FmtValue.doubleValue for i in range(count.value)}


# ------------------------------------------------------------------------ memória
class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def memory():
    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    gb = 1024 ** 3
    return {"total": m.ullTotalPhys / gb, "used": (m.ullTotalPhys - m.ullAvailPhys) / gb, "pct": m.dwMemoryLoad}


def uptime_s():
    ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    return ctypes.windll.kernel32.GetTickCount64() / 1000


# ------------------------------------------------------------------------- GPU
GPU_FIELDS = ["name", "temperature.gpu", "utilization.gpu", "utilization.memory", "clocks.gr", "clocks.mem",
              "clocks.max.gr", "power.draw", "power.limit", "fan.speed", "memory.used", "memory.total",
              "pstate", "utilization.encoder", "clocks_throttle_reasons.active", "driver_version"]


class GpuReader(threading.Thread):
    """Mantém um nvidia-smi rodando em loop (-lms) e guarda a última linha."""

    def __init__(self):
        super().__init__(daemon=True)
        self.last, self.em, self.proc = None, 0.0, None

    def _vigia(self):
        """nvidia-smi travado não termina sozinho: derruba para o run() abrir outro."""
        while True:
            time.sleep(5)
            p = self.proc
            if p and p.poll() is None and time.time() - max(self.em, self.aberto_em) > LEITURA_MAX_S * 3:
                p.kill()

    def run(self):
        self.aberto_em = time.time()
        threading.Thread(target=self._vigia, daemon=True).start()
        while True:
            try:
                self.aberto_em = time.time()
                p = self.proc = subprocess.Popen(
                    ["nvidia-smi", "--query-gpu=" + ",".join(GPU_FIELDS), "--format=csv,noheader,nounits",
                     "-lms", str(int(INTERVAL * 1000))],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW)
                for line in p.stdout:
                    parts = [x.strip() for x in line.split(",")]
                    if len(parts) == len(GPU_FIELDS):
                        self.last, self.em = dict(zip(GPU_FIELDS, parts)), time.time()
            except Exception:
                pass
            time.sleep(3)

    def snapshot(self):
        d = self.last
        if not d or time.time() - self.em > LEITURA_MAX_S:
            return None

        def num(k):
            try:
                return float(d[k])
            except (ValueError, KeyError):
                return None

        try:
            reasons = int(d.get("clocks_throttle_reasons.active", "0"), 16)
        except ValueError:
            reasons = 0
        # 0x1 = ocioso; 0x4 = limite de aplicação; ignorados. Os demais indicam limitação.
        limits = []
        if reasons & 0x4 or reasons & 0x80:
            limits.append("POWER")
        if reasons & 0x20 or reasons & 0x40:
            limits.append("TÉRMICO")
        if reasons & 0x8:
            limits.append("SLOWDOWN")
        util = num("utilization.gpu") or 0
        if reasons & 0x1 or util < 50:  # parada/leve: o driver marca limite de energia mesmo sem carga
            limits = []
        return {
            "name": d["name"].replace("NVIDIA GeForce ", ""),
            "temp": num("temperature.gpu"), "util": num("utilization.gpu"), "memUtil": num("utilization.memory"),
            "clock": num("clocks.gr"), "clockMax": num("clocks.max.gr"), "memClock": num("clocks.mem"),
            "power": num("power.draw"), "powerLimit": num("power.limit"), "fan": num("fan.speed"),
            "vramUsed": (num("memory.used") or 0) / 1024, "vramTotal": (num("memory.total") or 0) / 1024,
            "driver": d.get("driver_version"), "pstate": d.get("pstate"), "encoder": num("utilization.encoder"), "limits": limits,
        }


# ------------------------------------------------------------------------- FPS
PRESENTMON = os.path.join(ROOT, "PresentMon", "PresentMon.exe")
# programas que desenham na tela mas não são jogos
FPS_IGNORE = {"dwm.exe", "explorer.exe", "claude.exe", "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe",
              "steamwebhelper.exe", "steam.exe", "discord.exe", "epicgameslauncher.exe", "nvidia app.exe",
              "nvcontainer.exe", "nvidia overlay.exe", "code.exe", "searchhost.exe", "shellexperiencehost.exe",
              "startmenuexperiencehost.exe", "textinputhost.exe", "applicationframehost.exe", "lockapp.exe",
              "librehardwaremonitor.exe", "spotify.exe", "whatsapp.exe", "obs64.exe", "xboxpcapp.exe",
              "gamebar.exe", "widgets.exe", "powertoys.exe", "teams.exe", "ms-teams.exe", "slack.exe",
              "msedgewebview2.exe", "epicwebhelper.exe", "battle.net.exe", "riotclientux.exe",
              "nvidia share.exe", "eadesktop.exe", "ubisoftconnect.exe", "galaxyclient.exe", "vlc.exe",
              # players de vídeo: desenham como jogo, mas não são
              "jellyfin desktop.exe", "jellyfinmediaplayer.exe", "jellyfin media player.exe", "mpv.exe",
              "mpc-hc64.exe", "mpc-hc.exe", "mpc-be64.exe", "potplayermini64.exe", "potplayer.exe", "kodi.exe",
              "plex.exe", "plex htpc.exe", "stremio.exe", "wwahost.exe", "netflix.exe", "primevideo.exe",
              "disney+.exe", "itunes.exe", "applemusic.exe", "obs32.exe", "streamlabs obs.exe",
              # aplicativos que desenham pela placa de vídeo
              "windowsterminal.exe", "gemini.exe", "antigravity.exe", "antigravity ide.exe", "cursor.exe",
              "devenv.exe", "photos.exe", "notepad.exe", "taskmgr.exe", "telegram.exe", "chatgpt.exe",
              "brave.exe", "vivaldi.exe", "notion.exe", "obsidian.exe", "batteryhub.exe"}


def sem_exe(nome):
    return re.sub(r"\.exe$", "", nome, flags=re.I)


class FpsReader(threading.Thread):
    """Roda o PresentMon (Intel) e calcula FPS, 1% low e frametime do jogo em foco."""

    # Sem jogo aberto, o PresentMon fica calado, e isso é normal. Depois de SILENCIO_MAX segundos sem
    # nada, confere se a sessão de captura do Windows ainda existe: se caiu, ele ficou "mudo" e é
    # reiniciado. SILENCIO_TOTAL é só uma garantia.
    SILENCIO_MAX = 45
    SILENCIO_TOTAL = 1800
    QUADRO_MAX_S = 4      # sem quadro novo por esse tempo, o jogo fechou ou parou: o FPS some

    def __init__(self, port=8090):
        super().__init__(daemon=True)
        self.lock = threading.Lock()
        self.frames = {}      # pid -> deque[(t_ms, frametime_ms)]
        self.names = {}       # pid -> exe
        self.visto = {}       # pid -> t_ms do último quadro já entregue às sessões
        self.pid_atual, self.exe_atual = None, None   # jogo mostrado agora (para "fechar jogo")
        self.now_ms = 0.0
        self.ultimo_quadro = time.time()   # no relógio do PC: o now_ms para junto com os quadros
        self.erro = None
        self.ultima_linha = time.time()
        self.proc, self.aberto_em, self.reiniciando = None, time.time(), False
        self.suspeitas = set()              # sessões de captura sem dono na última conferência
        self.ignorado = lambda app: False   # programas marcados como "não é jogo"
        # nome de sessão próprio por porta: duas cópias do painel não derrubam uma à outra
        self.sessao = f"pcmonitor_{port}"

    def _sessao_viva(self):
        try:
            return subprocess.run(["logman", "query", self.sessao, "-ets"], capture_output=True, timeout=10,
                                  creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return True   # não deu para saber: não reinicia à toa

    @staticmethod
    def _logman(*args):
        return subprocess.run(["logman", *args, "-ets"], capture_output=True, text=True, errors="replace", timeout=10,
                              creationflags=subprocess.CREATE_NO_WINDOW).stdout

    @staticmethod
    def _sessoes_lidas():
        """Sessões com um PresentMon vivo lendo. Não dá para usar a porta: outro programa pode ocupá-la."""
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "$ErrorActionPreference='Stop'; Get-CimInstance Win32_Process -Filter \"Name='PresentMon.exe'\" | "
                            "ForEach-Object { '>' + $_.CommandLine }"],
                           capture_output=True, text=True, errors="replace", timeout=20,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        linhas = r.stdout.split("\n>") if r.returncode == 0 else []
        if not linhas or any(not x.strip(">\r\n ") for x in linhas):
            raise RuntimeError("não deu para ver quem lê as sessões de captura")
        return set(re.findall(r"--session_name\s+(\S+)", r.stdout))

    def limpar_orfas(self, listar=None, lendo=None, parar=None):
        """Para as sessões de captura de painéis que já fecharam. Uma sessão sem ninguém lendo fica no
        Windows e pode fazer todas as outras perderem os eventos: o FPS some sem erro nenhum.
        Só para na segunda conferência seguida: outra cópia do painel pode estar abrindo."""
        achadas = set(re.findall(r"(?m)^(pcmonitor_\d+)\s", (listar or (lambda: self._logman("query")))()))
        if self.sessao not in achadas:
            return                          # o logman às vezes devolve a lista incompleta
        sem_dono = achadas - {self.sessao}
        if sem_dono:                        # só procura os donos quando há o que conferir
            sem_dono -= (lendo or self._sessoes_lidas)()
        for n in sem_dono & self.suspeitas:
            print("captura órfã encerrada:", n)
            (parar or (lambda s: self._logman("stop", s)))(n)
        self.suspeitas = sem_dono

    def deve_reiniciar(self, agora, sessao_viva=None):
        calado = agora - self.ultima_linha
        if calado <= self.SILENCIO_MAX:
            return False
        return calado > self.SILENCIO_TOTAL or not (sessao_viva or self._sessao_viva)()

    def _vigia(self):
        voltas = 0
        while True:
            time.sleep(15)
            p = self.proc
            if not p or p.poll() is not None:
                continue
            voltas += 1
            if voltas % 2 == 0 and time.time() - self.ultima_linha > self.SILENCIO_MAX:
                seguro("sessões órfãs", self.limpar_orfas)
            if time.time() - self.aberto_em > 10:
                self.erro = None      # continua aberto: está capturando
            if self.deve_reiniciar(time.time()):
                self.reiniciando = True
                p.kill()

    def run(self):
        from collections import deque
        if not os.path.exists(PRESENTMON):
            self.erro = "PresentMon não encontrado"
            return
        args = [PRESENTMON, "--output_stdout", "--no_console_stats", "--stop_existing_session",
                "--session_name", self.sessao, "--no_track_input", "--no_track_gpu"]
        for ex in sorted(FPS_IGNORE):
            args += ["--exclude", ex]
        threading.Thread(target=self._vigia, daemon=True).start()
        while True:
            try:
                with self.lock:  # o relógio do PresentMon recomeça a cada execução
                    self.frames.clear()
                    self.names.clear()
                    self.visto.clear()
                    self.now_ms = 0.0
                self.ultima_linha = self.aberto_em = time.time()
                p = self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                                 errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
                header, ultima_msg = None, ""
                for line in p.stdout:
                    self.ultima_linha = time.time()
                    cols = line.rstrip("\r\n").lstrip("﻿").split(",")
                    if header is None:
                        if "Application" not in cols:
                            ultima_msg = line.strip() or ultima_msg
                        else:
                            header = {c: i for i, c in enumerate(cols)}
                            i_app, i_pid = header["Application"], header["ProcessID"]
                            i_t = header.get("CPUStartTimeInMs", header.get("TimeInMs"))
                            i_ft = header.get("FrameTime", header.get("MsBetweenPresents"))
                            self.erro = None
                        continue
                    if cols[i_app].startswith("<"):  # "<unknown>": processo sem nome (sistema)
                        continue
                    if cols[i_app].lower() in FPS_IGNORE:  # garantia, além do --exclude do PresentMon
                        continue
                    try:
                        pid, t, ft = int(cols[i_pid]), float(cols[i_t]), float(cols[i_ft])
                    except (ValueError, IndexError):
                        continue
                    with self.lock:
                        dq = self.frames.get(pid)
                        if dq is None:
                            dq = self.frames[pid] = deque()
                            self.names[pid] = cols[i_app]
                        dq.append((t, ft))
                        self.now_ms = max(self.now_ms, t)
                        self.ultimo_quadro = time.time()
                        while dq and dq[0][0] < t - 10000:
                            dq.popleft()
                p.wait()
                if not self.reiniciando:
                    self.erro = ultima_msg or "PresentMon parou"
            except Exception as e:
                self.erro = str(e)
            time.sleep(1 if self.reiniciando else 5)
            self.reiniciando = False

    @staticmethod
    def _foreground_pid():
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        pid = wt.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def snapshot(self):
        with self.lock:
            now = self.now_ms
            if time.time() - self.ultimo_quadro > self.QUADRO_MAX_S:
                self.frames.clear()
                self.names.clear()
                self.visto.clear()
            # descarta processos sem quadros recentes
            for pid in [p for p, dq in self.frames.items() if not dq or dq[-1][0] < now - 3000]:
                self.frames.pop(pid, None)
                self.names.pop(pid, None)
                self.visto.pop(pid, None)
            jogos = {pid: dq for pid, dq in self.frames.items() if not self.ignorado(sem_exe(self.names.get(pid, "?")))}
            if not jogos:
                self.pid_atual = self.exe_atual = None
                return {"fps": None, "erro": self.erro}
            fg = self._foreground_pid()
            recent = {pid: sum(1 for t, _ in dq if t >= now - 2000) for pid, dq in jogos.items()}
            pid = fg if recent.get(fg) else max(recent, key=recent.get)
            dq = list(self.frames[pid])
            name = self.names.get(pid, "?")
            # quadros novos desde a última leitura (para o 1% low e a média da sessão inteira)
            desde = self.visto.get(pid, -1.0)
            novos = [ft for t, ft in dq if t > desde]
            self.visto[pid] = dq[-1][0]
            self.pid_atual, self.exe_atual = pid, name
        last = [ft for t, ft in dq if t >= now - 1000] or [ft for _, ft in dq[-10:]]
        avg = sum(last) / len(last)
        fts = sorted(ft for _, ft in dq)
        p99 = fts[min(len(fts) - 1, int(len(fts) * 0.99))]
        return {
            "fps": round(1000 / avg, 1) if avg > 0 else None,
            "low1": round(1000 / p99, 1) if p99 > 0 else None,
            "frametime": round(avg, 2),
            "app": sem_exe(name),
            "erro": None,
            "_novos": novos,  # uso interno (sessões); não vai para a página
        }


# ---------------------------------------------------------------------- HWiNFO
HWINFO_TYPES = {0: "none", 1: "temp", 2: "volt", 3: "fan", 4: "current", 5: "power", 6: "clock", 7: "usage", 8: "other"}


def _cstr(b):
    return b.split(b"\x00", 1)[0].decode("cp1252", "replace")


def read_hwinfo():
    """Lê a memória compartilhada do HWiNFO. Devolve (sensores, leituras) ou None."""
    try:
        head = mmap.mmap(-1, 44, tagname="Global\\HWiNFO_SENS_SM2", access=mmap.ACCESS_READ)
    except OSError:
        return None
    try:
        hdr = head[:44]
    finally:
        head.close()
    sig, ver, rev, poll, s_off, s_size, s_num, r_off, r_size, r_num = struct.unpack("<IIIqIIIIII", hdr)
    if sig != 0x53695748 or r_num == 0:  # 'HWiS'; 'DEAD' quando o HWiNFO fecha
        return None
    total = r_off + r_size * r_num
    try:
        mm = mmap.mmap(-1, total, tagname="Global\\HWiNFO_SENS_SM2", access=mmap.ACCESS_READ)
    except OSError:
        return None
    try:
        raw = mm[:total]
    finally:
        mm.close()
    sensors = []
    for i in range(s_num):
        o = s_off + i * s_size
        user = _cstr(raw[o + 136:o + 264]) or _cstr(raw[o + 8:o + 136])
        sensors.append(user)
    readings = []
    for i in range(r_num):
        o = r_off + i * r_size
        rtype, sidx, rid = struct.unpack_from("<III", raw, o)
        label = _cstr(raw[o + 140:o + 268]) or _cstr(raw[o + 12:o + 140])
        unit = _cstr(raw[o + 268:o + 284])
        value, vmin, vmax, vavg = struct.unpack_from("<dddd", raw, o + 284)
        readings.append({
            "type": HWINFO_TYPES.get(rtype, "other"), "sensor": sensors[sidx] if sidx < len(sensors) else "?",
            "label": label, "unit": unit, "value": value, "min": vmin, "max": vmax, "avg": vavg,
        })
    return {"age": time.time() - poll if poll > 1e9 else None, "readings": readings}


LHM_URL = "http://127.0.0.1:8085/data.json"
LHM_TYPES = {"Temperature": "temp", "Voltage": "volt", "Fan": "fan", "Current": "current", "Power": "power",
             "Clock": "clock", "Load": "usage"}


def _lhm_num(s):
    m = re.match(r"\s*(-?[\d.,]+)\s*(.*)", s or "")
    if not m:
        return None, ""
    return float(m.group(1).replace(",", ".")), m.group(2).strip()


def read_lhm():
    """Lê o servidor web do LibreHardwareMonitor (só em 127.0.0.1). Mesmo formato do HWiNFO."""
    try:
        with urllib.request.urlopen(LHM_URL, timeout=0.8) as r:
            tree = json.load(r)
    except Exception:
        return None
    readings, names = [], {}

    def walk(node, hw_name, hw_id):
        if node.get("HardwareId"):
            hw_id = node["HardwareId"]
            hw_name = re.sub(r"\s+", " ", node.get("Text", "").replace("\x00", "")).strip()
            # vários aparelhos com o mesmo nome (ex.: dois SSDs iguais) ganham número
            n = names.setdefault(hw_name, [])
            if hw_id not in n:
                n.append(hw_id)
            if len(n) > 1 or re.match(r"/(nvme|hdd|ata|ssd)/", hw_id):
                hw_name = f"{hw_name} #{int(hw_id.rstrip('/').split('/')[-1]) + 1}" if hw_id.split("/")[-1].isdigit() else hw_name
        if node.get("SensorId") and node.get("Type"):
            v, unit = _lhm_num(node.get("Value"))
            if v is not None:
                vmin, _ = _lhm_num(node.get("Min"))
                vmax, _ = _lhm_num(node.get("Max"))
                readings.append({
                    "type": LHM_TYPES.get(node["Type"], "other"), "sensor": hw_name, "hwid": hw_id,
                    "label": node.get("Text", "").strip(), "unit": unit, "value": v,
                    "min": vmin if vmin is not None else v, "max": vmax if vmax is not None else v, "avg": v,
                })
        for c in node.get("Children") or []:
            walk(c, hw_name, hw_id)

    walk(tree, "", "")
    return {"age": 0, "readings": readings, "source": "lhm"} if readings else None


def pick(readings, *, type_=None, label=None, sensor=None, unit=None):
    for r in readings:
        if type_ and r["type"] != type_:
            continue
        if unit and r["unit"] != unit:
            continue
        if label and not re.search(label, r["label"], re.I):
            continue
        if sensor and not re.search(sensor, r["sensor"], re.I):
            continue
        return r
    return None


def saude_ssd(rd, hwid):
    """Vida, gravações e espaço que o próprio SSD informa (só pelo LibreHardwareMonitor)."""
    v = {r["label"]: r["value"] for r in rd if hwid and r.get("hwid") == hwid and r["type"] != "temp"}

    def num(label, div=1, casas=None):
        return round(v[label] / div, casas) if label in v else None
    return {
        "vida": num("Life"), "gravadoTB": num("Data Written", 1000, 1), "lidoTB": num("Data Read", 1000, 1),
        "horas": num("Power On Hours"), "livreGB": num("Free Space"), "totalGB": num("Total Space"),
        "reserva": num("Available Spare"), "reservaMin": num("Available Spare Threshold"),
    }


def summarize_hwinfo(hw):
    rd = hw["readings"]
    out = {}

    def val(r):
        return round(r["value"], 1) if r else None

    out["cpuTemp"] = val(pick(rd, type_="temp", label=r"^CPU Package$")) or val(pick(rd, type_="temp", label=r"^Core Max$"))
    out["cpuTempMax"] = (pick(rd, type_="temp", label=r"^CPU Package$") or {}).get("max")
    out["cpuPower"] = val(pick(rd, type_="power", label=r"^CPU Package( Power)?$"))
    vc = pick(rd, type_="volt", label=r"^Vcore$") or pick(rd, type_="volt", label=r"VID")
    out["cpuVcore"] = round(vc["value"], 3) if vc else None

    p_cl, e_cl = [], []
    for r in rd:
        if r["type"] != "clock":
            continue
        m = re.match(r"^([PE])-core\s*#?\d+( Clock)?$", r["label"], re.I)
        if m:
            (p_cl if m.group(1).upper() == "P" else e_cl).append(r["value"])
    if not p_cl:  # CPUs sem P/E
        p_cl = [r["value"] for r in rd if r["type"] == "clock" and re.match(r"^(CPU )?Core #?\d+( Clock)?$", r["label"])]
    out["pClock"] = round(max(p_cl)) if p_cl else None
    out["eClock"] = round(max(e_cl)) if e_cl else None

    out["gpuHotspot"] = val(pick(rd, type_="temp", label=r"Hot ?Spot"))
    out["gpuMemJunction"] = val(pick(rd, type_="temp", label=r"Memory Junction"))
    out["mbTemp"] = val(pick(rd, type_="temp", label=r"^(Motherboard|System|Mainboard)"))

    fans = []
    for r in rd:
        if r["type"] == "fan" and r["value"] > 0 and not re.search(r"GPU|NVIDIA|Radeon", r["sensor"] + r["label"], re.I):
            fans.append({"label": r["label"].replace("Fan #", "Fan "), "rpm": round(r["value"])})
    out["fans"] = fans[:8]

    drives = []
    for r in rd:
        hwinfo_drive = re.search(r"S\.M\.A\.R\.T|Drive", r["sensor"]) and r["label"] == "Drive Temperature"
        lhm_drive = re.match(r"/(nvme|hdd|ata|ssd)/", r.get("hwid", "")) and r["label"] in ("Composite Temperature", "Temperature")
        if r["type"] == "temp" and (hwinfo_drive or lhm_drive):
            name = re.sub(r"^S\.M\.A\.R\.T\.:\s*", "", r["sensor"])
            name = re.sub(r"\s*\(.*\)$", "", name)
            name = re.sub(r"\s+", " ", re.sub(r"\b(NVMe|SSD|Solid State Drive)\b", " ", name)).strip()
            drives.append({"name": name, "temp": round(r["value"]), **saude_ssd(rd, r.get("hwid"))})
    out["drives"] = drives[:4]

    fps = pick(rd, unit="FPS", label=r"Framerate|FPS") or pick(rd, unit="FPS")
    out["fps"] = val(fps)
    ft = pick(rd, unit="ms", label=r"Frame ?time")
    out["frametime"] = val(ft)
    fps_low = pick(rd, unit="FPS", label=r"1%")
    out["fps1"] = val(fps_low)
    return out


# ----------------------------------------------------------------- baterias
# BatteryHub (Wireless Device Battery Monitor, github.com/krisgfx9) grava este arquivo.
BATERIA_JSON = os.path.join(os.environ.get("LOCALAPPDATA", ""), "WirelessBattery", "status.json")


def read_baterias():
    try:
        with open(BATERIA_JSON, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    try:
        from datetime import datetime
        idade = time.time() - datetime.fromisoformat(d.get("updated", "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        idade = None
    devs = []
    for x in d.get("devices") or []:
        d1 = {k: x.get(k) for k in ("name", "kind", "via", "percent", "charging", "asleep", "connected", "low")}
        if not isinstance(d1["percent"], (int, float)) or d1["percent"] < 0:
            d1["percent"] = None      # -1: o aparelho não informa a carga (ex.: DualSense por Bluetooth)
        devs.append(d1)
    return {"idade": round(idade) if idade is not None else None, "devices": devs}


# ----------------------------------------------------------- configuração local
# config.local.json fica fora do GitHub (chaves de API, endereços da sua rede).
# Veja config.exemplo.json. Mudanças valem sem reiniciar o painel.
CONFIG_PATH = os.path.join(ROOT, "config.local.json")
CONFIG_PADRAO = {
    "alertas": {
        "gpu_temp": 83,           # °C
        "cpu_temp": 90,           # °C
        "bateria": 15,            # % ou menos
        "gpu_termico_s": 10,      # segundos seguidos limitada por temperatura
        "ssd_vida": 10,           # % de vida restante de um SSD, ou menos
        "g5_disco": 90,           # % de uso de um disco do servidor
        "folga": 3,               # °C abaixo do limite para o alerta de temperatura sumir
    },
    "g5": {"url": None, "nome": None},  # ex.: http://192.168.0.10/status.json, "Servidor"
    "enderecos": [],                  # nomes extras usados para abrir o painel, ex.: ["pc.minharede.net"]
    "https": True,                    # https com certificado próprio do PC (dados/https); precisa do cryptography
    "controles": {"ligado": False},   # liga os botões que mexem no PC (mídia, volume, energia, fechar jogo)
    "energia": {
        "preco_kwh": None,        # R$ por kWh com impostos; sem ele, o custo não aparece
        "resto_w": 60,            # estimativa do resto do PC (placa-mãe, RAM, SSDs, ventoinhas)
        "eficiencia_fonte": 0.9,  # perdas da fonte
    },
}
_cfg = {"mtime": None, "dados": CONFIG_PADRAO}


def _mesclar(base, extra):
    out = dict(base)
    for k, v in (extra or {}).items():
        out[k] = _mesclar(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def config():
    try:
        mt = os.path.getmtime(CONFIG_PATH)
    except OSError:
        mt = None
    if mt != _cfg["mtime"]:
        _cfg["mtime"] = mt
        try:
            with open(CONFIG_PATH, encoding="utf-8-sig") as f:
                _cfg["dados"] = _mesclar(CONFIG_PADRAO, json.load(f))
        except (OSError, ValueError):
            _cfg["dados"] = CONFIG_PADRAO
    return _cfg["dados"]


# ------------------------------------------------------- servidor G5 (opcional)
class G5Reader(threading.Thread):
    """Lê o status.json do portal do servidor a cada 15 s, se configurado."""

    def __init__(self):
        super().__init__(daemon=True)
        self.dados, self.ok_em, self.falhas = None, None, 0

    def run(self):
        while True:
            url = config()["g5"].get("url")
            if url:
                try:
                    with urllib.request.urlopen(url, timeout=5) as r:
                        self.dados = json.load(r)
                    self.ok_em, self.falhas = time.time(), 0
                except Exception:
                    self.falhas += 1
            else:
                self.dados, self.ok_em, self.falhas = None, None, 0
            time.sleep(15)

    def snapshot(self):
        if not config()["g5"].get("url"):
            return None
        d = self.dados or {}
        discos = {k: v.get("uso_pct") for k, v in (d.get("discos") or {}).items() if isinstance(v, dict)}
        return {
            "nome": config()["g5"].get("nome") or "Servidor",
            "online": self.falhas < 3,  # 3 falhas seguidas (45 s) antes de alarmar
            "idade": round(time.time() - self.ok_em) if self.ok_em else None,
            "temp": d.get("temp_c"), "cpu": d.get("cpu_pct"),
            "containers": d.get("containers"),
            "foraDoAr": sorted(k for k, v in (d.get("servicos") or {}).items() if v is False),
            "discos": discos,
            "torrent": d.get("torrent"),
        }


# ---------------------------------------------------------------------- alertas
class Alertas:
    """Regras de alerta. O tablet cuida do som, do pisca e do silêncio."""

    def __init__(self):
        self.ativos = {}          # id -> desde (timestamp)
        self.termico_desde = None

    def avaliar(self, snap, g5):
        lim = config()["alertas"]
        agora = time.time()
        novos = {}  # id -> (nivel, titulo, detalhe)

        def temp(id_, nome, valor, limite):
            if valor is None:
                return
            ja = id_ in self.ativos
            if valor >= limite or (ja and valor > limite - lim["folga"]):
                novos[id_] = ("critico", f"{nome} {round(valor)}°C", f"limite {limite}°C")

        temp("gpu_temp", "GPU", (snap.get("gpu") or {}).get("temp"), lim["gpu_temp"])
        temp("cpu_temp", "CPU", (snap.get("cpu") or {}).get("temp"), lim["cpu_temp"])

        if "TÉRMICO" in ((snap.get("gpu") or {}).get("limits") or []):
            self.termico_desde = self.termico_desde or agora
            seg = agora - self.termico_desde
            if seg >= lim["gpu_termico_s"]:
                novos["gpu_termico"] = ("critico", "GPU limitada por temperatura", f"há {round(seg)} s")
        else:
            self.termico_desde = None

        for d in ((snap.get("baterias") or {}).get("devices") or []):
            p = d.get("percent")
            if p is not None and p <= lim["bateria"] and not d.get("charging") and d.get("connected") is not False:
                novos[f"bat:{d.get('name')}"] = ("aviso", f"Bateria {p}%", d.get("name") or "dispositivo")

        for d in ((snap.get("hw") or {}).get("drives") or []):
            vida, res, minimo = d.get("vida"), d.get("reserva"), d.get("reservaMin")
            if res is not None and minimo is not None and res < minimo:
                novos[f"ssd:{d['name']}"] = ("critico", "SSD no fim: faça backup", f"{d['name']} · reserva em {res}%")
            elif vida is not None and vida <= lim["ssd_vida"]:
                novos[f"ssd:{d['name']}"] = ("aviso", f"SSD com {vida}% de vida", d["name"])

        if g5:
            if not g5["online"]:
                novos["g5_off"] = ("critico", "Servidor G5 sem resposta", "o portal não responde")
            else:
                parados = (g5.get("containers") or {}).get("parados") or []
                if parados:
                    novos["g5_cont"] = ("critico", f"G5: {len(parados)} container(s) parado(s)",
                                        ", ".join(map(str, parados[:4])))
                if g5["foraDoAr"]:
                    novos["g5_serv"] = ("critico", "G5: serviço fora do ar", ", ".join(g5["foraDoAr"][:4]))
                for nome, uso in g5["discos"].items():
                    if uso is not None and uso >= lim["g5_disco"]:
                        novos[f"g5_disco:{nome}"] = ("aviso", f"G5: disco {nome} em {uso}%", f"limite {lim['g5_disco']}%")

        self.ativos = {k: self.ativos.get(k, agora) for k in novos}
        return [{"id": k, "nivel": n, "titulo": t, "detalhe": dt, "desde": self.ativos[k]}
                for k, (n, t, dt) in novos.items()]


# --------------------------------------------------------------------- amostragem
def sampler(gpu, fps, g5, sessoes, win, jf, ven):
    alertas = Alertas()
    ultima_limpeza = time.time()
    q = Pdh()
    q.add("cpu", r"\Processor Information(_Total)\% Processor Utility")
    q.add("cpuTime", r"\Processor Information(_Total)\% Processor Time")
    q.add("perf", r"\Processor Information(_Total)\% Processor Performance")
    q.add("cores", r"\Processor Information(*)\% Processor Utility")
    q.add("netRx", r"\Network Interface(*)\Bytes Received/sec")
    q.add("netTx", r"\Network Interface(*)\Bytes Sent/sec")
    q.add("diskR", r"\PhysicalDisk(_Total)\Disk Read Bytes/sec")
    q.add("diskW", r"\PhysicalDisk(_Total)\Disk Write Bytes/sec")
    q.add("procs", r"\System\Processes")
    q.collect()
    time.sleep(INTERVAL)

    base_mhz = 2100
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "(Get-CimInstance Win32_Processor | Select -First 1 | ConvertTo-Json -Compress)"],
                             capture_output=True, text=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        info = json.loads(out.stdout)
        base_mhz = info.get("MaxClockSpeed") or base_mhz
        cpu_name = re.sub(r"\(R\)|\(TM\)|13th Gen |\d+th Gen |CPU|Processor", "", info.get("Name", "")).strip()
        cpu_name = re.sub(r"\s+", " ", cpu_name.replace("Intel Core", "Core"))
        threads = info.get("NumberOfLogicalProcessors")
        cores = info.get("NumberOfCores")
    except Exception:
        cpu_name, threads, cores = "CPU", None, None

    emu = nomes.Emuladores()

    def coletar():
        nonlocal ultima_limpeza
        q.collect()
        cpu = q.value("cpu")
        if cpu is None:
            cpu = q.value("cpuTime")
        perf = q.value("perf")
        cores_util = {k: v for k, v in q.array("cores").items() if "_Total" not in k}
        core_list = []
        for k, v in cores_util.items():
            m = re.match(r"(\d+),(\d+)", k)
            if m:
                core_list.append((int(m.group(1)), int(m.group(2)), v))
        core_list.sort()
        rx = sum(v for k, v in q.array("netRx").items() if not re.search(r"loopback|isatap|teredo", k, re.I))
        tx = sum(v for k, v in q.array("netTx").items() if not re.search(r"loopback|isatap|teredo", k, re.I))

        hw = seguro("sensores", lambda: read_lhm() or read_hwinfo())
        if hw and (hw.get("age") or 0) > LEITURA_MAX_S:
            hw = None                 # HWiNFO aberto, mas sem atualizar
        hws = seguro("resumo", lambda: summarize_hwinfo(hw)) if hw else None

        snap = {
            "ts": time.time(),
            "uptime": uptime_s(),
            "cpu": {
                "name": cpu_name, "cores": cores, "threads": threads,
                "util": min(cpu, 100) if cpu is not None else None,
                "clock": round(base_mhz * perf / 100) if perf else None,
                "coreUtil": [round(min(v, 100)) for _, _, v in core_list],
            },
            "gpu": seguro("gpu", gpu.snapshot),
            "mem": memory(),
            "net": {"rx": rx * 8 / 1e6, "tx": tx * 8 / 1e6},
            "disk": {"read": (q.value("diskR") or 0) / 1e6, "write": (q.value("diskW") or 0) / 1e6},
            "hw": hws,
            "fps": seguro("fps", fps.snapshot, {"fps": None, "erro": "falha ao ler o FPS"}),
            "baterias": seguro("baterias", read_baterias),
            "hwinfo": hw is not None,
            "fonte": (hw.get("source", "hwinfo") if hw else None),
        }
        if hws:
            snap["cpu"]["temp"] = hws["cpuTemp"]
            snap["cpu"]["tempMax"] = hws["cpuTempMax"]
            snap["cpu"]["power"] = hws["cpuPower"]
            snap["cpu"]["pClock"] = hws["pClock"]
            snap["cpu"]["eClock"] = hws["eClock"]
        snap["g5"] = seguro("g5", g5.snapshot)
        snap["alertas"] = seguro("alertas", lambda: alertas.avaliar(snap, snap["g5"]), [])
        novos = snap["fps"].pop("_novos", None)
        if snap["fps"].get("app"):      # emulador: o nome do jogo que está dentro dele
            snap["fps"]["titulo"] = seguro("emulador", lambda: emu.jogo(snap["fps"]["app"], fps.pid_atual))
        try:
            sessoes.tick(snap, novos)
            if time.time() - ultima_limpeza > 86400:
                sessoes.limpar()
                ultima_limpeza = time.time()
        except Exception as e:  # nunca derrubar o painel por causa do histórico
            print("sessoes:", e)
        snap["sessao"] = sessoes.atual_resumo()
        snap["midia"] = seguro("midia", lambda: controles.midia_atual(win, jf))
        ligado = bool(config()["controles"].get("ligado"))
        som = None
        if ligado and win:
            seguro("volume do jogo", lambda: win.seguir_jogo(fps.pid_atual, fps.exe_atual))
            som = seguro("volume do jogo", win.som_do_jogo)
            if som:
                som["nome"] = sessoes.nome(seguro("emulador", lambda: emu.jogo(som["app"], som["pid"])) or som["app"])
        snap["controles"] = {
            "ligado": ligado,
            "energia": controles.energia_snapshot() if ligado else None,
            "jogo": {"app": fps.exe_atual, "pid": fps.pid_atual} if fps.pid_atual else None,
            "ventoinhas": ven.snapshot() if ligado else None,
            "som": som,
        }
        with state_lock:
            state.clear()
            state.update(snap)
            state["_raw"] = hw["readings"] if hw else []

    while True:
        t0 = time.time()
        seguro("coleta", coletar)     # se falhar, o "ts" fica velho e a página avisa
        time.sleep(max(0.05, INTERVAL - (time.time() - t0)))


# ------------------------------------------------------------------------- HTTP
def host_permitido(host):
    """O endereço digitado é deste PC? Barra o site que aponta o próprio domínio para cá ("DNS
    rebinding"): nesse ataque o navegador manda o nome do site, nunca o IP ou o nome do PC."""
    host = (host or "").strip().lower()
    host = host[1:].split("]")[0] if host.startswith("[") else host.rsplit(":", 1)[0] if ":" in host else host
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    pc = NOME_PC.lower()
    return host in {"localhost", pc, pc + ".local", *(str(e).lower() for e in config().get("enderecos") or [])}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=STATIC, **kw)

    def log_message(self, *a):
        pass

    def _http_simples(self):
        """Com o https ligado, o http (sem TLS) de outro aparelho só entrega o ca.crt e manda o
        resto para o https. No próprio PC o http continua normal. Devolve True se já respondeu."""
        if self.server.tls is None or https_local.eh_https(self) or self.client_address[0] in ("127.0.0.1", "::1"):
            return False
        if self.path.split("?")[0] == "/ca.crt":
            self._ca()
            return True
        host = self.headers.get("Host") or "localhost"
        self.send_response(301)
        self.send_header("Location", f"https://{host}{self.path}")
        self.send_header("Content-Length", "0")
        self.end_headers()
        return True

    def _ca(self):
        try:
            with open(os.path.join(ROOT, "dados", "https", "ca.crt"), "rb") as f:
                corpo = f.read()
        except OSError:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-x509-ca-cert")
        self.send_header("Content-Disposition", 'attachment; filename="pcmonitor-ca.crt"')
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_HEAD(self):
        if self._http_simples():
            return
        return super().do_HEAD()

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    pin = None

    def eh_local(self):
        """Pedido feito no próprio PC. O Host também conta: um proxy no PC repassa pedidos de fora."""
        host = (self.headers.get("Host") or "").lower()
        return (self.client_address[0] in ("127.0.0.1", "::1")
                and re.fullmatch(r"(127\.0\.0\.1|localhost|\[::1\])(:\d+)?", host) is not None)

    def _host_errado(self):
        if host_permitido(self.headers.get("Host")):
            return False
        self._json({"ok": False, "msg": "endereço não reconhecido; acrescente em \"enderecos\" no config.local.json"}, 403)
        return True

    def do_GET(self):
        if self._http_simples():
            return
        if self.path.startswith("/api/") and self._host_errado():
            return
        if self.path.split("?")[0] == "/ca.crt":
            return self._ca()
        if self.path.startswith("/api/stats"):
            with state_lock:
                snap = {k: v for k, v in state.items() if k != "_raw"}
            snap["idade"] = round(time.time() - snap["ts"], 1) if snap.get("ts") else None
            snap["pin"] = {"existe": bool(self.pin and self.pin.existe), "local": self.eh_local()}
            return self._json(snap)
        m = re.match(r"/api/jellyfin/imagem/([0-9a-f]{32})$", self.path)
        if m:
            try:
                corpo, tipo = self.jf.imagem(m.group(1))
            except Exception:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Cache-Control", "max-age=86400")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
            return
        m = re.match(r"/api/sessoes(?:/(\d+))?/?(?:\?.*)?$", self.path)
        if m:
            if m.group(1):
                d = self.sessoes.detalhe(int(m.group(1)))
                if d is None:
                    return self.send_error(404)
                return self._json(d)
            mes = re.search(r"[?&]mes=(\d{4}-\d\d)(?:&|$)", self.path)
            return self._json(self.sessoes.lista(mes=mes and mes.group(1)))
        if self.path.startswith("/api/sensors"):
            with state_lock:
                raw = list(state.get("_raw", []))
            return self._json([{**r, "value": round(r["value"], 2), "min": round(r["min"], 2),
                                "max": round(r["max"], 2)} for r in raw])
        return super().do_GET()

    def do_POST(self):
        if self._http_simples():
            return
        # lê o pedido antes de recusar: fechar sem ler derruba a conexão e a resposta pode não chegar
        try:
            corpo = self.rfile.read(max(0, min(int(self.headers.get("Content-Length") or 0), 10000)))
        except ValueError:
            return self.send_error(400)
        if self.path != "/api/controle":
            return self.send_error(404)
        # cabeçalho próprio: um site qualquer aberto no navegador não consegue mandar (o CORS barra)
        if self.headers.get("X-PC-Monitor") != "1":
            return self.send_error(403)
        if self._host_errado():
            return
        try:
            pedido = json.loads(corpo or b"{}")
            acao = pedido.get("acao")
            if acao in ("criar_pin", "remover_pin"):
                if not self.eh_local():
                    return self._json({"ok": False, "msg": "o PIN só muda no próprio PC, em http://127.0.0.1"}, 403)
                if acao == "criar_pin":
                    self.pin.criar(pedido.get("valor"))
                else:
                    self.pin.remover()
                return self._json({"ok": True, "msg": "PIN criado" if acao == "criar_pin" else "PIN removido"})
            if self.pin and not self.eh_local():
                self.pin.conferir(self.client_address[0], self.headers.get("X-PC-Monitor-Pin"))
            if acao in self.ACOES_HISTORICO:     # só mexem no histórico do painel, não no PC
                return self._json({"ok": True, "msg": self._historico(acao, pedido.get("valor"))})
            if not config()["controles"].get("ligado"):
                return self._json({"ok": False, "msg": "controles desligados no config.local.json"}, 403)
            msg = self._acao(acao, pedido.get("valor"))
            return self._json({"ok": True, "msg": msg})
        except PinErrado as e:
            return self._json({"ok": False, "pin": True, "msg": str(e)}, 401)
        except Bloqueado as e:
            return self._json({"ok": False, "msg": str(e)}, 429)
        except Exception as e:
            return self._json({"ok": False, "msg": str(e)}, 400)

    ACOES_HISTORICO = ("nao_e_jogo", "e_jogo", "renomear")

    def _historico(self, acao, valor):
        nome = None
        if acao == "renomear":
            valor, nome = valor.get("app"), str(valor.get("nome") or "")
        app = str(valor or "").strip()
        if not app:
            raise ValueError("faltou o programa")
        if acao == "renomear":
            self.sessoes.renomear(app, nome)
            return "nome: " + self.sessoes.nome(app)
        self.sessoes.ignorar(app, acao == "nao_e_jogo")
        return f"{app}: " + ("não conta mais como jogo" if acao == "nao_e_jogo" else "voltou a contar como jogo")

    def _acao(self, acao, valor):
        with state_lock:
            midia = state.get("midia") or {}
        if acao in ("toggle", "next", "prev", "seek", "legenda"):
            if midia.get("fonte") == "jellyfin":
                if not midia.get("controlavel"):
                    raise RuntimeError("esse aparelho não aceita controle remoto pelo Jellyfin")
                self.jf.comando(midia["sessao"], acao, valor)
            elif acao == "legenda":
                raise RuntimeError("legenda só pelo Jellyfin")
            else:
                self.win.comando(f"seek {float(valor)}" if acao == "seek" else acao)
            return "ok"
        if acao == "volume":
            self.win.comando(f"vol {max(0, min(100, int(valor)))}")
            return "ok"
        if acao == "mudo":
            self.win.comando("mudo")
            return "ok"
        if acao == "volume_jogo":
            self.win.volume_jogo(valor.get("pid"), valor.get("volume"))
            return "ok"
        if acao == "mudo_jogo":
            self.win.mudo_jogo(valor)
            return "ok"
        if acao == "clipe":
            controles.clipe_nvidia()
            return "clipe pedido (Alt+F10)"
        if acao == "energia":
            return "plano: " + controles.trocar_plano("desempenho" if valor == "desempenho" else "equilibrado")
        if acao == "ventoinhas":
            self.ven.mudar("maximo" if valor == "maximo" else "curva")
            return "ventoinhas no máximo" if valor == "maximo" else "ventoinhas na curva do painel"
        if acao == "fechar_jogo":
            pid, exe = self.fps.pid_atual, self.fps.exe_atual
            if not pid or int(valor or 0) != pid:
                raise RuntimeError("o jogo mudou; confira e tente de novo")
            controles.fechar_processo(pid, exe)
            return f"{exe} fechado"
        raise ValueError(f"ação desconhecida: {acao}")

    def end_headers(self):
        if self.path.endswith((".woff2", ".mp4")):
            self.send_header("Cache-Control", "max-age=604800")
        elif not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8090)
    args = ap.parse_args()
    gpu = GpuReader()
    gpu.start()
    fps = FpsReader(args.port)
    g5 = G5Reader()
    g5.start()
    Handler.sessoes = sessoes = Sessoes(os.path.join(ROOT, "dados"), config, {sem_exe(x) for x in FPS_IGNORE})
    fps.ignorado = sessoes.ignorado
    # só para o próprio programa: o jogo dentro de um emulador já vem com o nome certo
    sessoes.achar_nome = lambda app: (nomes.do_caminho(nomes.caminho_do_processo(fps.pid_atual))
                                      if app == sem_exe(fps.exe_atual or "") else None)
    Handler.pin = Pin(os.path.join(ROOT, "dados"))
    Handler.win = win = controles.MidiaWindows()
    win.start()
    Handler.jf = jf = controles.Jellyfin(config)
    jf.start()
    Handler.fps = fps
    fps.start()
    Handler.ven = ven = Ventoinhas(os.path.join(ROOT, "dados"), config, temperaturas)
    ven.start()
    threading.Thread(target=sampler, args=(gpu, fps, g5, sessoes, win, jf, ven), daemon=True).start()
    tls = None
    if config().get("https", True):
        tls, motivo = https_local.preparar(os.path.join(ROOT, "dados", "https"))
        if tls is None:
            print("HTTPS desligado:", motivo)
    srv = https_local.Servidor(("0.0.0.0", args.port), Handler, tls)
    print(f"PC Monitor em {'https' if tls else 'http'}://{https_local.ips_do_pc()[0]}:{args.port}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
