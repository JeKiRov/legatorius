"""Línea de comandos: `legatorius sevilla.org` y ya está."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .buscar import ETIQUETAS, Resultado, buscar
from .directorio import TIPOS, Organismo, buscar_nombre, equipos, equipos_de, por_dominio
from .mensaje import mailto, redactar
from .pasada import documento, elegir, guardar, informe, recorrer
from .pagina import llano
from .red import Cliente, ErrorRed, normalizar_host

AYUDA = """¿Has encontrado un fallo en una web pública española? Legatorius te dice a quién contárselo.

  legatorius sevilla.org               a quién avisar (vale también el nombre: legatorius ayuntamiento de sevilla)
  legatorius mensaje sevilla.org       el correo ya redactado
  legatorius lista sevilla             busca en el directorio
  legatorius pasada                    revisa muchas webs y guarda resultados.json
  legatorius resumen resultados.json   los números de una pasada

Añade --help a cualquiera para ver sus opciones. Solo lee páginas públicas: no escanea ni envía nada."""
ORDENES = ("mensaje", "lista", "pasada", "resumen")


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
        lineas.append("  " + _color("2", ETIQUETAS[p.clase] + (f" · {p.nota}" if p.nota else "")))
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
        lineas += [_color("2", f"  · {a}") for a in dict.fromkeys(r.avisos)]
    if p and p.clase != "seguridad" and not r.revisar:
        lineas += ["", "  No cuentes el fallo en el primer correo: pide antes un canal seguro.",
                   f"  Mensaje listo:  legatorius mensaje {o.host}"]
    else:
        lineas += ["", f"  Mensaje listo:  legatorius mensaje {o.host}"]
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


def _lista(args) -> int:
    encontrados = buscar_nombre(" ".join(args.quien), limite=40)
    for o in encontrados:
        print(f"{o.nombre}\t{o.host}\t{TIPOS[o.tipo]}\t{o.comunidad}")
    return 0 if encontrados else 1


def _pasada(args) -> int:
    lista = elegir(args.tipo or (), 0 if args.todos else args.poblacion, args.comunidad)
    salida = Path(args.salida)
    parcial = salida.with_suffix(".parcial.jsonl")
    print(f"{len(lista)} organismos. Puedes cortar con Ctrl+C y seguir luego con la misma orden.", file=sys.stderr)

    def avance(hechos: int, total: int, fila: dict) -> None:
        print(f"[{hechos}/{total}] {fila['nombre']}: {fila['security_txt']['estado']}, {fila['nivel']}", file=sys.stderr)

    try:
        filas = recorrer(lista, parcial, _cliente(args), args.hilos, avance)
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
    if orden in ("", "mensaje", "lista"):
        s.add_argument("quien", nargs="+", help="dominio o nombre del organismo")
    if orden == "":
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
    if orden == "resumen":
        s.add_argument("fichero")
    args = s.parse_args(argv)
    try:
        return {"": _uno, "mensaje": _mensaje, "lista": _lista, "pasada": _pasada, "resumen": _resumen}[orden](args)
    except (ValueError, ErrorRed, OSError) as exc:
        print(f"legatorius: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
