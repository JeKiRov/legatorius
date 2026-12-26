"""Qué hace una web contigo nada más entrar, antes de que aceptes nada.

Hay dos niveles de certeza y no se mezclan nunca:
- lo que el navegador ha pedido de verdad al abrir la portada (`pedidas`, `envios`)
- lo que solo aparece escrito en el código (`empresas`, `quiza`), que no demuestra que salga nada
Ni siquiera lo primero demuestra una infracción.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from html.parser import HTMLParser
from importlib import resources
from urllib.parse import urljoin, urlsplit

from . import navegador
from .buscar import Resultado
from .directorio import dominio_base, organismos
from .red import Cliente, Respuesta

BIEN, OJO, MAL, DUDA, NADA = "bien", "ojo", "mal", "?", "sin comprobar"
CLASES = {
    "publicidad": "publicidad", "grabacion": "graba lo que haces en la página", "medicion": "mide lo que haces",
    "redes": "red social", "contenido": "contenido",
}
EXPLICA = {"Tag Manager": "carga herramientas de medición o de publicidad"}
GRAVES = ("publicidad", "grabacion", "medicion")
# Lo que el navegador pide solo, sin que toques nada.
CARGAN = {"script": ("src",), "iframe": ("src",), "img": ("src", "srcset"), "embed": ("src",), "object": ("data",), "audio": ("src",),
          "video": ("src", "poster"), "source": ("src", "srcset"), "track": ("src",), "input": ("src",)}
ENLACES_QUE_CARGAN = {"stylesheet", "icon", "shortcut", "preload", "prefetch", "modulepreload", "apple-touch-icon"}
# Con cualquier otro tipo, el navegador ni lo ejecuta ni lo descarga: son datos, o un script frenado hasta que aceptes.
EJECUTA = re.compile(r"^(|module|(text|application)/(x-)?(java|ecma|j|live)script(1\.\d)?)\s*(;.*)?$", re.I)
COMENTARIO = re.compile(r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|/\*.*?\*/|//[^\n]*""", re.S)
# Para traer algo de fuera, el código tiene que crear un elemento o pedirlo. Si solo guarda la dirección, no carga nada.
PIDE = re.compile(r"createElement|\.src\s*=|\bsrc\s*:|\bfetch\s*\(|sendBeacon|XMLHttpRequest|importScripts|\bimport\s*\(|document\.write|getScript|loadScript|new\s+Image", re.I)
# Un trozo de código que habla de permisos puede estar esperando a que aceptes: no se puede afirmar que ya haya avisado a nadie.
ESPERA = re.compile(r"(?<!gtag\(')(?<!gtag\(\")(consent|cookie(?!_|domain|flags|expires|prefix|update)|acept|accept|rgpd|gdpr)", re.I)
URL_EN_SCRIPT = re.compile(r"""["'(=]\s*(?:https?:)?(//[a-z0-9.-]+\.[a-z]{2,}(?:/[^\s"'<>)\\]{0,80})?)""", re.I)


@dataclass
class Punto:
    apartado: str
    nivel: str
    texto: str
    detalle: str = ""


