"""El cliente contra un servidor de verdad, en esta misma máquina."""
import gzip
import shutil
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from legatorius.red import MAX_BYTES, Cliente, ErrorRed, decodificar, normalizar_host


class Servidor(BaseHTTPRequestHandler):
    vistos: list = []

    def log_message(self, *_):
        pass

    def do_GET(self):
        type(self).vistos.append((self.path, self.headers.get("User-Agent")))
        if self.path == "/lento":
            time.sleep(2)
        if self.path == "/gotea":
            self.send_response(200)
            self.end_headers()
            try:
                for _ in range(60):
                    self.wfile.write(b"x")
                    self.wfile.flush()
                    time.sleep(0.1)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if self.path == "/galletas":
            self.send_response(302)
            self.send_header("Location", "/fin")
            self.send_header("Set-Cookie", "a=1; Path=/")
            self.send_header("Set-Cookie", "b=2; Max-Age=60")
            self.end_headers()
            return
        if self.path == "/bucle":
            self.send_response(302)
            self.send_header("Location", "/bucle")
            self.end_headers()
            return
        if self.path == "/salta":
            self.send_response(301)
            self.send_header("Location", "/ñandú?a=á")
            self.end_headers()
            return
        cuerpo, extra, estado = b"hola", {}, 200
        if self.path == "/gzip":
            cuerpo, extra = gzip.compress("cañón".encode()), {"Content-Encoding": "gzip"}
        if self.path == "/enorme":
            cuerpo = b"x" * (MAX_BYTES * 2)
        if self.path == "/latin":
            cuerpo = "Peñíscola".encode("latin-1")
        if self.path == "/robots.txt":
            cuerpo = b"User-agent: *\nDisallow: /cerrado\n"
        if self.path == "/404":
            estado = 404
        self.send_response(estado)
        self.send_header("Content-Type", "text/plain")
        for k, v in extra.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        try:
            self.wfile.write(cuerpo)
        except (BrokenPipeError, ConnectionResetError):
            pass


def arrancar(contexto=None):
    s = ThreadingHTTPServer(("127.0.0.1", 0), Servidor)
    if contexto:
        s.socket = contexto.wrap_socket(s.socket, server_side=True)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


class Red(unittest.TestCase):
    def test_una_web_que_gotea_no_espera_para_siempre(self):
        inicio = time.monotonic()
        with self.assertRaises(ErrorRed) as c:
            Cliente(espera=0, timeout=0.3, permitir_privadas=True).leer(self.base + "/gotea")
        self.assertEqual(c.exception.tipo, "tiempo")
        self.assertLess(time.monotonic() - inicio, 3)

    def test_todas_las_cookies_tambien_las_de_los_saltos(self):
        r = self.c.leer(self.base + "/galletas")
        self.assertEqual([g[1].split(";")[0] for g in r.galletas], ["a=1", "b=2"])
        self.assertIn("content-type", r.cabeceras)

    def test_dns_que_cambia_entre_medias(self):
        """El dominio parece público al comprobarlo y luego lleva a esta máquina."""
        c = Cliente(espera=0, timeout=2)
        antes = len(Servidor.vistos)
        with mock.patch.object(c, "_comprobar_destino"), mock.patch("urllib.request.getproxies", dict), self.assertRaises(ErrorRed) as e:
            c.leer(self.base + "/interno")
        self.assertEqual(e.exception.tipo, "privada")
        self.assertEqual(len(Servidor.vistos), antes)

    @classmethod
    def setUpClass(cls):
        cls.s = arrancar()
        cls.base = f"http://127.0.0.1:{cls.s.server_port}"
        cls.c = Cliente(espera=0, timeout=1, permitir_privadas=True)

    @classmethod
    def tearDownClass(cls):
        cls.s.shutdown()
        cls.s.server_close()

    def test_lee_y_se_identifica(self):
        self.assertEqual(self.c.leer(self.base + "/").texto, "hola")
        self.assertIn("Legatorius", Servidor.vistos[-1][1])

    def test_comprimido_latin1_y_errores(self):
        self.assertEqual(self.c.leer(self.base + "/gzip").texto, "cañón")
        self.assertEqual(self.c.leer(self.base + "/latin").texto, "Peñíscola")
        self.assertEqual(self.c.leer(self.base + "/404").estado, 404)

    def test_corta_las_paginas_enormes(self):
        self.assertEqual(len(self.c.leer(self.base + "/enorme").cuerpo), MAX_BYTES)

    def test_redirecciones(self):
        r = self.c.leer(self.base + "/salta")
        self.assertEqual(r.estado, 200)
        self.assertIn("%C3%B1", r.url)
        with self.assertRaises(ErrorRed) as e:
            self.c.leer(self.base + "/bucle")
        self.assertEqual(e.exception.tipo, "saltos")

    def test_tiempo_agotado_y_puerto_cerrado(self):
        with self.assertRaises(ErrorRed) as e:
            self.c.leer(self.base + "/lento")
        self.assertEqual(e.exception.tipo, "tiempo")
        with self.assertRaises(ErrorRed):
            self.c.leer("http://127.0.0.1:1/")

    def test_no_entra_en_redes_internas(self):
        for url in ("http://127.0.0.1/", "http://localhost/", "http://169.254.169.254/latest/", "http://[::1]/", "http://10.0.0.1/"):
            with self.assertRaises(ErrorRed) as e:
                Cliente(espera=0, timeout=1).leer(url)
            self.assertEqual(e.exception.tipo, "privada", url)

    def test_direcciones_que_no_valen(self):
        for url in ("file:///etc/passwd", "ftp://x.es/", "https://u:p@x.es/", "https:///x"):
            with self.assertRaises(ErrorRed):
                self.c.leer(url)

    def test_robots(self):
        self.assertTrue(self.c.permitido(self.base + "/abierto"))
        self.assertFalse(self.c.permitido(self.base + "/cerrado/x"))

    def test_espera_entre_peticiones(self):
        c = Cliente(espera=0.2, timeout=1, permitir_privadas=True)
        t = time.monotonic()
        for _ in range(3):
            c.leer(self.base + "/")
        self.assertGreaterEqual(time.monotonic() - t, 0.39)

    @unittest.skipUnless(shutil.which("openssl"), "hace falta openssl")
    def test_certificado_sin_validar(self):
        with tempfile.TemporaryDirectory() as d:
            clave, cert = Path(d, "k.pem"), Path(d, "c.pem")
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", clave, "-out", cert,
                            "-days", "2", "-subj", "/CN=otra.es"], check=True, capture_output=True)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert, clave)
            s = arrancar(ctx)
            try:
                r = self.c.leer(f"https://127.0.0.1:{s.server_port}/")
                self.assertEqual((r.texto, r.tls), ("hola", "malo"))
            finally:
                s.shutdown()
                s.server_close()

    def test_normalizar_host(self):
        self.assertEqual(normalizar_host(" https://WWW.Sevilla.org/x?y "), "www.sevilla.org")
        self.assertEqual(normalizar_host("peñascosa.es"), "xn--peascosa-e3a.es")
        for malo in ("", "http://", "sevilla", "a b.es", "-x.es", "x..es", "127.0.0.1", "x.es;rm"):
            with self.assertRaises(ValueError, msg=malo):
                normalizar_host(malo)

    def test_decodificar(self):
        self.assertEqual(decodificar(b"\xef\xbb\xbfhola"), "hola")
        self.assertEqual(decodificar("ñ".encode("cp1252"), "inventado"), "ñ")
