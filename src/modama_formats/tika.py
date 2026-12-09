"""Metadata and text from an Apache Tika server, for the types Tika reads better than we do.

Tika runs as a server of its own (`apache/tika`, `/rmeta/text`), so that its parsers
never run in this process. Named by MODAMA_FORMATS_TIKA_URL; without it, nothing is
asked and the records are as without Tika. A server that does not answer is reported
once and the rest goes on without it.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.parse import urlsplit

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
MAX_SIZE = 100 << 20  # bytes sent per file; larger files are not sent
TIMEOUT = 120.0  # seconds per file
WORKERS = 4  # files sent at once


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


def answer_from(parts: list[dict]) -> Answer:
    """Tika's `/rmeta` answer for one file: the first part is the file itself, the rest are embedded files."""
    top = parts[0] if parts else {}
    metadata = {
        k: v
        for k, v in top.items()
        if not k.startswith(("tk:", "X-TIKA:", "Content-Length"))
        and k != "Content-Type"
    }
    errors = [
        str(v)
        for k, v in top.items()
        if k.startswith(("tk:EXCEPTION", "X-TIKA:EXCEPTION"))
    ]
    text = top.get("tk:content", top.get("X-TIKA:content", "")) or ""
    return Answer(
        type=top.get("Content-Type", ""),
        metadata=metadata,
        text=text.strip(),
        parts=len(parts),
        error=errors[0].splitlines()[0] if errors else "",
    )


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
        self.down = ""  # why the server did not answer, once it did not

    def _connection(self):
        cls = (
            http.client.HTTPSConnection
            if self.scheme == "https"
            else http.client.HTTPConnection
        )
        return cls(self.host, self.port, timeout=TIMEOUT)

    def ask(self, path: str) -> Answer:
        """Send one file to `/rmeta/text`; any failure is in the answer's error."""
        if self.down:
            return Answer(error=f"Tika not reached: {self.down}")
        try:
            size = os.path.getsize(path)
            if size > MAX_SIZE:
                return Answer(error=f"not sent to Tika: {size} bytes, over {MAX_SIZE}")
            conn = self._connection()
            try:
                with open(path, "rb") as f:
                    conn.request(
                        "PUT",
                        self.base + "/rmeta/text",
                        body=f,
                        headers={
                            "Accept": "application/json",
                            "Content-Length": str(size),
                        },
                    )
                    response = conn.getresponse()
                    body = response.read()
            finally:
                conn.close()
        except (ConnectionError, TimeoutError, http.client.HTTPException) as e:
            # The server, not the file: stop asking
            self.down = f"{type(e).__name__}: {e}"
            log.warning("Tika at %s not reached: %s", self.url, self.down)
            return Answer(error=f"Tika not reached: {self.down}")
        except OSError as e:
            return Answer(error=f"cannot read the file: {e.strerror or e}")
        if response.status != 200:
            return Answer(error=f"Tika answered {response.status} {response.reason}")
        try:
            return answer_from(json.loads(body))
        except (ValueError, TypeError, AttributeError) as e:
            return Answer(error=f"Tika's answer cannot be read: {e}")


def from_environment() -> Server | None:
    url = os.environ.get("MODAMA_FORMATS_TIKA_URL", "").strip()
    return Server(url) if url else None


def ask_all(server: Server, files: dict[str, str]) -> dict[str, Answer]:
    """Answers by key for files given as {key: absolute path}, several at once."""
    with ThreadPoolExecutor(WORKERS) as pool:
        answers = pool.map(server.ask, files.values())
        return dict(zip(files, answers, strict=True))
