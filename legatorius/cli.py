"""Línea de comandos: `legatorius sevilla.org` y ya está."""
from __future__ import annotations

import argparse
import json
import os
import sys
import textwrap
from datetime import date
from pathlib import Path

from . import __version__, agenda, derechos, navegador
from .buscar import ETIQUETAS, Resultado, buscar
from .directorio import TIPOS, Organismo, buscar_nombre, equipos, equipos_de, por_dominio
from .examen import Examen, aclara, examinar, titulos
from .informe import en_html
from .mensaje import mailto, redactar
from .pasada import documento, elegir, guardar, informe, recorrer
from .pagina import llano
from .red import Cliente, ErrorRed, normalizar_host

AYUDA = """Legatorius lleva tu mensaje a las administraciones públicas españolas.

Has visto un fallo de seguridad en su web
  legatorius sevilla.org               a quién avisar (vale también el nombre: legatorius ayuntamiento de sevilla)
  legatorius mensaje sevilla.org       el correo ya redactado

Quieres saber qué hacen con tus datos
  legatorius examen sevilla.org            con quién se conecta la portada sin aceptar nada
  legatorius derecho acceso sevilla.org    la carta para pedirles tus datos. También: DERECHOS

Has enviado algo y esperas respuesta
  legatorius enviado acceso sevilla.org    lo anota y calcula el plazo (o: enviado aviso sevilla.org)
  legatorius plazos                        qué vence y cuándo
  legatorius reclamar 1                    la reclamación, si no contestan
  legatorius contestado 1                  lo cierra

El directorio y muchas webs a la vez
  legatorius lista sevilla             busca en el directorio
  legatorius pasada                    revisa muchas webs y guarda resultados.json
  legatorius resumen resultados.json   los números de una pasada

Añade --help a cualquiera para ver sus opciones. Solo lee páginas públicas: no escanea ni envía nada."""
AYUDA = AYUDA.replace("DERECHOS", ", ".join(d for d in derechos.DERECHOS if d != "acceso"))
ORDENES = ("mensaje", "examen", "derecho", "enviado", "plazos", "reclamar", "contestado", "lista", "pasada", "resumen")
TONOS = {"bien": "32", "ojo": "33", "mal": "31", "?": "33"}


def _color(codigo: str, texto: str) -> str:
    activo = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    return f"\033[{codigo}m{texto}\033[0m" if activo else texto


def resolver(texto: str) -> Organismo:
    """Acepta un dominio, una dirección o el nombre del organismo."""
    texto = " ".join(texto.split())
    if "." in texto and " " not in texto:
        host = normalizar_host(texto)
        return por_dominio(host) or Organismo("otro-" + host, host, "otro", host)
    encontrados = buscar_nombre(texto)
    if not encontrados:
        raise ValueError(f"No encuentro «{texto}» en el directorio. Prueba con el dominio de su web.")
    consulta = llano(texto)
    exactos = [o for o in encontrados if consulta in [llano(n) for n in o.nombres]]
    if len(encontrados) == 1 or exactos and (len(exactos) == 1 or exactos[0].tipo == "ayuntamiento"):
        return (exactos or encontrados)[0]
    opciones = "\n".join(f"  {o.nombre}  ({o.host})" for o in encontrados)
    raise ValueError(f"Hay varios con ese nombre. Escribe el dominio del que quieras:\n{opciones}")


