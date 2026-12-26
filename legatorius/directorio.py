"""El directorio de organismos y los equipos de respuesta que les corresponden."""
from __future__ import annotations

import csv
import difflib
import json
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from urllib.parse import urlsplit

from .pagina import llano

TIPOS = {
    "ministerio": "Gobierno y ministerios", "institucion": "Instituciones", "organismo": "Organismos del Estado",
    "empresa": "Empresas públicas", "comunidad": "Comunidades autónomas", "sanidad": "Sanidad",
    "diputacion": "Diputaciones y cabildos", "ayuntamiento": "Ayuntamientos", "universidad": "Universidades públicas",
    "otro": "Otros",
}
AUTONOMICOS = {"comunidad", "sanidad", "institucion", "diputacion", "ayuntamiento"}


@dataclass(frozen=True)
class Organismo:
    id: str
    nombre: str
    tipo: str
    web: str
    comunidad: str = ""
    poblacion: int = 0
    alias: str = ""
    fuente: str = ""

    @property
    def host(self) -> str:
        return urlsplit("//" + self.web).hostname or self.web

    @property
    def url(self) -> str:
        return "https://" + self.web

    @property
    def nombres(self) -> list[str]:
        corto = self.nombre
        for prefijo in ("Ayuntamiento de ", "Ciudad Autónoma de ", "Diputación de ", "Diputación Foral de ",
                        "Cabildo de ", "Consell Insular de ", "Consell Insular d'", "Consell de "):
            corto = corto.removeprefix(prefijo)
        return [n.strip() for n in [self.nombre, corto, *self.alias.split(";")] if n.strip()]


ARTICULOS = {
    "el": "ayuntamiento ajuntament concello cabildo consell consejo instituto institut servicio servei servizo ministerio parlamento parlament hospital "
          "congreso senado tribunal banco defensor principado gobierno centro fondo boletín govern museo punto",
    "la": "universidad universitat universidade diputación diputació deputación comunidad junta generalitat xunta agencia asamblea fiscalía dirección casa "
          "ciudad región entidad fábrica oficina tesorería presidencia sindicatura biblioteca comisión confederación conselleria guardia policía seguridad sanidad",
    "las": "cortes corts", "los": "puertos paradores",
}


def con_articulo(nombre: str, preposicion: str = "") -> str:
    """`Ayuntamiento de Lepe` -> `el Ayuntamiento de Lepe`, o `del…` y `al…` si se le da la preposición."""
    primera = nombre.split()[0].lower() if nombre.split() else ""
    articulo = next((a for a, palabras in ARTICULOS.items() if primera in palabras.split()), "")
    if articulo == "el" and preposicion in ("de", "a"):
        return f"{'del' if preposicion == 'de' else 'al'} {nombre}"
    return " ".join(p for p in (preposicion, articulo, nombre) if p)


def dominio_base(host: str) -> str:
    """`sede.madrid.es` -> `madrid.es`; `www.mapa.gob.es` -> `mapa.gob.es`."""
    partes = host.lower().rstrip(".").split(".")
    dobles = {"gob.es", "com.es", "org.es", "nom.es", "edu.es"}
    n = 3 if ".".join(partes[-2:]) in dobles else 2
    return ".".join(partes[-n:])


@lru_cache(maxsize=1)
def organismos() -> tuple[Organismo, ...]:
    fichero = resources.files("legatorius").joinpath("datos/organismos.csv")
    with fichero.open(encoding="utf-8", newline="") as f:
        return tuple(Organismo(r["id"], r["nombre"], r["tipo"], r["web"], r["comunidad"], int(r["poblacion"] or 0),
                               r["alias"], r["fuente"]) for r in csv.DictReader(f))


@lru_cache(maxsize=1)
def equipos() -> dict[str, dict]:
    return json.loads(resources.files("legatorius").joinpath("datos/equipos.json").read_text(encoding="utf-8"))


def equipos_de(organismo: Organismo) -> list[str]:
    """Quién coordina el aviso si el organismo no contesta, por orden."""
    if organismo.tipo == "universidad":
        return ["rediris", "ccn-cert"]
    if organismo.tipo == "empresa":
        return ["incibe-cert", "ccn-cert"]
    if organismo.tipo == "otro":
        return ["incibe-cert"]
    propios = [k for k, e in equipos().items()
               if e.get("comunidad") == organismo.comunidad and organismo.tipo in AUTONOMICOS]
    return [*propios, "ccn-cert", "incibe-cert"]


def por_dominio(host: str) -> Organismo | None:
    host = host.lower().removeprefix("www.")
    exactos = [o for o in organismos() if o.host.removeprefix("www.") == host]
    if exactos:
        return exactos[0] if len(exactos) == 1 else None
    base = dominio_base(host)
    if base in ("gob.es", "gencat.cat", "euskadi.eus"):
        return None
    cercanos = [o for o in organismos() if dominio_base(o.host) == base]
    return cercanos[0] if len(cercanos) == 1 else None


def buscar_nombre(texto: str, limite: int = 8) -> list[Organismo]:
    consulta = llano(texto)
    if not consulta:
        return []
    palabras = consulta.split()
    puntuados = []
    for o in organismos():
        nombres = [llano(n) for n in o.nombres]
        if consulta in nombres:
            puntos = 100
        elif any(n.startswith(consulta + " ") for n in nombres):
            puntos = 70
        elif all(any(p == q or (len(p) > 3 and q.startswith(p)) for q in " ".join(nombres).split()) for p in palabras):
            puntos = 50
        else:
            continue
        puntuados.append((-puntos, -o.poblacion, o.nombre, o))
    if not puntuados:
        claves = {llano(n): o for o in organismos() for n in o.nombres}
        parecidos = difflib.get_close_matches(consulta, claves, n=limite, cutoff=0.82)
        return list(dict.fromkeys(claves[p] for p in parecidos))
    puntuados.sort(key=lambda x: x[:3])
    return [p[3] for p in puntuados[:limite]]
