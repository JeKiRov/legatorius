"""Lo que has enviado, cuándo vence y qué toca después. Se guarda solo en tu equipo."""
from __future__ import annotations

import calendar
import json
import os
from datetime import date, timedelta
from pathlib import Path

AVISO = "aviso"  # un fallo de seguridad comunicado
DIAS_AVISO = 15
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")


def fichero() -> Path:
    if propio := os.environ.get("LEGATORIUS_DATOS"):
        return Path(propio) / "agenda.json"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "legatorius" / "agenda.json"


def larga(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def vence(enviado: date, tipo: str) -> date:
    """Un mes de fecha a fecha. Si cae en fin de semana, el lunes: los festivos locales no los sabe."""
    if tipo == AVISO:
        return enviado + timedelta(days=DIAS_AVISO)
    ano, mes = enviado.year + enviado.month // 12, enviado.month % 12 + 1
    fin = date(ano, mes, min(enviado.day, calendar.monthrange(ano, mes)[1]))
    return fin + timedelta(days={5: 2, 6: 1}.get(fin.weekday(), 0))


def leer() -> list[dict]:
    try:
        datos = json.loads(fichero().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        # Nunca se da por vacía: la siguiente escritura borraría lo que hubiera.
        raise ValueError(f"No puedo leer tu agenda ({fichero()}). Guarda una copia y arréglala o muévela.") from exc
    if not isinstance(datos, list):
        raise ValueError(f"Tu agenda ({fichero()}) no tiene el formato esperado.")
    return datos


def _guardar(datos: list[dict]) -> None:
    destino = fichero()
    destino.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    provisional = destino.with_name(destino.name + ".nuevo")
    with open(os.open(provisional, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    os.replace(provisional, destino)


def anotar(organismo_id: str, nombre: str, host: str, tipo: str, enviado: date) -> dict:
    datos = leer()
    ficha = {"n": max((d["n"] for d in datos), default=0) + 1, "id": organismo_id, "nombre": nombre, "web": host, "tipo": tipo,
             "enviado": enviado.isoformat(), "vence": vence(enviado, tipo).isoformat(), "cerrado": ""}
    _guardar([*datos, ficha])
    return ficha


def buscar(n: int) -> dict:
    ficha = next((d for d in leer() if d["n"] == n), None)
    if not ficha:
        raise ValueError(f"No tienes nada anotado con el número {n}. Mira la lista con: legatorius plazos")
    return ficha


def cerrar(n: int, hoy: date) -> dict:
    buscar(n)
    datos = leer()
    ficha = next(d for d in datos if d["n"] == n)
    ficha["cerrado"] = hoy.isoformat()
    _guardar(datos)
    return ficha


def situacion(ficha: dict, hoy: date) -> tuple[int, str]:
    """(días que faltan, frase). Negativo si ya ha vencido."""
    faltan = (date.fromisoformat(ficha["vence"]) - hoy).days
    if ficha["cerrado"]:
        return faltan, "contestado"
    if faltan > 1:
        return faltan, f"faltan {faltan} días"
    if faltan >= 0:
        return faltan, "vence mañana" if faltan else "vence hoy"
    return faltan, f"venció hace {-faltan} día" + ("s" if faltan < -1 else "")
