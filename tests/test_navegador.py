"""Lo que se ve salir en el navegador, y lo que solo está escrito. La prueba entera usa un Chromium de verdad contra un servidor local."""
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from legatorius import cli, examen, informe, navegador, pasada
from legatorius.buscar import buscar
from legatorius.directorio import Organismo
from legatorius.navegador import Peticion, SinNavegador, Visita
from tests.falsa import ClienteFalso

AYTO = Organismo("ayto-0", "Ayuntamiento de Villaprueba", "ayuntamiento", "www.villaprueba.es", "Andalucía", 30000)
GTAG = "<script>var s=document.createElement('script');s.src='https://www.googletagmanager.com/gtag/js?id=G-1';document.head.append(s)</script>"
PORTADA = "<title>Ayuntamiento de Villaprueba</title><h1>Bienvenidos</h1>"


def sale(host, ruta="/", tipo="Script", **mas):
    return Peticion(host, ruta, tipo, **{"estado": 200, "salio": True, **mas})


def visita(*peticiones, **mas):
    return Visita(**{"navegador": "Chrome/159.0", "fecha": "2026-12-26T20:00:00Z", "url": "https://www.villaprueba.es/", "estado": 200, "completa": True, "peticiones": list(peticiones), **mas})


def examina(portada, abrir):
    c = ClienteFalso({"https://www.villaprueba.es/": PORTADA + portada, "http://www.villaprueba.es/": "-> https://www.villaprueba.es/"})
    r = buscar(AYTO, c, completo=True)
    return r, examen.examinar(r, c, abrir=abrir)


def frases(e, apartado):
    return [p.texto for p in e.puntos if p.apartado == apartado]