def ficha(r: Resultado) -> str:
    o, lineas = r.organismo, []
    lineas += ["", _color("1", o.nombre) + _color("2", f"  {o.host}"), ""]
    p = r.principal
    if p and not r.revisar:
        lineas.append("  AVISA A")
        lineas.append("  " + _color("1;32" if p.clase == "seguridad" else "1;33", p.valor))
        lineas.append("  " + _color("2", ETIQUETAS[p.clase] + (f" ({p.nota})" if p.nota else "")))
        otros = [c for c in r.canales[1:] if c.valor != p.valor]
        if otros:
            lineas += ["", "  TAMBIÉN"] + [f"  {c.valor}  " + _color("2", c.nota or ETIQUETAS[c.clase]) for c in otros]
    elif r.revisar and r.leida:
        lineas.append(_color("33", "  No me fío de esta web. " + ". ".join(r.revisar) + "."))
        lineas.append("  Avisa directamente al equipo de respuesta.")
    elif not r.leida:
        lineas.append(_color("33", "  No he podido leer la web. " + (r.avisos[-1] + "." if r.avisos else "")))
        lineas.append("  Avisa al equipo de respuesta o prueba más tarde.")
    else:
        lineas.append("  No he encontrado un contacto a la vista. Avisa al equipo de respuesta.")
    lineas += ["", "  SI NO CONTESTAN" if p and not r.revisar else "  EQUIPOS DE RESPUESTA"]
    for clave in equipos_de(o):
        e = equipos()[clave]
        lineas.append(f"  {e['correo']}  " + _color("2", e["nombre"]))
    texto = {"vigente": "sí, vigente", "caducado": "sí, pero caducado", "incompleto": "sí, pero incompleto",
             "no_publica": "no lo publica", "sin_comprobar": "no se pudo comprobar"}[r.security_txt]
    lineas += ["", _color("2", f"  security.txt: {texto}")]
    if r.leida or p:
        lineas += [_color("2", f"  {a}") for a in dict.fromkeys(r.avisos)]
    if p and p.clase != "seguridad" and not r.revisar:
        lineas += ["", "  No cuentes el fallo en el primer correo: pide antes un canal seguro.",
                   f"  Mensaje listo:  legatorius mensaje {o.host}"]
    else:
        lineas += ["", f"  Mensaje listo:  legatorius mensaje {o.host}"]
    lineas.append(f"  Cuando lo envíes:  legatorius enviado aviso {o.host}")
    return "\n".join(lineas) + "\n"


def _cliente(args) -> Cliente:
    return Cliente(espera=args.espera, timeout=args.timeout)


def _uno(args) -> int:
    r = buscar(resolver(" ".join(args.quien)), _cliente(args))
    print(json.dumps(r.dict(), ensure_ascii=False, indent=2) if args.json else ficha(r))
    return 0


def _mensaje(args) -> int:
    o = resolver(" ".join(args.quien))
    r = buscar(o, _cliente(args))
    fiable = r.principal if not r.revisar else None
    correos = [c for c in r.canales if c.tipo == "correo"] if fiable else []
    equipo = equipos()[equipos_de(o)[0]]
    nivel = correos[0].clase if correos else "equipo"
    destino = correos[0].valor if correos else equipo["correo"]
    asunto, cuerpo = redactar(o.host, nivel, equipo["nombre"], args.firma)
    print(f"Para: {destino}\nAsunto: {asunto}\n\n{cuerpo}")
    if args.enlace:
        print(mailto(destino, asunto, cuerpo))
    print(_color("2", "Revísalo antes de enviarlo y deja solo lo que sea verdad."), file=sys.stderr)
    return 0


def ficha_examen(r: Resultado, e: Examen) -> str:
    o = r.organismo
    lineas = ["", _color("1", o.nombre) + _color("2", f"  {o.host}")]
    if not e.leida:
        lineas += ["", _color("33", "  No he podido leer la web. " + (r.avisos[-1] + "." if r.avisos else ""))]
    elif "La portada no parece la del organismo" in r.revisar:
        lineas += ["", _color("33", "  Esta portada no parece la del organismo. Comprueba la dirección.")]
    for clave, titulo in titulos(e).items():
        puntos = [p for p in e.puntos if p.apartado == clave]
        if puntos:
            lineas += ["", "  " + titulo.upper()]
        for p in puntos:
            texto = textwrap.wrap(p.texto, 92) or [""]
            lineas.append(f"  {_color('1;' + TONOS[p.nivel], p.nivel.ljust(5))} {texto[0]}")
            lineas += [" " * 8 + t for t in texto[1:]]
            lineas += [" " * 8 + _color("2", t) for t in textwrap.wrap(p.detalle, 92, break_on_hyphens=False)]
    if e.leida:
        lineas += [""] + [_color("2", "  " + t) for t in textwrap.wrap(aclara(e), 98)]
    if o.tipo != "otro" and any(c in cosas.values() for cosas in (*(e.pedidas if e.navegador else e.empresas).values(), *e.quiza.values()) for c in ("medicion", "publicidad", "grabacion", "redes")):
        lineas.append(_color("2", "  Qué pide la AEPD a las administraciones: https://www.aepd.es/guias/orientaciones-analitica-web-aapp.pdf"))
    lineas += ["", f"  Pregúntales qué tienen de ti:  legatorius derecho acceso {o.host}"]
    return "\n".join(lineas) + "\n"