@dataclass
class Examen:
    host: str
    puntos: list[Punto] = field(default_factory=list)
    empresas: dict[str, dict[str, str]] = field(default_factory=dict)  # Google -> {"Analytics": "medicion"}
    quiza: dict[str, dict[str, str]] = field(default_factory=dict)     # lo mismo, pero puede que espere a que aceptes
    otros: list[str] = field(default_factory=list)
    cookies: list[dict] = field(default_factory=list)
    gestor: str = ""
    dpd: str = NADA
    leida: bool = False
    # Lo que ha hecho el navegador. Si `navegador` está vacío, no se ha podido comprobar nada de esto.
    navegador: str = ""
    visto: str = ""                # cuándo
    sin_navegador: str = ""        # por qué no
    pedidas: dict[str, dict[str, str]] = field(default_factory=dict)
    envios: dict[str, dict[str, str]] = field(default_factory=dict)    # de esas, las que mandan una medición o un aviso de visita
    denegados: dict[str, dict[str, str]] = field(default_factory=dict)  # envíos que la propia web marca como «sin permiso»
    cortadas: dict[str, dict[str, str]] = field(default_factory=dict)  # las ha intentado, pero no han salido
    otras_cortadas: list[str] = field(default_factory=list)
    a_medias: bool = False         # no terminó de cargar: lo visto vale, lo que falta no se sabe
    pruebas: list[dict] = field(default_factory=list)

    def dice(self, apartado: str, nivel: str, texto: str, detalle: str = "") -> None:
        self.puntos.append(Punto(apartado, nivel, texto, detalle))

    def dict(self) -> dict:
        """Compacto: esto se guarda por miles en una pasada."""
        return {"leida": self.leida, "navegador": self.navegador, "visto": self.visto, "sin_navegador": self.sin_navegador, "pedidas": self.pedidas,
                "envios": self.envios, "denegados": self.denegados, "cortadas": self.cortadas, "otras_cortadas": self.otras_cortadas[:15], "a_medias": self.a_medias, "pruebas": self.pruebas[:25],
                "empresas": self.empresas, "quiza": self.quiza, "otros": self.otros[:15], "gestor": self.gestor,
                "cookies": self.cookies[:20], "dpd": self.dpd}


@lru_cache(maxsize=1)
def _datos() -> dict:
    return json.loads(resources.files("legatorius").joinpath("datos/rastreadores.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _publicos() -> frozenset[str]:
    return frozenset(dominio_base(o.host) for o in organismos())


def _publica(host: str) -> bool:
    """Otra administración no es una empresa."""
    return dominio_base(host) in _publicos() or bool(re.search(r"\.(gob\.es|gencat\.cat|euskadi\.eus|europa\.eu)$", "." + host))


def de_quien(url: str) -> tuple[str, str, str] | None:
    """(empresa, clase, qué es). Gana la entrada más concreta: google.com/maps antes que google.com."""
    p = urlsplit(url)
    host, conocidos = (p.hostname or "").lower(), _datos()["terceros"]
    con_ruta = [k for k in conocidos if "/" in k]
    for k in con_ruta:
        dominio, ruta = k.split("/", 1)
        if (host == dominio or host.endswith("." + dominio)) and p.path.lstrip("/").startswith(ruta):
            return tuple(conocidos[k])
    trozos = host.split(".")
    for i in range(len(trozos) - 1):
        if (v := conocidos.get(".".join(trozos[i:]))):
            return tuple(v)
    return None


def _gestor(host: str) -> str:
    trozos = host.split(".")
    return next((v for i in range(len(trozos) - 1) if (v := _datos()["gestores"].get(".".join(trozos[i:])))), "")


class _Cargas(HTMLParser):
    """Las direcciones que el navegador va a pedir solo con abrir la página."""

    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base, self.urls, self.tardias, self.guiones, self.formularios = base, [], [], [], []
        self.automatico = False  # el gestor de cookies frena los scripts por su cuenta
        self._dentro: list[str] = []
        self._vivo = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "").strip() for k, v in attrs}
        if tag == "base" and a.get("href"):
            self.base = urljoin(self.base, a["href"])
        if tag in ("noscript", "template"):
            self._dentro.append(tag)
        if self._dentro:
            return
        if tag == "script":
            self._vivo = bool(EJECUTA.match(a.get("type", "")))
            self.automatico |= a.get("data-blockingmode", "").lower() == "auto"
            if not self._vivo:
                return
        if tag == "form" and a.get("action"):
            self.formularios.append(self._url(a["action"]))
        if tag == "link" and ENLACES_QUE_CARGAN & set(a.get("rel", "").lower().split()) and a.get("href"):
            self.urls.append(self._url(a["href"]))
        for atributo in CARGAN.get(tag, ()):
            valor = a.get(atributo, "")
            if tag == "input" and a.get("type", "").lower() != "image":
                continue
            # Lo que lleva loading="lazy" no se pide hasta que te acercas bajando por la página.
            destino = self.tardias if a.get("loading", "").lower() == "lazy" else self.urls
            for trozo in valor.split(",") if atributo == "srcset" else [valor]:
                if trozo.strip():
                    destino.append(self._url(trozo.split()[0]))

    def handle_endtag(self, tag):
        if tag in self._dentro:
            while self._dentro and self._dentro.pop() != tag:
                pass
        if tag == "script":
            self._vivo = False

    def handle_data(self, data):
        if self._vivo and not self._dentro:
            self.guiones.append(data)

    def _url(self, valor: str) -> str:
        try:
            return urljoin(self.base, valor)
        except ValueError:
            return ""


