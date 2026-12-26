import unittest
from datetime import datetime, timedelta, timezone

from legatorius.securitytxt import analizar

FUTURO = (datetime.now(timezone.utc) + timedelta(days=200)).strftime("%Y-%m-%dT%H:%M:%SZ")


class SecurityTxt(unittest.TestCase):
    def test_vigente(self):
        r = analizar(f"Contact: mailto:seguridad@x.es\nContact: https://x.es/avisos\nExpires: {FUTURO}\nPolicy: https://x.es/p\n")
        self.assertEqual(r.estado, "vigente")
        self.assertEqual([c["valor"] for c in r.contactos], ["seguridad@x.es", "https://x.es/avisos"])
        self.assertEqual(r.politica, "https://x.es/p")
        self.assertEqual(r.avisos, [])

    def test_mayusculas_bom_crlf_y_comentarios(self):
        r = analizar(f"\ufeff# hola\r\nCONTACT : mailto:a@x.es\r\n\r\nexpires: {FUTURO.lower()}\r\n")
        self.assertEqual(r.estado, "vigente")

    def test_caducado(self):
        r = analizar("Contact: mailto:a@x.es\nExpires: 2022-01-01T00:00:00Z")
        self.assertEqual(r.estado, "caducado")

    def test_sin_fecha_o_con_fecha_mala(self):
        self.assertEqual(analizar("Contact: mailto:a@x.es").estado, "incompleto")
        r = analizar("Contact: mailto:a@x.es\nExpires: el año que viene")
        self.assertEqual(r.estado, "incompleto")
        self.assertIn("La fecha de caducidad no es válida", r.avisos)

    def test_correo_sin_mailto_se_acepta_con_aviso(self):
        r = analizar(f"Contact: a@x.es\nExpires: {FUTURO}")
        self.assertEqual(r.contactos, [{"tipo": "correo", "valor": "a@x.es"}])
        self.assertIn("El correo no lleva «mailto:»", r.avisos)

    def test_firmado(self):
        r = analizar("-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA512\n\nContact: mailto:a@x.es\n"
                     f"Expires: {FUTURO}\n- -- nota\n-----BEGIN PGP SIGNATURE-----\n\nabc\n-----END PGP SIGNATURE-----")
        self.assertTrue(r.firmado)
        self.assertEqual(r.estado, "vigente")

    def test_una_pagina_de_error_no_es_security_txt(self):
        self.assertIsNone(analizar("<!doctype html><p>Contact: mailto:a@x.es</p>"))
        self.assertIsNone(analizar("No encontrado"))
        self.assertIsNone(analizar(""))
        self.assertIsNone(analizar("User-agent: *\nDisallow: /"))

    def test_contactos_peligrosos_fuera(self):
        r = analizar(f"Contact: javascript:alert(1)\nContact: https://x.es/\"><script>\nContact: mailto:a@x.es?bcc=z@z.es\nExpires: {FUTURO}")
        self.assertEqual([c["valor"] for c in r.contactos], ["a@x.es"])
