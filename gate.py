#!/usr/bin/env python3
"""The gate: Claudia's one way out, and the only holder of the token.

It runs as a user of its own (claudia-gate.service), so nothing Claudia
runs can read the token. On a unix socket it takes two kinds of request:

- POST /v1/messages: sent on to api.anthropic.com with the token put in.
- CONNECT host:443: a tunnel to a public address, never to this server
  or a private network. Her web pages, curl and git go this way.

Anything else gets 403. It logs what it lets through, never a header.

  gate.py serve SOCKET [GROUP]   the gate; the token comes in
                                 CLAUDE_CODE_OAUTH_TOKEN
  gate.py bridge SOCKET PORT     in her sandbox: 127.0.0.1:PORT to the
                                 gate; returns once the port is open
"""

from __future__ import annotations

import asyncio
import grp
import ipaddress
import os
import re
import socket
import ssl
import sys

HOST = "api.anthropic.com"
API = (HOST, 443)  # tests point it at a fake server
TLS: ssl.SSLContext | None = ssl.create_default_context()
OWN = {ipaddress.ip_address("128.199.49.139")}  # this server
PORT = 443
TARGET = re.compile(r"/v1/messages(/count_tokens)?(\?[A-Za-z0-9=&_.-]*)?\Z")
FIELD = re.compile(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+:[\t\x20-\x7e\x80-\xff]*\Z")
DROP = {
    b"authorization",
    b"x-api-key",
    b"host",
    b"connection",
    b"keep-alive",
    b"proxy-authorization",
    b"proxy-connection",
    b"upgrade",
}
LIMIT = 64 * 1024
TOKEN = b""


def log(text: str) -> None:
    print(text, flush=True)


def public(addr: str) -> bool:
    ip = ipaddress.ip_address(addr.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and ip not in OWN


async def pipe(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await r.read(65536)
            if not data:
                return
            w.write(data)
            await w.drain()
    except (ConnectionError, OSError):
        return


async def join(r1, w1, r2, w2) -> None:  # type: ignore[no-untyped-def]
    """Pipe both ways until one side ends, then close both."""
    tasks = [asyncio.ensure_future(pipe(r1, w2)), asyncio.ensure_future(pipe(r2, w1))]
    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for t in tasks:
        t.cancel()
    for w in (w1, w2):
        w.close()


async def deny(w: asyncio.StreamWriter, status: str) -> None:
    w.write(
        f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode()
    )
    try:
        await w.drain()
    except ConnectionError:
        pass
    w.close()


async def forward(method: bytes, target: str, fields: list[bytes], r, w) -> None:  # type: ignore[no-untyped-def]
    try:
        ur, uw = await asyncio.wait_for(
            asyncio.open_connection(
                *API, ssl=TLS, server_hostname=HOST if TLS else None
            ),
            30,
        )
    except (OSError, asyncio.TimeoutError):
        return await deny(w, "502 Bad Gateway")
    # The token goes right after the request line, before any of her fields.
    head = [
        method + b" " + target.encode() + b" HTTP/1.1",
        b"Host: " + HOST.encode(),
        b"Authorization: Bearer " + TOKEN,
        b"Connection: close",
    ]
    head += [f for f in fields if f.split(b":", 1)[0].strip().lower() not in DROP]
    uw.write(b"\r\n".join(head) + b"\r\n\r\n")
    log(f"{method.decode()} {target}")
    await join(r, w, ur, uw)


async def tunnel(target: str, r, w) -> None:  # type: ignore[no-untyped-def]
    host, _, port = target.rpartition(":")
    host = host.strip("[]")
    if not host or port != str(PORT):
        log(f"refused CONNECT {target[:200]}")
        return await deny(w, "403 Forbidden")
    try:
        found = await asyncio.get_event_loop().getaddrinfo(
            host, PORT, type=socket.SOCK_STREAM
        )
    except (OSError, UnicodeError):
        return await deny(w, "502 Bad Gateway")
    # Connect to the address checked here, so a second DNS answer cannot differ.
    addrs = [str(a[4][0]) for a in found if public(str(a[4][0]))]
    if not addrs:
        log(f"refused CONNECT {target[:200]}")
        return await deny(w, "403 Forbidden")
    try:
        ur, uw = await asyncio.wait_for(asyncio.open_connection(addrs[0], PORT), 30)
    except (OSError, asyncio.TimeoutError):
        return await deny(w, "502 Bad Gateway")
    w.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
    log(f"CONNECT {host}")
    await join(r, w, ur, uw)


async def handle(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
    try:
        raw = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 30)
    except (
        asyncio.IncompleteReadError,
        asyncio.LimitOverrunError,
        asyncio.TimeoutError,
        ConnectionError,
    ):
        w.close()
        return
    lines = raw[:-4].split(b"\r\n")
    first = lines[0].split(b" ")
    if (
        len(first) != 3
        or first[2] not in (b"HTTP/1.1", b"HTTP/1.0")
        or not all(FIELD.match(f) for f in lines[1:])
    ):
        return await deny(w, "400 Bad Request")
    method, target = first[0], first[1].decode("ascii", "replace")
    if method == b"CONNECT":
        await tunnel(target, r, w)
    elif method == b"POST" and TARGET.match(target):
        await forward(method, target, lines[1:], r, w)
    else:
        log(f"refused {method.decode('ascii', 'replace')} {target[:200]}")
        await deny(w, "403 Forbidden")


def serve(path: str, group: str | None) -> None:
    global TOKEN
    token = os.environ.pop("CLAUDE_CODE_OAUTH_TOKEN", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,}", token):
        sys.exit("gate: no token in CLAUDE_CODE_OAUTH_TOKEN")
    TOKEN = token.encode()

    async def main() -> None:
        if os.path.exists(path):
            os.unlink(path)
        server = await asyncio.start_unix_server(handle, path, limit=LIMIT)
        if group:
            os.chown(path, -1, grp.getgrnam(group).gr_gid)
        os.chmod(path, 0o660)
        ready = os.environ.get("NOTIFY_SOCKET")  # tell systemd the socket is there
        if ready:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as n:
                n.sendto(b"READY=1", "\0" + ready[1:] if ready[0] == "@" else ready)
        async with server:
            await server.serve_forever()

    asyncio.run(main())


def bridge(path: str, port: int) -> None:
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", port))
    s.listen(64)
    if os.fork():
        return  # the port is open; the child serves it

    async def through(r, w) -> None:  # type: ignore[no-untyped-def]
        try:
            ur, uw = await asyncio.open_unix_connection(path)
        except OSError:
            w.close()
            return
        await join(r, w, ur, uw)

    async def main() -> None:
        server = await asyncio.start_server(through, sock=s)
        async with server:
            await server.serve_forever()

    asyncio.run(main())


if __name__ == "__main__":
    if len(sys.argv) in (3, 4) and sys.argv[1] == "serve":
        serve(sys.argv[2], sys.argv[3] if len(sys.argv) == 4 else None)
    elif len(sys.argv) == 4 and sys.argv[1] == "bridge":
        bridge(sys.argv[2], int(sys.argv[3]))
    else:
        sys.exit(__doc__)