Empresas = dict[str, dict[str, str]]


def terceros(contenido: str, url: str, propias: set[str]) -> tuple[Empresas, Empresas, list[str], str]:
    """Lo que se lee en el código: empresas, las que quizá esperen a que aceptes o bajes, dominios sin identificar y gestor de cookies."""
    lector = _Cargas(url)
    try:
        lector.feed(contenido)
        lector.close()
    except (AssertionError, ValueError):
        pass
    vistas = [u for u in lector.urls if u.startswith(("http://", "https://"))]
    # Google Analytics, el píxel de Facebook y compañía se cargan con un trozo de código dentro de la página.
    dudosas = [u for u in lector.tardias if u.startswith(("http://", "https://")) and dominio_base(urlsplit(u).hostname or "") not in propias and de_quien(u)]
    for guion in lector.guiones:
        guion = COMENTARIO.sub(lambda m: m[1] or " ", guion)
        if not PIDE.search(guion):
            continue
        for m in URL_EN_SCRIPT.finditer(guion):
            destino = "https:" + m[1]
            quien = de_quien(destino)
            if quien and quien[1] in GRAVES or _gestor(urlsplit(destino).hostname or ""):
                (dudosas if quien and ESPERA.search(guion) else vistas).append(destino)
    empresas: Empresas = {}
    quiza: Empresas = {}
    otros: list[str] = []
    gestor = ""
    for u in vistas:
        try:
            host = (urlsplit(u).hostname or "").lower()
        except ValueError:
            continue
        if "." not in host or dominio_base(host) in propias:
            continue
        if nombre := _gestor(host):
            gestor = gestor or nombre
        elif quien := de_quien(u):
            empresas.setdefault(quien[0], {})[quien[2]] = quien[1]
        elif not _publica(host) and dominio_base(host) not in otros:
            otros.append(dominio_base(host))
    if gestor and lector.automatico:  # frena solo la medición y la publicidad que haya detrás de él
        for nombre in list(empresas):
            if frenadas := {k: v for k, v in empresas[nombre].items() if v in GRAVES}:
                quiza[nombre] = frenadas
                empresas[nombre] = {k: v for k, v in empresas[nombre].items() if v not in GRAVES}
                if not empresas[nombre]:
                    del empresas[nombre]
    for u in dudosas:
        nombre, clase, que = de_quien(u)
        if que not in empresas.get(nombre, {}):
            quiza.setdefault(nombre, {})[que] = clase
    return empresas, quiza, otros, gestor


def _dias(cabecera: str) -> int:
    """Cuánto dura una cookie. 0 si se borra al cerrar el navegador."""
    if m := re.search(r";\s*max-age\s*=\s*(-?\d+)", cabecera, re.I):
        return max(0, round(int(m[1]) / 86400))
    if m := re.search(r";\s*expires\s*=\s*([^;]+)", cabecera, re.I):
        try:
            fecha = parsedate_to_datetime(m[1].strip().replace("-", " "))
        except (ValueError, TypeError, IndexError):
            return 0
        if fecha.tzinfo is None:
            fecha = fecha.replace(tzinfo=timezone.utc)
        return max(0, round((fecha - datetime.now(timezone.utc)).total_seconds() / 86400))
    return 0


def _cookie(host: str, nombre: str, dias: int, propias: set[str]) -> dict:
    de, clase = "", ""
    for patron, quien, que in _datos()["cookies"]:
        if re.search(patron, nombre, re.I if que == "tecnica" else 0):
            de, clase = quien, que
            break
    return {"nombre": nombre, "dias": dias, "de": de, "clase": clase, "ajena": dominio_base(host) not in propias}


