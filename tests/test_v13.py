"""Defeitos corrigidos na v1.3. Rode com:  python -m unittest"""
import http.client
import json
import os
import tempfile
import threading
import time
import unittest
from collections import deque
from unittest import mock

import server
from https_local import Servidor
from sessoes import Sessoes
from ventoinhas import Ventoinhas


def dispositivo(pct):
    return {"name": "DualSense", "kind": "gamepad", "percent": pct, "charging": False, "connected": True}


class Bateria(unittest.TestCase):
    def ler(self, pct):
        with tempfile.TemporaryDirectory() as d:
            arq = os.path.join(d, "status.json")
            with open(arq, "w", encoding="utf-8") as f:
                json.dump({"updated": "", "devices": [dispositivo(pct)]}, f)
            with mock.patch.object(server, "BATERIA_JSON", arq):
                return server.read_baterias()

    def test_menos_um_e_sem_leitura(self):
        self.assertIsNone(self.ler(-1)["devices"][0]["percent"])

    def test_sem_leitura_nao_alerta_e_baixa_alerta(self):
        for pct, esperado in ((-1, 0), (5, 1), (80, 0)):
            with self.subTest(pct=pct):
                self.assertEqual(len(server.Alertas().avaliar({"baterias": self.ler(pct)}, None)), esperado)


class Gpu(unittest.TestCase):
    def leitor(self, idade):
        g = server.GpuReader()
        g.last = dict.fromkeys(server.GPU_FIELDS, "50")
        g.em = time.time() - idade
        return g

    def test_leitura_nova_aparece(self):
        self.assertEqual(self.leitor(1).snapshot()["temp"], 50)

    def test_leitura_parada_vira_sem_leitura(self):
        self.assertIsNone(self.leitor(server.LEITURA_MAX_S + 1).snapshot())


class Coleta(unittest.TestCase):
    def test_temperaturas_velhas_nao_chegam_nas_ventoinhas(self):
        antigo = dict(server.state)
        try:
            for idade, esperado in ((1, (40, 50)), (server.LEITURA_MAX_S + 1, (None, None))):
                server.state.clear()
                server.state.update(ts=time.time() - idade, cpu={"temp": 40}, gpu={"temp": 50})
                self.assertEqual(server.temperaturas(), esperado)
        finally:
            server.state.clear()
            server.state.update(antigo)

    def test_fonte_com_erro_nao_derruba_a_coleta(self):
        def quebra():
            raise RuntimeError("falhou")
        self.assertEqual(server.seguro("teste", quebra, "padrao"), "padrao")
        self.assertEqual(server.seguro("teste", lambda: 7), 7)


class Fps(unittest.TestCase):
    def leitor(self, exe="jogo.exe", ignorado=lambda app: False):
        f = server.FpsReader(1)
        f.ignorado = ignorado
        f.frames[1] = deque((i * 16.0, 16.0) for i in range(200))
        f.names[1], f.now_ms = exe, 199 * 16.0
        return f

    def test_silencio_sem_jogo_nao_reinicia(self):
        f = server.FpsReader(1)
        f.ultima_linha = 0
        self.assertFalse(f.deve_reiniciar(f.SILENCIO_MAX + 1, sessao_viva=lambda: True))

    def test_reinicia_quando_a_captura_caiu(self):
        f = server.FpsReader(1)
        f.ultima_linha = 0
        self.assertTrue(f.deve_reiniciar(f.SILENCIO_MAX + 1, sessao_viva=lambda: False))

    def test_com_linhas_chegando_nem_consulta(self):
        f = server.FpsReader(1)
        f.ultima_linha = 100
        self.assertFalse(f.deve_reiniciar(110, sessao_viva=lambda: self.fail("não devia consultar")))

    def test_silencio_muito_longo_reinicia_por_garantia(self):
        f = server.FpsReader(1)
        f.ultima_linha = 0
        self.assertTrue(f.deve_reiniciar(f.SILENCIO_TOTAL + 1, sessao_viva=lambda: True))

    def test_programa_ignorado_nao_vira_fps(self):
        self.assertAlmostEqual(self.leitor().snapshot()["fps"], 62.5)
        self.assertIsNone(self.leitor(ignorado=lambda app: app == "jogo").snapshot()["fps"])

    def test_programas_comuns_ja_vem_ignorados(self):
        for exe in ("gemini.exe", "windowsterminal.exe", "antigravity ide.exe"):
            self.assertIn(exe, server.FPS_IGNORE)


class ComSessoes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = {"energia": {"preco_kwh": 1.0}}
        self.s = Sessoes(self.tmp.name, lambda: self.cfg)

    def tearDown(self):
        self.s.db.close()
        self.tmp.cleanup()

    def jogar(self, app, seg=60, fps=60, t0=1000.0, s=None):
        s = s or self.s
        for i in range(seg + 1):
            s.tick({"fps": {"fps": fps, "app": app}, "gpu": {"power": 100}}, [1000 / fps] * int(fps), agora=t0 + i)
        for i in range(125):    # some por mais de 2 min: fecha a sessão
            s.tick({"fps": {"fps": None}}, None, agora=t0 + seg + 1 + i)

    def jogos(self):
        return [x["jogo"] for x in self.s.lista()["sessoes"]]