def _examen(args) -> int:
    cliente = _cliente(args)
    r = buscar(resolver(" ".join(args.quien)), cliente, completo=True)
    if not args.sin_navegador and r.portada and sys.stderr.isatty():
        print("Abriendo la portada en el navegador para ver qué pide…", file=sys.stderr)
    e = examinar(r, cliente, abrir=None if args.sin_navegador else navegador.abrir)
    if args.html:
        Path(args.html).write_text(en_html(r, e), encoding="utf-8")
        print(f"Guardado en {args.html}", file=sys.stderr)
    print(json.dumps({**r.dict(), "examen": e.dict(), "puntos": [vars(p) for p in e.puntos]}, ensure_ascii=False, indent=2) if args.json else ficha_examen(r, e))
    return 0


def _derecho(args) -> int:
    o = resolver(" ".join(args.quien))
    d = derechos.DERECHOS[args.derecho]
    destino, nota = "[su delegado de protección de datos: búscalo en la política de privacidad de su web]", ""
    if not args.sin_red:
        r = buscar(o, _cliente(args), completo=True)
        correos = [c for c in r.canales if c.tipo == "correo"] if not r.revisar else []
        dpd = next((c for c in correos if c.clase == "dpd"), None)
        general = next((c for c in correos if c.clase == "general"), None)
        if dpd or general:
            destino = (dpd or general).valor
        if general and not dpd:
            nota = "No encuentro el correo de su delegado de protección de datos: este es el general."
    asunto, cuerpo = derechos.carta(o, args.derecho, agenda.larga(date.today()))
    print(f"Para: {destino}\nAsunto: {asunto}\n\n{cuerpo}")
    consejos = [nota, d.ojo, "Cambia lo que va entre corchetes y quita lo que no sea tu caso."]
    if o.tipo != "otro":
        consejos.append(f"Para poder reclamar necesitas demostrar que lo enviaste. Lo más seguro es presentarla en el registro electrónico, "
                        f"que da justificante: {derechos.REGISTRO}")
    else:
        consejos.append("Para poder reclamar necesitas demostrar que lo enviaste: guarda el correo y pide que confirmen que lo han recibido.")
    consejos.append(f"Cuando la envíes, apúntalo y te calculo el plazo: legatorius enviado {args.derecho} {o.host}")
    print("\n".join(_color("2", c) for c in consejos if c), file=sys.stderr)
    return 0


def _fecha(texto: str) -> date:
    for separador in ("/", "-", "."):
        trozos = texto.split(separador)
        if len(trozos) == 3 and all(t.isdigit() for t in trozos):
            a, b, c = map(int, trozos)
            try:
                return date(a, b, c) if a > 31 else date(c, b, a)
            except ValueError:
                break
    raise ValueError(f"No entiendo la fecha «{texto}». Escríbela así: 26/12/2026")


def _enviado(args) -> int:
    o, cuando = resolver(" ".join(args.quien)), _fecha(args.fecha) if args.fecha else date.today()
    if cuando > date.today():
        raise ValueError("Esa fecha todavía no ha llegado.")
    f = agenda.anotar(o.id, o.nombre, o.host, args.que, cuando)
    limite = agenda.larga(date.fromisoformat(f["vence"]))
    if args.que == agenda.AVISO:
        print(f"Anotado con el número {f['n']}. Si el {limite} no han contestado, escribe al equipo de respuesta: legatorius {o.host}")
    else:
        print(f"Anotado con el número {f['n']}. Tienen hasta el {limite}, contando desde que lo recibieron.")
    return 0


