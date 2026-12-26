import json
import unittest

from legatorius.buscar import _identidad, buscar, clasificar
from legatorius.directorio import Organismo, buscar_nombre, dominio_base, equipos, equipos_de, organismos, por_dominio
from legatorius.pagina import Pagina
from legatorius.red import ErrorRed
from tests.falsa import ClienteFalso
from tests.test_securitytxt import FUTURO

AYTO = Organismo("ayto-0", "Ayuntamiento de Villaprueba", "ayuntamiento", "www.villaprueba.es", "Andalucía", 30000)
PIE = '<footer><a href="/aviso-legal">Aviso legal</a><a href="/privacidad">Protección de datos</a><a href="/contacto">Contacto</a></footer>'
PORTADA = "<title>Ayuntamiento de Villaprueba</title><h1>Bienvenidos</h1>" + PIE


def valores(r):
    return [(c.clase, c.valor) for c in r.canales]


class Buscar(unittest.TestCase):
    def test_security_txt_manda_y_no_se_lee_mas(self):
        c = ClienteFalso({"https://www.villaprueba.es/.well-known/security.txt": f"Contact: mailto:csirt@villaprueba.es\nExpires: {FUTURO}",
                          "https://www.villaprueba.es/": PORTADA})
        r = buscar(AYTO, c)
        self.assertEqual((r.nivel, r.security_txt, r.principal.valor), ("seguridad", "vigente", "csirt@villaprueba.es"))
        self.assertFalse([u for u in c.pedidas if "contacto" in u])

    def test_caducado_sirve_pero_se_dice(self):
        r = buscar(AYTO, ClienteFalso({"https://www.villaprueba.es/security.txt": "Contact: mailto:a@villaprueba.es\nExpires: 2020-01-01T00:00:00Z",
                                       "https://www.villaprueba.es/": PORTADA}))
        self.assertEqual((r.security_txt, r.principal.nota), ("caducado", "security.txt caducado"))

    def test_sin_security_txt_usa_lo_que_la_web_ensena(self):
        r = buscar(AYTO, ClienteFalso({
            "https://www.villaprueba.es/": PORTADA,
            "https://www.villaprueba.es/contacto": "<p>Teléfono 950</p><a href='mailto:registro@villaprueba.es'>Registro</a><form><textarea></textarea></form>",
            "https://www.villaprueba.es/privacidad": "<p>Puede contactar con el Delegado de Protección de Datos en consultas.rgpd@asesoria.com o dpd@villaprueba.es</p>",
        }))
        self.assertEqual(r.security_txt, "no_publica")
        self.assertEqual(valores(r), [("dpd", "dpd@villaprueba.es"), ("dpd", "consultas.rgpd@asesoria.com"),
                                      ("general", "registro@villaprueba.es"), ("formulario", "https://www.villaprueba.es/contacto")])

    def test_no_ensena_correos_de_personas_ni_de_la_empresa_que_hizo_la_web(self):
        r = buscar(AYTO, ClienteFalso({
            "https://www.villaprueba.es/": PORTADA + "<p>Diseño web: info@agencia.com</p>",
            "https://www.villaprueba.es/contacto": "<p>Concejala: maria.lopez@villaprueba.es</p><p>juan@villaprueba.es</p>",
        }))
        self.assertEqual(valores(r), [])
        self.assertEqual(r.nivel, "equipo")

    def test_seguridad_a_secas_puede_ser_la_policia(self):
        bases = {"villaprueba.es"}
        self.assertIsNone(clasificar("seguridad@villaprueba.es", "Concejalía de Seguridad Ciudadana y Policía Local", bases))
        self.assertEqual(clasificar("seguridad@villaprueba.es", "Para comunicar una vulnerabilidad", bases), "seguridad")
        self.assertEqual(clasificar("seguridad.informatica@villaprueba.es", "", bases), "seguridad")

    def test_buzones_como_los_de_verdad(self):
        casos = {
            "dpd": "delegadoprotecciondatos delegado.protecciondatos oficprotecciondatos protecciondatos proteccion.datos "
                   "delegadodeprotecciondedatos delegat_proteccio_dades protecciodedades proteccio.dades dpd dpd.consejeria dpo "
                   "delegada-proteccion-datos dataprotec.dpd lopd datospersonales datuenbabesa rgpd2 protdatos",
            "general": "info info2 informacion informacion.ciudadana registro registrogeneral registre rexistro ayuntamiento "
                       "ayuntamientodelepe aytolepe ajuntament ajuntamentdereus concello udala udaletxea atencionciudadana "
                       "atencioalciutada contacto contacta secretaria oac oac.general 010 sac buzondelciudadano webmaster web",
            "tic": "informatica sistemas cau tic soporte.web serviciosinformaticos",
            "seguridad": "csirt ciberseguridad seguridad.informacion seguridadtic seguridad-informatica vulnerabilidades "
                         "responsable.seguridad.informacion seguretat.informacio cert soc",
            None: "maria.lopez jperez juan alcaldesa turismo informacionturistica infojuventud policialocal deportes biblioteca "
                  "seguridad certificados social socorro webinar sedentarismo sacramento.ruiz prensa matricula contratacion",
        }
        for clase, buzones in casos.items():
            for buzon in buzones.split():
                self.assertEqual(clasificar(f"{buzon}@villaprueba.es", "", {"villaprueba.es"}), clase, buzon)
        self.assertEqual(clasificar("dpd@asesoria.com", "", {"villaprueba.es"}), "dpd")
        self.assertIsNone(clasificar("dpd@aepd.es", "Puede reclamar ante la Agencia", {"villaprueba.es"}))

    def test_pueblo_con_el_correo_en_la_diputacion(self):
        self.assertEqual(clasificar("ayuntamiento.villaprueba@dipgra.es", "", {"villaprueba.es"}), "general")
        self.assertIsNone(clasificar("info@empresa.com", "", {"villaprueba.es"}))
        self.assertEqual(clasificar("villaprueba@villaprueba.es", "", {"villaprueba.es"}), "general")

    def test_dominio_que_cambio_de_manos(self):
        for portada in ("<title>Casino online</title>Apuestas deportivas en Villaprueba info@villaprueba.es",
                        "<title>Zapatos baratos</title><a href='mailto:info@villaprueba.es'>c</a>"):
            r = buscar(AYTO, ClienteFalso({"https://www.villaprueba.es/": portada}))
            self.assertIn("La portada no parece la del organismo", r.revisar)

    def test_web_que_bloquea_no_cuenta_como_que_no_lo_publica(self):
        r = buscar(AYTO, ClienteFalso({"https://www.villaprueba.es/": 403, "https://www.villaprueba.es/.well-known/security.txt": 403,
                                       "https://www.villaprueba.es/security.txt": 403}))
        self.assertEqual((r.security_txt, r.leida, r.nivel), ("sin_comprobar", False, "equipo"))
        self.assertIn("La web no deja leerse a los programas", r.avisos)

    def test_pagina_de_error_con_estado_200(self):
        r = buscar(AYTO, ClienteFalso({"https://www.villaprueba.es/": PORTADA,
                                       "https://www.villaprueba.es/.well-known/security.txt": "<html>No existe. Contact: x</html>"}))
        self.assertEqual(r.security_txt, "no_publica")

    def test_certificado_malo_se_marca(self):
        r = buscar(AYTO, ClienteFalso({"https://www.villaprueba.es/": PORTADA}, sin_tls={"www.villaprueba.es"}))
        self.assertIn("El certificado de la web no es válido", r.revisar)

    def test_sin_www_y_redirecciones(self):
        r = buscar(AYTO, ClienteFalso({"https://villaprueba.es/": "-> https://web.villaprueba.es/inicio",
                                       "https://web.villaprueba.es/inicio": PORTADA,
                                       "https://villaprueba.es/.well-known/security.txt": f"Contact: https://villaprueba.es/avisos\nExpires: {FUTURO}"}))
        self.assertEqual((r.security_txt, r.principal.tipo, r.web_final), ("vigente", "web", "https://web.villaprueba.es/inicio"))

    def test_robots(self):
        r = buscar(AYTO, ClienteFalso({"https://www.villaprueba.es/robots.txt": "User-agent: *\nDisallow: /", "https://www.villaprueba.es/": PORTADA}))
        self.assertFalse(r.leida)

    def test_otras_lenguas(self):
        cat = Organismo("ayto-1", "Ayuntamiento de Vilaprova", "ayuntamiento", "www.vilaprova.cat", "Cataluña", 30000)
        r = buscar(cat, ClienteFalso({"https://www.vilaprova.cat/": "<title>Ajuntament de Vilaprova</title><a href='/dades'>Protecció de dades</a><a href='/c'>Contacte</a>",
                                      "https://www.vilaprova.cat/dades": "Delegat de Protecció de Dades: dpd@vilaprova.cat",
                                      "https://www.vilaprova.cat/c": "ajuntament@vilaprova.cat"}))
        self.assertEqual(valores(r), [("dpd", "dpd@vilaprova.cat"), ("general", "ajuntament@vilaprova.cat")])
        eus = Organismo("ayto-2", "Ayuntamiento de Herriproba", "ayuntamiento", "www.herriproba.eus", "País Vasco", 30000)
        r = buscar(eus, ClienteFalso({"https://www.herriproba.eus/": "<title>Herriprobako Udala</title><p>Herriproba</p><a href='/k'>Kontaktua</a>",
                                      "https://www.herriproba.eus/k": "udala@herriproba.eus"}))
        self.assertEqual(valores(r), [("general", "udala@herriproba.eus")])

    def test_no_se_piden_muchas_paginas(self):
        c = ClienteFalso({"https://www.villaprueba.es/": PORTADA + '<a href="/vulnerabilidades">Comunicar vulnerabilidades</a>' * 9})
        buscar(AYTO, c)
        self.assertLessEqual(len(c.pedidas), 12)

    def test_portadas_que_mandan_a_otra_pagina(self):
        for salto in ('<meta http-equiv="refresh" content="0; url=/es/">', '<script>window.location.href = "/es/";</script>'):
            r = buscar(AYTO, ClienteFalso({"https://www.villaprueba.es/": salto, "https://www.villaprueba.es/es/": PORTADA + "info@villaprueba.es"}))
            self.assertEqual((r.revisar, valores(r)), ([], [("general", "info@villaprueba.es")]), salto)

    def test_la_privacidad_enlazada_desde_el_aviso_legal(self):
        r = buscar(AYTO, ClienteFalso({"https://www.villaprueba.es/": '<title>Villaprueba</title><a href="/legal">Aviso legal</a>',
                                       "https://www.villaprueba.es/legal": '<a href="/rgpd">Política de privacidad</a>',
                                       "https://www.villaprueba.es/rgpd": "dpd@villaprueba.es"}))
        self.assertEqual(valores(r), [("dpd", "dpd@villaprueba.es")])

    def test_direcciones_de_siempre_si_no_hay_enlaces(self):
        r = buscar(AYTO, ClienteFalso({"https://www.villaprueba.es/": "<title>Villaprueba</title>",
                                       "https://www.villaprueba.es/contacto": "registro@villaprueba.es"}))
        self.assertEqual(valores(r), [("general", "registro@villaprueba.es")])

    def test_todos_los_organismos_se_reconocen_por_su_nombre(self):
        for o in organismos():
            self.assertTrue(_identidad(o, Pagina("x", titulo=o.nombres[1])), o.nombre)
        uni = next(o for o in organismos() if o.host == "www.upc.edu")
        self.assertTrue(_identidad(uni, Pagina("x", titulo="Universitat Politècnica de Catalunya")))

    def test_salida_en_json(self):
        json.dumps(buscar(AYTO, ClienteFalso({"https://www.villaprueba.es/": PORTADA})).dict())

    def test_red_caida(self):
        r = buscar(AYTO, ClienteFalso({"https://otra.es/": ErrorRed("x")}))
        self.assertEqual((r.leida, r.security_txt), (False, "sin_comprobar"))


