"""Abre una portada en Chromium o Chrome y apunta qué pide de verdad.

Perfil nuevo y vacío en cada visita, sin aceptar cookies, sin pulsar ni bajar por la página.
Se habla con el navegador por una tubería: no abre ningún puerto ni necesita instalar nada más.
"""
from __future__ import annotations

import json
import os
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

# Brave, Edge o Firefox no sirven aquí: bloquean rastreadores por su cuenta y darían por limpias webs que no lo están.
PROGRAMAS = ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome", "chrome")
MARCAS = [
    "--headless=new", "--remote-debugging-pipe", "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync",
    "--disable-background-networking", "--disable-component-update", "--disable-default-apps", "--disable-domain-reliability", "--mute-audio",
    "--disable-features=Translate,OptimizationHints,MediaRouter", "--password-store=basic", "--window-size=1366,900", "--lang=es-ES", "--accept-lang=es-ES,es",
]
MINIMO, TOPE = 8.0, 35.0  # Analytics puede tardar unos segundos en enviar la primera medición
CORTADAS = 1500           # más peticiones que esto no se apuntan


class SinNavegador(Exception):
    """No hay navegador, o no ha podido abrir la página."""


@dataclass
class Peticion:
    host: str
    ruta: str                # sin lo que va detrás del «?», que puede identificar a alguien
    tipo: str                # Script, Image, Ping, Document…
    estado: int = 0          # código HTTP, si ha contestado
    salio: bool = False      # ha llegado a enviarse; False: se ha quedado en el navegador
    fallo: str = ""
    sin_permiso: bool = False  # Google la marca como «cookies denegadas» (gcs=G100)


@dataclass
class Visita:
    navegador: str = ""
    fecha: str = ""
    url: str = ""
    estado: int = 0
    completa: bool = False
    peticiones: list[Peticion] = field(default_factory=list)
    galletas: list[tuple[str, str, int]] = field(default_factory=list)  # dominio, nombre, días que dura


def buscar_programa() -> str:
    if os.name != "posix":
        return ""
    if propio := os.environ.get("LEGATORIUS_NAVEGADOR"):
        return shutil.which(propio) or ""
    return next((r for p in PROGRAMAS if (r := shutil.which(p))), "")


def _alto(fd: int) -> int:
    """El mismo canal, con un número que no choque con el 3 y el 4, que son los que usa Chromium."""
    import fcntl  # en Windows no existe, y allí el resto de Legatorius sigue funcionando

    nuevo = fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 10)
    os.close(fd)
    return nuevo