def _plazos(args) -> int:
    hoy, fichas = date.today(), agenda.leer()
    abiertas = [f for f in fichas if args.todo or not f["cerrado"]]
    if not abiertas:
        print("No tienes nada pendiente.")
        return 0
    for f in sorted(abiertas, key=lambda f: (bool(f["cerrado"]), f["vence"])):
        dias, frase = agenda.situacion(f, hoy)
        tono = "2" if f["cerrado"] else "1;31" if dias < 0 else "33" if dias <= 7 else "32"
        print(f"{f['n']:>3}  {_color(tono, frase.ljust(22))} {f['tipo'].ljust(14)} {f['nombre']}")
        if dias < 0 and not f["cerrado"]:
            orden = f"legatorius {f['web']}" if f["tipo"] == agenda.AVISO else f"legatorius reclamar {f['n']}"
            print(_color("2", f"     Siguiente paso: {orden}"))
    return 0


def _organismo_de(f: dict) -> Organismo:
    from .directorio import organismos
    return next((o for o in organismos() if o.id == f["id"]), None) or Organismo(f["id"], f["nombre"], "otro", f["web"])


def _reclamar(args) -> int:
    f = agenda.buscar(args.numero)
    o, hoy, limite = _organismo_de(f), date.today(), date.fromisoformat(f["vence"])
    if f["tipo"] == agenda.AVISO:
        correos = "\n".join(f"  {equipos()[c]['correo']}  {equipos()[c]['nombre']}" for c in equipos_de(o))
        print(f"Eso fue un aviso de seguridad. Si no contestan, escribe al equipo de respuesta:\n{correos}")
        return 0
    if hoy <= limite and not args.contestaron:
        raise ValueError(f"Todavía están en plazo: tienen hasta el {agenda.larga(limite)}. Si ya te han contestado mal, añade --contestaron.")
    a = derechos.autoridades()[derechos.autoridad_de(o)]
    print(derechos.reclamacion(o, f["tipo"], agenda.larga(date.fromisoformat(f["enviado"])), agenda.larga(limite), agenda.larga(hoy), args.contestaron))
    consejos = [f"Le toca a: {a['nombre']} ({a['corto']}). {a['web']}",
                "Es gratis y no necesitas abogado. Tienen formulario propio en su sede: copia ahí el texto y adjunta los documentos.",
                "El plazo cuenta desde que recibieron tu solicitud. Si la enviaste por carta, mira la fecha del acuse."]
    if o.tipo not in ("otro", "empresa"):
        consejos.append("A una administración no la multan (artículo 77 de la LOPDGDD), pero la autoridad puede declarar la infracción y obligarla a corregir.")
    print("\n".join(_color("2", c) for c in consejos), file=sys.stderr)
    return 0


def _contestado(args) -> int:
    f = agenda.cerrar(args.numero, date.today())
    print(f"Cerrado: {f['tipo']}, {f['nombre']}.")
    return 0


def _lista(args) -> int:
    encontrados = buscar_nombre(" ".join(args.quien), limite=40)
    for o in encontrados:
        print(f"{o.nombre}\t{o.host}\t{TIPOS[o.tipo]}\t{o.comunidad}")
    return 0 if encontrados else 1


def _pasada(args) -> int:
    lista = elegir(args.tipo or (), 0 if args.todos else args.poblacion, args.comunidad)
    salida = Path(args.salida)
    parcial = salida.with_suffix(".parcial.jsonl")
    if args.navegador and not navegador.buscar_programa():
        raise ValueError("no encuentro Chromium ni Chrome: instálalo o quita --navegador")
    print(f"{len(lista)} organismos. Puedes cortar con Ctrl+C y seguir luego con la misma orden.", file=sys.stderr)

    def avance(hechos: int, total: int, fila: dict) -> None:
        print(f"[{hechos}/{total}] {fila['nombre']}: {fila['security_txt']['estado']}, {fila['nivel']}", file=sys.stderr)

    try:
        # Cada navegador abierto gasta memoria: con más de cuatro a la vez, las webs tardan y se pierden peticiones.
        filas = recorrer(lista, parcial, _cliente(args), min(args.hilos, 4) if args.navegador else args.hilos, avance,
                         examina=not args.sin_examen, abrir=navegador.abrir if args.navegador else None)
    except KeyboardInterrupt:
        print("\nCortado. Lo hecho está guardado; repite la orden para seguir.", file=sys.stderr)
        return 130
    doc = documento(filas)
    guardar(doc, salida)
    parcial.unlink(missing_ok=True)
    print(informe(doc))
    print(f"Guardado en {salida}", file=sys.stderr)
    return 0


