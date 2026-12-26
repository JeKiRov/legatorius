"""Una internet de mentira: un diccionario de URL a respuesta."""
from __future__ import annotations

from urllib.parse import urljoin

from legatorius.red import Cliente, ErrorRed, Respuesta


class ClienteFalso(Cliente):
    def __init__(self, webs: dict, sin_tls: set | None = None):
        super().__init__(espera=0)
        self.webs, self.sin_tls, self.pedidas = webs, sin_tls or set(), []

    def leer(self, url: str) -> Respuesta:
        for _ in range(6):
            self.pedidas.append(url)
            host = url.split("/")[2]
            if not any(u.split("/")[2] == host for u in self.webs):
                raise ErrorRed("El dominio no existe o no responde", "dns")
            valor = self.webs.get(url, self.webs.get(url.rstrip("/"), self.webs.get(url + "/", 404)))
            if isinstance(valor, ErrorRed):
                raise valor
            if isinstance(valor, int):
                return Respuesta(url, valor, b"<html><body>Error</body></html>", "text/html")
            if valor.startswith("-> "):
                url = urljoin(url, valor[3:])
                continue
            tipo = "text/plain" if url.endswith(".txt") and not valor.lstrip().startswith("<") else "text/html"
            return Respuesta(url, 200, valor.encode(), tipo, "utf-8", "malo" if host in self.sin_tls else "")
        raise ErrorRed("Demasiadas redirecciones", "saltos")
