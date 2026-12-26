"""Recorre muchos organismos y guarda el resultado para el observatorio."""
from __future__ import annotations

import json
import os
import random
import threading
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .buscar import Resultado, buscar
from .examen import GRAVES, examinar
from .directorio import TIPOS, Organismo, equipos, organismos
from .red import Cliente

FORMATO = 1


def elegir(tipos: Iterable[str] = (), minimo: int = 20000, comunidad: str = "") -> list[Organismo]:
    tipos = set(tipos)
    if tipos - TIPOS.keys():
        raise ValueError(f"Tipo desconocido: {', '.join(sorted(tipos - TIPOS.keys()))}. Usa: {', '.join(TIPOS)}")
    return [o for o in organismos()
            if (not tipos or o.tipo in tipos) and (o.tipo != "ayuntamiento" or o.poblacion >= minimo)
            and (not comunidad or o.comunidad == comunidad)]


def recorrer(lista: list[Organismo], parcial: Path, cliente: Cliente | None = None, hilos: int = 12,
             avance: Callable[[int, int, dict], None] | None = None, examina: bool = False, abrir=None) -> list[dict]:
    """Guarda cada resultado según llega, así que se puede cortar y seguir después."""
    cliente = cliente or Cliente()
    hechos: dict[str, dict] = {}
    if parcial.exists():
        for linea in parcial.read_text(encoding="utf-8").splitlines():
            try:
                fila = json.loads(linea)
                hechos[fila["id"]] = fila
            except (json.JSONDecodeError, KeyError):
                continue
    pendientes = [o for o in lista if o.id not in hechos]
    random.shuffle(pendientes)
    cerrojo = threading.Lock()
    total = len(lista)

    def uno(o: Organismo) -> dict:
        try:
            r = buscar(o, cliente, completo=examina)
            fila = r.dict()
            # Si la portada no es la del organismo, lo que haga esa web no es cosa suya.
            if examina and not r.revisar:
                fila["examen"] = examinar(r, cliente, abrir=abrir).dict()
            return fila
        except Exception as exc:  # una web rara no puede tirar la pasada entera
            r = Resultado(o)
            r.avisos.append(f"Error inesperado: {type(exc).__name__}")
            return r.dict()

    with parcial.open("a", encoding="utf-8") as f, ThreadPoolExecutor(max_workers=max(1, min(hilos, 24))) as grupo:
        tareas = {grupo.submit(uno, o) for o in pendientes}
        try:
            for tarea in as_completed(tareas):
                fila = tarea.result()
                with cerrojo:
                    hechos[fila["id"]] = fila
                    f.write(json.dumps(fila, ensure_ascii=False) + "\n")
                    f.flush()
                if avance:
                    avance(sum(o.id in hechos for o in lista), total, fila)
        except KeyboardInterrupt:
            for t in tareas:
                t.cancel()
            raise
    return [hechos[o.id] for o in lista if o.id in hechos]


def resumir(filas: list[dict]) -> dict:
    def cuenta(grupo: list[dict]) -> dict:
        txt = Counter(f["security_txt"]["estado"] for f in grupo)
        niveles = Counter("sin_confirmar" if f["revisar"] else f["nivel"] for f in grupo)
        concluyentes = sum(n for k, n in txt.items() if k != "sin_comprobar")
        return {"total": len(grupo), "concluyentes": concluyentes, "con_security_txt": concluyentes - txt["no_publica"],
                "vigentes": txt["vigente"], "niveles": dict(sorted(niveles.items()))}

    return {"todos": cuenta(filas),
            "por_tipo": {t: cuenta([f for f in filas if f["tipo"] == t]) for t in TIPOS if any(f["tipo"] == t for f in filas)}}


def documento(filas: list[dict]) -> dict:
    return {"formato": FORMATO, "herramienta": f"legatorius {__version__}",
            "fecha": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "equipos": equipos(), "resumen": resumir(filas), "organismos": filas}


def guardar(doc: dict, destino: Path) -> None:
    provisional = destino.with_name(destino.name + ".nuevo")
    provisional.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(provisional, destino)


