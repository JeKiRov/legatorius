"""Cartas para saber qué tienen de ti, corregirlo o borrarlo, y para reclamar si no contestan.

Los artículos citados son del Reglamento General de Protección de Datos (RGPD). Las cartas son un
modelo para que las adaptes: no sustituyen a un abogado.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from .directorio import Organismo, con_articulo

REGISTRO = "https://reg.redsara.es/"


@dataclass(frozen=True)
class Derecho:
    titulo: str
    articulo: str
    resumen: str
    pide: str
    ojo: str = ""


DERECHOS = {
    "acceso": Derecho(
        "acceso a mis datos", "15", "qué tienen de ti, de dónde lo han sacado y a quién se lo han dado",
        """Quiero ejercer mi derecho de acceso. Les pido que me digan:

- Qué datos míos tienen, con una copia.
- Para qué los usan y con qué base legal.
- De dónde los han sacado, si no se los di yo.
- A quién se los han dado o se los van a dar, con el nombre de cada destinatario.
- Si salen de la Unión Europea y con qué garantías.
- Cuánto tiempo los van a guardar.
- Si han tomado alguna decisión sobre mí de forma automática y con qué criterios.""",
        "Si tienen muchos datos tuyos, pueden pedirte que concretes. Ayuda decir desde ya qué trámite o servicio te interesa."),
    "rectificacion": Derecho(
        "rectificación de mis datos", "16", "corregir un dato que está mal o incompleto",
        """Quiero ejercer mi derecho de rectificación.

Dato que está mal: [qué pone ahora]
Lo correcto es: [qué debería poner]
Lo demuestra: [documento que adjunto]

Les pido también que avisen del cambio a quienes hayan recibido el dato (artículo 19).""",
        "Adjunta algo que demuestre el dato correcto."),
    "supresion": Derecho(
        "supresión de mis datos", "17", "que borren tus datos",
        """Quiero ejercer mi derecho de supresión. Les pido que borren: [qué datos, o todos los que tengan]

Motivo: [ya no hacen falta / retiro mi consentimiento / no tenían base para usarlos]

Les pido también que avisen a quienes hayan recibido esos datos (artículo 19). Si la ley les obliga a conservar alguno, díganme cuál, por qué norma y hasta cuándo.""",
        "Una administración puede negarse si necesita el dato para cumplir una ley o una función pública. Tiene que explicártelo."),
    "oposicion": Derecho(
        "oposición al uso de mis datos", "21", "que dejen de usarlos para algo",
        """Quiero ejercer mi derecho de oposición. Les pido que dejen de usar mis datos para: [qué uso]

Por mi situación: [por qué te perjudica]""",
        "Si es para publicidad, no hace falta dar motivos y tienen que parar siempre."),
    "limitacion": Derecho(
        "limitación del uso de mis datos", "18", "que los guarden sin usarlos mientras se aclara algo",
        """Quiero ejercer mi derecho a la limitación. Les pido que conserven estos datos sin usarlos: [qué datos]

Motivo: [no son exactos y lo están comprobando / no quiero que los borren porque los necesito para reclamar / he pedido la oposición y está pendiente]"""),
    "portabilidad": Derecho(
        "portabilidad de mis datos", "20", "llevarte tus datos en un fichero que otro pueda leer",
        """Quiero ejercer mi derecho a la portabilidad. Les pido los datos que les he dado en un formato estructurado y de uso común, como CSV o JSON.

[Opcional: envíenlos directamente a …]""",
        "Solo vale para datos que diste tú con tu consentimiento o por un contrato. No vale para lo que una administración hace por ley: ahí usa el derecho de acceso."),
    "brecha": Derecho(
        "información sobre una brecha de seguridad", "15, 33 y 34", "si te han afectado cuando les han robado datos",
        """He sabido que han sufrido un incidente de seguridad: [qué ha pasado y dónde lo he leído]

Quiero saber si me afecta. Les pido que me digan:

