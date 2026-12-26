"""Encuentra a quién avisar: primero security.txt; si no hay, los contactos que la web enseña."""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from . import securitytxt
from .directorio import Organismo, dominio_base, equipos_de
from .pagina import Pagina, leer_pagina, llano
from .red import Cliente, ErrorRed, Respuesta

MAX_PAGINAS = 4
CERTIFICADO_MALO = "El certificado de la web no es válido"
CERTIFICADO_INCOMPLETO = "Al certificado de la web le falta el intermedio"
ORDEN = ("seguridad", "tic", "dpd", "general", "formulario")
ETIQUETAS = {
    "seguridad": "Contacto de seguridad", "tic": "Informática", "dpd": "Delegado de Protección de Datos",
    "general": "Contacto general", "formulario": "Formulario de contacto", "equipo": "Equipo de respuesta",
}

PAGINAS = (
    ("seguridad", re.compile(r"divulgacion (coordinada|responsable)|vulnerabilidad|vulnerabilitat|vulnerability|"
                             r"responsible disclosure|\bcsirt\b|bug bounty|comunicar un fallo de seguridad")),
    ("dpd", re.compile(r"delegad[oa] de proteccion|proteccion de datos|proteccio de dades|proteccion de datos persoais|"
                       r"datuen babes|\bdpd\b|\brgpd\b|privacidad|privacitat|privacidade|pribatutasun")),
    ("contacto", re.compile(r"\bcontact|\bkontaktu|harremanetarako|atencion (al |a la )?ciudadan|atencio (al |a la )?ciutada|"
                            r"atencion cidada|\bbuzon\b|\bbustia\b|directorio de telefonos")),
    ("legal", re.compile(r"aviso legal|avis legal|nota legal|lege oharra|informacion legal")),
)

RESTO = r"([._-].*|\d*)$"
ROLES = (
    ("seguridad", re.compile(r"^(csirt|cert|soc|ciso|ciberseguridad|ciberseguretat|zibersegurtasun\w*|cybersecurity|security|"
                             r"vulnerabilidad\w*|vulnerabilitat\w*|incidentes?[._-]?(de[._-]?)?seguridad|"
                             r"(responsable[._-]?)?(de[._-]?)?segur(idad|etat|idade)[._-]?(de[._-]?)?(la[._-]?)?"
                             r"(informatica|informacion|informacio|tic|ti|digital))" + RESTO)),
    ("dpd", re.compile(r"^(dpd|dpo|dpdp|lopd|lopdgdd|rgpd|gdpr|arco)" + RESTO + r"|[._-](dpd|dpo|rgpd)$|"
                       r"deleg\w*[._-]?(de[._-]?)?(la[._-]?)?prot|prot(ecc?i[oó]n?|ecc?|ec)?[._-]?(de[._-]?)?(les[._-]?)?(datos|dades|dats)|"
                       r"^privaci|^datuen|^datuak|datos[._-]?(personales|persoais)$|^dades[._-]?personals")),
    ("tic", re.compile(r"^(informatica|informatika|sistemas|sistemes|tics?|nntt|nuevastecnologias|novestecnologies|cau|cpd|"
                       r"serviciosinformaticos|servicioinformatica|soporte|suport|tecnologia|transformaciondigital)" + RESTO)),
    ("general", re.compile(
        # Palabras que valen seguidas de cualquier cosa (ayuntamientodelepe@)…
        r"^(info(?!r)|informacion|informacio|informazioa|contact|kontakt|atencion|atencio|registr|rexistr|erregistr|"
        r"ayuntamiento|ayto|ajuntament|concello|udaletxe|secretaria|idazkari|alcaldia|alkatetza|correo|correu|buzon|bustia|"
        r"consultas|sugerencias|quejas|ciudadan|ciutadan|cidadan|administracio|webmaster|rectorado|participacion|transparencia|bulego)|"
        # …y otras que solo valen enteras (sac@ sí, sacramento@ no).
        r"^(oac|oiac|omac|omic|sac|saic|010|012|060|ajt|udala?|general|oficina|web|portal|sede|gerencia|comunicacion|secretario)" + RESTO)),
)
# Un buzón de turismo o de deportes no sabrá qué hacer con esto.
DEPARTAMENTO = re.compile(r"turis|juven|joven|deport|esport|cultur|bibliote|museo|museu|emple|mujer|dona|igualdad|prensa|premsa|"
                          r"consumo|polic|social|urbanis|ambiente|escuel|escol|padron|tribut|recauda|matric|mayores|archivo|"
                          r"teatr|merca|obras|licita|contrata|perfil|eventos|reservas|visitas|entradas|tienda|admision|beca|alumn")
