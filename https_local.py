"""HTTPS do PC Monitor com um certificado próprio do PC.

Com https, o Chrome do tablet instala o painel como app de verdade (tela cheia, tela acesa pelo
Wake Lock), sem precisar de chrome://flags. Em dados/https ficam:
  ca.crt / ca.key        a "autoridade" (CA) só deste PC: instale o ca.crt no tablet uma vez;
  servidor.crt / .key    o certificado do painel, com o IP do PC, assinado pela CA.
O certificado é refeito sozinho quando o IP do PC muda; a CA continua a mesma.

A mesma porta atende os dois: conexão que começa com TLS vira https; texto puro (http) só
entrega o ca.crt e manda o resto para o https. No próprio PC (127.0.0.1) o http continua normal.

Precisa do pacote "cryptography" (python -m pip install cryptography). Sem ele, fica só http.
"""
import datetime
import ipaddress
import os
import socket
import ssl
import time
from http.server import ThreadingHTTPServer


def ips_do_pc():
    """IP do PC na rede local e 127.0.0.1. O connect de UDP não manda nada pela rede."""
    ips = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 53))
            ip = s.getsockname()[0]
            if ip and ip != "0.0.0.0":
                ips.append(ip)
    except OSError:
        pass
    return ips + ["127.0.0.1"]


def _gerar(pasta, ips):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    os.makedirs(pasta, exist_ok=True)
    agora = datetime.datetime.now(datetime.timezone.utc)
    pem = serialization.Encoding.PEM
    pkcs8 = dict(encoding=pem, format=serialization.PrivateFormat.PKCS8,
                 encryption_algorithm=serialization.NoEncryption())
    uso = dict(content_commitment=False, key_encipherment=False, data_encipherment=False,
               key_agreement=False, encipher_only=False, decipher_only=False)
    arq_ca, arq_ca_key = os.path.join(pasta, "ca.crt"), os.path.join(pasta, "ca.key")
    if os.path.exists(arq_ca) and os.path.exists(arq_ca_key):
        with open(arq_ca, "rb") as f:
            ca = x509.load_pem_x509_certificate(f.read())
        with open(arq_ca_key, "rb") as f:
            ca_key = serialization.load_pem_private_key(f.read(), None)
    else:
        ca_key = ec.generate_private_key(ec.SECP256R1())
        nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "PC Monitor (CA deste PC)"),
                          x509.NameAttribute(NameOID.ORGANIZATION_NAME, "PC Monitor")])
        ca = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(ca_key.public_key())
              .serial_number(x509.random_serial_number())
              .not_valid_before(agora - datetime.timedelta(days=1))
              .not_valid_after(agora + datetime.timedelta(days=3650))
              .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
              .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, **uso),
                             critical=True)
              .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
              .sign(ca_key, hashes.SHA256()))
        with open(arq_ca_key, "wb") as f:
            f.write(ca_key.private_bytes(**pkcs8))
        with open(arq_ca, "wb") as f:
            f.write(ca.public_bytes(pem))
    chave = ec.generate_private_key(ec.SECP256R1())
    san = [x509.IPAddress(ipaddress.ip_address(i)) for i in ips] + [x509.DNSName("localhost")]
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, ips[0])]))
            .issuer_name(ca.subject).public_key(chave.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(agora - datetime.timedelta(days=1))
            .not_valid_after(agora + datetime.timedelta(days=397))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=False, crl_sign=False, **uso),
                           critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    with open(os.path.join(pasta, "servidor.key"), "wb") as f:
        f.write(chave.private_bytes(**pkcs8))
    with open(os.path.join(pasta, "servidor.crt"), "wb") as f:
        f.write(cert.public_bytes(pem) + ca.public_bytes(pem))
    with open(os.path.join(pasta, "ips.txt"), "w", encoding="utf-8") as f:
        f.write(",".join(ips))


def preparar(pasta):
    """Garante o certificado com os IPs de agora e devolve o contexto TLS (ou None e o motivo)."""
    ips = ips_do_pc()
    crt, key = os.path.join(pasta, "servidor.crt"), os.path.join(pasta, "servidor.key")
    try:
        with open(os.path.join(pasta, "ips.txt"), encoding="utf-8") as f:
            atuais = f.read().strip()
    except OSError:
        atuais = ""
    velho = not os.path.exists(crt) or time.time() - os.path.getmtime(crt) > 300 * 86400
    try:
        if velho or not os.path.exists(key) or atuais != ",".join(ips):
            _gerar(pasta, ips)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(crt, key)
        return ctx, None
    except ImportError:
        return None, "falta o pacote cryptography (python -m pip install cryptography)"
    except Exception as e:  # noqa: BLE001 (o painel segue em http)
        return None, str(e)


class Servidor(ThreadingHTTPServer):
    """ThreadingHTTPServer que atende http e https na mesma porta."""

    def __init__(self, endereco, handler, tls=None):
        self.tls = tls
        super().__init__(endereco, handler)

    def finish_request(self, request, client_address):
        # roda na thread da conexão: espiar o primeiro byte não trava as outras
        if self.tls is not None:
            request.settimeout(30)
            try:
                primeiro = request.recv(1, socket.MSG_PEEK)
            except OSError:
                return
            if primeiro == b"\x16":  # ClientHello do TLS
                try:
                    seguro = self.tls.wrap_socket(request, server_side=True)
                except (ssl.SSLError, OSError):
                    return
                try:
                    super().finish_request(seguro, client_address)
                finally:
                    seguro.close()
                return
        super().finish_request(request, client_address)


def eh_https(handler):
    return isinstance(handler.request, ssl.SSLSocket)
