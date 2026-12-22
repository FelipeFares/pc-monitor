"""Novidades da v1.4: PIN, nomes, comparação, resumo do mês e SSDs."""
import json
import os
import sqlite3
import tempfile
import time
import unittest
from datetime import datetime

import nomes
import server
from pin import Bloqueado, Pin, PinErrado
from sessoes import Sessoes
from tests import test_v13 as base


class TestePin(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p = Pin(self.tmp.name)

    def test_sem_pin_tudo_passa(self):
        self.assertFalse(self.p.existe)
        self.p.conferir("tablet", None)

    def test_certo_passa_errado_nao(self):
        self.p.criar("4321")
        self.p.conferir("tablet", "4321")
        for ruim in ("1234", "", None):
            with self.assertRaises(PinErrado):
                self.p.conferir("tablet", ruim)

    def test_so_aceita_4_a_8_numeros(self):
        for ruim in ("123", "123456789", "12a4", "", None):
            with self.assertRaises(ValueError):
                self.p.criar(ruim)

    def test_sobrevive_ao_reinicio_e_nao_fica_legivel(self):
        self.p.criar("4321")
        with open(os.path.join(self.tmp.name, "pin.json"), encoding="utf-8") as f:
            self.assertNotIn("4321", f.read())
        Pin(self.tmp.name).conferir("tablet", "4321")

    def test_cinco_erros_bloqueiam_so_aquele_aparelho(self):
        self.p.criar("4321")
        for _ in range(5):
            with self.assertRaises(PinErrado):
                self.p.conferir("intruso", "0000", agora=100)
        with self.assertRaises(Bloqueado):
            self.p.conferir("intruso", "4321", agora=110)
        self.p.conferir("tablet", "4321", agora=110)
        self.p.conferir("intruso", "4321", agora=100 + 61)

    def test_pedido_sem_pin_nao_conta_como_tentativa(self):
        self.p.criar("4321")
        for _ in range(9):
            with self.assertRaises(PinErrado):
                self.p.conferir("tablet", None)
        self.p.conferir("tablet", "4321")

    def test_remover(self):
        self.p.criar("4321")
        self.p.remover()
        Pin(self.tmp.name).conferir("tablet", None)


class PinHttp(base.Http):
    def setUp(self):
        super().setUp()
        server.Handler.pin = Pin(self.tmp.name)
        self.local = True
        original = server.Handler.eh_local
        server.Handler.eh_local = lambda h: self.local
        self.addCleanup(setattr, server.Handler, "eh_local", original)

    def test_so_o_proprio_pc_cria(self):
        self.local = False
        self.assertEqual(self.acao("criar_pin", "4321")[0], 403)
        self.local = True
        self.assertEqual(self.acao("criar_pin", "4321")[0], 200)

    def test_outro_aparelho_precisa_do_pin(self):
        self.jogar("editor")
        self.acao("criar_pin", "4321")
        self.assertEqual(self.acao("nao_e_jogo", "editor")[0], 200)    # no próprio PC não pede
        self.local = False
        st, d = self.acao("e_jogo", "editor")
        self.assertEqual((st, d["pin"]), (401, True))
        st, _ = self.pedir("POST", "/api/controle", {"acao": "e_jogo", "valor": "editor"},
                           X_PC_Monitor="1", X_PC_Monitor_Pin="4321")
        self.assertEqual(st, 200)

    def test_stats_diz_se_ha_pin(self):
        self.assertEqual(self.pedir("GET", "/api/stats")[1]["pin"], {"existe": False, "local": True})


class Local(unittest.TestCase):
    def test_atalho_por_proxy_nao_conta_como_local(self):
        for ip, host, esperado in (("127.0.0.1", "127.0.0.1:8090", True), ("127.0.0.1", "localhost:8090", True),
                                   ("127.0.0.1", "192.168.0.10:8090", False), ("192.168.0.5", "127.0.0.1", False)):
            h = server.Handler.__new__(server.Handler)
            h.client_address, h.headers = (ip, 1), {"Host": host}
            self.assertEqual(h.eh_local(), esperado, (ip, host))


class Nomes(unittest.TestCase):
    def test_nome_do_steam(self):
        with tempfile.TemporaryDirectory() as d:
            apps = os.path.join(d, "steamapps")
            os.makedirs(os.path.join(apps, "common", "Ceu 2", "bin"))
            with open(os.path.join(apps, "appmanifest_1.acf"), "w", encoding="utf-8") as f:
                f.write('"AppState"\n{\n "name"  "Trails in the Sky 2nd Chapter"\n "installdir"  "Ceu 2"\n}')
            self.assertEqual(nomes.do_caminho(os.path.join(apps, "common", "Ceu 2", "bin", "sora_2nd.exe")),
                             "Trails in the Sky 2nd Chapter")
            self.assertIsNone(nomes.do_caminho(os.path.join(apps, "common", "Outro", "x.exe")))

    def test_nome_da_epic(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "a.item"), "w", encoding="utf-8") as f:
                json.dump({"DisplayName": "Jogo Bonito", "InstallLocation": "D:\\Jogos\\abc"}, f)
            self.assertEqual(nomes.do_caminho("d:/jogos/ABC/bin/x.exe", epic=d), "Jogo Bonito")
            self.assertIsNone(nomes.do_caminho("d:/jogos/abcd/x.exe", epic=d))

    def test_caminho_do_proprio_processo(self):
        self.assertTrue(nomes.caminho_do_processo(os.getpid()).lower().endswith(".exe"))
        self.assertIsNone(nomes.caminho_do_processo(0))