def leer_cookies(galletas: list[tuple[str, str]], propias: set[str]) -> list[dict]:
    salida: dict[str, dict] = {}
    for host, cabecera in galletas:
        nombre = cabecera.split("=", 1)[0].strip()[:80]
        if nombre and "=" in cabecera:
            salida[nombre] = _cookie(host, nombre, _dias(cabecera), propias)
    return list(salida.values())


def es_envio(p: navegador.Peticion) -> tuple[str, str, str] | None:
    """(empresa, clase, qué es) si esa dirección es donde se mandan las mediciones, y no de donde se baja el programa."""
    for patron, empresa, que, clase in _datos()["envios"]:
        if re.search(patron, p.host + p.ruta):
            return empresa, clase, que
    return None


def mirar_visita(e: Examen, v: navegador.Visita, propias: set[str]) -> None:
    """Pasa al examen lo que ha pedido el navegador. Una petición que no ha salido no cuenta como hecha."""
    e.navegador, e.visto, e.a_medias, e.otros = v.navegador, v.fecha, not v.completa, []
    propias = propias | {dominio_base(urlsplit(v.url).hostname or "")}
    pruebas: dict[tuple, dict] = {}
    for p in v.peticiones:
        if "." not in p.host or dominio_base(p.host) in propias:
            continue
        envio = es_envio(p)
        quien = envio or de_quien(f"https://{p.host}{p.ruta}")
        if not quien and (_gestor(p.host) or _publica(p.host)):
            continue
        if quien and not envio and _gestor(p.host):
            continue
        que = "envío" if envio and p.salio else "petición" if p.salio else "cortada"
        clave = (que, p.host, p.ruta)
        pruebas.setdefault(clave, {"que": que, "host": p.host, "ruta": p.ruta, "tipo": p.tipo, "estado": p.estado, "veces": 0, **({"fallo": p.fallo} if p.fallo and not p.salio else {})})["veces"] += 1
        if not quien:
            donde = e.otros if p.salio else e.otras_cortadas
            if dominio_base(p.host) not in donde:
                donde.append(dominio_base(p.host))
            continue
        empresa, clase, nombre = quien
        (e.pedidas if p.salio else e.cortadas).setdefault(empresa, {})[nombre] = clase
        if envio and p.salio:
            (e.denegados if p.sin_permiso else e.envios).setdefault(empresa, {})[nombre] = clase
    for empresa, cosas in list(e.cortadas.items()):  # si otra igual ha salido, no está cortada
        e.cortadas[empresa] = {k: c for k, c in cosas.items() if k not in e.pedidas.get(empresa, {})}
        if not e.cortadas[empresa]:
            del e.cortadas[empresa]
    e.otras_cortadas = [h for h in e.otras_cortadas if h not in e.otros]
    orden = {"envío": 0, "petición": 1, "cortada": 2}
    e.pruebas = sorted(pruebas.values(), key=lambda x: (orden[x["que"]], x["host"], x["ruta"]))
    vistas = {c["nombre"]: c for c in e.cookies}
    vistas.update({nombre: _cookie(dominio, nombre, dias, propias) for dominio, nombre, dias in v.galletas})
    e.cookies = list(vistas.values())


def _tiempo(dias: int) -> str:
    if dias >= 700:
        return f"{round(dias / 365)} años"
    if dias >= 335:
        return "un año"
    if dias >= 60:
        return f"{round(dias / 30)} meses"
    return f"{dias} días" if dias > 1 else "un día"


def _por_gravedad(empresas: Empresas) -> list[tuple[str, dict[str, str]]]:
    return sorted(((k, v) for k, v in empresas.items() if v), key=lambda x: min(list(CLASES).index(c) for c in x[1].values()))


def _que_son(cosas: dict[str, str]) -> str:
    orden = sorted(cosas.items(), key=lambda x: list(CLASES).index(x[1]))
    return ", ".join(f"{k} ({EXPLICA.get(k, CLASES[v])})" if v != "contenido" and k != CLASES[v] else k for k, v in orden)