SEGUNDO_PLATO = re.compile(r"^(web|webmaster|portal|sede|comunicacion|participacion|transparencia|rectorado|gerencia|alcald|alkate)")
SUPERVISOR = re.compile(r"(^|\.)(aepd\.es|apdcat\.\w+|avpd\.\w+|ctpdandalucia\.es|google\.\w+|facebook\.com|meta\.com|microsoft\.com)$")
CIBER = re.compile(r"ciberseg|ciberseguretat|vulnerabilidad|vulnerabilitat|seguridad (informatica|de la informacion)|"
                   r"seguretat (informatica|de la informacio)|incidentes? de seguridad|fallos? de seguridad")
DPD_CERCA = re.compile(r"delegad[oa] (de|en) proteccio|delegat de proteccio|\bdpd\b|\bdpo\b|datuak babesteko")
AGENCIA = re.compile(r"(diseno|desarroll|disseny|desenvolup|realiza|creacion)\w* (de |del |por |per )?(la |el )?(web|sitio|portal)|powered by|"
                     r"agencia espanola de proteccion|autoritat catalana|datuak babesteko euskal")
APARCADO = re.compile(r"(domain|dominio)( name)? (is |esta |en )?(for sale|en venta|a la venta|caducado|expired)|sedoparking|"
                      r"buy this domain|parked (free|domain)|casino online|apuestas deportivas|hugedomains")
UNIVERSIDAD = re.compile(r"\b(universita\w*|universidade|unibertsitate\w*)\b")
GENERICOS = {"sanidad", "hospitales", "salud", "hacienda", "paro", "certificado digital", "juzgados", "tribunales",
             "aeropuertos", "dni"}
SALTO = re.compile(r"""<meta[^>]+http-equiv=["']?refresh["']?[^>]+url\s*=\s*["']?([^"'>\s]+)|"""
                   r"""(?:window|document|self|top)\.location(?:\.href)?\s*=\s*["']([^"']+)["']|"""
                   r"""location\.replace\(\s*["']([^"']+)["']""", re.I)


@dataclass
class Canal:
    clase: str
    tipo: str
    valor: str
    origen: str
    nota: str = ""

    def dict(self) -> dict:
        return {k: v for k, v in vars(self).items() if v}


@dataclass
class Resultado:
    organismo: Organismo
    canales: list[Canal] = field(default_factory=list)
    security_txt: str = "sin_comprobar"
    security_txt_url: str = ""
    security_txt_caduca: str = ""
    avisos: list[str] = field(default_factory=list)
    revisar: list[str] = field(default_factory=list)
    web_final: str = ""
    leida: bool = False
    portada: Respuesta | None = field(default=None, repr=False)  # para el examen; no se guarda
    fecha: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))

    @property
    def nivel(self) -> str:
        return self.canales[0].clase if self.canales else "equipo"

    @property
    def principal(self) -> Canal | None:
        return self.canales[0] if self.canales else None

    def dict(self) -> dict:
        o = self.organismo
        return {
            "id": o.id, "nombre": o.nombre, "tipo": o.tipo, "comunidad": o.comunidad, "poblacion": o.poblacion,
            "alias": o.alias, "web": o.url, "web_final": self.web_final, "nivel": self.nivel,
            "canales": [c.dict() for c in self.canales], "equipos": equipos_de(o),
            "security_txt": {"estado": self.security_txt, "url": self.security_txt_url, "caduca": self.security_txt_caduca},
            "avisos": self.avisos, "revisar": self.revisar, "leida": self.leida, "fecha": self.fecha,
        }


def clasificar(correo: str, contexto: str, bases: set[str]) -> str | None:
    """La función del buzón, o None si no conviene enseñarlo (personal, de otra empresa o desconocido)."""
    local, dominio = correo.split("@")
    ctx = llano(contexto)
    propio = dominio_base(dominio) in bases
    if not propio and (AGENCIA.search(ctx[-160:]) or SUPERVISOR.search(dominio)):
        return None
    for clase, patron in ROLES:
        if patron.search(local):
            if clase == "seguridad" and not propio:
                return None
            if clase == "general" and DEPARTAMENTO.search(local):
                return None
            if clase in ("tic", "general") and not propio and not _oficial(dominio, local, bases):
                return None
            return clase
    if local in ("seguridad", "seguretat", "seguridade", "incidentes", "incidencias") and propio and CIBER.search(ctx):
        return "seguridad"
    # Un buzón propio que se llama como el organismo: sevilla@sevilla.org
    if propio and len(local) > 2 and local == dominio.split(".")[0]:
        return "general"
    if DPD_CERCA.search(ctx[-260:]) and not re.search(r"^[a-z]{2,}[._][a-z]{2,}", local) and (propio or "dpd" in local):
        return "dpd"
    return None