class Certeza(unittest.TestCase):
    def test_en_el_codigo_pero_sin_salir(self):
        """Lo de Zaragoza: Analytics está en la página y el navegador no lo pide."""
        r, e = examina(GTAG, lambda url: visita(sale("www.villaprueba.es", "/a.css")))
        self.assertEqual((e.pedidas, e.envios), ({}, {}))
        self.assertEqual(frases(e, "entrada"), ["El navegador no se ha conectado con ninguna empresa ni ha guardado cookies de seguimiento"])
        self.assertEqual(frases(e, "codigo"), ["El código nombra a Google, pero el navegador no lo ha pedido: Analytics (mide lo que haces)"])
        self.assertNotIn("mal", [p.nivel for p in e.puntos if p.apartado in ("entrada", "codigo")])
        self.assertEqual(informe.titular(e), "Al entrar, la portada no se conecta con ninguna empresa conocida.")

    def test_bajar_el_programa_no_es_enviar(self):
        _, e = examina(GTAG, lambda url: visita(sale("www.googletagmanager.com", "/gtag/js")))
        self.assertEqual((e.pedidas, e.envios), ({"Google": {"Analytics": "medicion"}}, {}))
        self.assertEqual([(p.nivel, p.texto, p.detalle) for p in e.puntos if p.apartado == "entrada"], [("ojo", "Se conecta con Google: Analytics (mide lo que haces)", "No he visto que envíe mediciones")])
        self.assertEqual(frases(e, "codigo"), [])

    def test_un_envio_visto(self):
        r, e = examina(GTAG, lambda url: visita(sale("www.googletagmanager.com", "/gtag/js"), sale("region1.google-analytics.com", "/g/collect", "Ping", estado=204), sale("region1.google-analytics.com", "/g/collect", "Ping", estado=204),
                                                galletas=[("villaprueba.es", "_ga", 400), ("villaprueba.es", "JSESSIONID", 0)]))
        self.assertEqual(e.envios, {"Google": {"Analytics": "medicion"}})
        p = next(p for p in e.puntos if p.nivel == "mal" and p.apartado == "entrada")
        self.assertEqual((p.texto, p.detalle), ("Envía un aviso de la visita a Google: Analytics (mide lo que haces)", "Petición vista: region1.google-analytics.com/g/collect"))
        self.assertIn("Te deja la cookie _ga, de Google Analytics, que dura un año", frases(e, "entrada"))
        self.assertEqual(e.pruebas[0], {"que": "envío", "host": "region1.google-analytics.com", "ruta": "/g/collect", "tipo": "Ping", "estado": 204, "veces": 2})
        self.assertEqual(informe.titular(e), "Al entrar, sin aceptar cookies, la portada envía un aviso de la visita a Google.")
        self.assertIn("region1.google-analytics.com", informe.en_html(r, e))
        texto = cli.ficha_examen(r, e)
        self.assertIn("COMPROBADO EN EL NAVEGADOR, SIN ACEPTAR COOKIES", texto)
        self.assertIn("no demuestra una infracción", " ".join(texto.split()))

    def test_a_medias_no_se_absuelve(self):
        _, e = examina("", lambda url: visita(sale("www.villaprueba.es"), completa=False))
        self.assertEqual([p.nivel for p in e.puntos if p.apartado == "entrada"], ["?"])
        self.assertIn("no ha terminado de cargar", informe.titular(e))

    def test_con_las_cookies_denegadas_se_dice(self):
        _, e = examina(GTAG, lambda url: visita(sale("region1.google-analytics.com", "/g/collect", sin_permiso=True)))
        self.assertEqual((e.envios, e.denegados), ({}, {"Google": {"Analytics": "medicion"}}))
        self.assertEqual([p.nivel for p in e.puntos if p.apartado == "entrada"], ["ojo"])
        self.assertTrue(navegador.sin_permiso("https://region1.google-analytics.com/g/collect?v=2&gcs=G100&dl=x"))
        for url in ("https://a.es/?gcs=G111", "https://a.es/?gcs=G101", "https://a.es/", "https://a.es/?gcs="):
            self.assertFalse(navegador.sin_permiso(url))

    def test_lo_que_no_llega_a_salir_no_cuenta(self):
        _, e = examina("", lambda url: visita(sale("www.google-analytics.com", "/g/collect", estado=0, salio=False, fallo="net::ERR_NAME_NOT_RESOLVED")))
        self.assertEqual((e.pedidas, e.envios, e.cortadas), ({}, {}, {"Google": {"Analytics": "medicion"}}))
        self.assertEqual([(p.nivel, p.texto) for p in e.puntos if p.apartado == "entrada"], [("?", "Intenta conectar con Google, pero no sale: Analytics (mide lo que haces)")])

    def test_si_la_red_lo_corta_todo_no_sale_limpia(self):
        for fallo, detalle in (("net::ERR_NAME_NOT_RESOLVED", "Lo corta tu red o tu DNS: en otra conexión podría salir"), ("csp", "Lo frena la propia web o el navegador")):
            r, e = examina("", lambda url, f=fallo: visita(sale("cdn.raro.example", estado=0, salio=False, fallo=f)))
            self.assertEqual([(p.nivel, p.texto, p.detalle) for p in e.puntos if p.apartado == "entrada"], [("?", "Intenta conectar, pero no sale, con raro.example", detalle)])
            self.assertIn("algo lo corta", informe.titular(e))

    def test_otros_sitios(self):
        _, e = examina("", lambda url: visita(sale("cdn.raro.example"), sale("sede.administracion.gob.es"), sale("static.villaprueba.es"), sale("consent.cookiebot.com"), sale("localhost")))
        self.assertEqual((e.pedidas, e.otros), ({}, ["raro.example"]))

    def test_si_el_navegador_falla_solo_queda_el_codigo(self):
        def falla(url):
            raise SinNavegador("no encuentro Chromium ni Chrome")
        for abrir, motivo in ((falla, "no encuentro Chromium ni Chrome"), (lambda url: visita(estado=403), "la web da error 403 al navegador"), (lambda url: visita(completa=False), "la web no ha llegado a cargar"), (None, "sin pedir")):
            with self.subTest(motivo):
                r, e = examina(GTAG, abrir)
                self.assertEqual((e.navegador, e.sin_navegador, e.pedidas), ("", motivo, {}))
                self.assertEqual(frases(e, "codigo"), ["Referencia a Google: Analytics (mide lo que haces)"])
                self.assertFalse([p for p in e.puntos if p.apartado in ("entrada", "codigo") and p.nivel == "mal"])
                self.assertIn("una referencia no confirma que se envíen datos", " ".join(cli.ficha_examen(r, e).split()))
                self.assertIn("contiene referencias", informe.titular(e))

    def test_que_es_un_envio(self):
        for direccion, si in (("www.google-analytics.com/j/collect", True), ("region1.analytics.google.com/g/collect", True), ("www.google-analytics.com/analytics.js", False), ("www.googletagmanager.com/gtm.js", False),
                              ("www.facebook.com/tr/", True), ("www.facebook.com/plugins/page.php", False), ("connect.facebook.net/es_ES/fbevents.js", False), ("www.facebook.com/trabajo", False),
                              ("static.doubleclick.net/instream/ad_status.js", False), ("googleads.g.doubleclick.net/pagead/id", False), ("googleads.g.doubleclick.net/pagead/viewthroughconversion/1/", True),
                              ("k.clarity.ms/collect", True), ("www.clarity.ms/tag/abc", False), ("noesgoogle-analytics.com/g/collect", False), ("www.youtube.com/embed/x", False)):
            with self.subTest(direccion):
                host, _, ruta = direccion.partition("/")
                self.assertEqual(bool(examen.es_envio(Peticion(host, "/" + ruta, ""))), si)

    def test_resumen_de_una_pasada(self):
        visitas = iter([visita(sale("region1.google-analytics.com", "/g/collect")), visita(sale("fonts.googleapis.com", "/css"))])
        c = ClienteFalso({"https://www.villaprueba.es/": PORTADA + GTAG, "https://www.otra.es/": PORTADA.replace("Villaprueba", "Otra") + GTAG})
        otra = Organismo("ayto-1", "Ayuntamiento de Otra", "ayuntamiento", "www.otra.es", "Andalucía", 30000)
        with tempfile.TemporaryDirectory() as d:
            filas = pasada.recorrer([AYTO, otra], Path(d, "p.jsonl"), c, 1, examina=True, abrir=lambda url: next(visitas))
        texto = pasada.informe(pasada.documento(filas))
        self.assertIn("2 portadas abiertas con un perfil vacío", texto)
        self.assertIn("| Envían un aviso de la visita a una herramienta de medición o publicidad | 1 (50,0 %) |", texto)
        self.assertIn("| Contienen referencias a herramientas de medición, publicidad o grabación de terceros | 2 (100,0 %) |", texto)
        self.assertIn("- Google: 1 webs (50,0 %)", texto)


