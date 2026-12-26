"""Saca de una página los enlaces y los correos que cualquiera puede ver."""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

from .securitytxt import CORREO

ARROBA = re.compile(r"\s*[\[({<]\s*(?:at|arroba|arrova|@)\s*[\])}>]\s*|\s+arroba\s+", re.I)
PUNTO = re.compile(r"\s*[\[({<]\s*(?:dot|punto|punt|\.)\s*[\])}>]\s*", re.I)
FICHERO = re.compile(r"\.(png|jpe?g|gif|svg|webp|avif|css|js|ico|pdf|woff2?)$", re.I)
BLOQUES = {"p", "div", "li", "td", "th", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "br",
           "dt", "dd", "address", "footer", "header", "ul", "ol", "table", "form"}


def llano(texto: str) -> str:
    """Minúsculas, sin tildes y con un solo espacio: para comparar nombres."""
    sin = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", sin.lower()).strip()


@dataclass
class Correo:
    valor: str
    contexto: str


@dataclass
class Pagina:
    url: str
    titulo: str = ""
    texto: str = ""
    enlaces: list[tuple[str, str]] = field(default_factory=list)
    correos: list[Correo] = field(default_factory=list)
    formulario: bool = False


class _Lector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes: list[str] = []
        self.titulo: list[str] = []
        self.enlaces: list[tuple[str, str]] = []
        self.scripts: list[str] = []
        self.base = ""
        self.campos = 0
        self.formulario = False
        self._pila: list[str] = []
        self._enlace: tuple[str, list[str]] | None = None

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag in ("script", "style", "noscript", "template", "title", "svg"):
            self._pila.append(tag)
        if tag == "base" and a.get("href"):
            self.base = a["href"]
        if tag == "meta" and a.get("property", a.get("name", "")).lower() in ("og:site_name", "og:title", "application-name"):
            self.titulo.append(" " + a.get("content", ""))
        if tag in BLOQUES:
            self.partes.append("\n")
        if tag == "form":
            self.campos = 0
        if tag == "textarea":
            self.formulario = True
        if tag == "img" and a.get("alt"):
            self.partes.append(f" {a['alt']} ")
            if self._enlace:
                self._enlace[1].append(a["alt"])
        if a.get("data-cfemail"):
            self.partes.append(f" {_cloudflare(a['data-cfemail'])} ")
        if tag == "a":
            href = a.get("href", "").strip()
            self._cerrar_enlace()
            self._enlace = (href, [a.get("title", ""), a.get("aria-label", "")])
            if href.lower().startswith("mailto:"):
                self.partes.append(f" {unquote(href[7:].split('?')[0])} ")
            elif "/cdn-cgi/l/email-protection#" in href:
                self.partes.append(f" {_cloudflare(href.split('#', 1)[1])} ")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self._pila and self._pila[-1] == tag:
            self._pila.pop()

    def handle_endtag(self, tag):
        if tag in self._pila:
            while self._pila and self._pila.pop() != tag:
                pass
        if tag == "a":
            self._cerrar_enlace()
        if tag in BLOQUES:
            self.partes.append("\n")

    def _cerrar_enlace(self):
        if self._enlace:
            href, textos = self._enlace
            self.enlaces.append((href, " ".join(" ".join(textos).split())[:200]))
            self._enlace = None

    def handle_data(self, data):
        dentro = self._pila[-1] if self._pila else ""
        if dentro == "title":
            self.titulo.append(data)
        elif dentro == "script":
            self.scripts.append(data)
            self.partes.append(f" {_joomla(data)} ")
        elif not dentro:
            self.partes.append(data)
            if self._enlace:
                self._enlace[1].append(data)


def _cloudflare(cifrado: str) -> str:
    try:
        datos = bytes.fromhex(re.sub(r"[^0-9a-fA-F].*", "", cifrado))
        return bytes(b ^ datos[0] for b in datos[1:]).decode("utf-8")
    except (ValueError, IndexError, UnicodeDecodeError):
        return ""


def _joomla(script: str) -> str:
    """Joomla parte el correo en trozos dentro de un script: `addy = 'inf&#111;' + '&#64;'; …`."""
    correos = []
    for nombre in dict.fromkeys(re.findall(r"var\s+(addy\w*)\s*=", script)):
        if nombre.startswith("addy_text"):
            continue
        trozos = []
        for valor in re.findall(rf"\b{re.escape(nombre)}\s*=((?:[^;']|'[^']*')*);", script):
            trozos += re.findall(r"'([^']*)'", valor)
        correos.append(html.unescape("".join(trozos)).strip())
    return " ".join(correos)


def leer_pagina(contenido: str, url: str) -> Pagina:
    lector = _Lector()
    try:
        lector.feed(contenido)
        lector.close()
        lector._cerrar_enlace()
    except (AssertionError, ValueError):
        pass
    base = urljoin(url, lector.base) if lector.base else url
    pagina = Pagina(url=url, titulo=" ".join("".join(lector.titulo).split())[:300], formulario=lector.formulario)
    for href, texto in lector.enlaces:
        if not href or href.startswith("#") or href.lower().startswith(("javascript:", "mailto:", "tel:", "data:")):
            continue
        try:
            destino = urljoin(base, href)
            if urlsplit(destino).scheme in ("http", "https"):
                pagina.enlaces.append((destino.split("#")[0], texto))
        except ValueError:
            continue

    texto = PUNTO.sub(".", ARROBA.sub("@", "".join(lector.partes)))
    texto = re.sub(r"[ \t\r\f\v\u00a0\u200b]+", " ", texto)
    pagina.texto = re.sub(r"\s*\n\s*", "\n", texto).strip()
    vistos = set()
    for m in CORREO.finditer(pagina.texto):
        valor = m.group(0).strip(".-'").lower()
        if valor in vistos or FICHERO.search(valor) or not CORREO.fullmatch(valor):
            continue
        vistos.add(valor)
        contexto = pagina.texto[max(0, m.start() - 220):m.end() + 60]
        pagina.correos.append(Correo(valor, " ".join(contexto.split())))
    return pagina
