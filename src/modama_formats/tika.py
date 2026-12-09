"""Metadata and text from an Apache Tika server, for the types Tika reads better than we do.

Tika runs as a server of its own (`apache/tika`, `/rmeta/text`), so that its parsers
never run in this process. Named by MODAMA_FORMATS_TIKA_URL; without it, nothing is
asked and the records are as without Tika. A server that cannot be reached is reported
once and the rest goes on without it; a file Tika fails on, or answers too slowly or
too long for, gets an error of its own.

Files are opened as every read of a file's content is (files.regular): never through a
symlink, never a FIFO or device, so that what goes to Tika is the file the walk saw.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from . import files
from .extraction import MAX_ITEMS, MAX_STRING

log = logging.getLogger("modama_formats")

# The types Tika read as well as or better than our own extractors in the comparison
# of 2026-12-09 (modama: docs/search/requirements.md, 2.2): office documents and PDF
TYPES = (
    "application/pdf",
    "application/msword",
    "application/vnd.ms-excel",
    "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.",
    "application/vnd.ms-word.",
    "application/vnd.ms-excel.",
    "application/vnd.ms-powerpoint.",
    "application/vnd.oasis.opendocument.",
)
MAX_SIZE = 100 << 20  # bytes of a file sent; larger files are not sent
MAX_ANSWER = 32 << 20  # bytes of Tika's answer read; a longer one is an error
MAX_TEXT = 200_000  # characters of the text kept
TIMEOUT = 120.0  # seconds per file, for sending it and reading the answer
CONNECT_TIMEOUT = 10.0  # seconds to reach the server
WORKERS = 4  # files sent at once
CHUNK = 1 << 16


def wanted(mime: str) -> bool:
    return any(mime == t or (t.endswith(".") and mime.startswith(t)) for t in TYPES)


@dataclass
class Answer:
    """What Tika said about one file: its type, its own metadata keys, its text, or why not."""

    type: str = ""
    metadata: dict = field(default_factory=dict)
    text: str = ""
    parts: int = 0
    error: str = ""

    def as_record(self) -> dict:
        out: dict = {}
        if self.type:
            out["type"] = self.type
        if self.metadata:
            out["metadata"] = self.metadata
        if self.text:
            out["text"] = self.text
        if self.parts > 1:
            out["embedded"] = self.parts - 1
        if self.error:
            out["error"] = self.error
        return out


def _cut(value):
    """A metadata value within the extraction's limits: strings cut, lists shortened, anything else as text."""
    if isinstance(value, str):
        return value if len(value) <= MAX_STRING else value[:MAX_STRING] + "…"
    if isinstance(value, list):
        return [_cut(v) for v in value[:MAX_ITEMS]]
    if isinstance(value, bool | int | float) or value is None:
        return value
    return _cut(json.dumps(value, ensure_ascii=False))


def answer_from(parts) -> Answer:
    """Tika's `/rmeta` answer for one file: a list whose first object is the file itself, the rest its embedded files.

    Anything else is an error of the answer, never an exception.
    """
    if not isinstance(parts, list) or not parts or not isinstance(parts[0], dict):
        return Answer(error="Tika's answer is not a list of objects")
    top = parts[0]
    metadata = {
        str(k): _cut(v)
        for k, v in list(top.items())[:MAX_ITEMS]
        if not str(k).startswith(("tk:", "X-TIKA:", "Content-Length"))
        and k != "Content-Type"
    }
    errors = [
        str(v)
        for k, v in top.items()
        if str(k).startswith(("tk:EXCEPTION", "X-TIKA:EXCEPTION"))
    ]
    text = top.get("tk:content", top.get("X-TIKA:content", ""))
    text = text.strip() if isinstance(text, str) else ""
    first_line = (errors[0].splitlines() or [""])[0] if errors else ""
    kind = top.get("Content-Type", "")
    return Answer(
        type=kind if isinstance(kind, str) else "",
        metadata=metadata,
        text=text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "…",
        parts=len(parts),
        error=first_line[:MAX_STRING] if errors else "",
    )


class _Unreachable(Exception):
    """The server, not the file: stop asking it."""


