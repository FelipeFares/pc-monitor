"""Sessões de captura órfãs: uma sobra impede o Windows de entregar quadros a todas as outras."""
import time
import unittest
from collections import deque

import server

LOGMAN = """
Data Collector Set                      Type                          Status
-------------------------------------------------------------------------------
Eventlog-Security                       Trace                         Running
pcmonitor_8090                          Trace                         Running
pcmonitor_8091                          Trace                         Running
outro_pcmonitor_8092                    Trace                         Running
"""


class Orfas(unittest.TestCase):
    def setUp(self):
        self.f = server.FpsReader(8090)
        self.paradas = []

    def limpar(self, texto=LOGMAN, lendo=()):
        self.f.limpar_orfas(listar=lambda: texto, lendo=lambda: {"pcmonitor_8090", *lendo}, parar=self.paradas.append)

    def test_para_a_orfa_na_segunda_vez_que_ve(self):
        self.limpar()
        self.assertEqual(self.paradas, [])      # pode ser outra cópia do painel ainda abrindo
        self.limpar()
        self.assertEqual(self.paradas, ["pcmonitor_8091"])

    def test_nao_mexe_na_que_tem_um_presentmon_lendo(self):
        for _ in range(3):
            self.limpar(lendo=("pcmonitor_8091",))
        self.assertEqual(self.paradas, [])

    def test_visto_so_uma_vez_recomeca_a_conta(self):
        self.limpar()
        self.limpar(lendo=("pcmonitor_8091",))
        self.limpar()
        self.assertEqual(self.paradas, [])

    def test_listagem_incompleta_do_windows_nao_zera_a_conta(self):
        self.limpar()
        self.limpar(texto="")
        self.limpar()
        self.assertEqual(self.paradas, ["pcmonitor_8091"])

    def test_sem_saber_quem_le_nao_para_nada(self):
        def falha():
            raise RuntimeError("não deu para listar")
        for _ in range(3):
            with self.assertRaises(RuntimeError):
                self.f.limpar_orfas(listar=lambda: LOGMAN, lendo=falha, parar=self.paradas.append)
        self.assertEqual(self.paradas, [])


class JogoFechado(unittest.TestCase):
    def leitor(self, idade):
        f = server.FpsReader(1)
        f.frames[1] = deque((i * 16.0, 16.0) for i in range(200))
        f.names[1], f.now_ms, f.ultimo_quadro = "jogo.exe", 199 * 16.0, time.time() - idade
        return f

    def test_fps_some_quando_os_quadros_param(self):
        f = self.leitor(server.FpsReader.QUADRO_MAX_S + 1)
        self.assertIsNone(f.snapshot()["fps"])
        self.assertIsNone(f.pid_atual)

    def test_fps_continua_com_quadros_chegando(self):
        self.assertAlmostEqual(self.leitor(1).snapshot()["fps"], 62.5)


if __name__ == "__main__":
    unittest.main()