def informe(doc: dict) -> str:
    """El resumen en Markdown, con los números listos para contarlo."""
    r, lineas = doc["resumen"], []
    t = r["todos"]
    lineas += [f"# Legatorius ({doc['fecha'][:10]})", "",
               f"De {t['concluyentes']} webs públicas comprobadas, **{t['con_security_txt']} publican security.txt** "
               f"({_pct(t['con_security_txt'], t['concluyentes'])}) y {t['vigentes']} lo tienen vigente.", "",
               "| Tipo | Comprobadas | Con security.txt | Vigente | % |", "|---|---:|---:|---:|---:|"]
    for tipo, c in r["por_tipo"].items():
        lineas.append(f"| {TIPOS[tipo]} | {c['concluyentes']} | {c['con_security_txt']} | {c['vigentes']} | "
                      f"{_pct(c['con_security_txt'], c['concluyentes'])} |")
    bien = [f["nombre"] for f in doc["organismos"] if f["security_txt"]["estado"] == "vigente" and not f["revisar"]]
    if bien:
        lineas += ["", "## Lo hacen bien", "", *[f"- {n}" for n in sorted(bien)]]
    lineas += _informe_examen([f["examen"] for f in doc["organismos"] if f.get("examen")])
    sin = t["total"] - t["concluyentes"]
    if sin:
        lineas += ["", f"{sin} webs no dejaron comprobarlo (bloquean programas, tardan o fallan) y no cuentan en el porcentaje."]
    return "\n".join(lineas) + "\n"


def _informe_examen(filas: list[dict]) -> list[str]:
    leidas = [f for f in filas if f["leida"]]
    if not leidas:
        return []
    n = len(leidas)

    def con(prueba) -> str:
        c = sum(bool(prueba(f)) for f in leidas)
        return f"{c} ({_pct(c, n)})"

    abiertas = [f for f in leidas if f.get("navegador")]
    lineas = _informe_navegador(abiertas) if abiertas else []
    empresas = Counter(e for f in leidas for e in f["empresas"])
    lineas += ["", "## Servicios detectados en las portadas", "", f"De {n} portadas leídas, sin aceptar nada. Las cuatro primeras filas son referencias en el código: no dicen cuántas webs envían datos.", "",
              "| | Webs |", "|---|---:|",
              f"| Mencionan servicios de terceros | {con(lambda f: f['empresas'])} |",
              f"| Contienen referencias a herramientas de medición, publicidad o grabación de terceros | {con(lambda f: any(c in GRAVES for e in f['empresas'].values() for c in e.values()))} |",
              f"| Tienen alguna de publicidad | {con(lambda f: any('publicidad' in e.values() for e in f['empresas'].values()))} |",
              f"| Tienen alguna que quizá espere a que aceptes (sin contar arriba) | {con(lambda f: f.get('quiza'))} |",
              f"| No enseñan un contacto del delegado de protección de datos | {con(lambda f: f['dpd'] == 'no lo encuentro')} |"]
    if empresas:
        lineas += ["", "Empresas más citadas en las portadas", "", *[f"- {e}: {c} webs ({_pct(c, n)})" for e, c in empresas.most_common(8)]]
    return lineas


def _informe_navegador(filas: list[dict]) -> list[str]:
    """Lo único que se puede afirmar: peticiones que se han visto salir."""
    n = len(filas)

    def con(prueba) -> str:
        c = sum(bool(prueba(f)) for f in filas)
        return f"{c} ({_pct(c, n)})"

    envian = Counter(e for f in filas for e in f["envios"])
    lineas = ["", "## Comprobado en el navegador", "", f"{n} portadas abiertas con un perfil vacío, sin aceptar cookies ni bajar por la página:", "",
              "| | Webs |", "|---|---:|",
              f"| Envían un aviso de la visita a una herramienta de medición o publicidad | {con(lambda f: f['envios'])} |",
              f"| Lo envían, pero marcado como «cookies denegadas» | {con(lambda f: f['denegados'] and not f['envios'])} |",
              f"| Se conectan con alguna empresa, para lo que sea | {con(lambda f: f['pedidas'])} |",
              f"| Dejan alguna cookie de medición o publicidad | {con(lambda f: any(c['clase'] in GRAVES for c in f['cookies']))} |",
              f"| No se conectan con nadie más | {con(lambda f: not f['pedidas'] and not f['otros'] and not f['a_medias'] and not f['cortadas'] and not f['otras_cortadas'])} |"]
    if envian:
        lineas += ["", "Quién recibe esos avisos:", "", *[f"- {e}: {c} webs ({_pct(c, n)})" for e, c in envian.most_common(8)]]
    return lineas + ["", "No demuestra que incumplan nada: una medición puede estar permitida sin consentimiento en algunos casos. Antes de nombrar a un organismo, repite su examen y guarda el informe."]


def _pct(parte: int, todo: int) -> str:
    return f"{100 * parte / todo:.1f} %".replace(".", ",") if todo else "–"
