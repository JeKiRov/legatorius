"""El mensaje, ya redactado. A un buzón general nunca le cuenta el fallo: solo pide un canal seguro."""
from __future__ import annotations

from urllib.parse import quote

ASUNTO_SEGURIDAD = "Aviso de vulnerabilidad en {web}"
ASUNTO_GENERAL = "Posible fallo de seguridad en su web: ¿a quién envío los detalles?"

SEGURIDAD = """Buenos días:

He encontrado un fallo de seguridad en {web} y quiero contárselo para que puedan corregirlo.

Dónde está: [dirección o apartado]
Qué ocurre: [explicación en una o dos frases]
Cómo reproducirlo: [pasos]
Qué podría hacer alguien con malas intenciones: [consecuencias]
Cuándo lo vi: [fecha y hora]

No he accedido a más información de la necesaria para comprobarlo, no he guardado datos de nadie y no lo he publicado.

¿Pueden confirmarme que lo han recibido? Si prefieren que les envíe los detalles cifrados, díganme cómo.

Un saludo,
{firma}
"""

GENERAL = """Buenos días:

He encontrado un posible fallo de seguridad en {web}. Prefiero no dar detalles por este correo, porque no sé quién lo lee.

¿Pueden pasar este mensaje al responsable de seguridad o de informática y decirme a qué dirección le envío la explicación?

No he accedido a más información de la necesaria para comprobarlo, no he guardado datos de nadie y no lo he publicado.

Si no es posible, lo comunicaré a {equipo}, que coordina este tipo de avisos.

Un saludo,
{firma}
"""


def redactar(web: str, nivel: str, equipo: str, firma: str = "[tu nombre]") -> tuple[str, str]:
    if nivel in ("seguridad", "equipo"):
        return ASUNTO_SEGURIDAD.format(web=web), SEGURIDAD.format(web=web, firma=firma)
    return ASUNTO_GENERAL, GENERAL.format(web=web, equipo=equipo, firma=firma)


def mailto(correo: str, asunto: str, cuerpo: str) -> str:
    return f"mailto:{quote(correo, safe='@')}?subject={quote(asunto)}&body={quote(cuerpo.replace(chr(10), chr(13) + chr(10)))}"
