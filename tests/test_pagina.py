import unittest

from legatorius.pagina import leer_pagina, llano


def correos(html):
    return [c.valor for c in leer_pagina(html, "https://www.x.es/").correos]


class Pagina(unittest.TestCase):
    def test_formas_de_esconder_un_correo(self):
        self.assertEqual(correos('<a href="mailto:Info@X.es?subject=hola">Escríbenos</a>'), ["info@x.es"])
        self.assertEqual(correos("<p>dpd [at] x [dot] es</p>"), ["dpd@x.es"])
        self.assertEqual(correos("<p>dpd (arroba) x.es</p>"), ["dpd@x.es"])
        self.assertEqual(correos("<p>registro arroba x.es</p>"), ["registro@x.es"])
        self.assertEqual(correos("<p>info&#64;x&#46;es</p>"), ["info@x.es"])

    def test_cloudflare(self):
        clave = 0x42
        cifrado = bytes([clave, *[b ^ clave for b in b"dpd@x.es"]]).hex()
        self.assertEqual(correos(f'<span class="__cf_email__" data-cfemail="{cifrado}">[email&#160;protected]</span>'), ["dpd@x.es"])
        self.assertEqual(correos(f'<a href="/cdn-cgi/l/email-protection#{cifrado}">correo</a>'), ["dpd@x.es"])

    def test_joomla(self):
        html = """<span id="cloak1">protegida<script>
        document.getElementById('cloak1').innerHTML = '';
        var prefix = '&#109;a' + 'i&#108;' + '&#116;o';
        var path = 'hr' + 'ef' + '=';
        var addy1 = 'r&#101;g&#105;str&#111;' + '&#64;';
        addy1 = addy1 + 'x' + '&#46;' + '&#101;s';
        var addy_text1 = 'r&#101;g&#105;str&#111;' + '&#64;' + 'x' + '&#46;' + '&#101;s';
        </script></span>"""
        self.assertEqual(correos(html), ["registro@x.es"])

    def test_no_confunde_imagenes_ni_estilos(self):
        self.assertEqual(correos('<img src="logo@2x.png"><style>a{b:c@d.es}</style><p>foto@2x.png</p>'), [])

    def test_enlaces_y_titulo(self):
        p = leer_pagina('<title>Ayuntamiento de X</title><meta property="og:site_name" content="Equis">'
                        '<a href="/legal"><img alt="Aviso legal"></a><a href="javascript:x()">no</a>', "https://www.x.es/es/")
        self.assertEqual(p.enlaces, [("https://www.x.es/legal", "Aviso legal")])
        self.assertIn("Equis", p.titulo)

    def test_html_roto(self):
        self.assertEqual(correos("<div><a href='mailto:info@x.es'>a<div></a></span><p"), ["info@x.es"])

    def test_llano(self):
        self.assertEqual(llano("  A Coruña/La Ñora·"), "a coruna la nora")
