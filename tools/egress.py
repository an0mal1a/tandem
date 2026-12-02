"""Proxy de salida del navegador del escaneo: solo deja abrir conexiones a direcciones públicas.

El navegador carga la portada como cualquier visitante, con su propia red (en paralelo, HTTP/2,
caché): estilos, scripts, fuentes e imágenes. Todas sus conexiones pasan por aquí, también las
redirecciones, los iframes y los websockets, que el enrutado de Playwright no vuelve a filtrar. Cada
nombre se resuelve aquí y la conexión solo se abre si todas sus direcciones son públicas (nada de la
red local, del propio servidor ni de los contenedores vecinos). Se conecta a la IP ya comprobada, así
que un cambio de DNS a mitad de la carga no cuela.

No lee ni guarda lo que pasa: en HTTPS solo ve el nombre y el puerto (túnel CONNECT).

    with EgressProxy() as proxy:
        browser = playwright.chromium.launch(proxy=proxy.playwright())
"""
from __future__ import annotations

import ipaddress
import select
import socket
import socketserver
import threading
from urllib.parse import urlsplit

HEAD_LIMIT = 65536
CONNECT_TIMEOUT = 10
IDLE_TIMEOUT = 60
REFUSED = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
BAD_GATEWAY = b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
HOP_HEADERS = {b"proxy-connection", b"proxy-authorization", b"connection", b"keep-alive"}


def _public_ip(raw: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw.split("%", 1)[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def public_addresses(host: str, port: int) -> list[tuple]:
    """Direcciones a las que conectar, o [] si alguna no es pública (o el nombre no resuelve)."""
    if not host or not 0 < port < 65536:
        return []
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError, ValueError):
        return []
    found = []
    for family, kind, proto, _, address in infos:
        if not _public_ip(address[0]):
            return []
        found.append((family, kind, proto, address))
    return found


def _read_head(sock: socket.socket) -> tuple[bytes, bytes] | None:
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(8192)
        if not chunk or len(data) + len(chunk) > HEAD_LIMIT:
            return None
        data += chunk
    head, _, rest = data.partition(b"\r\n\r\n")
    return head, rest


def _pipe(left: socket.socket, right: socket.socket) -> None:
    sockets = [left, right]
    while True:
        readable, _, broken = select.select(sockets, [], sockets, IDLE_TIMEOUT)
        if broken or not readable:
            return
        for sock in readable:
            data = sock.recv(65536)
            if not data:
                return
            (right if sock is left else left).sendall(data)


class _Handler(socketserver.BaseRequestHandler):
    server: _Server

    def handle(self) -> None:
        client = self.request
        client.settimeout(IDLE_TIMEOUT)
        upstream = None
        try:
            read = _read_head(client)
            if read is None:
                return
            head, rest = read
            lines = head.split(b"\r\n")
            parts = lines[0].decode("latin-1").split()
            if len(parts) != 3:
                return
            method, target, version = parts
            if method == "CONNECT":
                host, _, port = target.rpartition(":")
                host, port = host.strip("[]"), int(port) if port.isdigit() else 0
            else:
                url = urlsplit(target)
                if url.scheme != "http" or not url.hostname:
                    client.sendall(REFUSED)
                    return
                host, port = url.hostname, url.port or 80
            upstream = self.server.open(host, port)
            if upstream is None:
                client.sendall(REFUSED)
                return
            if method == "CONNECT":
                client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                if rest:
                    upstream.sendall(rest)
            else:
                path = url.path or "/"
                if url.query:
                    path += "?" + url.query
                headers = [line for line in lines[1:] if line.split(b":", 1)[0].strip().lower() not in HOP_HEADERS]
                upstream.sendall(b"\r\n".join([f"{method} {path} {version}".encode("latin-1"), *headers,
                                               b"Connection: close", b"", b""]) + rest)
            _pipe(client, upstream)
        except (OSError, ValueError):
            pass
        finally:
            if upstream is not None:
                upstream.close()


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.refused: list[str] = []
        self.lock = threading.Lock()

    def open(self, host: str, port: int) -> socket.socket | None:
        addresses = public_addresses(host, port)
        if not addresses:
            with self.lock:
                if len(self.refused) < 200:
                    self.refused.append(f"{host}:{port}")
            return None
        for family, kind, proto, address in addresses:
            sock = socket.socket(family, kind, proto)
            sock.settimeout(CONNECT_TIMEOUT)
            try:
                sock.connect(address)
            except OSError:
                sock.close()
                continue
            sock.settimeout(IDLE_TIMEOUT)
            return sock
        return None


class EgressProxy:
    """Proxy local (127.0.0.1, puerto libre) que vive mientras dure el `with`."""

    def __init__(self) -> None:
        self.server = _Server()
        self.thread = threading.Thread(target=self.server.serve_forever, name="egress-proxy", daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    @property
    def refused(self) -> list[str]:
        """Destinos que no se dejaron abrir (host:puerto), para el registro."""
        with self.server.lock:
            return list(self.server.refused)

    def playwright(self) -> dict:
        # «<-loopback>» quita la excepción por defecto de Chromium: localhost también pasa por aquí.
        return {"server": self.url, "bypass": "<-loopback>"}

    def __enter__(self) -> EgressProxy:
        self.thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        if self.thread.is_alive():
            self.server.shutdown()
        self.server.server_close()
