"""PIN dos controles: outro aparelho só mexe no PC com ele. No próprio PC não é pedido.

É criado na tela CONTROLES aberta no PC. Em dados/pin.json fica só o resumo (hash), nunca o número.
Cinco erros seguidos bloqueiam aquele aparelho por 1 minuto.
"""

import hashlib
import hmac
import json
import os
import re
import threading
import time

ERROS_MAX, BLOQUEIO_S, VOLTAS = 5, 60, 200_000


class PinErrado(Exception):
    pass


class Bloqueado(Exception):
    pass


class Pin:
    def __init__(self, pasta):
        self.arq = os.path.join(pasta, "pin.json")
        self.lock = threading.Lock()
        self.erros = {}       # aparelho (IP) -> [quantos, hora do último]
        self.ultimo_ok = None   # evita refazer a conta (lenta de propósito) a cada toque
        self.dados = None
        if os.path.exists(self.arq):
            # arquivo estragado: dá erro ao abrir o painel, em vez de liberar tudo em silêncio
            with open(self.arq, encoding="utf-8") as f:
                d = json.load(f)
            self.dados = {"sal": bytes.fromhex(d["sal"]), "hash": bytes.fromhex(d["hash"])}

    @property
    def existe(self):
        return self.dados is not None

    @staticmethod
    def _resumo(pin, sal):
        return hashlib.pbkdf2_hmac("sha256", pin.encode(), sal, VOLTAS)

    def criar(self, pin):
        pin = str(pin or "")
        if not re.fullmatch(r"[0-9]{4,8}", pin):
            raise ValueError("o PIN precisa ter de 4 a 8 números")
        sal = os.urandom(16)
        novo = {"sal": sal, "hash": self._resumo(pin, sal)}
        with self.lock:
            with open(self.arq + ".tmp", "w", encoding="utf-8") as f:
                json.dump({k: v.hex() for k, v in novo.items()}, f)
            os.replace(self.arq + ".tmp", self.arq)
            self.dados, self.ultimo_ok, self.erros = novo, None, {}

    def remover(self):
        with self.lock:
            if os.path.exists(self.arq):
                os.remove(self.arq)
            self.dados, self.ultimo_ok, self.erros = None, None, {}

    def conferir(self, aparelho, pin, agora=None):
        agora = time.time() if agora is None else agora
        with self.lock:
            if self.dados is None:
                return
            n, em = self.erros.get(aparelho, (0, 0))
            if n >= ERROS_MAX:
                if agora - em < BLOQUEIO_S:
                    raise Bloqueado(f"muitas tentativas; espere {round(BLOQUEIO_S - (agora - em))} s")
                n = 0
            if not pin:
                raise PinErrado("digite o PIN dos controles")
            pin = str(pin)
            if pin == self.ultimo_ok or hmac.compare_digest(self._resumo(pin, self.dados["sal"]), self.dados["hash"]):
                self.ultimo_ok = pin
                self.erros.pop(aparelho, None)
                return
            self.erros[aparelho] = (n + 1, agora)
            raise PinErrado("PIN errado")