class Apuntes(unittest.TestCase):
    def pasa(self, *mensajes):
        a = navegador._Apunta()
        for metodo, datos in mensajes:
            a.apunta("Network." + metodo, datos)
        return [(p.host, p.salio, p.estado) for p in a.todas]

    def test_el_salto_interno_a_https_no_ha_salido(self):
        pide = {"requestId": "1", "request": {"url": "http://www.youtube.com/a"}, "type": "Document"}
        salto = {**pide, "request": {"url": "https://www.youtube.com/a"}, "redirectResponse": {"status": 307, "headers": {"Non-Authoritative-Reason": "HSTS"}}}
        self.assertEqual(self.pasa(("requestWillBeSent", pide), ("requestWillBeSent", salto), ("loadingFailed", {"requestId": "1", "errorText": "net::ERR_FAILED"})), [("www.youtube.com", False, 0)])
        salto["redirectResponse"] = {"status": 302, "headers": {"Location": "x"}}
        self.assertEqual(self.pasa(("requestWillBeSent", pide), ("requestWillBeSent", salto)), [("www.youtube.com", True, 302), ("www.youtube.com", False, 0)])

    def test_cuando_cuenta_como_enviada(self):
        pide = ("requestWillBeSent", {"requestId": "1", "request": {"url": "https://a.es/x"}, "type": "Ping"})
        extra = ("requestWillBeSentExtraInfo", {"requestId": "1"})
        self.assertEqual(self.pasa(pide), [("a.es", False, 0)])
        self.assertEqual(self.pasa(pide, extra), [("a.es", True, 0)])
        self.assertEqual(self.pasa(extra, pide), [("a.es", True, 0)])
        self.assertEqual(self.pasa(pide, ("responseReceived", {"requestId": "1", "response": {"status": 200, "fromDiskCache": True}})), [("a.es", False, 200)])
        # Si el aviso de la petición se pierde, la respuesta la delata.
        self.assertEqual(self.pasa(("responseReceived", {"requestId": "9", "type": "Script", "response": {"url": "https://a.es/y", "status": 200}})), [("a.es", True, 200)])
        self.assertEqual(self.pasa(("responseReceived", {"requestId": "9", "response": {"url": "data:text/plain,x", "status": 200}})), [])
        self.assertEqual(self.pasa(("requestWillBeSent", {"requestId": "1", "request": {"url": "data:image/png;base64,AA"}}), extra), [])