class NomesNasSessoes(base.ComSessoes):
    def test_nome_achado_sozinho_e_nome_escolhido(self):
        self.s.achar_nome = lambda app: "Trails"
        self.jogar("sora_2nd")
        self.assertEqual(self.s.lista()["sessoes"][0]["nome"], "Trails")
        self.assertEqual(self.s.lista()["sessoes"][0]["jogo"], "sora_2nd")
        self.s.renomear("sora_2nd", "  Céu 2 ")
        self.assertEqual(self.s.lista()["jogos"][0]["nome"], "Céu 2")
        self.s.renomear("sora_2nd", "")
        self.assertEqual(self.s.lista()["jogos"][0]["nome"], "Trails")

    def test_sem_nome_usa_o_programa(self):
        self.jogar("jogo")
        self.assertEqual(self.s.lista()["sessoes"][0]["nome"], "jogo")

    def test_falha_ao_achar_o_nome_nao_perde_a_sessao(self):
        def quebra(app):
            raise OSError("x")
        self.s.achar_nome = quebra
        self.jogar("jogo")
        self.assertEqual(self.jogos(), ["jogo"])

    def test_nome_na_sessao_aberta(self):
        self.s.achar_nome = lambda app: "Trails"
        for i in range(40):
            self.s.tick({"fps": {"fps": 60, "app": "sora"}}, [16.6] * 60, agora=1000.0 + i)
        self.assertEqual(self.s.atual_resumo()["nome"], "Trails")


class Comparar(base.ComSessoes):
    def test_so_as_outras_do_mesmo_jogo(self):
        for i, (app, fps) in enumerate((("jogo", 60), ("outro", 30), ("jogo", 90), ("jogo", 120))):
            self.jogar(app, fps=fps, t0=1000 + i * 5000)
        ids = {x["fps_med"]: x["id"] for x in self.s.lista()["sessoes"]}
        d = self.s.detalhe(ids[90.0])
        self.assertEqual([x["fps_med"] for x in d["outras"]], [120.0, 60.0])

    def test_guarda_o_driver(self):
        for i in range(40):
            self.s.tick({"fps": {"fps": 60, "app": "j"}, "gpu": {"driver": "599.1"}}, [16.6] * 60, agora=1000.0 + i)
        self.assertEqual(self.s.lista()["sessoes"][0]["driver"], "599.1")


