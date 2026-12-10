"""Tests for the gate: python -m pytest test_gate.py"""

from __future__ import annotations

import asyncio
from pathlib import Path

import gate

SECRET = b"sk-ant-oat01-test-secret"


async def ask(sock: str, request: bytes) -> bytes:
    r, w = await asyncio.open_unix_connection(sock)
    w.write(request)
    await w.drain()
    answer = await asyncio.wait_for(r.read(), 5)
    w.close()
    return answer


def run(tmp_path: Path, requests: list[bytes]) -> tuple[list[bytes], list[bytes]]:
    """Send each request through the gate to a fake API; return the
    answers and what the fake API got."""
    got: list[bytes] = []

    async def api(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        head = await r.readuntil(b"\r\n\r\n")
        size = int(head.lower().split(b"content-length: ")[1].split(b"\r\n")[0])
        got.append(head + await r.readexactly(size))
        w.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
        await w.drain()
        w.close()

    async def main() -> list[bytes]:
        fake = await asyncio.start_server(api, "127.0.0.1", 0)
        gate.API = fake.sockets[0].getsockname()[:2]
        gate.TLS = None
        gate.TOKEN = SECRET
        sock = str(tmp_path / "gate.sock")
        server = await asyncio.start_unix_server(gate.handle, sock, limit=gate.LIMIT)
        answers = [await ask(sock, q) for q in requests]
        server.close()
        fake.close()
        return answers

    return asyncio.run(main()), got


def test_token_goes_in(tmp_path: Path) -> None:
    q = (
        b"POST /v1/messages?beta=true HTTP/1.1\r\nHost: 127.0.0.1:8787\r\n"
        b"Authorization: Bearer gate\r\nX-Api-Key: guess\r\n"
        b"anthropic-beta: oauth-2025-04-20\r\nContent-Length: 5\r\n\r\nhello"
    )
    answers, got = run(tmp_path, [q])
    assert answers[0].startswith(b"HTTP/1.1 200 OK") and answers[0].endswith(b"ok")
    head, body = got[0].split(b"\r\n\r\n")
    lines = head.split(b"\r\n")
    assert lines[:4] == [
        b"POST /v1/messages?beta=true HTTP/1.1",
        b"Host: api.anthropic.com",
        b"Authorization: Bearer " + SECRET,
        b"Connection: close",
    ]
    assert b"Bearer gate" not in head and b"guess" not in head and b"8787" not in head
    assert b"anthropic-beta: oauth-2025-04-20" in lines and body == b"hello"
    assert SECRET not in answers[0]


def test_refused(tmp_path: Path) -> None:
    bad = [
        b"CONNECT 127.0.0.1:8384 HTTP/1.1\r\n\r\n",  # Syncthing on this server
        b"CONNECT localhost:443 HTTP/1.1\r\n\r\n",
        b"CONNECT 128.199.49.139:443 HTTP/1.1\r\n\r\n",  # this server
        b"CONNECT 169.254.169.254:443 HTTP/1.1\r\n\r\n",  # the cloud's metadata
        b"CONNECT [::ffff:127.0.0.1]:443 HTTP/1.1\r\n\r\n",
        b"CONNECT example.com:25 HTTP/1.1\r\n\r\n",  # only port 443
        b"GET http://example.com/ HTTP/1.1\r\nHost: example.com\r\n\r\n",
        b"POST /api/oauth/claude_cli/create_api_key HTTP/1.1\r\n\r\n",
        b"GET /v1/messages HTTP/1.1\r\n\r\n",
        b"POST /v1/files HTTP/1.1\r\n\r\n",
        b"POST /v1/messages/../files HTTP/1.1\r\n\r\n",
    ]
    answers, got = run(tmp_path, bad)
    firsts = {a.split(b"\r\n")[0] for a in answers}
    assert len(answers) == len(bad) and firsts == {b"HTTP/1.1 403 Forbidden"}
    assert got == []


def test_a_field_cannot_hide_a_line_break(tmp_path: Path) -> None:
    q = b"POST /v1/messages HTTP/1.1\r\nX: a\nContent-Length: 0\r\n\r\n"
    answers, got = run(tmp_path, [q])
    assert answers[0].startswith(b"HTTP/1.1 400") and got == []


def test_public() -> None:
    assert gate.public("1.1.1.1") and gate.public("2606:4700::1111")
    for a in [
        "127.0.0.1",
        "10.1.2.3",
        "100.64.0.1",
        "169.254.169.254",
        "::1",
        "::ffff:10.0.0.1",
        "128.199.49.139",
    ]:
        assert not gate.public(a), a