def _oficial(dominio: str, local: str, bases: set[str]) -> bool:
    """Ayuntamientos pequeños con el correo en la diputación o en un proveedor corriente."""
    raices = {b.split(".")[0] for b in bases}
    if re.search(r"(^|\.)(dip|dipu|diba|ddgi|local|gva|gencat|xunta|jccm|juntadeandalucia|eudel|animsa)", dominio):
        return True
    return any(len(r) > 4 and r.replace("ayto", "").strip("-") in local.replace(".", "") for r in raices)


def _identidad(o: Organismo, pagina: Pagina) -> bool:
    """¿La portada es de verdad la del organismo? Evita enseñar el correo de un dominio que cambió de manos."""
    # Sin correos ni dominios: que ponga info@villaprueba.es no demuestra que sea Villaprueba.
    crudo = f"{pagina.titulo} {pagina.texto[:6000]} {pagina.texto[-3000:]}"
    zona = UNIVERSIDAD.sub("universidad", llano(re.sub(r"\S*[@.]\w{2,}\S*", " ", crudo)))
    if APARCADO.search(zona):
        return False
    if o.tipo == "otro" or "." in o.nombre and o.nombre.lower() in crudo.lower():
        return True
    for nombre in o.nombres:
        n = UNIVERSIDAD.sub("universidad", llano(nombre))
        if n in GENERICOS:
            continue
        if re.search(rf"\b{re.escape(n)}\b", zona):
            return True
        utiles = [p for p in n.split() if len(p) > 3 and p not in ("para", "ministerio", "nacional", "instituto", "servicio")]
        if len(utiles) > 1 and sum(p in zona for p in utiles) / len(utiles) >= 0.65:
            return True
    return False


def _security_txt(cliente: Cliente, o: Organismo, r: Resultado) -> None:
    host = o.host
    otros = [host.removeprefix("www.") if host.startswith("www.") else "www." + host]
    concluyente = False
    for h in [host, *otros]:
        for ruta in ("/.well-known/security.txt", "/security.txt"):
            try:
                resp = cliente.leer(f"https://{h}{ruta}")
            except ErrorRed as exc:
                if exc.tipo in ("dns", "rechazo", "tls", "privada", "tiempo"):
                    break
                continue
            if resp.estado in (404, 410) or (resp.estado == 200 and resp.parece_html):
                concluyente = True
                continue
            if resp.estado != 200:
                continue
            datos = securitytxt.analizar(resp.texto, resp.url)
            concluyente = True
            if datos is None:
                continue
            r.security_txt, r.security_txt_url = datos.estado, resp.url
            r.security_txt_caduca = datos.caduca.strftime("%Y-%m-%d") if datos.caduca else ""
            r.avisos += datos.avisos
            if resp.tipo and resp.tipo != "text/plain":
                r.avisos.append("security.txt no se sirve como texto plano")
            _anotar_tls(r, resp)
            if dominio_base(urlsplit(resp.url).hostname or "") != dominio_base(host):
                r.avisos.append("security.txt está en otro dominio")
            for c in datos.contactos:
                nota = "" if datos.estado == "vigente" else f"security.txt {datos.estado}"
                r.canales.append(Canal("seguridad", c["tipo"], c["valor"], resp.url, nota))
            if datos.politica:
                r.canales.append(Canal("seguridad", "web", datos.politica, resp.url, "Política de avisos"))
            return
    r.security_txt = "no_publica" if concluyente else "sin_comprobar"


def _anotar_tls(r: Resultado, resp: Respuesta) -> None:
    if resp.tls == "malo" and CERTIFICADO_MALO not in r.revisar:
        r.revisar.append(CERTIFICADO_MALO)
    elif resp.tls == "incompleto" and CERTIFICADO_INCOMPLETO not in r.avisos:
        r.avisos.append(CERTIFICADO_INCOMPLETO)


def _portada(cliente: Cliente, o: Organismo) -> Respuesta:
    error: ErrorRed | None = None
    alternativa = o.host.removeprefix("www.") if o.host.startswith("www.") else "www." + o.host
    for url in (o.url, f"https://{alternativa}", "http://" + o.web):
        try:
            if not cliente.permitido(url):
                raise ErrorRed("La web pide que no la lean los programas (robots.txt)", "robots")
            resp = cliente.leer(url)
        except ErrorRed as exc:
            error = error or exc
            if exc.tipo == "robots":
                break
            continue
        if resp.estado == 200:
            return _saltar(cliente, resp)
        error = ErrorRed({401: "La web pide contraseña", 403: "La web no deja leerse a los programas",
                          429: "La web pide ir más despacio"}.get(resp.estado, f"La web da error {resp.estado}"), "estado")
        if resp.estado in (403, 429):
            break
    raise error or ErrorRed("No se pudo leer la web")