def _examina_entrada(e: Examen, resp: Respuesta, propias: set[str]) -> None:
    """Lo que se sabe sin navegador: el código y las cookies que manda el servidor en su respuesta."""
    e.empresas, e.quiza, e.otros, e.gestor = terceros(resp.texto, resp.url, propias)
    e.cookies = leer_cookies(resp.galletas, propias)


def _cuenta_navegador(e: Examen) -> None:
    def ejemplo(empresa: str, cosas: dict[str, str]) -> str:
        suyas = [p for p in e.pruebas if p["que"] == "envío" and (q := es_envio(navegador.Peticion(p["host"], p["ruta"], ""))) and q[0] == empresa and q[2] in cosas]
        return f"{suyas[0]['host']}{suyas[0]['ruta']}" if suyas else ""

    for empresa, cosas in _por_gravedad(e.envios):
        e.dice("entrada", MAL, f"Envía un aviso de la visita a {empresa}: {_que_son(cosas)}", f"Petición vista: {ejemplo(empresa, cosas)}")
    for empresa, cosas in _por_gravedad({k: {q: c for q, c in v.items() if q not in e.envios.get(k, {})} for k, v in e.denegados.items()}):
        e.dice("entrada", OJO, f"Envía un aviso a {empresa} marcado como «cookies denegadas»: {_que_son(cosas)}", "Va sin cookies de medición, pero la petición sale igual. Petición vista: " + ejemplo(empresa, cosas))
    for empresa, cosas in _por_gravedad({k: {q: c for q, c in v.items() if q not in e.envios.get(k, {}) and q not in e.denegados.get(k, {})} for k, v in e.pedidas.items()}):
        sigue = any(c in GRAVES for c in cosas.values())
        e.dice("entrada", OJO, f"Se conecta con {empresa}: {_que_son(cosas)}", "No he visto que envíe mediciones" if sigue and empresa not in e.envios and empresa not in e.denegados else "")
    if e.otros:
        e.dice("entrada", OJO, f"También se conecta con {_lista(e.otros)}")
    def motivo(empresa: str = "") -> str:
        # Si lo frenan las normas de la web o del navegador, no saldría en ninguna red. Si lo corta la tuya, en otra sí.
        suyas = [p.get("fallo", "") for p in e.pruebas if p["que"] == "cortada" and (de_quien(f"https://{p['host']}{p['ruta']}") or ("",))[0] == empresa]
        return "Lo corta tu red o tu DNS: en otra conexión podría salir" if any(f.startswith("net::") or not f for f in suyas) else "Lo frena la propia web o el navegador"

    for empresa, cosas in _por_gravedad(e.cortadas):
        e.dice("entrada", DUDA, f"Intenta conectar con {empresa}, pero no sale: {_que_son(cosas)}", motivo(empresa))
    if e.otras_cortadas:
        e.dice("entrada", DUDA, f"Intenta conectar, pero no sale, con {_lista(e.otras_cortadas)}", motivo())


def _cuenta_codigo(e: Examen) -> None:
    """Con navegador, solo lo que no se ha pedido. Sin él, todo, y dicho como lo que es: una referencia."""
    if e.navegador:
        hechas = {(k, q) for v in (e.pedidas, e.cortadas) for k, cosas in v.items() for q in cosas}
        faltan: Empresas = {}
        for fuente in (e.empresas, e.quiza):
            for empresa, cosas in fuente.items():
                for q, c in cosas.items():
                    if (empresa, q) not in hechas:
                        faltan.setdefault(empresa, {})[q] = c
        for empresa, cosas in _por_gravedad(faltan):
            e.dice("codigo", DUDA, f"El código nombra a {empresa}, pero el navegador no lo ha pedido: {_que_son(cosas)}", "Puede esperar a que aceptes o bajes por la página, o ser código que ya no se usa")
        return
    for empresa, cosas in _por_gravedad(e.empresas):
        e.dice("codigo", OJO, f"Referencia a {empresa}: {_que_son(cosas)}")
    for empresa, cosas in _por_gravedad(e.quiza):
        e.dice("codigo", DUDA, f"Quizá, referencia a {empresa}: {_que_son(cosas)}", "Está preparado en la página, pero puede que espere a que aceptes o a que bajes por ella")
    if e.otros:
        e.dice("codigo", OJO, f"También aparecen referencias a {_lista(e.otros)}")


