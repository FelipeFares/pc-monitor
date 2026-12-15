"""Ventoinhas do gabinete com curva própria do painel.

Por que uma curva própria: em várias placas (ex.: ASUS com chip Nuvoton), depois que um programa mexe
numa ventoinha, o "voltar ao automático" do LibreHardwareMonitor não devolve a curva da BIOS. Então,
quando o painel assume, ele mesmo faz a curva até o PC reiniciar.

Modos:
  bios    o painel não mexe (é como o PC liga)
  curva   o painel controla pela temperatura (botão PADRÃO)
  maximo  100% (botão MÁXIMO)

Segurança: sem temperatura por 10 s, ou erro ao ler, vai a 100%. Sobe na hora, desce devagar.
O modo fica salvo em dados/ventoinhas.json e vale até o PC reiniciar.
"""

import ctypes
import json
import os
import threading
import time
import urllib.parse
import urllib.request

LHM = "http://127.0.0.1:8085"

# curvas padrão parecidas com a de uma BIOS comum: [temperatura °C, %]
CURVA_CPU = [[0, 35], [50, 35], [70, 60], [80, 85], [88, 100]]
CURVA_GABINETE = [[0, 60], [65, 60], [78, 80], [86, 100]]
DESCE_POR_S = 2.0   # % por segundo, para não ficar sobe-desce


def boot_ts():
    """Hora em que o Windows ligou (arredondada), para saber se o PC reiniciou."""
    ms = ctypes.windll.kernel32.GetTickCount64
    ms.restype = ctypes.c_ulonglong
    return round((time.time() - ms() / 1000) / 120) * 120


def interpolar(curva, t):
    pts = sorted(curva)
    if t <= pts[0][0]:
        return pts[0][1]
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * (t - t0) / max(1e-9, t1 - t0)
    return pts[-1][1]


class Ventoinhas(threading.Thread):
    def __init__(self, pasta, config, temperaturas):
        super().__init__(daemon=True)
        self.config, self.temperaturas = config, temperaturas
        self.arq = os.path.join(pasta, "ventoinhas.json")
        self.modo, self.erro, self.lista = "bios", None, []   # lista: [{id, nome, fonte, curva, alvo, rpm}]
        self.lock = threading.Lock()
        self.sem_temp_desde = None
        try:
            d = json.load(open(self.arq, encoding="utf-8"))
            if abs(d.get("boot", 0) - boot_ts()) <= 240 and d.get("modo") in ("curva", "maximo"):
                self.modo = d["modo"]   # o painel reiniciou mas o PC não: continua de onde estava
        except (OSError, ValueError):
            pass

    # ------------------------------------------------------------ LHM
    def _set(self, sid, valor):
        q = urllib.parse.urlencode({"action": "Set", "id": sid, "value": valor})
        with urllib.request.urlopen(urllib.request.Request(f"{LHM}/Sensor?{q}", data=b"", method="POST"), timeout=3) as r:
            d = json.loads(r.read())
        if d.get("result") != "ok":
            raise RuntimeError(d.get("message") or "LHM recusou")

    def _descobrir(self):
        """Controles da placa-mãe (não os da GPU) que têm uma ventoinha girando."""
        with urllib.request.urlopen(f"{LHM}/data.json", timeout=3) as r:
            raiz = json.loads(r.read())
        sensores = {}

        def andar(n):
            if n.get("SensorId"):
                sensores[n["SensorId"]] = n
            for k in n.get("Children") or []:
                andar(k)
        andar(raiz)

        def rpm(n):
            try:
                return float(str(n.get("RawValue") or n.get("Value") or "0").split()[0].replace(",", "."))
            except ValueError:
                return 0.0

        cfg = (self.config().get("ventoinhas") or {}).get("lista") or {}
        lista = []
        for sid, n in sensores.items():
            if n.get("Type") != "Control" or not sid.startswith("/lpc/"):
                continue
            fan = sensores.get(sid.replace("/control/", "/fan/"))
            c = cfg.get(sid)
            if c is None and not (fan and rpm(fan) > 0):
                continue      # conector vazio
            c = c or {}
            primeiro = sid.endswith("/control/0")   # na maioria das placas o 1º é o CPU_FAN
            lista.append({
                "id": sid, "fan": fan and fan["SensorId"],
                "nome": c.get("nome") or ("CPU" if primeiro else n.get("Text", sid)),
                "fonte": c.get("fonte") or ("cpu" if primeiro else "max"),
                "curva": c.get("curva") or (CURVA_CPU if primeiro else CURVA_GABINETE),
                "alvo": None, "rpm": None,
            })
        lista.sort(key=lambda x: x["id"])
        return lista

    # ---------------------------------------------------------- modos
    def mudar(self, modo):
        if modo not in ("curva", "maximo"):
            raise ValueError(modo)
        with self.lock:
            self.modo = modo
            for f in self.lista:
                f["alvo"] = None          # aplica já no próximo passo
        try:
            os.makedirs(os.path.dirname(self.arq), exist_ok=True)
            json.dump({"modo": modo, "boot": boot_ts()}, open(self.arq, "w", encoding="utf-8"))
        except OSError:
            pass

    def _alvo(self, f, temps):
        if self.modo == "maximo":
            return 100.0
        cpu, gpu = temps
        t = cpu if f["fonte"] == "cpu" else gpu if f["fonte"] == "gpu" else max(x for x in (cpu, gpu) if x is not None)
        return max(0.0, min(100.0, interpolar(f["curva"], t)))

    def run(self):
        while True:
            try:
                ligado = bool((self.config().get("ventoinhas") or {}).get("ligado", True))
                if self.modo != "bios" and ligado:
                    if not self.lista:
                        self.lista = self._descobrir()
                    cpu, gpu = self.temperaturas()
                    if cpu is None and gpu is None:
                        self.sem_temp_desde = self.sem_temp_desde or time.time()
                    else:
                        self.sem_temp_desde = None
                    pane = self.sem_temp_desde and time.time() - self.sem_temp_desde > 10
                    with self.lock:
                        for f in self.lista:
                            if pane or (f["fonte"] == "cpu" and cpu is None) or (f["fonte"] == "gpu" and gpu is None):
                                novo = 100.0
                            elif self.sem_temp_desde:
                                continue   # espera um pouco antes de entrar em pane
                            else:
                                novo = self._alvo(f, (cpu, gpu))
                            antigo = f["alvo"]
                            if antigo is not None and novo < antigo:
                                novo = max(novo, antigo - DESCE_POR_S)
                            novo = round(novo, 1)
                            if antigo is None or abs(novo - antigo) >= 1 or (novo == 100 and antigo != 100):
                                self._set(f["id"], novo)
                                f["alvo"] = novo
                    self.erro = None
            except Exception as e:
                self.erro = str(e)
                self.lista = []   # descobre de novo (o LHM pode ter reiniciado)
            time.sleep(1)

    def snapshot(self):
        with self.lock:
            return {
                "modo": self.modo, "erro": self.erro,
                "lista": [{"nome": f["nome"], "alvo": f["alvo"]} for f in self.lista],
            }