class _Chromium:
    def __init__(self, programa: str, perfil: str, extra: tuple[str, ...]):
        suyo_lee, escribe = os.pipe()
        lee, suyo_escribe = os.pipe()
        self.escribe, self.lee = _alto(escribe), _alto(lee)
        suyos = _alto(suyo_lee), _alto(suyo_escribe)
        # Un Python mínimo pone los canales en su sitio y se convierte en el navegador.
        coloca = "import os,sys\nos.dup2(int(sys.argv[1]),3)\nos.dup2(int(sys.argv[2]),4)\nos.execv(sys.argv[3],sys.argv[3:])"
        try:
            self.proceso = subprocess.Popen([sys.executable, "-I", "-S", "-c", coloca, str(suyos[0]), str(suyos[1]), programa, *MARCAS, f"--user-data-dir={perfil}", *extra, "about:blank"],
                                            pass_fds=suyos, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            os.close(self.escribe)
            os.close(self.lee)
            raise
        finally:
            for fd in suyos:
                os.close(fd)
        os.set_blocking(self.lee, False)
        self.oido = selectors.DefaultSelector()
        self.oido.register(self.lee, selectors.EVENT_READ)
        self.resto, self.cola, self.numero = b"", [], 0

    def manda(self, metodo: str, sesion: str = "", **datos) -> int:
        self.numero += 1
        mensaje = {"id": self.numero, "method": metodo, "params": datos, **({"sessionId": sesion} if sesion else {})}
        try:
            os.write(self.escribe, json.dumps(mensaje).encode() + b"\0")
        except OSError as exc:
            raise SinNavegador("el navegador se ha cerrado") from exc
        return self.numero

    def oye(self, hasta: float) -> dict | None:
        """El siguiente mensaje, o None si llega la hora."""
        while not self.cola:
            queda = hasta - time.monotonic()
            if queda <= 0 or not self.oido.select(queda):
                return None
            trozo = os.read(self.lee, 1 << 20)
            if not trozo:
                raise SinNavegador("el navegador se ha cerrado")
            *enteros, self.resto = (self.resto + trozo).split(b"\0")
            self.cola += [json.loads(x) for x in enteros if x]
        return self.cola.pop(0)

    def pide(self, metodo: str, sesion: str = "", plazo: float = 15.0, **datos) -> dict:
        """Manda y espera la respuesta. Lo que llegue mientras tanto se guarda para después."""
        numero, hasta, otros = self.manda(metodo, sesion, **datos), time.monotonic() + plazo, []
        while (m := self.oye(hasta)) is not None:
            if m.get("id") == numero:
                self.cola = otros + self.cola
                if "error" in m:
                    raise SinNavegador(str(m["error"].get("message", ""))[:120])
                return m.get("result", {})
            otros.append(m)
        raise SinNavegador("el navegador no contesta")

    def cierra(self) -> None:
        self.oido.close()
        for fd in (self.escribe, self.lee):
            os.close(fd)
        for senal, plazo in ((signal.SIGTERM, 3), (signal.SIGKILL, 5)):
            try:
                os.killpg(self.proceso.pid, senal)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                self.proceso.wait(plazo)
                if senal == signal.SIGKILL:
                    break
            except subprocess.TimeoutExpired:
                continue


def sin_permiso(url: str) -> bool:
    """Google Analytics y Ads dicen en cada envío si hay permiso: G100 es «ni publicidad ni medición»."""
    return (parse_qs(urlsplit(url).query).get("gcs") or [""])[0] == "G100"


class _Apunta:
    """Va juntando lo que cuenta el navegador de cada petición."""

    def __init__(self):
        self.todas: list[Peticion] = []
        self.vivas: dict[str, Peticion] = {}
        self.adelantadas: set[str] = set()  # el aviso de que ha salido puede llegar antes que la petición
        self.pagina = ""           # la petición de la propia portada
        self.cargada = 0.0
        self.ultima = time.monotonic()

    def apunta(self, metodo: str, d: dict) -> None:
        quien = d.get("requestId", "")
        if metodo == "Network.requestWillBeSent":
            if (antes := self.vivas.get(quien)) and (r := d.get("redirectResponse")):
                if any(k.lower() == "non-authoritative-reason" for k in r.get("headers", {})):
                    self.todas.remove(antes)  # el propio navegador la ha pasado a https: esa no ha salido
                else:
                    antes.salio, antes.estado = True, r.get("status", 0)
            url = d["request"]["url"]
            if not url.startswith(("http://", "https://")) or len(self.todas) >= CORTADAS:
                self.vivas.pop(quien, None)
                return
            try:
                p = urlsplit(url)
                nueva = Peticion((p.hostname or "").lower(), p.path[:200] or "/", d.get("type", ""), sin_permiso=sin_permiso(url))
            except ValueError:
                return
            nueva.salio = quien in self.adelantadas
            self.adelantadas.discard(quien)
            self.vivas[quien] = nueva
            self.todas.append(nueva)
            self.ultima = time.monotonic()
        elif metodo == "Network.responseReceived" and quien not in self.vivas:
            # Una respuesta sin su petición: se perdió el aviso, pero la petición existió.
            url = d["response"].get("url", "")
            if url.startswith(("http://", "https://")):
                self.apunta("Network.requestWillBeSent", {"requestId": quien, "request": {"url": url}, "type": d.get("type", "")})
                self.apunta(metodo, d)
        elif metodo == "Network.webSocketCreated":
            p = urlsplit(d["url"])
            self.vivas[quien] = nueva = Peticion((p.hostname or "").lower(), p.path[:200] or "/", "WebSocket")
            self.todas.append(nueva)
        elif p := self.vivas.get(quien):
            if metodo == "Network.responseReceived":
                r = d["response"]
                p.estado = r.get("status", 0)
                p.salio |= not (r.get("fromDiskCache") or r.get("fromServiceWorker") or r.get("fromPrefetchCache"))
            elif metodo in ("Network.requestWillBeSentExtraInfo", "Network.webSocketHandshakeResponseReceived"):
                p.salio = True  # lo dice la capa de red: las cabeceras ya van por el cable
            elif metodo == "Network.loadingFailed" and not p.estado:
                p.fallo = d.get("blockedReason") or d.get("errorText", "")
        elif metodo == "Network.requestWillBeSentExtraInfo":
            self.adelantadas.add(quien)


def abrir(url: str, programa: str = "", minimo: float = MINIMO, tope: float = TOPE, extra: tuple[str, ...] = ()) -> Visita:
    """Entra una vez y se queda mirando. No toca nada de la página."""
    programa = programa or buscar_programa()
    if not programa:
        raise SinNavegador("no encuentro Chromium ni Chrome")
    if os.geteuid() == 0 and "--no-sandbox" not in extra:
        raise SinNavegador("Chromium no arranca como root: usa tu usuario de siempre")
    perfil = tempfile.mkdtemp(prefix="legatorius-")
    try:
        try:
            c = _Chromium(programa, perfil, extra)
        except OSError as exc:
            raise SinNavegador(f"no se ha podido arrancar ({exc.strerror})") from exc
        try:
            return _mira(c, url, minimo, tope)
        except (KeyError, ValueError, TypeError) as exc:
            raise SinNavegador(f"no entiendo lo que contesta ({type(exc).__name__})") from exc
        finally:
            c.cierra()
    finally:
        shutil.rmtree(perfil, ignore_errors=True)


def _prepara(c: _Chromium, sesion: str) -> None:
    c.manda("Network.enable", sesion)
    # Los marcos y los procesos en segundo plano van aparte: se paran al nacer hasta que se les escucha.
    c.manda("Target.setAutoAttach", sesion, autoAttach=True, waitForDebuggerOnStart=True, flatten=True)


def _mira(c: _Chromium, url: str, minimo: float, tope: float) -> Visita:
    v = Visita(navegador=c.pide("Browser.getVersion", plazo=25)["product"], fecha=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    c.manda("Browser.setDownloadBehavior", behavior="deny")
    pestana = c.pide("Target.createTarget", url="about:blank")["targetId"]
    s = c.pide("Target.attachToTarget", targetId=pestana, flatten=True)["sessionId"]
    # Hay que esperar cada respuesta: si se navega antes de que esté escuchando, se pierden las primeras peticiones.
    c.pide("Page.enable", s)
    c.pide("Network.enable", s)
    c.pide("Target.setAutoAttach", s, autoAttach=True, waitForDebuggerOnStart=True, flatten=True)
    a, empieza = _Apunta(), time.monotonic()
    r = c.pide("Page.navigate", s, plazo=tope, url=url)
    if r.get("errorText") and "ERR_ABORTED" not in r["errorText"]:
        raise SinNavegador(f"la web no carga en el navegador ({r['errorText']})")
    a.pagina = r.get("loaderId", "")
    fin = empieza + tope
    while (ahora := time.monotonic()) < fin:
        if a.cargada and ahora - a.cargada >= minimo and ahora - a.ultima >= 2:
            break
        m = c.oye(min(fin, ahora + 0.5))
        if m is None or "method" not in m:
            continue
        metodo, d, suya = m["method"], m.get("params", {}), m.get("sessionId", "")
        if metodo == "Target.attachedToTarget":
            _prepara(c, d["sessionId"])
            c.manda("Runtime.runIfWaitingForDebugger", d["sessionId"])
        elif metodo == "Page.loadEventFired" and suya == s:
            a.cargada = a.cargada or time.monotonic()
        elif metodo == "Page.javascriptDialogOpening":
            c.manda("Page.handleJavaScriptDialog", suya, accept=False)
        elif metodo == "Page.frameNavigated" and suya == s and not d["frame"].get("parentId"):
            v.url, a.pagina = d["frame"]["url"], d["frame"].get("loaderId", a.pagina)
        elif metodo.startswith("Network."):
            a.apunta(metodo, d)
    v.completa, v.peticiones = bool(a.cargada), a.todas
    v.estado = a.vivas[a.pagina].estado if a.pagina in a.vivas else 0
    hoy = time.time()
    for g in c.pide("Storage.getCookies").get("cookies", []):
        v.galletas.append((g["domain"].lstrip("."), g["name"][:80], 0 if g.get("session") else max(0, round((g.get("expires", 0) - hoy) / 86400))))
    return v