- Si había datos míos entre los afectados, y cuáles.
- Qué día ocurrió y qué día lo descubrieron.
- Qué consecuencias puede tener para mí.
- Qué han hecho para frenarlo y qué me recomiendan hacer.
- Si lo han comunicado a la autoridad de protección de datos.""",
        "Mientras contestan: cambia la contraseña que usaras allí y desconfía de correos o llamadas que citen esos datos."),
}

CARTA = """A la atención del delegado de protección de datos {de_organismo}

Buenos días:

Soy [tu nombre y apellidos]. {vinculo}

{pide}

El artículo 12.3 del RGPD les da un mes para contestar desde que reciben esta solicitud, y el 12.5 dice que es gratis. Si necesitan más tiempo, tienen que avisarme dentro de ese mes y explicar por qué.

Pueden contestarme en [tu correo]. No adjunto copia de mi DNI: la Agencia Española de Protección de Datos indica que, como regla general, no hace falta. Si tienen dudas razonables sobre quién soy, díganme qué dato necesitan para comprobarlo.

[Ciudad], {fecha}
[Tu nombre]
"""

RECLAMACION = """{autoridad}

Asunto: {el_organismo} no ha atendido mi solicitud de {titulo}

Soy [tu nombre y apellidos], con domicilio en [dirección] y correo [tu correo].

El {enviado} pedí {a_organismo} ({web}) {resumen}, según el artículo {articulo} del RGPD. Lo envié por [registro electrónico / correo / carta certificada].

{situacion}

El artículo 12.3 del RGPD obliga a contestar en un mes desde que se recibe la solicitud. Ese plazo terminó el {vence}.

Pido que se tramite esta reclamación, que se obligue {a_organismo} a atender mi solicitud y que se tomen las medidas que correspondan.

Adjunto:
- Copia de la solicitud del {enviado}.
- Justificante del envío.
- [La respuesta que me dieron, si hubo alguna.]

[Ciudad], {fecha}
[Tu nombre]
"""


@lru_cache(maxsize=1)
def autoridades() -> dict[str, dict]:
    return json.loads(resources.files("legatorius").joinpath("datos/autoridades.json").read_text(encoding="utf-8"))


def autoridad_de(o: Organismo) -> str:
    """Cataluña, País Vasco y Andalucía tienen autoridad propia para su sector público. Lo demás va a la AEPD."""
    if o.tipo not in ("otro", "ministerio", "organismo", "empresa"):
        for clave, a in autoridades().items():
            if a.get("comunidad") == o.comunidad:
                return clave
    return "aepd"


def carta(o: Organismo, derecho: str, fecha: str) -> tuple[str, str]:
    d = DERECHOS[derecho]
    vinculo = "[Qué relación tienes: vivo en el municipio / soy paciente / estudié allí / hice tal trámite.]"
    return (f"Solicitud de {d.titulo} (artículo {d.articulo} del RGPD)" if "," not in d.articulo else f"Solicitud de {d.titulo}",
            CARTA.format(de_organismo=con_articulo(o.nombre, "de"), vinculo=vinculo, pide=d.pide, fecha=fecha))


def reclamacion(o: Organismo, derecho: str, enviado: str, vence: str, fecha: str, contestaron: bool = False) -> str:
    d = DERECHOS[derecho]
    situacion = ("Me contestaron, pero la respuesta no resuelve lo que pedí: [explica qué falta]." if contestaron
                 else "Hasta hoy no he recibido respuesta.")
    return RECLAMACION.format(autoridad=autoridades()[autoridad_de(o)]["nombre"], el_organismo=con_articulo(o.nombre), a_organismo=con_articulo(o.nombre, "a"), web=o.host, titulo=d.titulo,
                              resumen=f"mi derecho de {d.titulo}" if derecho != "brecha" else d.titulo, articulo=d.articulo.split(",")[0],
                              enviado=enviado, vence=vence, situacion=situacion, fecha=fecha)