class NaoEJogo(ComSessoes):
    def test_programa_quase_parado_nao_vira_sessao(self):
        self.jogar("terminal", fps=2)
        self.jogar("jogo", fps=60, t0=5000)
        self.assertEqual(self.jogos(), ["jogo"])

    def test_ignorar_esconde_e_voltar_restaura(self):
        self.jogar("editor")
        self.jogar("jogo", t0=5000)
        self.s.ignorar("editor", True)
        L = self.s.lista()
        self.assertEqual([x["jogo"] for x in L["sessoes"]], ["jogo"])
        self.assertEqual([j["jogo"] for j in L["jogos"]], ["jogo"])
        self.assertEqual(L["ignorados"], ["editor"])
        self.assertTrue(self.s.ignorado("EDITOR"))
        self.s.ignorar("editor", False)
        self.assertEqual(self.jogos(), ["jogo", "editor"])

    def test_ignorado_continua_depois_de_reabrir(self):
        self.s.ignorar("editor", True)
        self.s.db.close()
        self.s = Sessoes(self.tmp.name, lambda: self.cfg)
        self.assertTrue(self.s.ignorado("editor"))

    def test_ignorar_encerra_a_sessao_aberta(self):
        for i in range(40):
            self.s.tick({"fps": {"fps": 60, "app": "editor"}}, [16.6] * 60, agora=1000.0 + i)
        self.assertIsNotNone(self.s.atual_resumo())
        self.s.ignorar("editor", True)
        self.assertIsNone(self.s.atual_resumo())


class CurvaSegura(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.temps = (50, 50)
        self.v = Ventoinhas(self.tmp.name, dict, lambda: self.temps)
        self.v.modo, self.enviado = "curva", {}
        self.v._set = lambda sid, valor: self.enviado.__setitem__(sid, valor)
        self.v.lista = [{"id": f, "nome": f, "fonte": f, "curva": [[0, 30], [100, 60]], "alvo": None}
                        for f in ("cpu", "gpu", "max")]

    def tearDown(self):
        self.tmp.cleanup()

    def test_gpu_que_sumiu_leva_gpu_e_max_a_100(self):
        self.v.passo(0)
        self.temps = (50, None)
        self.v.passo(5)
        self.assertEqual(self.enviado["max"], 45)
        self.v.passo(16)
        self.assertEqual((self.enviado["cpu"], self.enviado["gpu"], self.enviado["max"]), (45, 100, 100))

    def test_pc_sem_leitura_de_gpu_usa_a_cpu(self):
        self.temps = (50, None)
        self.v.passo(0)
        self.v.passo(60)
        self.assertEqual(self.enviado["max"], 45)

    def test_sem_nenhuma_temperatura_vai_a_100(self):
        self.temps = (None, None)
        self.v.passo(0)
        self.v.passo(11)
        self.assertEqual(set(self.enviado.values()), {100})


class Endereco(unittest.TestCase):
    def test_host(self):
        with mock.patch.object(server, "NOME_PC", "meupc"):
            for h in ("192.168.0.10:8090", "127.0.0.1:8090", "localhost", "[::1]:8090", "MeuPC:8090", "meupc.local"):
                self.assertTrue(server.host_permitido(h), h)
            for h in ("site-ruim.com", "site-ruim.com:8090", "127.0.0.1.site-ruim.com", "meupc.site-ruim.com", "", None):
                self.assertFalse(server.host_permitido(h), h)

    def test_host_da_configuracao(self):
        with mock.patch.object(server, "config", lambda: {"enderecos": ["pc.minharede.net"]}):
            self.assertTrue(server.host_permitido("pc.minharede.net:8090"))


class Http(ComSessoes):
    def setUp(self):
        super().setUp()
        self.cfg["controles"] = {"ligado": True}
        p = mock.patch.object(server, "config", lambda: self.cfg)
        p.start()
        self.addCleanup(p.stop)
        server.Handler.sessoes = self.s
        self.srv = Servidor(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.porta = self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def pedir(self, metodo, caminho, corpo=None, host=None, **cab):
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        cab = {k.replace("_", "-"): v for k, v in cab.items()}
        c.request(metodo, caminho, json.dumps(corpo) if corpo is not None else None,
                  {"Host": host or f"127.0.0.1:{self.porta}", **cab})
        r = c.getresponse()
        b = r.read()
        c.close()
        try:
            return r.status, json.loads(b)
        except ValueError:
            return r.status, b

    def acao(self, acao, valor, **k):
        return self.pedir("POST", "/api/controle", {"acao": acao, "valor": valor}, X_PC_Monitor="1", **k)

    def test_site_de_fora_e_barrado(self):
        self.assertEqual(self.acao("nada", None, host="site-ruim.com")[0], 403)
        self.assertEqual(self.pedir("GET", "/api/sessoes", host="site-ruim.com")[0], 403)
        self.assertEqual(self.pedir("GET", "/api/sessoes")[0], 200)

    def test_stats_diz_a_idade_dos_dados(self):
        antigo = dict(server.state)
        server.state["ts"] = time.time() - 30
        try:
            self.assertAlmostEqual(self.pedir("GET", "/api/stats")[1]["idade"], 30, delta=2)
        finally:
            server.state.clear()
            server.state.update(antigo)

    def test_nao_e_jogo_funciona_com_controles_desligados(self):
        self.jogar("editor")
        self.cfg["controles"] = {"ligado": False}
        self.assertEqual(self.acao("nao_e_jogo", "editor")[0], 200)
        self.assertEqual(self.jogos(), [])
        self.assertEqual(self.acao("e_jogo", "editor")[0], 200)
        self.assertEqual(self.jogos(), ["editor"])
        self.assertEqual(self.acao("volume", 10)[0], 403)


if __name__ == "__main__":
    unittest.main()