LOCAL = {
    "www.villaprueba.example/": """<title>Ayuntamiento de Villaprueba</title><script>document.cookie="_ga=GA1.1.1.1;max-age=63072000";
        function pon(u){var s=document.createElement('script');s.src=u;document.head.append(s)}
        pon('http://www.googletagmanager.com/gtag/js?id=G-1'); function alAceptar(){pon('http://static.hotjar.com/c/hotjar-1.js')}</script>
        <img src="http://widgets.raro.example/a.png"><script src="http://bloqueado.example/x.js"></script><div style="height:20000px"></div>
        <iframe loading="lazy" src="http://player.vimeo.com/video/1"></iframe><script>setTimeout(() => alert('hola'), 100)</script>""",
    "www.googletagmanager.com/gtag/js": "navigator.sendBeacon('http://px.ads.linkedin.com/collect?dl=secreto', 'x')",
}


@unittest.skipUnless(navegador.buscar_programa(), "falta Chromium o Chrome")
class DeVerdad(unittest.TestCase):
    def setUp(self):
        self.recibidas = recibidas = []

        class Servidor(BaseHTTPRequestHandler):
            def do_GET(self):
                clave = self.headers["Host"].split(":")[0] + self.path.split("?")[0]
                recibidas.append(clave)
                cuerpo = LOCAL.get(clave, "x").encode()
                self.send_response(500 if clave.startswith("rota.") else 200)
                self.send_header("Content-Type", "text/javascript" if "/js" in clave else "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            do_POST = do_GET

            def log_message(self, *a):
                pass

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Servidor)
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)

    def abre(self, host, **mas):
        # La consulta horaria de Chromium no pertenece a la página de prueba.
        reglas = ("MAP bloqueado.example ~NOTFOUND, MAP clients2.google.com ~NOTFOUND, "
                  f"MAP * 127.0.0.1:{self.servidor.server_port}")
        extra = [f"--host-resolver-rules={reglas}", "--no-proxy-server"]
        if os.geteuid() == 0:  # solo en la máquina de pruebas, y solo con páginas de aquí
            extra.append("--no-sandbox")
        return navegador.abrir(f"http://{host}/", extra=tuple(extra), **{"minimo": 3.0, "tope": 40.0, **mas})

    def test_lo_apuntado_es_lo_que_ha_llegado_al_servidor(self):
        carpeta = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, carpeta)  # falla si queda el perfil sin borrar
        with mock.patch.object(tempfile, "tempdir", carpeta):
            v = self.abre("www.villaprueba.example")
        self.assertEqual((v.estado, v.completa, v.url), (200, True, "http://www.villaprueba.example/"))
        fuera = {p.host + p.ruta for p in v.peticiones if p.salio and "villaprueba" not in p.host}
        self.assertEqual(fuera, {x for x in self.recibidas if "villaprueba" not in x})
        self.assertEqual(fuera, {"www.googletagmanager.com/gtag/js", "px.ads.linkedin.com/collect", "widgets.raro.example/a.png"})
        self.assertEqual([(p.host, p.fallo) for p in v.peticiones if not p.salio], [("bloqueado.example", "net::ERR_NAME_NOT_RESOLVED")])
        self.assertIn("_ga", [n for _, n, _ in v.galletas])
        self.assertNotIn("secreto", json.dumps([vars(p) for p in v.peticiones]))
        e = examen.Examen("www.villaprueba.example")
        examen.mirar_visita(e, v, {"villaprueba.example"})
        self.assertEqual((set(e.envios), set(e.pedidas), e.otros), ({"Microsoft"}, {"Google", "Microsoft"}, ["raro.example"]))

    def test_web_que_falla(self):
        self.assertEqual(self.abre("rota.example").estado, 500)
        with self.assertRaises(SinNavegador):
            self.abre("bloqueado.example")

    def test_no_se_eterniza(self):
        with mock.patch.dict(LOCAL, {"www.lenta.example/": "<script>setInterval(() => fetch('/' + Math.random()), 50)</script>"}):
            empieza = time.monotonic()
            self.abre("www.lenta.example", tope=6.0)
        self.assertLess(time.monotonic() - empieza, 25)


class SinPrograma(unittest.TestCase):
    def test_se_explica(self):
        with mock.patch.object(navegador, "buscar_programa", lambda: ""), self.assertRaisesRegex(SinNavegador, "no encuentro Chromium"):
            navegador.abrir("https://www.villaprueba.es/")
        with mock.patch.object(os, "geteuid", lambda: 1000), self.assertRaises(SinNavegador):
            navegador.abrir("https://www.villaprueba.es/", programa="/bin/false")


if __name__ == "__main__":
    unittest.main()
