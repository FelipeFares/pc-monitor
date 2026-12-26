"""Sessão com o nome do jogo que está dentro do emulador (Lichii, Eden)."""
import os
import tempfile
import unittest

import nomes
import sessoes

LINHA = "[  61.132091] Frontend <Info> main_window.cpp:3664:BootGame: Booting game: 0400D4201C6EA000 | {} (64-bit) | 1.1.1\n"


class NomeNoEmulador(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dados = d.name
        self.exe = os.path.join(d.name, "app", "lichii.exe")
        self.janelas = []
        self.e = nomes.Emuladores(dados=d.name, caminho=lambda pid: self.exe, janelas=lambda pid: self.janelas)

    def log(self, texto, *pasta, nome="eden_log.txt", modo="a"):
        p = os.path.join(self.dados, *(pasta or ("lichii",)), "log")
        os.makedirs(p, exist_ok=True)
        with open(os.path.join(p, nome), modo, encoding="utf-8") as f:
            f.write(texto)
        return os.path.join(p, nome)

    def test_le_do_titulo_da_janela(self):
        self.janelas = ["Outra", "Lichii 2026.12.3 | Mario Tennis Fever (64-bit) | 1.1.1 | NVIDIA"]
        self.assertEqual(self.e.jogo("lichii", 7), "Mario Tennis Fever")

    def test_le_do_registro(self):
        self.log("inicio\n" + LINHA.format("Mario Tennis Fever") + "mais\n")
        self.assertEqual(self.e.jogo("lichii", 7), "Mario Tennis Fever")

    def test_trocar_de_jogo_sem_fechar_o_emulador(self):
        self.log(LINHA.format("Jogo A"))
        self.assertEqual(self.e.jogo("lichii", 7), "Jogo A")
        self.log(LINHA.format("Jogo B"))
        self.assertEqual(self.e.jogo("lichii", 7), "Jogo B")

    def test_abrir_o_emulador_de_novo_nao_herda_o_jogo_anterior(self):
        self.log(LINHA.format("Jogo A"))
        self.e.jogo("lichii", 7)
        self.log("registro novo\n", modo="w")
        self.assertIsNone(self.e.jogo("lichii", 8))

    def test_usa_o_registro_mais_novo(self):
        velho = self.log(LINHA.format("Velho"), nome="eden_log_2.txt")
        os.utime(velho, (1, 1))
        self.log(LINHA.format("Novo"))
        self.assertEqual(self.e.jogo("lichii", 7), "Novo")

    def test_ignora_o_registro_antigo_guardado(self):
        self.log(LINHA.format("Velho"), nome="eden_log.txt.old.txt")
        self.assertIsNone(self.e.jogo("lichii", 7))

    def test_emulador_portatil_usa_a_pasta_user_dele(self):
        self.log(LINHA.format("Errado"))
        self.log(LINHA.format("Portátil"), "app", "user")
        self.assertEqual(self.e.jogo("lichii", 7), "Portátil")

    def test_sem_nome_de_verdade_fica_o_emulador(self):
        self.log(LINHA.format("main"))
        self.assertIsNone(self.e.jogo("lichii", 7))

    def test_jogo_comum_nao_e_emulador(self):
        self.janelas = ["X | Mario (64-bit)"]
        self.assertIsNone(self.e.jogo("sora_2nd", 7))


class SessaoDoEmulador(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.s = sessoes.Sessoes(d.name, lambda: {})
        self.addCleanup(self.s.db.close)

    def jogar(self, titulo, t0, n=40):
        for i in range(n):
            self.s.tick({"fps": {"fps": 60, "app": "lichii", "titulo": titulo}}, [16.6] * 60, agora=t0 + i)

    def test_sessao_leva_o_nome_do_jogo(self):
        self.jogar("Mario Tennis Fever", 1000)
        self.assertEqual(self.s.atual.jogo, "Mario Tennis Fever")

    def test_outro_jogo_abre_outra_sessao(self):
        self.jogar("Jogo A", 1000)
        self.jogar("Jogo B", 1040)
        self.assertEqual(self.s.atual.jogo, "Jogo B")

    def test_sem_nome_usa_o_programa(self):
        self.jogar(None, 1000)
        self.assertEqual(self.s.atual.jogo, "lichii")

    def test_nao_e_jogo_vale_para_o_nome(self):
        self.s.ignorar("Jogo A", True)
        self.jogar("Jogo A", 1000)
        self.assertIsNone(self.s.atual)


if __name__ == "__main__":
    unittest.main()