def _resumen(args) -> int:
    print(informe(json.loads(Path(args.fichero).read_text(encoding="utf-8"))))
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--timeout", type=float, default=15, help="segundos por petición (15)")
    comun.add_argument("--espera", type=float, default=1, help="segundos entre peticiones a una misma web (1)")

    if not argv or argv[0] in ("-h", "--help", "ayuda"):
        print(AYUDA)
        return 0
    if argv[0] in ("-V", "--version"):
        print(f"legatorius {__version__}")
        return 0

    orden = argv.pop(0) if argv[0] in ORDENES else ""
    s = argparse.ArgumentParser(prog=f"legatorius {orden}".strip(), parents=[comun])
    if orden == "derecho":
        s.add_argument("derecho", choices=list(derechos.DERECHOS), help="; ".join(f"{k}: {d.resumen}" for k, d in derechos.DERECHOS.items()))
        s.add_argument("--sin-red", action="store_true", help="no busca el correo, solo escribe la carta")
    if orden == "enviado":
        s.add_argument("que", choices=[agenda.AVISO, *derechos.DERECHOS], help="qué enviaste: aviso (un fallo de seguridad) o un derecho")
        s.add_argument("--fecha", help="cuándo, si no fue hoy (26/12/2026)")
    if orden == "plazos":
        s.add_argument("--todo", action="store_true", help="también lo que ya está contestado")
    if orden in ("reclamar", "contestado"):
        s.add_argument("numero", type=int, help="el que sale en legatorius plazos")
    if orden == "reclamar":
        s.add_argument("--contestaron", action="store_true", help="contestaron, pero mal o a medias")
    if orden in ("", "mensaje", "lista", "examen", "derecho", "enviado"):
        s.add_argument("quien", nargs="+", help="dominio o nombre del organismo")
    if orden == "examen":
        s.add_argument("--html", metavar="ARCHIVO", help="guarda además un informe en una página")
        s.add_argument("--sin-navegador", action="store_true", help="solo lee el código, sin abrir la portada en Chromium o Chrome")
    if orden in ("", "examen"):
        s.add_argument("--json", action="store_true", help="salida para otros programas")
    if orden == "mensaje":
        s.add_argument("--firma", default="[tu nombre]")
        s.add_argument("--enlace", action="store_true", help="añade un enlace mailto: para abrir el correo")
    if orden == "pasada":
        s.add_argument("-o", "--salida", default="resultados.json")
        s.add_argument("--tipo", action="append", choices=[t for t in TIPOS if t != "otro"], help="se puede repetir")
        s.add_argument("--comunidad", default="", help="por ejemplo, Andalucía")
        s.add_argument("--poblacion", type=int, default=20000, help="ayuntamientos desde estos habitantes (20000)")
        s.add_argument("--todos", action="store_true", help="todos los ayuntamientos")
        s.add_argument("--hilos", type=int, default=12)
        s.add_argument("--navegador", action="store_true", help="abre cada portada en Chromium o Chrome y cuenta solo lo que se pide de verdad. Tarda mucho más")
        s.add_argument("--sin-examen", action="store_true", help="solo los contactos: más rápido, sin rastreadores ni correo")
    if orden == "resumen":
        s.add_argument("fichero")
    args = s.parse_args(argv)
    try:
        return {"": _uno, "mensaje": _mensaje, "examen": _examen, "derecho": _derecho, "enviado": _enviado, "plazos": _plazos,
                "reclamar": _reclamar, "contestado": _contestado, "lista": _lista, "pasada": _pasada, "resumen": _resumen}[orden](args)
    except (ValueError, ErrorRed, OSError) as exc:
        print(f"legatorius: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
