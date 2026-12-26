"""Peticiones HTTP prudentes: pocas, pequeñas, identificadas y solo de lectura."""
from __future__ import annotations

import gzip
import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
import zlib
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from . import PROYECTO, __version__

AGENTE = f"Legatorius/{__version__} (+{PROYECTO})"
MAX_BYTES = 1024 * 1024
MAX_SALTOS = 5


class ErrorRed(Exception):
    """No se pudo leer la página. `motivo` es corto y apto para enseñarlo."""

    def __init__(self, motivo: str, tipo: str = "red"):
        super().__init__(motivo)
        self.motivo = motivo
        self.tipo = tipo


@dataclass
class Respuesta:
    url: str
    estado: int
    cuerpo: bytes
    tipo: str = ""
    charset: str = ""
    tls: str = ""  # "" bien, "incompleto" o "malo"
    saltos: list[str] = field(default_factory=list)
    cabeceras: dict = field(default_factory=dict)
    galletas: list[tuple[str, str]] = field(default_factory=list)  # (servidor que la pone, cabecera Set-Cookie)

    @property
    def texto(self) -> str:
        return decodificar(self.cuerpo, self.charset)

    @property
    def parece_html(self) -> bool:
        inicio = self.cuerpo[:600].lstrip(b"\xef\xbb\xbf \r\n\t").lower()
        return "html" in self.tipo or inicio.startswith((b"<!doctype", b"<html", b"<head", b"<?xml", b"<script"))


def decodificar(datos: bytes, charset: str = "") -> str:
    candidatos = [charset] if charset else []
    declarado = re.search(rb"""<meta[^>]+charset=["']?\s*([\w-]+)""", datos[:4096], re.I)
    if declarado:
        candidatos.append(declarado.group(1).decode("ascii", "ignore"))
    for nombre in [*candidatos, "utf-8-sig", "cp1252"]:
        try:
            return datos.decode("utf-8-sig" if nombre.lower().replace("_", "-") in ("utf-8", "utf8") else nombre)
        except (LookupError, UnicodeDecodeError):
            continue
    return datos.decode("utf-8", "replace")


def normalizar_host(valor: str) -> str:
    """`https://WWW.Sevilla.org/algo` -> `www.sevilla.org`. Lanza ValueError si no es un dominio."""
    valor = valor.strip()
    partes = urlsplit(valor if "://" in valor else "//" + valor)
    host = (partes.hostname or "").rstrip(".")
    if not host:
        raise ValueError("Escribe un dominio, por ejemplo sevilla.org")
    try:
        host = host.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise ValueError("El dominio no es válido") from exc
    if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}", host):
        raise ValueError("El dominio no es válido")
    return host


def _url_ascii(url: str) -> str:
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ErrorRed("La dirección no es una web", "url")
    if p.username or p.password:
        raise ErrorRed("La dirección lleva credenciales", "url")
    try:
        host = p.hostname.encode("idna").decode("ascii")
        puerto = p.port
    except (UnicodeError, ValueError) as exc:
        raise ErrorRed("La dirección no es válida", "url") from exc
    red = f"[{host}]" if ":" in host else host
    if puerto:
        red += f":{puerto}"
    return urlunsplit((p.scheme, red, quote(p.path or "/", safe="/%:@!$&'()*+,;=~-._"),
                       quote(p.query, safe="=&%/?:@!$'()*+,;~-._[]"), ""))


def _comprobar_vecino(conexion) -> None:
    """El nombre se resuelve dos veces: al comprobarlo y al conectar. Un DNS tramposo puede cambiar entre medias."""
    direccion = conexion.sock.getpeername()[0]
    if not ipaddress.ip_address(direccion.split("%")[0]).is_global:
        conexion.close()
        raise ErrorRed("El dominio apunta a una red interna", "privada")


class _Http(http.client.HTTPConnection):
    def connect(self):
        super().connect()
        _comprobar_vecino(self)


class _Https(http.client.HTTPSConnection):
    def connect(self):
        super().connect()
        _comprobar_vecino(self)


class _ManejaHttp(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_Http, req)


class _ManejaHttps(urllib.request.HTTPSHandler):
    def __init__(self, contexto):
        super().__init__(context=contexto)
        self._propio = contexto

    def https_open(self, req):
        return self.do_open(_Https, req, context=self._propio)