def _saltar(cliente: Cliente, resp: Respuesta) -> Respuesta:
    """Muchas portadas son una página vacía que manda a otra con HTML o JavaScript."""
    salto = SALTO.search(resp.texto)
    if salto and len(leer_pagina(resp.texto, resp.url).texto) < 300:
        destino = urljoin(resp.url, html.unescape(next(g for g in salto.groups() if g)))
        try:
            if destino.rstrip("/") != resp.url.rstrip("/") and cliente.permitido(destino):
                otra = cliente.leer(destino)
                return otra if otra.estado == 200 else resp
        except ErrorRed:
            pass
    return resp


def buscar(organismo: Organismo, cliente: Cliente, completo: bool = False) -> Resultado:
    """Con `completo` sigue leyendo aunque ya haya contacto de seguridad: el delegado de datos también interesa."""
    r = Resultado(organismo)
    _security_txt(cliente, organismo, r)
    try:
        resp = _portada(cliente, organismo)
    except ErrorRed as exc:
        r.avisos.append(exc.motivo)
        if exc.tipo == "dns":
            r.revisar.append("El dominio no responde")
        return r
    r.leida, r.web_final, r.portada = True, resp.url, resp
    _anotar_tls(r, resp)
    portada = leer_pagina(resp.texto, resp.url)
    if not _identidad(organismo, portada):
        r.revisar.append("La portada no parece la del organismo")
    bases = {dominio_base(organismo.host), dominio_base(urlsplit(resp.url).hostname or "")}
    if any(c.clase == "seguridad" for c in r.canales) and not completo:
        return _ordenar(r)

    paginas, formularios = [portada], []
    pedidas, clases = {portada.url.rstrip("/")}, set()
    pendientes = _paginas_utiles(portada, bases, clases, pedidas)
    # Si la portada no enlaza nada útil, se prueban las dos direcciones de siempre.
    pendientes = pendientes or [("contacto", urljoin(resp.url, "/contacto")), ("legal", urljoin(resp.url, "/aviso-legal"))]
    while pendientes and len(pedidas) <= MAX_PAGINAS:
        clase, url = pendientes.pop(0)
        if url.rstrip("/") in pedidas:
            continue
        pedidas.add(url.rstrip("/"))
        clases.add(clase)
        try:
            if not cliente.permitido(url):
                continue
            otra = cliente.leer(url)
        except ErrorRed:
            continue
        if otra.estado != 200 or not otra.parece_html:
            continue
        leida = leer_pagina(otra.texto, otra.url)
        paginas.append(leida)
        if clase == "contacto" and leida.formulario:
            formularios.append(leida.url)
        # El aviso legal suele ser quien enlaza la política de privacidad.
        esperan = clases | {c for c, _ in pendientes}
        pendientes += _paginas_utiles(leida, bases, esperan, pedidas)

    vistos: set[str] = set()
    for p in paginas:
        for c in p.correos:
            clase = clasificar(c.valor, c.contexto, bases)
            if clase and c.valor not in vistos:
                vistos.add(c.valor)
                r.canales.append(Canal(clase, "correo", c.valor, p.url))
    r.canales += [Canal("formulario", "web", u, u) for u in dict.fromkeys(formularios)]
    return _ordenar(r)


def _paginas_utiles(pagina: Pagina, bases: set[str], ya: set[str], pedidas: set[str]) -> list[tuple[str, str]]:
    """Un enlace por clase de página que falte por leer, siempre dentro de la web del organismo."""
    elegidas: list[tuple[str, str]] = []
    for clase, patron in PAGINAS:
        if clase in ya:
            continue
        for url, texto in pagina.enlaces:
            p = urlsplit(url)
            if dominio_base(p.hostname or "") not in bases or re.search(r"\.(pdf|docx?|odt|zip|jpe?g|png)$", p.path, re.I):
                continue
            if url.rstrip("/") in pedidas or url in {u for _, u in elegidas}:
                continue
            if patron.search(llano(texto)) or patron.search(llano(p.path)):
                elegidas.append((clase, url))
                break
    return elegidas


def _ordenar(r: Resultado) -> Resultado:
    """El mejor primero y como mucho dos por clase, para no convertir esto en una lista de correo."""
    tipo = {"correo": 0, "web": 1, "telefono": 2}
    base = dominio_base(r.organismo.host)

    def clave(par):
        i, c = par
        ajeno = c.tipo == "correo" and dominio_base(c.valor.split("@")[1]) != base
        politica = c.nota == "Política de avisos"
        peor = c.clase == "general" and bool(SEGUNDO_PLATO.search(c.valor))
        return (ORDEN.index(c.clase), politica, ajeno, peor, tipo.get(c.tipo, 3) if c.clase != "seguridad" else 0, i)

    salida, cuenta = [], {}
    for _, c in sorted(enumerate(r.canales), key=clave):
        cuenta[c.clase] = cuenta.get(c.clase, 0) + 1
        if cuenta[c.clase] <= (4 if c.clase == "seguridad" else 2):
            salida.append(c)
    r.canales = salida
    return r