class Mes(base.ComSessoes):
    def setUp(self):
        super().setUp()
        for mes, app in ((11, "a"), (12, "a"), (12, "b")):
            self.jogar(app, t0=datetime(2026, mes, 10 + len(app) + (app == "b") * 5, 12).timestamp())

    def test_filtra_e_soma_o_mes(self):
        L = self.s.lista(mes="2026-12")
        self.assertEqual([x["jogo"] for x in L["sessoes"]], ["b", "a"])
        self.assertEqual([m["mes"] for m in L["meses"]], ["2026-12", "2026-11"])
        self.assertEqual(L["total"]["n"], 2)
        self.assertAlmostEqual(L["total"]["wh"], sum(x["wh"] for x in L["sessoes"]), places=1)
        self.assertEqual(self.s.lista()["total"]["n"], 3)

    def test_mudar_o_preco_nao_muda_o_custo_antigo(self):
        antes = self.s.db.execute("SELECT SUM(wh) FROM sessoes").fetchone()[0] / 1000
        self.cfg["energia"]["preco_kwh"] = 50.0
        self.assertAlmostEqual(self.s.lista()["total"]["custo"], round(antes, 2), places=2)

    def test_sem_preco_nao_ha_custo(self):
        self.cfg["energia"]["preco_kwh"] = None
        self.jogar("c", t0=datetime(2026, 10, 1, 12).timestamp())
        self.assertIsNone(self.s.lista(mes="2026-10")["total"]["custo"])


class BancoAntigo(unittest.TestCase):
    def test_banco_da_v12_ganha_colunas_e_fixa_o_preco(self):
        with tempfile.TemporaryDirectory() as d:
            db = sqlite3.connect(os.path.join(d, "sessoes.db"))
            db.executescript("""CREATE TABLE sessoes (id INTEGER PRIMARY KEY, jogo TEXT NOT NULL, inicio REAL NOT NULL,
                fim REAL, quadros INTEGER, ft_total_ms REAL, fps_med REAL, fps_low1 REAL, fps_min REAL, gpu_tmax REAL,
                gpu_tmed REAL, cpu_tmax REAL, cpu_tmed REAL, gpu_wmed REAL, cpu_wmed REAL, wh REAL, lim_power_s REAL,
                lim_term_s REAL);
                CREATE TABLE jogos (app TEXT PRIMARY KEY COLLATE NOCASE, ignorado INTEGER NOT NULL DEFAULT 0);
                INSERT INTO sessoes (jogo, inicio, fim, wh) VALUES ('velho', 1000, 2000, 2000);""")
            db.commit()
            db.close()
            preco = {"v": 1.0}
            for _ in range(2):         # abrir de novo não pode falhar nem trocar o preço
                s = Sessoes(d, lambda: {"energia": {"preco_kwh": preco["v"]}})
                self.assertEqual(s.lista()["sessoes"][0]["custo"], 2.0)
                s.db.close()
                preco["v"] = 9.0


class Ssd(unittest.TestCase):
    def leituras(self, vida=97, reserva=100, minimo=25):
        def r(tipo, label, v, un):
            return {"type": tipo, "label": label, "value": v, "unit": un, "sensor": "Netac NVMe SSD 2TB #1",
                    "hwid": "/nvme/0", "min": v, "max": v}
        return {"readings": [r("temp", "Composite Temperature", 54.0, "°C"), r("other", "Life", vida, "%"),
                             r("other", "Available Spare", reserva, "%"),
                             r("other", "Available Spare Threshold", minimo, "%"),
                             r("other", "Data Written", 66400.0, "GB"), r("other", "Power On Hours", 12976.0, ""),
                             r("other", "Free Space", 378.6, "GB"), r("other", "Total Space", 2000.4, "GB")]}

    def test_resumo(self):
        d = server.summarize_hwinfo(self.leituras())["drives"][0]
        self.assertEqual((d["name"], d["temp"], d["vida"], d["gravadoTB"], d["horas"], d["livreGB"], d["totalGB"]),
                         ("Netac 2TB #1", 54, 97, 66.4, 12976, 379, 2000))

    def alertas(self, **k):
        return [a["nivel"] for a in server.Alertas().avaliar({"hw": server.summarize_hwinfo(self.leituras(**k))}, None)]

    def test_alertas(self):
        self.assertEqual(self.alertas(), [])
        self.assertEqual(self.alertas(vida=8), ["aviso"])
        self.assertEqual(self.alertas(reserva=20), ["critico"])


if __name__ == "__main__":
    unittest.main()
