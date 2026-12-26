"""Escolha da legenda do Jellyfin, entre todas as do episódio."""
import unittest

import controles


def leg(i, nome, **k):
    return {"Type": "Subtitle", "Index": i, "DisplayTitle": nome, **k}


class Legendas(unittest.TestCase):
    def setUp(self):
        self.jf = controles.Jellyfin(lambda: {})
        self.pedidos = []
        self.resposta = None
        self.jf._req = self._req

    def _req(self, caminho, metodo="GET", corpo=None, bruto=False):
        self.pedidos.append((caminho, metodo, corpo))
        if isinstance(self.resposta, Exception):
            raise self.resposta
        return self.resposta

    def sessao(self, streams, item="ep1"):
        it = {"Id": item, "Name": "Episódio"}
        if streams is not None:
            it["MediaStreams"] = streams
        s = {"Id": "s1", "UserId": "u1", "NowPlayingItem": it, "PlayState": {"SubtitleStreamIndex": 0}}
        self.jf.sessoes = [s]
        return s

    def test_lista_todas_e_so_legendas(self):
        s = self.sessao([leg(0, "Português"), {"Type": "Audio", "Index": 1}, leg(3, "English")])
        self.assertEqual(self.jf.resumo(s, True)["legendas"],
                         [{"index": 0, "nome": "Português"}, {"index": 3, "nome": "English"}])

    def test_nomes_repetidos_sao_numerados(self):
        s = self.sessao([leg(0, "Português"), leg(2, "Português"), leg(3, "English")])
        self.assertEqual([x["nome"] for x in self.jf._legendas(s)], ["Português (1)", "Português (2)", "English"])

    def test_legenda_baixada_no_meio_do_episodio_aparece(self):
        self.jf._legendas(self.sessao([leg(0, "Português")]))
        s = self.sessao([leg(0, "Português"), leg(1, "English")])
        self.assertEqual(len(self.jf._legendas(s)), 2)

    def test_falha_ao_buscar_a_lista_tenta_de_novo(self):
        s = self.sessao(None)
        self.resposta = OSError("fora do ar")
        self.assertEqual(self.jf._legendas(s), [])
        self.resposta = {"MediaStreams": [leg(0, "Português")]}
        self.assertEqual(len(self.jf._legendas(s)), 1)

    def test_troca_para_a_escolhida(self):
        self.sessao([leg(0, "Português"), leg(3, "English")])
        self.jf.comando("s1", "legenda", 3)
        self.assertEqual(self.pedidos, [("/Sessions/s1/Command", "POST",
                         {"Name": "SetSubtitleStreamIndex", "Arguments": {"Index": "3"}})])

    def test_desligar(self):
        self.sessao([leg(0, "Português")])
        self.jf.comando("s1", "legenda", -1)
        self.assertEqual(self.pedidos[0][2]["Arguments"], {"Index": "-1"})

    def test_recusa_legenda_que_nao_e_desse_episodio(self):
        self.sessao([leg(0, "Português")])
        with self.assertRaises(RuntimeError):
            self.jf.comando("s1", "legenda", 7)
        self.assertEqual(self.pedidos, [])


if __name__ == "__main__":
    unittest.main()
