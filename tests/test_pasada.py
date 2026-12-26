import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from legatorius import __version__, cli
from legatorius.directorio import Organismo
from legatorius.mensaje import mailto, redactar
from legatorius.pasada import documento, elegir, guardar, informe, recorrer
from tests.falsa import ClienteFalso
from tests.test_buscar import AYTO, PORTADA
from tests.test_securitytxt import FUTURO

OTRO = Organismo("ayto-9", "Ayuntamiento de Otropueblo", "ayuntamiento", "www.otropueblo.es", "Galicia", 25000)
WEBS = {"https://www.villaprueba.es/": PORTADA, "https://www.villaprueba.es/contacto": "info@villaprueba.es",
        "https://www.otropueblo.es/": "<title>Ayuntamiento de Otropueblo</title>",
        "https://www.otropueblo.es/.well-known/security.txt": f"Contact: mailto:csirt@otropueblo.es\nExpires: {FUTURO}"}


def ejecutar(*args, webs=WEBS):
    salida, errores = io.StringIO(), io.StringIO()
    with mock.patch.object(cli, "_cliente", lambda _a: ClienteFalso(webs)), \
            contextlib.redirect_stdout(salida), contextlib.redirect_stderr(errores):
        codigo = cli.main(list(args))
    return codigo, salida.getvalue(), errores.getvalue()


class Pasada(unittest.TestCase):
    def test_se_puede_cortar_y_seguir(self):
        with tempfile.TemporaryDirectory() as d:
            parcial = Path(d, "p.jsonl")
            recorrer([AYTO], parcial, ClienteFalso(WEBS))
            with parcial.open("a") as f:
                f.write('{"id": "a medias')
            c = ClienteFalso(WEBS)
            filas = recorrer([AYTO, OTRO], parcial, c)
            self.assertEqual([f["id"] for f in filas], ["ayto-0", "ayto-9"])
            self.assertFalse([u for u in c.pedidas if "villaprueba" in u])

    def test_un_fallo_raro_no_tira_la_pasada(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("legatorius.pasada.buscar", side_effect=RuntimeError):
            filas = recorrer([AYTO], Path(d, "p"), ClienteFalso({}))
        self.assertIn("Error inesperado: RuntimeError", filas[0]["avisos"])

    def test_documento_y_resumen(self):
        with tempfile.TemporaryDirectory() as d:
            doc = documento(recorrer([AYTO, OTRO], Path(d, "p"), ClienteFalso(WEBS)))
            guardar(doc, Path(d, "r.json"))
            leido = json.loads(Path(d, "r.json").read_text())
        self.assertEqual(leido["resumen"]["todos"], {"total": 2, "concluyentes": 2, "con_security_txt": 1, "vigentes": 1,
                                                    "niveles": {"general": 1, "seguridad": 1}})
        texto = informe(leido)
        self.assertIn("**1 publican security.txt** (50,0 %)", texto)
        self.assertIn("- Ayuntamiento de Otropueblo", texto)

    def test_elegir(self):
        lista = elegir(["ayuntamiento"], 100000)
        self.assertTrue(all(o.poblacion >= 100000 for o in lista))
        self.assertGreater(len(lista), 55)
        self.assertGreater(len(elegir()), 600)
        with self.assertRaises(ValueError):
            elegir(["bares"])


class Mensaje(unittest.TestCase):
    def test_a_un_buzon_general_no_se_le_cuenta_el_fallo(self):
        for nivel in ("general", "dpd", "tic", "formulario"):
            _, cuerpo = redactar("x.es", nivel, "CCN-CERT")
            self.assertNotIn("Cómo reproducirlo", cuerpo)
            self.assertIn("CCN-CERT", cuerpo)
        self.assertIn("Cómo reproducirlo", redactar("x.es", "seguridad", "CCN-CERT")[1])

    def test_mailto(self):
        enlace = mailto("info@x.es", "¿Qué tal & cómo?", "Línea 1\nLínea 2 & fin")
        datos = parse_qs(urlsplit(enlace).query)
        self.assertEqual(datos["subject"], ["¿Qué tal & cómo?"])
        self.assertEqual(datos["body"], ["Línea 1\r\nLínea 2 & fin"])


class Consola(unittest.TestCase):
    def test_un_dominio_cualquiera(self):
        codigo, salida, _ = ejecutar("villaprueba.es", webs={"https://villaprueba.es/": PORTADA, "https://villaprueba.es/contacto": "info@villaprueba.es"})
        self.assertEqual(codigo, 0)
        self.assertIn("AVISA A\n  info@villaprueba.es\n  Contacto general", salida)
        self.assertIn("No cuentes el fallo en el primer correo", salida)

    def test_por_nombre(self):
        webs = {"https://www.sevilla.org/": "<title>Ayuntamiento de Sevilla</title><a href='mailto:dpd@sevilla.org'>DPD</a>"}
        for consulta in (["sevilla"], ["Ayuntamiento", "de", "Sevilla"], ["https://www.sevilla.org/algo"], ["sevilla.org"]):
            codigo, salida, _ = ejecutar(*consulta, webs=webs)
            self.assertEqual(codigo, 0, consulta)
            self.assertIn("dpd@sevilla.org", salida)

    def test_json_mensaje_y_errores(self):
        webs = {"https://villaprueba.es/": PORTADA, "https://villaprueba.es/contacto": "info@villaprueba.es"}
        self.assertEqual(json.loads(ejecutar("--json", "villaprueba.es", webs=webs)[1])["nivel"], "general")
        codigo, salida, _ = ejecutar("mensaje", "villaprueba.es", "--firma", "Adrián", "--enlace", webs=webs)
        self.assertEqual(codigo, 0)
        self.assertIn("Para: info@villaprueba.es", salida)
        self.assertIn("mailto:info@villaprueba.es?subject=", salida)
        self.assertEqual(ejecutar("zzzzqqq")[0], 2)
        self.assertEqual(ejecutar("resumen", "/no/existe")[0], 2)

    def test_web_no_fiable_manda_al_equipo(self):
        codigo, salida, _ = ejecutar("sevilla", webs={"https://www.sevilla.org/": "<title>Casino online</title>info@sevilla.org"})
        self.assertNotIn("info@sevilla.org", salida)
        self.assertIn("incidentes@ccn-cert.cni.es", salida)
        self.assertIn("incidentes@ccn-cert.cni.es", ejecutar("mensaje", "sevilla", webs={})[1])

    def test_ayuda(self):
        self.assertIn("legatorius sevilla.org", ejecutar()[1])
        self.assertIn(__version__, ejecutar("--version")[1])
