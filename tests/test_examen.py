import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from unittest import mock

from legatorius import agenda, cli, derechos, examen, informe
from legatorius.buscar import buscar
from legatorius.directorio import Organismo, con_articulo, organismos
from legatorius.pasada import documento, recorrer
from legatorius.pasada import informe as resumen
from legatorius.red import Respuesta
from tests.falsa import ClienteFalso

AYTO = Organismo("ayto-0", "Ayuntamiento de Villaprueba", "ayuntamiento", "www.villaprueba.es", "Andalucía", 30000)
CABEZA = "<title>Ayuntamiento de Villaprueba</title><h1>Bienvenidos</h1>"
PROPIAS = {"villaprueba.es"}


def ver(contenido):
    empresas, _, otros, gestor = examen.terceros(contenido, "https://www.villaprueba.es/", PROPIAS)
    return empresas, otros, gestor


class Terceros(unittest.TestCase):
    def test_lo_que_se_carga_solo(self):
        empresas, otros, _ = ver("""
            <script async src="https://www.googletagmanager.com/gtag/js?id=G-1"></script>
            <link rel="stylesheet" href="https://fonts.googleapis.com/css?family=Lato">
            <iframe src="https://www.google.com/maps/embed?pb=1"></iframe><iframe src="//www.youtube-nocookie.com/embed/x"></iframe>
            <img src="/logo.png"><img srcset="https://cdn.raro.example/a.png 1x, /b.png 2x"><script src="https://static.villaprueba.es/a.js"></script>""")
        self.assertEqual(empresas, {"Google": {"Analytics": "medicion", "tipos de letra": "contenido", "Maps": "contenido", "YouTube": "contenido"}})
        self.assertEqual(otros, ["raro.example"])

    def test_los_trozos_de_codigo_de_siempre(self):
        empresas, *_ = ver("""<script>(function(w,d,s,l,i){j.src='https://www.googletagmanager.com/gtm.js?id='+i;})(window)</script>
            <script>!function(f,b,e,v){t.src=v}(window,document,'script','https://connect.facebook.net/en_US/fbevents.js');fbq('init','1');</script>
            <script>(function(h){r.src='//static.hotjar.com/c/hotjar-'+1})(window)</script>""")
        self.assertEqual(set(empresas), {"Google", "Meta", "Hotjar"})
        self.assertIn("publicidad", empresas["Meta"].values())

    def test_lo_que_no_se_carga_no_cuenta(self):
        for trozo in ('<script type="text/plain" data-cookieconsent="statistics" src="https://www.google-analytics.com/analytics.js"></script>',
                      '<script type="text/plain">j.src="https://www.googletagmanager.com/gtm.js"</script>',
                      '<iframe data-src="https://www.youtube.com/embed/x"></iframe>',
                      '<noscript><iframe src="https://www.googletagmanager.com/ns.html?id=1"></iframe></noscript>',
                      '<a href="https://www.facebook.com/villaprueba">Facebook</a>',
                      '<script>var enlace = "https://www.facebook.com/villaprueba";</script>',
                      '<!-- <script src="https://www.google-analytics.com/ga.js"></script> -->'):
            with self.subTest(trozo[:60]):
                self.assertEqual(ver(trozo)[:2], ({}, []))

    def test_guardar_una_direccion_no_es_cargarla(self):
        analytics = "https://www.googletagmanager.com/gtag/js?id=G-1"
        for trozo in (f'<script type="application/json">{{"src": "{analytics}"}}</script>', f'<script type="text/template"><script src="{analytics}"></script>',
                      f'<script>/* s.src = "{analytics}"; */ var a = 1; a.src = "/b.js";</script>', f"<script>a.src = '/b.js'; // s.src='{analytics}'</script>",
                      f'<script>var permitidos = ["{analytics}"];</script>', '<link rel="preconnect" href="https://www.googletagmanager.com">'):
            with self.subTest(trozo[:70]):
                self.assertEqual(examen.terceros(trozo, "https://www.villaprueba.es/", PROPIAS)[:3], ({}, {}, []))
        # Una dirección lleva «//» y no es un comentario.
        self.assertIn("Google", ver(f"<script>var u='https://a.es/x'; s.src='{analytics}'; // fin</script>")[0])

    def test_lo_que_espera_a_que_bajes(self):
        empresas, quiza, *_ = examen.terceros('<iframe loading="lazy" src="https://www.youtube.com/embed/1"></iframe><img loading="lazy" src="/a.png">', "https://www.villaprueba.es/", PROPIAS)
        self.assertEqual((empresas, quiza), ({}, {"Google": {"YouTube": "contenido"}}))

    def test_gestor_de_cookies(self):
        pagina = '<script src="https://consent.cookiebot.com/uc.js" data-cbid="1" {}></script><script src="https://www.googletagmanager.com/gtm.js"></script><script src="https://cdn.jsdelivr.net/a.js"></script>'
        empresas, quiza, otros, gestor = examen.terceros(pagina.format('data-blockingmode="auto"'), "https://www.villaprueba.es/", PROPIAS)
        self.assertEqual((set(empresas), set(quiza), otros, gestor), ({"jsDelivr"}, {"Google"}, [], "Cookiebot"))
        self.assertIn("Google", ver(pagina.format(""))[0])

    def test_lo_que_quiza_espera_a_que_aceptes_no_se_afirma(self):
        analytics = "s.src='https://www.googletagmanager.com/gtag/js?id=G-1';"
        for guion in ("if (localStorage.cookies_aceptadas) {%s}", "function alAceptar() {%s}", "if (getCookie('consent')) {%s}", "document.addEventListener('cookieAccepted', () => {%s})"):
            with self.subTest(guion):
                empresas, quiza, *_ = examen.terceros("<script>" + guion % analytics + "</script>", "https://www.villaprueba.es/", PROPIAS)
                self.assertEqual((empresas, set(quiza)), ({}, {"Google"}))
        # Esto carga siempre, aunque nombre las cookies o el permiso.
        for guion in ("%s gtag('config', 'G-1', {cookie_flags: 'SameSite=None'});", "gtag('consent', 'default', {ad_storage: 'denied'}); %s", "(function(){%s})(); ga('create', 'UA-1', {cookieDomain: 'auto'})"):
            with self.subTest(guion):
                self.assertIn("Google", ver("<script>" + guion % analytics + "</script>")[0])

    def test_otra_administracion_no_es_una_empresa(self):
        propio = organismos()[40].host
        self.assertEqual(ver(f'<img src="https://{propio}/a.png"><img src="https://administracion.gob.es/b.png">')[:2], ({}, []))

    def test_html_roto(self):
        self.assertEqual(ver("<script src='http://[mal'></script><iframe src='https://<'><img src=''>")[0], {})


