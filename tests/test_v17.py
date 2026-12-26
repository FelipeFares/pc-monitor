"""Salvar clipe: o painel confere se o vídeo apareceu mesmo e diz de qual programa ele é."""
import os
import tempfile
import unittest

import controles


class SalvarClipe(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.pasta = d.name
        self.apertos = 0

    def video(self, programa, nome, dados=b"x"):
        os.makedirs(os.path.join(self.pasta, programa), exist_ok=True)
        with open(os.path.join(self.pasta, programa, nome), "wb") as f:
            f.write(dados)

    def salvar(self, ao_apertar=lambda: None, ligada=True):
        def apertar():
            self.apertos += 1
            ao_apertar()
        return controles.salvar_clipe(nvidia=lambda: (ligada, self.pasta), apertar=apertar, limite=0.5, passo=0.02)

    def test_diz_de_qual_programa_e_o_clipe(self):
        self.assertEqual(self.salvar(lambda: self.video("Trails", "Trails 01.DVR.mp4")), "clipe salvo: Trails")

    def test_clipe_antigo_nao_conta(self):
        self.video("Trails", "velho.DVR.mp4")
        with self.assertRaisesRegex(RuntimeError, "não salvou"):
            self.salvar()
        self.assertEqual(self.apertos, 1)

    def test_gravacao_manual_nao_conta_como_clipe(self):
        with self.assertRaisesRegex(RuntimeError, "não salvou"):
            self.salvar(lambda: self.video("Trails", "gravacao.mp4"))

    def test_arquivo_vazio_ainda_nao_esta_salvo(self):
        with self.assertRaisesRegex(RuntimeError, "não salvou"):
            self.salvar(lambda: self.video("Trails", "a.DVR.mp4", b""))

    def test_sobreposicao_desligada_avisa_sem_apertar(self):
        with self.assertRaisesRegex(RuntimeError, "desligada"):
            self.salvar(ligada=False)
        self.assertEqual(self.apertos, 0)

    def test_primeiro_clipe_cria_a_pasta(self):
        self.pasta = os.path.join(self.pasta, "NVIDIA")
        self.assertEqual(self.salvar(lambda: self.video("Jogo", "a.DVR.mp4")), "clipe salvo: Jogo")

    def test_dois_toques_juntos_apertam_uma_vez(self):
        def de_novo():
            with self.assertRaisesRegex(RuntimeError, "já está"):
                self.salvar()
            self.video("Jogo", "a.DVR.mp4")
        self.salvar(de_novo)
        self.assertEqual(self.apertos, 1)


if __name__ == "__main__":
    unittest.main()
