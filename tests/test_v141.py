"""Sessões de captura órfãs: uma sobra impede o Windows de entregar quadros a todas as outras."""
import unittest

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

    def limpar(self, texto=LOGMAN, no_ar=()):
        self.f.limpar_orfas(listar=lambda: texto, no_ar=lambda porta: porta in no_ar, parar=self.paradas.append)

    def test_para_a_orfa_na_segunda_vez_que_ve(self):
        self.limpar()
        self.assertEqual(self.paradas, [])      # pode ser outra cópia do painel ainda abrindo
        self.limpar()
        self.assertEqual(self.paradas, ["pcmonitor_8091"])

    def test_nao_mexe_na_de_outro_painel_no_ar(self):
        for _ in range(3):
            self.limpar(no_ar=(8091,))
        self.assertEqual(self.paradas, [])

    def test_visto_so_uma_vez_recomeca_a_conta(self):
        self.limpar()
        self.limpar(no_ar=(8091,))
        self.limpar()
        self.assertEqual(self.paradas, [])


if __name__ == "__main__":
    unittest.main()
