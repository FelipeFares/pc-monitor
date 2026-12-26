"""Sessões de jogo: detecta quando um jogo começa e termina e guarda o resumo em SQLite.

Regras:
  * começa quando o mesmo jogo tem FPS por 30 s (pequenas falhas de até 10 s são toleradas);
  * termina quando o jogo some por 2 min (alt-tab e telas de carregamento não cortam a sessão);
  * outro jogo por 30 s fecha a sessão atual e abre outra;
  * menos de 10 FPS de média nesses 30 s não é jogo (programas comuns redesenham de vez em quando);
  * programas marcados como "não é jogo" ficam de fora, e as sessões deles somem das listas (continuam
    no banco: desmarcar traz tudo de volta).

O banco fica em dados/sessoes.db (fora do GitHub). Os resumos ficam para sempre;
os pontos do gráfico (um a cada 5 s) são apagados depois de 90 dias.
"""

import os
import sqlite3
import threading
import time

INICIO_S = 30
FALHA_CANDIDATO_S = 10
FIM_S = 120
FPS_MIN_JOGO = 10
BALDE_S = 5
RETER_DIAS = 90
SALVAR_S = 30

# histograma dos frametimes: 0,1 ms por faixa até 250 ms (o resto cai na última)
FT_PASSO, FT_FAIXAS = 0.1, 2500

ESQUEMA = """
CREATE TABLE IF NOT EXISTS sessoes (
  id INTEGER PRIMARY KEY,
  jogo TEXT NOT NULL,
  inicio REAL NOT NULL,
  fim REAL,
  quadros INTEGER, ft_total_ms REAL,
  fps_med REAL, fps_low1 REAL, fps_min REAL,
  gpu_tmax REAL, gpu_tmed REAL, cpu_tmax REAL, cpu_tmed REAL,
  gpu_wmed REAL, cpu_wmed REAL,
  wh REAL, lim_power_s REAL, lim_term_s REAL,
  preco_kwh REAL, driver TEXT
);
CREATE TABLE IF NOT EXISTS pontos (
  sessao INTEGER NOT NULL, t REAL NOT NULL,
  fps REAL, low1 REAL, gpu_t REAL, cpu_t REAL, gpu_w REAL, cpu_w REAL
);
CREATE TABLE IF NOT EXISTS jogos (
  app TEXT PRIMARY KEY COLLATE NOCASE,
  ignorado INTEGER NOT NULL DEFAULT 0,
  nome TEXT, nome_auto TEXT
);
CREATE INDEX IF NOT EXISTS pontos_sessao ON pontos(sessao, t);
CREATE INDEX IF NOT EXISTS sessoes_inicio ON sessoes(inicio);
"""
# colunas que vieram depois; bancos antigos ganham na primeira vez que abrem
COLUNAS = [("sessoes", "preco_kwh", "REAL"), ("sessoes", "driver", "TEXT"),
           ("jogos", "nome", "TEXT"), ("jogos", "nome_auto", "TEXT")]


class Media:
    """Média e máximo sem guardar todos os valores."""

    def __init__(self):
        self.soma, self.n, self.max = 0.0, 0, None

    def add(self, v):
        if v is None:
            return
        self.soma += v
        self.n += 1
        self.max = v if self.max is None else max(self.max, v)

    @property
    def med(self):
        return self.soma / self.n if self.n else None


class Corrida:
    """Acumuladores de uma sessão (ou de um candidato a sessão)."""

    def __init__(self, jogo, agora):
        self.jogo, self.inicio, self.ultimo = jogo, agora, agora
        self.driver = None
        self.id = None
        self.quadros, self.ft_total = 0, 0.0
        self.hist = [0] * FT_FAIXAS
        self.gpu_t, self.cpu_t, self.gpu_w, self.cpu_w = Media(), Media(), Media(), Media()
        self.wh = 0.0
        self.lim_power = self.lim_term = 0.0
        self.fps_min = None
        self.balde, self.balde_ini = [], agora
        self.pontos = []          # pontos ainda não gravados (enquanto é candidato)

    def quadro(self, fts):
        for ft in fts:
            if ft <= 0:
                continue
            self.quadros += 1
            self.ft_total += ft
            self.hist[min(FT_FAIXAS - 1, int(ft / FT_PASSO))] += 1

    @property
    def fps_med(self):
        return self.quadros * 1000 / self.ft_total if self.ft_total else None

    @property
    def fps_low1(self):
        """1% low: FPS do frametime no percentil 99 da sessão inteira."""
        if self.quadros < 100:
            return None
        alvo, acc = self.quadros * 0.99, 0
        for i, n in enumerate(self.hist):
            acc += n
            if acc >= alvo:
                return 1000 / ((i + 0.5) * FT_PASSO)
        return None