class Directorio(unittest.TestCase):
    def test_es_coherente(self):
        todos = organismos()
        self.assertGreater(len(todos), 6000)
        self.assertEqual(len({o.id for o in todos}), len(todos))
        for o in todos:
            self.assertRegex(o.host, r"^[a-z0-9.-]+\.[a-z0-9-]{2,}$", o.nombre)
            self.assertTrue(o.nombre and o.comunidad, o.id)
            for e in equipos_de(o):
                self.assertIn(e, equipos())

    def test_equipos_por_territorio(self):
        por = {o.nombre: equipos_de(o)[0] for o in organismos()}
        self.assertEqual(por["Ayuntamiento de València"], "csirt-cv")
        self.assertEqual(por["Ayuntamiento de Vigo"], "csirt-gal")
        self.assertEqual(por["Ayuntamiento de Bilbao"], "cyberzaintza")
        self.assertEqual(por["Ayuntamiento de Sevilla"], "ccn-cert")
        self.assertEqual(por["Universidad de Granada"], "rediris")
        self.assertEqual(por["Ministerio de Sanidad"], "ccn-cert")

    def test_buscar_por_nombre_y_dominio(self):
        self.assertEqual(buscar_nombre("Sevilla")[0].host, "www.sevilla.org")
        self.assertEqual(buscar_nombre("ayuntamiento de malaga")[0].nombre, "Ayuntamiento de Málaga")
        self.assertEqual(buscar_nombre("dgt")[0].host, "www.dgt.es")
        self.assertEqual(por_dominio("sede.madrid.es").nombre, "Ayuntamiento de Madrid")
        self.assertIsNone(por_dominio("example.com"))
        self.assertEqual(dominio_base("a.b.mapa.gob.es"), "mapa.gob.es")
