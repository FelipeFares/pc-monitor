"""Volume do jogo aberto, separado do volume do PC."""
import time
import unittest

import controles


class SomDoJogo(unittest.TestCase):
    def setUp(self):
        self.w = controles.MidiaWindows()
        self.enviados = []
        self.w.comando = self.enviados.append

    def ajudante(self, **estado):
        self.w.estado = {"recebido": time.time(), **estado}

    def test_avisa_o_ajudante_quando_o_jogo_muda(self):
        self.ajudante(jogoPid=0)
        self.w.seguir_jogo(50, "jogo.exe")
        self.assertEqual(self.enviados, ["jogo 50"])
        self.ajudante(jogoPid=50)
        self.w.seguir_jogo(50, "jogo.exe")
        self.assertEqual(self.enviados, ["jogo 50"])

    def test_jogo_pausado_ou_minimizado_continua_com_volume(self):
        self.ajudante(jogoPid=0)
        self.w.seguir_jogo(50, "jogo.exe")
        self.ajudante(jogoPid=50, jogoVol=30, jogoMudo=False)
        self.w.seguir_jogo(None, None)
        self.assertEqual(self.w.som_do_jogo(), {"pid": 50, "app": "jogo", "volume": 30, "mudo": False})

    def test_jogo_fechado_some(self):
        self.ajudante(jogoPid=0)
        self.w.seguir_jogo(50, "jogo.exe")
        self.ajudante(jogoPid=0)
        self.assertIsNone(self.w.som_do_jogo())

    def test_jogo_que_ainda_nao_tocou_som(self):
        self.ajudante(jogoPid=0)
        self.w.seguir_jogo(50, "jogo.exe")
        self.ajudante(jogoPid=50, jogoVol=None)
        self.assertIsNone(self.w.som_do_jogo()["volume"])

    def test_muda_volume_e_mudo_so_do_jogo_mostrado(self):
        self.ajudante(jogoPid=50, jogoVol=30, jogoMudo=False)
        self.w.volume_jogo(50, 45)
        self.w.volume_jogo(50, 900)
        self.w.mudo_jogo(50)
        self.assertEqual(self.enviados, ["voljogo 50 45", "voljogo 50 100", "mudojogo 50"])
        with self.assertRaises(RuntimeError):
            self.w.volume_jogo(51, 45)
        with self.assertRaises(RuntimeError):
            self.w.mudo_jogo(None)

    def test_sem_som_nao_finge_que_mudou(self):
        self.ajudante(jogoPid=50, jogoVol=None)
        with self.assertRaises(RuntimeError):
            self.w.volume_jogo(50, 45)
        self.assertEqual(self.enviados, [])


if __name__ == "__main__":
    unittest.main()