class Sessoes:
    def __init__(self, pasta, config, nunca_jogo=()):
        os.makedirs(pasta, exist_ok=True)
        self.config = config
        self.nunca_jogo = {x.lower() for x in nunca_jogo}   # lista que vem com o painel
        self.achar_nome = lambda app: None                  # nome pela loja (Steam, Epic)
        self.nomes = {}                                     # app em minúsculas -> nome bonito
        self.marcados = {}                                  # app em minúsculas -> nome, marcados na tela
        self.lock = threading.Lock()
        self.db = sqlite3.connect(os.path.join(pasta, "sessoes.db"), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.create_function("ignorado", 1, self.ignorado)
        with self.lock:
            self.db.executescript(ESQUEMA)
            self._atualizar_esquema()
            # sessões que ficaram abertas (painel fechado no meio do jogo): fecha no último ponto
            self.db.execute("""UPDATE sessoes SET fim = COALESCE(
                (SELECT MAX(t) FROM pontos WHERE pontos.sessao = sessoes.id), inicio) WHERE fim IS NULL""")
            self.db.commit()
            self._ler_jogos()
        self.limpar()
        self.atual = self.cand = None
        self.ultimo_tick = None
        self.salvo_em = 0.0

    def _preco(self):
        return (self.config().get("energia") or {}).get("preco_kwh")

    def _atualizar_esquema(self):
        for tabela, coluna, tipo in COLUNAS:
            if coluna not in [r["name"] for r in self.db.execute(f"PRAGMA table_info({tabela})")]:
                self.db.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")
                if coluna == "preco_kwh":   # sessões antigas ficam com o preço de hoje, e não mudam mais
                    self.db.execute("UPDATE sessoes SET preco_kwh = ?", (self._preco(),))

    # ------------------------------------------------- nomes e "não é jogo"
    def _ler_jogos(self):
        rows = self.db.execute("SELECT * FROM jogos").fetchall()
        self.marcados = {r["app"].lower(): r["app"] for r in rows if r["ignorado"]}
        self.nomes = {r["app"].lower(): r["nome"] or r["nome_auto"] for r in rows if r["nome"] or r["nome_auto"]}

    def nome(self, app):
        return self.nomes.get((app or "").lower(), app)

    def _guardar_nome(self, coluna, app, nome):
        self.db.execute(f"INSERT INTO jogos (app, {coluna}) VALUES (?, ?) "
                        f"ON CONFLICT(app) DO UPDATE SET {coluna} = excluded.{coluna}", (app, nome))
        self.db.commit()
        self._ler_jogos()

    def renomear(self, app, nome):
        """Nome escolhido na tela; vazio volta ao nome achado sozinho."""
        with self.lock:
            self._guardar_nome("nome", app, (nome or "").strip()[:80] or None)

    def ignorado(self, app):
        app = (app or "").lower()
        return app in self.marcados or app in self.nunca_jogo

    def ignorar(self, app, sim):
        with self.lock:
            self.db.execute("INSERT INTO jogos (app, ignorado) VALUES (?, ?) "
                            "ON CONFLICT(app) DO UPDATE SET ignorado = excluded.ignorado", (app, int(sim)))
            self.db.commit()
            self._ler_jogos()
            if self.atual and self.ignorado(self.atual.jogo):
                self._fechar(self.atual)
                self.atual = None
            if self.cand and self.ignorado(self.cand.jogo):
                self.cand = None

    # ------------------------------------------------------------------ coleta
    def tick(self, snap, novos, agora=None):
        agora = agora or time.time()
        dt = min(5.0, agora - self.ultimo_tick) if self.ultimo_tick else 1.0
        self.ultimo_tick = agora
        fps = snap.get("fps") or {}
        jogo = (fps.get("titulo") or fps.get("app")) if fps.get("fps") is not None else None
        if fps.get("titulo") and self.ignorado(jogo):       # jogo dentro do emulador marcado "não é jogo"
            jogo = None

        with self.lock:
            if self.atual and jogo == self.atual.jogo:
                self.cand = None
                self._amostra(self.atual, snap, novos, agora, dt)
            elif jogo:
                if not self.cand or self.cand.jogo != jogo:
                    self.cand = Corrida(jogo, agora)
                self._amostra(self.cand, snap, novos, agora, dt)
                if agora - self.cand.inicio >= INICIO_S and (self.cand.fps_med or 0) < FPS_MIN_JOGO:
                    self.cand = None              # quase parado: recomeça a contar
                elif agora - self.cand.inicio >= INICIO_S:
                    if self.atual:
                        self._fechar(self.atual)
                    self._abrir(self.cand)
                    self.atual, self.cand = self.cand, None
            if self.atual and jogo is None:
                # o PC continua ligado: a energia conta até a sessão fechar
                self._energia(self.atual, snap, dt)
            if self.cand and agora - self.cand.ultimo > FALHA_CANDIDATO_S:
                self.cand = None
            if self.atual and agora - self.atual.ultimo > FIM_S:
                self._fechar(self.atual)
                self.atual = None
            if self.atual and agora - self.salvo_em > SALVAR_S:
                self._salvar(self.atual)

    def _energia(self, c, snap, dt):
        en = self.config().get("energia") or {}
        gw = (snap.get("gpu") or {}).get("power") or 0
        cw = (snap.get("cpu") or {}).get("power") or 0
        resto = en.get("resto_w", 60)
        efic = en.get("eficiencia_fonte", 0.9) or 1
        c.wh += (gw + cw + resto) / efic * dt / 3600

    def _amostra(self, c, snap, novos, agora, dt):
        g, cpu, f = snap.get("gpu") or {}, snap.get("cpu") or {}, snap.get("fps") or {}
        c.ultimo = agora
        c.driver = g.get("driver") or c.driver
        c.quadro(novos or [])
        c.gpu_t.add(g.get("temp")); c.cpu_t.add(cpu.get("temp"))
        c.gpu_w.add(g.get("power")); c.cpu_w.add(cpu.get("power"))
        self._energia(c, snap, dt)
        lim = g.get("limits") or []
        if "POWER" in lim:
            c.lim_power += dt
        if "TÉRMICO" in lim:
            c.lim_term += dt
        c.balde.append((f.get("fps"), f.get("low1"), g.get("temp"), cpu.get("temp"), g.get("power"), cpu.get("power")))
        if agora - c.balde_ini >= BALDE_S:
            self._fechar_balde(c, agora)

    def _fechar_balde(self, c, agora):
        if not c.balde:
            return
        col = list(zip(*c.balde))

        def med(i):
            vs = [v for v in col[i] if v is not None]
            return round(sum(vs) / len(vs), 1) if vs else None

        p = (agora, med(0), med(1), med(2), med(3), med(4), med(5))
        if p[1] is not None and c.quadros > 0 and agora - c.inicio > 30:  # ignora o carregamento inicial
            c.fps_min = p[1] if c.fps_min is None else min(c.fps_min, p[1])
        if c.id is None:
            c.pontos.append(p)
        else:
            self.db.execute("INSERT INTO pontos VALUES (?,?,?,?,?,?,?,?)", (c.id, *p))
        c.balde, c.balde_ini = [], agora

    def _abrir(self, c):
        cur = self.db.execute("INSERT INTO sessoes (jogo, inicio) VALUES (?, ?)", (c.jogo, c.inicio))
        c.id = cur.lastrowid
        self.db.executemany("INSERT INTO pontos VALUES (?,?,?,?,?,?,?,?)", [(c.id, *p) for p in c.pontos])
        c.pontos = []
        self._salvar(c)
        try:
            nome = self.achar_nome(c.jogo)
        except Exception as e:
            nome = None
            print("nome do jogo:", e)
        if nome:
            self._guardar_nome("nome_auto", c.jogo, nome)

    def _salvar(self, c, fim=None):
        r = lambda v, d=1: round(v, d) if v is not None else None  # noqa: E731
        self.db.execute("""UPDATE sessoes SET fim=?, quadros=?, ft_total_ms=?, fps_med=?, fps_low1=?, fps_min=?,
            gpu_tmax=?, gpu_tmed=?, cpu_tmax=?, cpu_tmed=?, gpu_wmed=?, cpu_wmed=?, wh=?, lim_power_s=?, lim_term_s=?,
            preco_kwh=COALESCE(?, preco_kwh), driver=? WHERE id=?""", (fim, c.quadros, c.ft_total, r(c.fps_med), r(c.fps_low1), r(c.fps_min),
                            r(c.gpu_t.max), r(c.gpu_t.med), r(c.cpu_t.max), r(c.cpu_t.med),
                            r(c.gpu_w.med), r(c.cpu_w.med), r(c.wh, 2), round(c.lim_power), round(c.lim_term),
                            self._preco(), c.driver, c.id))
        self.db.commit()
        self.salvo_em = time.time()

    def _fechar(self, c):
        self._fechar_balde(c, c.ultimo)
        self._salvar(c, fim=c.ultimo)

    def limpar(self):
        antes = time.time() - RETER_DIAS * 86400
        with self.lock:
            self.db.execute("DELETE FROM pontos WHERE sessao IN (SELECT id FROM sessoes WHERE inicio < ?)", (antes,))
            self.db.commit()

    # ------------------------------------------------------------------ leitura
    def _custo(self, wh, preco):
        """Cada sessão guarda o preço do kWh do dia: mudar o preço depois não reescreve o passado."""
        preco = preco or self._preco()
        return round(wh / 1000 * preco, 2) if preco and wh is not None else None

    def _linha(self, row):
        d = dict(row)
        d.pop("ft_total_ms", None)
        d["aoVivo"] = bool(self.atual and self.atual.id == d["id"])
        fim = time.time() if d["aoVivo"] else (d["fim"] or d["inicio"])
        d["dur"] = round(fim - d["inicio"])
        d["custo"] = self._custo(d.get("wh"), d.pop("preco_kwh"))
        d["nome"] = self.nome(d["jogo"])
        return d

    _SOMA = """COUNT(*) n, SUM(COALESCE(fim, :agora) - inicio) seg, MAX(inicio) ultima, SUM(wh) wh,
        SUM(wh / 1000 * COALESCE(preco_kwh, :preco)) custo"""
    _MES = "strftime('%Y-%m', inicio, 'unixepoch', 'localtime')"

    def _soma(self, r):
        d = dict(r)
        d["seg"] = round(d["seg"] or 0)
        d["custo"] = round(d["custo"], 2) if d["custo"] is not None else None
        if "jogo" in d:
            d["nome"] = self.nome(d["jogo"])
        return d

    def lista(self, limite=200, mes=None):
        """Histórico inteiro ou de um mês ("2026-12")."""
        p = {"agora": time.time(), "preco": self._preco(), "mes": mes, "limite": limite}
        de = f"FROM sessoes WHERE NOT ignorado(jogo) AND (:mes IS NULL OR {self._MES} = :mes)"
        with self.lock:
            if self.atual:
                self._salvar(self.atual)
            rows = self.db.execute(f"SELECT * {de} ORDER BY inicio DESC LIMIT :limite", p).fetchall()
            jogos = self.db.execute(f"SELECT jogo, {self._SOMA} {de} GROUP BY jogo ORDER BY seg DESC", p).fetchall()
            total = self.db.execute(f"SELECT {self._SOMA} {de}", p).fetchone()
            meses = self.db.execute(f"""SELECT {self._MES} mes, {self._SOMA} FROM sessoes WHERE NOT ignorado(jogo)
                GROUP BY mes ORDER BY mes DESC""", p).fetchall()
        return {
            "sessoes": [self._linha(r) for r in rows],
            "jogos": [self._soma(j) for j in jogos],
            "mes": mes, "total": self._soma(total), "meses": [self._soma(m) for m in meses],
            "candidato": {"jogo": self.cand.jogo, "falta": round(max(0, INICIO_S - (time.time() - self.cand.inicio)))}
            if self.cand else None,
            "ignorados": sorted(self.marcados.values(), key=str.lower),
            "precoKwh": self._preco(),
        }

    def detalhe(self, sid):
        with self.lock:
            if self.atual and self.atual.id == sid:
                self._salvar(self.atual)
            row = self.db.execute("SELECT * FROM sessoes WHERE id=?", (sid,)).fetchone()
            if not row:
                return None
            pts = self.db.execute("SELECT t, fps, low1, gpu_t, cpu_t, gpu_w, cpu_w FROM pontos WHERE sessao=? ORDER BY t",
                                  (sid,)).fetchall()
            outras = self.db.execute("""SELECT * FROM sessoes WHERE jogo = ? COLLATE NOCASE AND id != ? AND fim IS NOT NULL
                AND fps_med IS NOT NULL ORDER BY inicio DESC LIMIT 6""", (row["jogo"], sid)).fetchall()
        d = self._linha(row)
        d["pontos"] = [list(p) for p in pts]
        d["outras"] = [self._linha(r) for r in outras]
        return d

    def atual_resumo(self):
        c = self.atual
        if not c:
            return None
        return {"id": c.id, "jogo": c.jogo, "nome": self.nome(c.jogo), "dur": round(time.time() - c.inicio)}