class Cookies(unittest.TestCase):
    def test_de_quien_son_y_cuanto_duran(self):
        pronto = (datetime.now(timezone.utc) + timedelta(days=400)).strftime("%a, %d-%b-%Y %H:%M:%S GMT")
        c = {x["nombre"]: x for x in examen.leer_cookies([
            ("www.villaprueba.es", "_ga=GA1.2; Max-Age=63072000; Path=/"), ("www.villaprueba.es", "PHPSESSID=abc; path=/; HttpOnly"),
            ("www.villaprueba.es", f"rara=1; expires={pronto}"), ("www.villaprueba.es", "TS01ab34cd=1; Path=/"), ("x.doubleclick.net", "IDE=1; Max-Age=100"), ("a.es", "sin valor")], PROPIAS)}
        self.assertEqual((c["_ga"]["de"], c["_ga"]["dias"]), ("Google Analytics", 730))
        self.assertEqual((c["PHPSESSID"]["clase"], c["PHPSESSID"]["dias"], c["TS01ab34cd"]["clase"]), ("tecnica", 0, "tecnica"))
        self.assertTrue(399 <= c["rara"]["dias"] <= 400 and not c["rara"]["clase"])
        self.assertTrue(c["IDE"]["ajena"])
        self.assertNotIn("sin valor", c)

    def test_tiempo_en_palabras(self):
        self.assertEqual([examen._tiempo(d) for d in (1, 30, 90, 365, 390, 730)], ["un día", "30 días", "3 meses", "un año", "un año", "2 años"])