class Server:
    """A Tika server at a URL such as http://127.0.0.1:9998."""

    def __init__(self, url: str):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"MODAMA_FORMATS_TIKA_URL is not an http(s) URL: {url!r}")
        self.url = url
        self.scheme = parts.scheme
        self.host = parts.hostname
        self.port = parts.port
        self.base = parts.path.rstrip("/")
        self.down = ""  # why the server could not be reached, once it could not

    def _connect(self) -> http.client.HTTPConnection:
        cls = (
            http.client.HTTPSConnection
            if self.scheme == "https"
            else http.client.HTTPConnection
        )
        conn = cls(self.host, self.port, timeout=CONNECT_TIMEOUT)
        try:
            conn.connect()
        except (OSError, ssl.SSLError) as e:  # refused, no route, no such name, TLS
            conn.close()
            raise _Unreachable(f"{type(e).__name__}: {e}") from None
        return conn

    def ask(self, path: str) -> Answer:
        """Send one file to `/rmeta/text`. Never raises: any failure is in the answer's error."""
        if self.down:
            return Answer(error=f"Tika not reached: {self.down}")
        try:
            fd = files.regular(path)
        except (OSError, files.NotRegular) as e:
            return Answer(error=f"not sent to Tika: {e}")
        try:
            with os.fdopen(fd, "rb") as f:
                size = os.fstat(f.fileno()).st_size
                if size > MAX_SIZE:
                    return Answer(
                        error=f"not sent to Tika: {size} bytes, over {MAX_SIZE}"
                    )
                return self._send(f, size)
        except _Unreachable as e:
            self.down = str(e)
            log.warning("Tika at %s not reached: %s", self.url, self.down)
            return Answer(error=f"Tika not reached: {self.down}")
        except Exception as e:  # noqa: BLE001 (this one file failed; the run goes on)
            return Answer(error=f"Tika failed on this file: {type(e).__name__}: {e}")

    def _send(self, f, size: int) -> Answer:
        deadline = time.monotonic() + TIMEOUT
        conn = self._connect()
        # Our own reference: http.client lets go of conn.sock once the response
        # says the connection will close, while the answer is still being read
        sock = conn.sock
        try:
            sock.settimeout(_remaining(deadline))
            conn.putrequest("PUT", self.base + "/rmeta/text")
            conn.putheader("Accept", "application/json")
            conn.putheader("Content-Length", str(size))
            conn.endheaders()
            left = size
            while left > 0:  # exactly the size announced, even if the file grows
                chunk = f.read(min(CHUNK, left))
                if not chunk:
                    return Answer(error="the file shrank while it was sent to Tika")
                sock.settimeout(_remaining(deadline))
                sock.sendall(chunk)
                left -= len(chunk)
            sock.settimeout(_remaining(deadline))
            response = conn.getresponse()
            body = bytearray()
            # The response closes the socket once it has read the whole answer
            while not response.isclosed():
                # read1: what has arrived, so that a server sending a byte at a
                # time still meets the deadline
                sock.settimeout(_remaining(deadline))
                chunk = response.read1(CHUNK)
                if not chunk:
                    break
                body += chunk
                if len(body) > MAX_ANSWER:
                    return Answer(error=f"Tika's answer is over {MAX_ANSWER} bytes")
        except socket.timeout:
            return Answer(error=f"Tika took longer than {TIMEOUT:g} s")
        finally:
            conn.close()
        if response.status != 200:
            return Answer(error=f"Tika answered {response.status} {response.reason}")
        try:
            parsed = json.loads(body)
        except (ValueError, RecursionError) as e:
            return Answer(error=f"Tika's answer cannot be read: {type(e).__name__}")
        return answer_from(parsed)


def _remaining(deadline: float) -> float:
    """Seconds left until the deadline; raises socket.timeout when there are none."""
    left = deadline - time.monotonic()
    if left <= 0:
        raise socket.timeout
    return left


def from_environment() -> Server | None:
    url = os.environ.get("MODAMA_FORMATS_TIKA_URL", "").strip()
    return Server(url) if url else None


def ask_all(server: Server, paths: dict[str, str]) -> dict[str, Answer]:
    """Answers by key for files given as {key: absolute path}, several at once."""
    with ThreadPoolExecutor(WORKERS) as pool:
        answers = pool.map(server.ask, paths.values())
        return dict(zip(paths, answers, strict=True))
