"""Lectura de security.txt según el RFC 9116, tolerante con los errores habituales."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

CAMPO = re.compile(r"^([A-Za-z][A-Za-z0-9-]*)\s*:\s*(.*?)\s*$")
CORREO = re.compile(r"[A-Za-z0-9._%+'-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}")
CONOCIDOS = {"contact", "expires", "encryption", "acknowledgments", "acknowledgements", "preferred-languages",
             "canonical", "policy", "hiring", "csaf"}


@dataclass
class SecurityTxt:
    url: str
    contactos: list[dict] = field(default_factory=list)
    caduca: datetime | None = None
    politica: str = ""
    cifrado: str = ""
    idiomas: str = ""
    firmado: bool = False
    avisos: list[str] = field(default_factory=list)

    @property
    def caducado(self) -> bool:
        return bool(self.caduca and self.caduca < datetime.now(timezone.utc))

    @property
    def estado(self) -> str:
        """`vigente`, `caducado` o `incompleto` (sin contacto o sin fecha válida)."""
        if not self.contactos or self.caduca is None:
            return "incompleto"
        return "caducado" if self.caducado else "vigente"


def _contacto(valor: str) -> dict | None:
    valor = valor.strip().strip("<>")
    minus = valor.lower()
    if minus.startswith("mailto:"):
        encontrado = CORREO.fullmatch(valor[7:].split("?")[0].strip())
        return {"tipo": "correo", "valor": encontrado.group(0)} if encontrado else None
    if minus.startswith("https://") or minus.startswith("http://"):
        return {"tipo": "web", "valor": valor} if re.fullmatch(r"https?://[^\s<>\"']+", valor, re.I) else None
    if minus.startswith("tel:"):
        numero = re.sub(r"[^\d+]", "", valor[4:])
        return {"tipo": "telefono", "valor": numero} if len(numero) >= 9 else None
    if CORREO.fullmatch(valor):
        return {"tipo": "correo", "valor": valor, "sin_mailto": True}
    return None


def _fecha(valor: str) -> datetime | None:
    texto = valor.strip().upper().replace("Z", "+00:00")
    try:
        fecha = datetime.fromisoformat(texto)
    except ValueError:
        return None
    return fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)


def _quitar_firma(texto: str) -> tuple[str, bool]:
    if "-----BEGIN PGP SIGNED MESSAGE-----" not in texto:
        return texto, False
    dentro = texto.split("-----BEGIN PGP SIGNED MESSAGE-----", 1)[1]
    dentro = re.split(r"\r?\n\r?\n", dentro, maxsplit=1)[-1]
    dentro = dentro.split("-----BEGIN PGP SIGNATURE-----", 1)[0]
    return re.sub(r"(?m)^- ", "", dentro), True


def analizar(texto: str, url: str = "") -> SecurityTxt | None:
    """Devuelve None si el texto no es un security.txt (por ejemplo, una página de error)."""
    cuerpo, firmado = _quitar_firma(texto.lstrip("\ufeff"))
    if re.match(r"\s*<(?:!doctype|html|head|\?xml|script)", cuerpo, re.I):
        return None
    resultado = SecurityTxt(url=url, firmado=firmado)
    vistos: dict[str, list[str]] = {}
    for linea in cuerpo.splitlines():
        if not linea.strip() or linea.lstrip().startswith("#"):
            continue
        campo = CAMPO.match(linea.strip())
        if campo:
            vistos.setdefault(campo.group(1).lower(), []).append(campo.group(2))
    if not CONOCIDOS & vistos.keys():
        return None

    for valor in vistos.get("contact", []):
        contacto = _contacto(valor)
        if contacto is None:
            resultado.avisos.append("Un contacto no se entiende")
            continue
        if contacto.pop("sin_mailto", False):
            resultado.avisos.append("El correo no lleva «mailto:»")
        if contacto["tipo"] == "web" and contacto["valor"].lower().startswith("http://"):
            resultado.avisos.append("El enlace de contacto no usa HTTPS")
        if contacto not in resultado.contactos:
            resultado.contactos.append(contacto)
    if not resultado.contactos:
        resultado.avisos.append("Falta el contacto, que es obligatorio")

    caducidades = vistos.get("expires", [])
    if not caducidades:
        resultado.avisos.append("Falta la fecha de caducidad, que es obligatoria")
    else:
        if len(caducidades) > 1:
            resultado.avisos.append("Hay más de una fecha de caducidad")
        resultado.caduca = _fecha(caducidades[0])
        if resultado.caduca is None:
            resultado.avisos.append("La fecha de caducidad no es válida")
        elif resultado.caducado:
            resultado.avisos.append("Está caducado")
        elif resultado.caduca > datetime.now(timezone.utc) + timedelta(days=366):
            resultado.avisos.append("Caduca a más de un año vista")

    def enlace(campo: str) -> str:
        return next((v for v in vistos.get(campo, []) if re.fullmatch(r"https?://[^\s<>\"']+", v, re.I)), "")

    resultado.politica = enlace("policy")
    resultado.cifrado = enlace("encryption")
    resultado.idiomas = (vistos.get("preferred-languages") or [""])[0][:60]
    return resultado