class Examen(unittest.TestCase):
    def examina(self, portada, webs=None):
        c = ClienteFalso({"https://www.villaprueba.es/": CABEZA + portada, "http://www.villaprueba.es/": "-> https://www.villaprueba.es/", **(webs or {})})
        r = buscar(AYTO, c, completo=True)
        return r, examen.examinar(r, c), c

    def test_entero(self):
        r, e, c = self.examina('<script src="https://www.googletagmanager.com/gtag/js"></script><a href="/privacidad">Protección de datos</a>',
                               {"https://www.villaprueba.es/privacidad": "Delegado de protección de datos: dpd@villaprueba.es"})
        self.assertEqual(e.dpd, "sí")
        self.assertFalse(any(u.startswith("http://") for u in c.pedidas))
        texto = cli.ficha_examen(r, e)
        for trozo in ("Referencia a Google: Analytics (mide lo que haces)", "dpd@villaprueba.es", "legatorius derecho acceso www.villaprueba.es"):
            self.assertIn(trozo, texto)
        self.assertLess(len(json.dumps(e.dict())), 1500)

    def test_web_que_no_avisa_a_nadie(self):
        _, e, _ = self.examina("<p>Hola</p>")
        self.assertEqual([p.nivel for p in e.puntos if p.apartado in ("entrada", "codigo")], ["bien"])

    def test_informe_no_deja_colar_html(self):
        r, e, _ = self.examina('<img src="https://malo.example/<b>">')
        e.dice("entrada", "mal", "<script>alert(1)</script>")
        pagina = informe.en_html(r, e)
        self.assertNotIn("<script>", pagina)
        self.assertIn("&lt;script&gt;", pagina)

    def test_pasada_con_examen(self):
        c = ClienteFalso({"https://www.villaprueba.es/": CABEZA + '<script src="https://connect.facebook.net/es/fbevents.js"></script>'})
        with tempfile.TemporaryDirectory() as d:
            filas = recorrer([AYTO], Path(d, "p.jsonl"), c, 1, examina=True)
        self.assertEqual(filas[0]["examen"]["empresas"], {"Meta": {"píxel de Facebook": "publicidad"}})
        texto = resumen(documento(filas))
        self.assertIn("| Tienen alguna de publicidad | 1 (100,0 %) |", texto)
        self.assertIn("- Meta: 1 webs (100,0 %)", texto)


class Derechos(unittest.TestCase):
    def test_cada_carta_dice_lo_suyo(self):
        for clave, d in derechos.DERECHOS.items():
            with self.subTest(clave):
                asunto, cuerpo = derechos.carta(AYTO, clave, "26 de diciembre de 2026")
                self.assertIn(d.titulo, asunto)
                self.assertIn("artículo 12.3", cuerpo)
                self.assertNotIn("{", cuerpo)

    def test_articulos(self):
        self.assertIn("de datos del Ayuntamiento de Villaprueba", derechos.carta(AYTO, "acceso", "x")[1])
        for nombre, frase in (("Universidad de Sevilla", "a la Universidad de Sevilla"), ("Cortes de Aragón", "a las Cortes de Aragón"), ("Renfe", "a Renfe"), ("Ministerio de Sanidad", "al Ministerio de Sanidad")):
            self.assertEqual(con_articulo(nombre, "a"), frase)
        sin = {o.nombre.split()[0] for o in organismos() if o.tipo in ("ayuntamiento", "ministerio", "comunidad", "universidad", "diputacion") and con_articulo(o.nombre) == o.nombre}
        self.assertLessEqual(len(sin), 12, sorted(sin))

    def test_a_quien_le_toca(self):
        for tipo, comunidad, esperada in (("ayuntamiento", "Andalucía", "ctpda"), ("universidad", "Cataluña", "apdcat"), ("sanidad", "País Vasco", "avpd"),
                                          ("ayuntamiento", "Galicia", "aepd"), ("ministerio", "Estado", "aepd"), ("empresa", "Andalucía", "aepd"), ("otro", "", "aepd")):
            self.assertEqual(derechos.autoridad_de(Organismo("a", "a", tipo, "a.es", comunidad)), esperada, (tipo, comunidad))

    def test_las_comunidades_existen_en_el_directorio(self):
        hay = {o.comunidad for o in organismos()}
        self.assertTrue({a["comunidad"] for a in derechos.autoridades().values() if "comunidad" in a} <= hay)