class _SinSaltos(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


class Cliente:
    """Un cliente para toda la pasada. Espera entre peticiones a un mismo servidor."""

    def __init__(self, espera: float = 1.0, timeout: float = 15.0, permitir_privadas: bool = False,
                 contexto: ssl.SSLContext | None = None, respetar_robots: bool = True):
        self.espera, self.timeout = espera, timeout
        self.permitir_privadas = permitir_privadas
        self.respetar_robots = respetar_robots
        self._seguro = contexto or ssl.create_default_context()
        self._flojo = ssl.create_default_context()
        self._flojo.check_hostname = False
        self._flojo.verify_mode = ssl.CERT_NONE
        self._turnos: dict[str, tuple[threading.Lock, list[float]]] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._cerrojo = threading.Lock()
        self.peticiones = 0

    # -- control -----------------------------------------------------------
    def _turno(self, host: str) -> None:
        with self._cerrojo:
            cerrojo, ultima = self._turnos.setdefault(host, (threading.Lock(), [0.0]))
        with cerrojo:
            falta = ultima[0] + self.espera - time.monotonic()
            if falta > 0:
                time.sleep(falta)
            ultima[0] = time.monotonic()

    def _comprobar_destino(self, host: str) -> None:
        if self.permitir_privadas:
            return
        try:
            direcciones = {i[4][0] for i in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
        except (socket.gaierror, UnicodeError) as exc:
            raise ErrorRed("El dominio no existe o no responde", "dns") from exc
        for d in direcciones:
            if not ipaddress.ip_address(d.split("%")[0]).is_global:
                raise ErrorRed("El dominio apunta a una red interna", "privada")

    # -- peticiones --------------------------------------------------------
    def _abridor(self, verificar: bool):
        contexto = self._seguro if verificar else self._flojo
        # Con proxy, el vecino es el proxy: ahí no se puede comprobar.
        if self.permitir_privadas or urllib.request.getproxies():
            return urllib.request.build_opener(_SinSaltos, urllib.request.HTTPSHandler(context=contexto))
        return urllib.request.build_opener(_SinSaltos, _ManejaHttp, _ManejaHttps(contexto))

    def _una(self, url: str, verificar: bool) -> tuple[int, dict, bytes, list[str]]:
        host = urlsplit(url).hostname or ""
        self._comprobar_destino(host)
        self._turno(host)
        self.peticiones += 1
        abridor = self._abridor(verificar)
        peticion = urllib.request.Request(url, headers={
            "User-Agent": AGENTE, "Accept": "text/html,text/plain;q=0.9,*/*;q=0.5",
            "Accept-Language": "es-ES,es;q=0.9", "Accept-Encoding": "gzip, deflate"})
        try:
            respuesta = abridor.open(peticion, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            respuesta = exc
        with respuesta as r:
            # El tiempo de urllib cuenta entre trozo y trozo: una web que gotea lo tendría esperando para siempre.
            crudo, fin = bytearray(), time.monotonic() + 3 * self.timeout
            while len(crudo) < MAX_BYTES and (trozo := r.read1(65536) if hasattr(r, "read1") else r.read(65536)):
                crudo += trozo
                if time.monotonic() > fin:
                    raise ErrorRed("La web tarda demasiado en contestar", "tiempo")
            cabeceras = {k.lower(): v for k, v in r.headers.items()}
            return (r.status, cabeceras, _descomprimir(bytes(crudo[:MAX_BYTES]), cabeceras.get("content-encoding", "")),
                    r.headers.get_all("Set-Cookie") or [])

    def leer(self, url: str) -> Respuesta:
        """GET siguiendo redirecciones. Si el certificado falla, lo lee pero lo marca en `tls`."""
        saltos: list[str] = []
        galletas: list[tuple[str, str]] = []
        tls = ""
        for _ in range(MAX_SALTOS + 1):
            url = _url_ascii(url)
            try:
                try:
                    estado, cab, cuerpo, puestas = self._una(url, True)
                except (urllib.error.URLError, ssl.SSLError) as exc:
                    causa = getattr(exc, "reason", exc)
                    if not isinstance(causa, ssl.SSLCertVerificationError):
                        raise
                    # 20 y 21: el servidor no envía el certificado intermedio. Los navegadores lo arreglan solos.
                    tls = tls if tls == "malo" else "incompleto" if causa.verify_code in (20, 21) else "malo"
                    estado, cab, cuerpo, puestas = self._una(url, False)
            except ErrorRed:
                raise
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
                raise _traducir(exc) from exc
            galletas += [(urlsplit(url).hostname or "", g) for g in puestas]
            if estado in (301, 302, 303, 307, 308) and cab.get("location"):
                saltos.append(url)
                url = urljoin(url, cab["location"].strip())
                continue
            tipo = cab.get("content-type", "").lower()
            charset = re.search(r"charset=[\"']?([\w-]+)", tipo)
            return Respuesta(url, estado, cuerpo, tipo.split(";")[0].strip(),
                             charset.group(1) if charset else "", tls, saltos, cab, galletas)
        raise ErrorRed("Demasiadas redirecciones", "saltos")

    def permitido(self, url: str) -> bool:
        """robots.txt, para las páginas normales (security.txt está hecho para leerlo)."""
        if not self.respetar_robots:
            return True
        p = urlsplit(url)
        origen = f"{p.scheme}://{p.netloc}"
        if origen not in self._robots:
            reglas = None
            try:
                r = self.leer(origen + "/robots.txt")
                if r.estado == 200 and not r.parece_html:
                    reglas = urllib.robotparser.RobotFileParser()
                    reglas.parse(r.texto.splitlines())
            except ErrorRed:
                pass
            self._robots[origen] = reglas
        reglas = self._robots[origen]
        return True if reglas is None else reglas.can_fetch(AGENTE, url)


def _descomprimir(datos: bytes, codificacion: str) -> bytes:
    codificacion = codificacion.lower().strip()
    try:
        if codificacion == "gzip" or datos[:2] == b"\x1f\x8b":
            return zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(datos, MAX_BYTES)
        if codificacion == "deflate":
            try:
                return zlib.decompressobj().decompress(datos, MAX_BYTES)
            except zlib.error:
                return zlib.decompressobj(-zlib.MAX_WBITS).decompress(datos, MAX_BYTES)
    except (zlib.error, gzip.BadGzipFile, EOFError):
        return b""
    return datos


def _traducir(exc: Exception) -> ErrorRed:
    causa = getattr(exc, "reason", exc)
    if isinstance(causa, socket.gaierror):
        return ErrorRed("El dominio no existe o no responde", "dns")
    if isinstance(causa, (TimeoutError, socket.timeout)):
        return ErrorRed("La web tarda demasiado en contestar", "tiempo")
    if isinstance(causa, ConnectionRefusedError):
        return ErrorRed("La web rechaza la conexión", "rechazo")
    if isinstance(causa, ssl.SSLError):
        return ErrorRed("La conexión segura de la web falla", "tls")
    return ErrorRed("No se pudo leer la web", "red")
