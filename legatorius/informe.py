"""El examen de una web en una página suelta, para guardarla o enviarla."""
from __future__ import annotations

import html
from datetime import datetime

from . import PROYECTO, __version__
from .buscar import Resultado
from .examen import Examen, aclara, titulos


NIVEL = {"?": "duda"}


def titular(e: Examen) -> str:
    if not e.leida:
        return "No se ha podido leer la web."
    if e.navegador:
        if e.envios:
            return f"Al entrar, sin aceptar cookies, la portada envía un aviso de la visita a {_y(e.envios)}."
        if e.pedidas:
            return f"Al entrar, sin aceptar cookies, la portada se conecta con {_y(e.pedidas)}."
        if e.cortadas or e.otras_cortadas:
            return "La portada intenta conectar con otros sitios, pero algo lo corta."
        return "La portada no ha terminado de cargar en el navegador." if e.a_medias else "Al entrar, la portada no se conecta con ninguna empresa conocida."
    n = len(e.empresas)
    if n:
        cantidad = "una empresa" if n == 1 else f"{n} empresas"
        return f"La portada contiene referencias a servicios de {cantidad}. Comprueba en la pestaña Red del navegador cuáles se solicitan antes de aceptar cookies."
    if e.quiza:
        return "Hay referencias a servicios que podrían depender del consentimiento."
    return "No se identificaron servicios de empresas conocidas en el HTML." if not e.otros else "La portada hace referencia a otros dominios."


def _y(empresas) -> str:
    nombres = sorted(empresas)
    if len(nombres) > 3:
        return f"{len(nombres)} empresas"
    return " y ".join([", ".join(nombres[:-1]), nombres[-1]] if len(nombres) > 1 else nombres)


def _pruebas(e: Examen) -> str:
    if not e.pruebas:
        return ""
    x = html.escape
    filas = "".join(f"<tr><td>{x(p['que'])}</td><td>{x(p['host'])}<wbr>{x(p['ruta'])}</td><td>{x(str(p['estado'] or p.get('fallo', '') or '–'))}</td><td>{p['veces']}</td></tr>" for p in e.pruebas[:300])
    return f"<details><summary>Peticiones a otros sitios ({len(e.pruebas)})</summary><div class=tabla><table><tr><th>Qué</th><th>Adónde</th><th>Respuesta</th><th>Veces</th></tr>{filas}</table></div></details>"


def en_html(r: Resultado, e: Examen) -> str:
    x, o = html.escape, r.organismo
    partes = []
    for clave, titulo in titulos(e).items():
        puntos = [p for p in e.puntos if p.apartado == clave]
        if puntos:
            filas = "".join(f'<li class="{NIVEL.get(p.nivel, p.nivel)}"><b>{x(p.nivel)}</b><div>{x(p.texto)}{f"<small>{x(p.detalle)}</small>" if p.detalle else ""}</div></li>' for p in puntos)
            partes.append(f"<section><h2>{x(titulo)}</h2><ul>{filas}</ul></section>")
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><meta name="referrer" content="no-referrer">
<title>Legatorius: {x(o.nombre)}</title><style>
:root{{color-scheme:light dark;--fondo:#f7f5f1;--tinta:#1b1c1f;--suave:#62646b;--linea:#d9d6ce;--bien:#1b7f5c;--ojo:#a15c00;--mal:#c4283a}}
@media(prefers-color-scheme:dark){{:root{{--fondo:#101218;--tinta:#e8e9ed;--suave:#9a9da8;--linea:#2a2d37;--bien:#5ec4a5;--ojo:#eab04d;--mal:#ff5a68}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--fondo);color:var(--tinta);font:17px/1.55 system-ui,sans-serif}}
main{{max-width:780px;margin:auto;padding:56px 20px 64px}}header p{{margin:0;color:var(--suave)}}
h1{{margin:10px 0 0;font-size:clamp(28px,5.4vw,42px);line-height:1.14;letter-spacing:-.015em;text-wrap:balance}}
section{{margin-top:40px}}h2{{margin:0 0 4px;font-size:19px}}ul{{list-style:none;margin:0;padding:0}}
li{{display:grid;grid-template-columns:52px 1fr;gap:12px;padding:12px 0;border-top:1px solid var(--linea)}}li div{{overflow-wrap:anywhere}}
.bien b{{color:var(--bien)}}.ojo b{{color:var(--ojo)}}.mal b{{color:var(--mal)}}small{{display:block;color:var(--suave);font-size:15px}}
.duda b{{color:var(--suave)}}details{{margin-top:40px}}summary{{cursor:pointer;font-weight:600}}.tabla{{overflow-x:auto}}
table{{border-collapse:collapse;width:100%;margin-top:10px;font-size:14px}}th,td{{text-align:left;vertical-align:top;border-top:1px solid var(--linea);padding:6px 10px 6px 0}}td:nth-child(2){{min-width:170px;overflow-wrap:anywhere}}td:nth-child(3){{min-width:74px;overflow-wrap:anywhere}}
footer{{margin-top:44px;padding-top:16px;border-top:1px solid var(--linea);color:var(--suave);font-size:15px}}a{{color:inherit}}
</style></head><body><main><header><p>{x(o.nombre)}, {x(o.host)}</p><h1>{x(titular(e))}</h1></header>
{''.join(partes)}
{_pruebas(e)}
<footer>{x(aclara(e))} Informe del {datetime.now():%d/%m/%Y a las %H:%M}. <a href="{PROYECTO}">Legatorius {__version__}</a></footer></main></body></html>
"""