class Agenda(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = Path(d.name)
        p = mock.patch.dict(os.environ, {"LEGATORIUS_DATOS": d.name})
        p.start()
        self.addCleanup(p.stop)

    def orden(self, *argumentos):
        fuera, error = StringIO(), StringIO()
        with redirect_stdout(fuera), redirect_stderr(error):
            codigo = cli.main(list(argumentos))
        return codigo, fuera.getvalue(), error.getvalue()

    def test_un_mes_de_fecha_a_fecha(self):
        for enviado, limite in ((date(2026, 1, 31), date(2026, 3, 2)), (date(2026, 12, 28), date(2027, 1, 28)), (date(2027, 1, 13), date(2027, 2, 15)), (date(2028, 1, 31), date(2028, 2, 29))):
            self.assertEqual(agenda.vence(enviado, "acceso"), limite, enviado)

    def test_de_principio_a_fin(self):
        self.assertEqual(self.orden("plazos")[1].strip(), "No tienes nada pendiente.")
        self.assertIn("número 1", self.orden("enviado", "acceso", "sevilla.org", "--fecha", "1/9/2026")[1])
        self.assertIn("número 2", self.orden("enviado", "aviso", "sevilla.org")[1])
        self.assertEqual(agenda.fichero().stat().st_mode & 0o777, 0o600)
        texto = self.orden("plazos")[1]
        self.assertIn("legatorius reclamar 1", texto)
        self.assertIn("faltan 15 días", texto)
        _, carta, consejos = self.orden("reclamar", "1")
        self.assertIn("Ese plazo terminó el 1 de octubre de 2026", carta)
        self.assertIn("CTPDA", consejos)
        self.assertIn("incidentes@ccn-cert.cni.es", self.orden("reclamar", "2")[1])
        self.assertEqual(self.orden("contestado", "1")[0], 0)
        self.assertNotIn("reclamar", self.orden("plazos")[1])
        self.assertIn("contestado", self.orden("plazos", "--todo")[1])

    def test_no_se_reclama_antes_de_tiempo(self):
        self.orden("enviado", "supresion", "sevilla.org")
        codigo, _, error = self.orden("reclamar", "1")
        self.assertEqual(codigo, 2)
        self.assertIn("Todavía están en plazo", error)
        self.assertIn("la respuesta no resuelve", self.orden("reclamar", "1", "--contestaron")[1])

    def test_agenda_rota_no_se_pisa(self):
        self.d.joinpath("agenda.json").write_text("roto")
        self.assertEqual(self.orden("enviado", "acceso", "sevilla.org")[0], 2)
        self.assertEqual(self.d.joinpath("agenda.json").read_text(), "roto")

    def test_fechas(self):
        self.assertEqual(cli._fecha("26/12/2026"), date(2026, 12, 26))
        self.assertEqual(cli._fecha("2026-12-26"), date(2026, 12, 26))
        for mala in ("31/2/2026", "ayer", "1/2"):
            with self.assertRaises(ValueError):
                cli._fecha(mala)
        self.assertEqual(self.orden("enviado", "acceso", "sevilla.org", "--fecha", "1/1/2090")[0], 2)

    def test_carta_sin_red(self):
        codigo, carta, consejos = self.orden("derecho", "acceso", "sevilla.org", "--sin-red")
        self.assertEqual(codigo, 0)
        self.assertIn("Ayuntamiento de Sevilla", carta)
        self.assertIn("reg.redsara.es", consejos)


if __name__ == "__main__":
    unittest.main()
