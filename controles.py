"""Controles do PC pelo tablet e cartão de mídia.

  * MidiaWindows: roda ferramentas/midia.ps1 (mídia do Windows + volume) e manda comandos para ele.
  * Jellyfin: lê /Sessions do servidor Jellyfin (se configurado) e controla a reprodução.
  * acoes: clipe da NVIDIA (Alt+F10), plano de energia e fechar o jogo detectado.

Os controles só funcionam com "controles": {"ligado": true} no config.local.json.
"""

import ctypes
import glob
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.request
import winreg

ROOT = os.path.dirname(os.path.abspath(__file__))
MIDIA_PS1 = os.path.join(ROOT, "ferramentas", "midia.ps1")
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EQUILIBRADO = "381b4222-f694-41f0-9685-ff5bb260df2e"   # GUID fixo do Windows

# nunca fechar estes, mesmo que apareçam no FPS
PROTEGIDOS = {"python.exe", "pythonw.exe", "explorer.exe", "dwm.exe", "csrss.exe", "winlogon.exe",
              "svchost.exe", "lsass.exe", "services.exe", "system", "presentmon.exe"}


# ------------------------------------------------------------- mídia do Windows
class MidiaWindows(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.estado, self.proc, self.erro = {}, None, None
        self.lock = threading.Lock()
        self.exes = {}      # pid -> programa, dos jogos que já apareceram

    def run(self):
        while True:
            try:
                self.proc = subprocess.Popen(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", MIDIA_PS1],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf-8", errors="replace", creationflags=SEM_JANELA)
                for linha in self.proc.stdout:
                    try:
                        d = json.loads(linha.lstrip("﻿"))
                    except ValueError:
                        continue
                    if "erro" in d:
                        self.erro = d["erro"]
                    else:
                        d["recebido"] = time.time()
                        self.estado, self.erro = d, None
                self.proc.wait()
            except Exception as e:
                self.erro = str(e)
            self.estado = {}
            time.sleep(5)

    def comando(self, texto):
        with self.lock:
            p = self.proc
            if not p or p.poll() is not None:
                raise RuntimeError("ajudante de mídia não está rodando")
            p.stdin.write(texto + "\n")
            p.stdin.flush()

    def snapshot(self):
        d = self.estado
        if not d or time.time() - d.get("recebido", 0) > 5:
            return None
        return d

    # ---- volume só do jogo
    def seguir_jogo(self, pid, exe):
        """Diz ao ajudante qual é o jogo. Sem jogo na tela (pausado, minimizado) ele continua no último,
        até o programa fechar: é justamente quando se está vendo um vídeo que o volume faz falta."""
        d = self.snapshot()
        if not pid or not d:
            return
        self.exes[pid] = exe
        if d.get("jogoPid") != pid:
            self.comando(f"jogo {int(pid)}")

    def som_do_jogo(self):
        """volume None = o jogo está aberto, mas ainda não tocou som nenhum."""
        d = self.snapshot()
        pid = d and d.get("jogoPid")
        if not pid:
            return None
        return {"pid": pid, "app": re.sub(r"\.exe$", "", self.exes.get(pid) or "jogo", flags=re.I),
                "volume": d.get("jogoVol"), "mudo": bool(d.get("jogoMudo"))}

    def _conferir_jogo(self, pid):
        j = self.som_do_jogo()
        if not j or not pid or int(pid) != j["pid"]:
            raise RuntimeError("o jogo mudou; confira e tente de novo")
        if j["volume"] is None:
            raise RuntimeError("o jogo ainda não tocou nenhum som")
        return j["pid"]

    def volume_jogo(self, pid, volume):
        self.comando(f"voljogo {self._conferir_jogo(pid)} {max(0, min(100, int(volume)))}")

    def mudo_jogo(self, pid):
        self.comando(f"mudojogo {self._conferir_jogo(pid)}")


# --------------------------------------------------------------------- Jellyfin
class Jellyfin(threading.Thread):
    def __init__(self, config):
        super().__init__(daemon=True)
        self.config = config
        self.sessoes, self.erro = [], None
        self.streams = {}   # item -> lista de legendas
        self.host = socket.gethostname().lower()

    def _cfg(self):
        j = self.config().get("jellyfin") or {}
        return (j.get("url") or "").rstrip("/"), j.get("api_key")

    def _req(self, caminho, metodo="GET", corpo=None, bruto=False):
        url, chave = self._cfg()
        dados = json.dumps(corpo).encode() if corpo is not None else (b"" if metodo == "POST" else None)
        r = urllib.request.Request(url + caminho, data=dados, method=metodo, headers={
            "Authorization": f'MediaBrowser Token="{chave}"', "Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=5) as resp:
            b = resp.read()
            if bruto:
                return b, resp.headers.get("Content-Type", "image/jpeg")
            return json.loads(b) if b else None

    def run(self):
        while True:
            url, chave = self._cfg()
            if url and chave:
                try:
                    self.sessoes = [s for s in (self._req("/Sessions?activeWithinSeconds=600") or [])
                                    if s.get("NowPlayingItem")]
                    self.erro = None
                except Exception as e:
                    self.sessoes, self.erro = [], str(e)
            else:
                self.sessoes = []
            time.sleep(2)

    def _legendas(self, s):
        """Todas as legendas do que está tocando. A sessão já traz a lista; se não trouxer, pergunta uma vez."""
        it = s["NowPlayingItem"]
        streams = it.get("MediaStreams")
        if streams is None:
            if it["Id"] not in self.streams:
                try:
                    self.streams[it["Id"]] = (self._req(f'/Users/{s["UserId"]}/Items/{it["Id"]}') or {}).get("MediaStreams") or []
                except Exception:
                    return []          # sem guardar: tenta de novo na próxima leitura
            streams = self.streams[it["Id"]]
        lista = [{"index": m["Index"], "nome": m.get("DisplayTitle") or m.get("Language") or "?"}
                 for m in streams if m.get("Type") == "Subtitle"]
        nomes = [x["nome"] for x in lista]
        vistos = {}
        for x in lista:                # nomes iguais: numera, para dar para distinguir
            n = x["nome"]
            if nomes.count(n) > 1:
                vistos[n] = vistos.get(n, 0) + 1
                x["nome"] = f"{n} ({vistos[n]})"
        return lista

    def escolher(self):
        """A sessão do PC primeiro; senão qualquer outra que esteja tocando."""
        pc = [s for s in self.sessoes if (s.get("DeviceName") or "").lower() == self.host]
        resto = [s for s in self.sessoes if s not in pc]
        for s in pc + resto:
            return s, bool(pc) and s is pc[0]
        return None, False

    def resumo(self, s, no_pc):
        it, ps = s["NowPlayingItem"], s.get("PlayState") or {}
        ep = None
        if it.get("Type") == "Episode":
            ep = f'T{it.get("ParentIndexNumber", "?")}E{it.get("IndexNumber", "?")}'
        return {
            "fonte": "jellyfin", "sessao": s["Id"], "noPc": no_pc,
            "aparelho": s.get("DeviceName"), "cliente": s.get("Client"),
            "titulo": it.get("Name"), "serie": it.get("SeriesName"), "episodio": ep, "ano": it.get("ProductionYear"),
            "imagem": f'/api/jellyfin/imagem/{it.get("SeriesId") or it["Id"]}',
            "pos": round((ps.get("PositionTicks") or 0) / 1e7, 1), "dur": round((it.get("RunTimeTicks") or 0) / 1e7, 1),
            "tocando": not ps.get("IsPaused"),
            "controlavel": bool(s.get("SupportsRemoteControl")),
            "legenda": ps.get("SubtitleStreamIndex", -1) if ps.get("SubtitleStreamIndex") is not None else -1,
            "legendas": self._legendas(s),
            "recebido": time.time(),
        }

    def comando(self, sid, acao, valor=None):
        if acao in ("toggle", "next", "prev"):
            nome = {"toggle": "PlayPause", "next": "NextTrack", "prev": "PreviousTrack"}[acao]
            self._req(f"/Sessions/{sid}/Playing/{nome}", "POST")
        elif acao == "seek":
            s = next((x for x in self.sessoes if x["Id"] == sid), None)
            if not s:
                raise RuntimeError("sessão do Jellyfin não está mais tocando")
            pos = (s.get("PlayState") or {}).get("PositionTicks") or 0
            alvo = max(0, int(pos + float(valor) * 1e7))
            self._req(f"/Sessions/{sid}/Playing/Seek?seekPositionTicks={alvo}", "POST")
        elif acao == "legenda":
            indice = int(valor)        # -1 desliga
            s = next((x for x in self.sessoes if x["Id"] == sid), None)
            if indice != -1 and (not s or indice not in [x["index"] for x in self._legendas(s)]):
                raise RuntimeError("essa legenda não é do que está tocando agora")
            self._req(f"/Sessions/{sid}/Command", "POST",
                      {"Name": "SetSubtitleStreamIndex", "Arguments": {"Index": str(indice)}})
        else:
            raise ValueError(acao)

    def imagem(self, item_id):
        return self._req(f"/Items/{item_id}/Images/Primary?fillHeight=360&quality=85", bruto=True)


def midia_atual(win, jf):
    """Junta as duas fontes num cartão só."""
    w = win.snapshot() if win else None
    s, no_pc = jf.escolher() if jf else (None, False)
    w_tem = bool(w and w.get("app") and w.get("titulo"))
    if s and (no_pc or not w_tem or "jellyfin" in (w.get("app") or "").lower()):
        r = jf.resumo(s, no_pc)
        if w:
            r["volume"], r["mudo"] = w.get("volume"), w.get("mudo")
        return r
    if w_tem:
        app = re.sub(r"(\.exe|!.*|_[a-z0-9]{10,}$)", "", w.get("app") or "", flags=re.I).split(".")[-1]
        return {"fonte": "windows", "app": app or w.get("app"), "titulo": w.get("titulo"), "artista": w.get("artista"),
                "pos": w.get("pos"), "dur": w.get("dur"), "tocando": w.get("estado") == "Playing",
                "podePausar": w.get("podePausar"), "podeProx": w.get("podeProx"), "podeAnt": w.get("podeAnt"),
                "podeBuscar": w.get("podeBuscar"), "controlavel": True, "noPc": True,
                "volume": w.get("volume"), "mudo": w.get("mudo")}
    if w:
        return {"fonte": None, "volume": w.get("volume"), "mudo": w.get("mudo")}
    return None


# ------------------------------------------------------------- plano de energia
_planos = {"em": 0, "lista": []}


def planos():
    if time.time() - _planos["em"] > 30:
        try:
            out = subprocess.run(["powercfg", "/list"], capture_output=True, text=True, timeout=10,
                                 creationflags=SEM_JANELA, errors="replace").stdout
            lista = []
            for m in re.finditer(r"([0-9a-f]{8}-[0-9a-f-]{27})\s+\((.+?)\)\s*(\*)?", out, re.I):
                lista.append({"guid": m.group(1).lower(), "nome": m.group(2), "ativo": bool(m.group(3))})
            _planos.update(em=time.time(), lista=lista)
        except Exception:
            pass
    return _planos["lista"]


def plano_desempenho(lista):
    for padrao in (r"ultimate|m[aá]ximo", r"high perf|alto desempenho|alto rendimento"):
        for p in lista:
            if re.search(padrao, p["nome"], re.I):
                return p
    return None


def energia_snapshot():
    lista = planos()
    d, e = plano_desempenho(lista), next((p for p in lista if p["guid"] == EQUILIBRADO), None)
    ativo = next((p for p in lista if p["ativo"]), None)
    return {
        "desempenho": d and d["nome"], "equilibrado": e and e["nome"],
        "ativo": "desempenho" if d and ativo is d else "equilibrado" if e and ativo is e else (ativo and ativo["nome"]),
    }


def trocar_plano(qual):
    lista = planos()
    p = plano_desempenho(lista) if qual == "desempenho" else next((x for x in lista if x["guid"] == EQUILIBRADO), None)
    if not p:
        raise RuntimeError("plano de energia não encontrado")
    subprocess.run(["powercfg", "/setactive", p["guid"]], check=True, timeout=10, creationflags=SEM_JANELA)
    _planos["em"] = 0
    return p["nome"]


# -------------------------------------------------------------- clipe e teclas
def clipe_nvidia():
    """Alt+F10: salva o Instant Replay da NVIDIA (precisa estar ligado no NVIDIA app)."""
    u = ctypes.windll.user32
    VK_MENU, VK_F10, UP = 0x12, 0x79, 0x0002
    u.keybd_event(VK_MENU, 0x38, 0, 0)
    u.keybd_event(VK_F10, 0x44, 0, 0)
    time.sleep(0.05)
    u.keybd_event(VK_F10, 0x44, UP, 0)
    u.keybd_event(VK_MENU, 0x38, UP, 0)


def nvidia_gravacao():
    """(sobreposição ligada, pasta dos vídeos), do registro do NVIDIA app."""
    pasta = os.path.join(os.path.expanduser("~"), "Videos", "NVIDIA")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\NVIDIA Corporation\Global\ShadowPlay\NVSPCAPS") as k:
            ligada = any(winreg.QueryValueEx(k, "IsShadowPlayEnabled")[0])
            try:
                pasta = winreg.QueryValueEx(k, "DefaultPathW")[0].decode("utf-16-le").rstrip("\0") or pasta
            except OSError:
                pass
            return ligada, pasta
    except OSError:
        return False, pasta


_clipe = threading.Lock()


def salvar_clipe(nvidia=nvidia_gravacao, apertar=clipe_nvidia, limite=10, passo=0.3):
    """Aperta Alt+F10 e só diz que salvou quando o vídeo aparece. A NVIDIA guarda numa pasta com o nome do
    programa gravado: ele vai na mensagem, para dar para ver se pegou o programa errado."""
    if not _clipe.acquire(blocking=False):
        raise RuntimeError("já está salvando um clipe")
    try:
        ligada, pasta = nvidia()
        if not ligada:
            raise RuntimeError("gravação desligada: ligue o NVIDIA overlay nas configurações do NVIDIA app")
        busca = os.path.join(glob.escape(pasta), "*", "*.DVR.mp4")
        antes, tamanhos = set(glob.glob(busca)), {}
        apertar()
        fim = time.monotonic() + limite
        while time.monotonic() < fim:
            time.sleep(passo)
            for arq in set(glob.glob(busca)) - antes:
                tam = os.path.getsize(arq)
                if tam and tam == tamanhos.get(arq):       # parou de crescer: terminou de gravar
                    return "clipe salvo: " + os.path.basename(os.path.dirname(arq))
                tamanhos[arq] = tam
        raise RuntimeError("não salvou: ligue a Repetição Instantânea (Alt+Shift+F10) e jogue um pouco antes")
    finally:
        _clipe.release()


def fechar_processo(pid, nome):
    if not pid or pid == os.getpid() or (nome or "").lower() in PROTEGIDOS:
        raise RuntimeError("esse processo não pode ser fechado pelo painel")
    subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True, timeout=10,
                   creationflags=SEM_JANELA, check=True)