def _cuenta_cookies(e: Examen) -> None:
    siguen = [c for c in e.cookies if c["clase"] in GRAVES]
    for c in siguen:
        e.dice("entrada", MAL, f"Te deja la cookie {c['nombre']}, de {c['de']}" + (f", que dura {_tiempo(c['dias'])}" if c["dias"] else ""))
    raras = [c for c in e.cookies if not c["clase"] and c["dias"] > 30]
    if raras:
        e.dice("entrada", OJO, "Te deja cookies que duran y no sé para qué son: " + ", ".join(f"{c['nombre']} ({_tiempo(c['dias'])})" for c in raras[:5]))
    if e.navegador:
        if e.a_medias:
            e.dice("entrada", DUDA, "La página no ha terminado de cargar: puede haber más de lo que se ha visto")
        elif not any(p.apartado == "entrada" for p in e.puntos):
            e.dice("entrada", BIEN, "El navegador no se ha conectado con ninguna empresa ni ha guardado cookies de seguimiento")
    elif not e.empresas and not e.quiza and not e.otros and not siguen and not raras:
        e.dice("codigo", BIEN, "No se detectaron referencias a terceros ni cookies de seguimiento en la respuesta inicial")


def _lista(cosas: list[str]) -> str:
    return ", ".join(cosas[:6]) + (f" y {len(cosas) - 6} más" if len(cosas) > 6 else "")


def titulos(e: Examen) -> dict[str, str]:
    """Los apartados, en orden. El título ya dice cuánto se puede afirmar."""
    return {"entrada": "Comprobado en el navegador, sin aceptar cookies" if e.navegador else "Cookies que llegan con la página",
            "codigo": "Solo en el código, sin confirmar" if e.navegador else "Servicios en el código de la portada, sin confirmar",
            "datos": "Tus datos"}


def aclara(e: Examen) -> str:
    """Qué se ha hecho para saberlo, y qué no se puede concluir."""
    if e.navegador:
        cuando = datetime.strptime(e.visto, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone()
        return (f"Visto con {e.navegador.split('.')[0].replace('/', ' ')} el {cuando:%d/%m/%Y a las %H:%M}, con un perfil vacío, sin aceptar nada ni bajar por la página. "
                "Otro día puede cambiar, y no demuestra una infracción.")
    return ("Solo he leído el código: una referencia no confirma que se envíen datos. "
            + ("" if e.sin_navegador == "sin pedir" else f"No he podido comprobarlo en el navegador: {e.sin_navegador}."))


def examinar(r: Resultado, cliente: Cliente, abrir=None) -> Examen:
    """Parte de lo que `buscar` ya ha leído. `abrir` entra con un navegador de verdad (navegador.abrir); sin él solo hay código."""
    o = r.organismo
    e = Examen(o.host)
    base = dominio_base(o.host)
    if resp := r.portada:
        e.leida = True
        propias = {base, dominio_base(urlsplit(resp.url).hostname or "")}
        _examina_entrada(e, resp, propias)
        if abrir:
            try:
                v = abrir(resp.url)
                if v.estado >= 400:
                    raise navegador.SinNavegador(f"la web da error {v.estado} al navegador")
                if not v.completa and not v.peticiones:
                    raise navegador.SinNavegador("la web no ha llegado a cargar")
                mirar_visita(e, v, propias)
            except navegador.SinNavegador as exc:
                e.sin_navegador = str(exc)
        else:
            e.sin_navegador = "sin pedir"
        if e.navegador:
            _cuenta_navegador(e)
        _cuenta_cookies(e)
        _cuenta_codigo(e)
    if r.leida:
        dpd = next((c for c in r.canales if c.clase == "dpd"), None)
        e.dpd = "sí" if dpd else "no lo encuentro"
        if dpd:
            e.dice("datos", BIEN, f"Enseña cómo escribir a su delegado de protección de datos: {dpd.valor}")
        elif o.tipo != "otro":
            e.dice("datos", OJO, "No encuentro cómo escribir a su delegado de protección de datos, que es obligatorio publicar")
    return e
