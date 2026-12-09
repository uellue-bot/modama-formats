"""Asking a Tika server (tika.py), against a stand-in server in this process; one test against a real Tika if MODAMA_FORMATS_TIKA_TEST_URL names one."""

import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import modama_formats_common
import pytest
from modama_formats import tika

PDF = (
    Path(modama_formats_common.__file__).parent
    / "office/tests/fixtures/pdf_info/testPDF.pdf"
)

ANSWER = [
    {
        "Content-Type": "application/pdf",
        "Content-Length": "34824",
        "dc:title": "Apache Tika - Apache Tika",
        "pdf:PDFVersion": "1.3",
        "tk:content": "\n\nApache Tika – a content analysis toolkit\n",
        "tk:parsed-by": ["org.apache.tika.parser.DefaultParser"],
    },
    {"Content-Type": "image/png", "tk:embedded-depth": "1"},
]


class StandIn(BaseHTTPRequestHandler):
    """Answers PUT /rmeta/text as Tika does, with the answer and status set on the server."""

    def do_PUT(self):
        length = int(self.headers["Content-Length"])
        self.server.received.append((self.path, self.rfile.read(length)))
        body = self.server.raw or json.dumps(self.server.answer).encode()
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.server.trickle:  # one byte at a time, each within any socket timeout
            for i in range(len(body)):
                self.wfile.write(body[i : i + 1])
                self.wfile.flush()
                time.sleep(self.server.trickle)
        else:
            self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def standin():
    server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
    server.answer, server.status, server.received = ANSWER, 200, []
    server.raw, server.trickle = b"", 0.0
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def url(server) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_which_types_go_to_tika():
    assert tika.wanted("application/pdf")
    assert tika.wanted(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert tika.wanted("application/vnd.oasis.opendocument.spreadsheet")
    assert tika.wanted("application/vnd.ms-excel")
    assert not tika.wanted("application/x-hdf5")
    assert not tika.wanted("image/tiff")
    assert not tika.wanted(
        "application/vnd.ms"
    )  # a prefix rule matches only below its dot


def test_an_answer_keeps_the_files_own_keys_and_text(standin, tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF-1.3 stand-in")
    answer = tika.Server(url(standin)).ask(str(f))
    assert standin.received == [("/rmeta/text", b"%PDF-1.3 stand-in")]
    assert answer.as_record() == {
        "type": "application/pdf",
        "metadata": {"dc:title": "Apache Tika - Apache Tika", "pdf:PDFVersion": "1.3"},
        "text": "Apache Tika – a content analysis toolkit",
        "embedded": 1,
    }


def test_tikas_exception_is_the_error(standin, tmp_path):
    standin.answer = [
        {
            "Content-Type": "application/pdf",
            "tk:EXCEPTION:runtime": "org.apache.tika.exception.EncryptedDocumentException: Unable to process: document is encrypted\n\tat …",
        }
    ]
    f = tmp_path / "locked.pdf"
    f.write_bytes(b"%PDF")
    answer = tika.Server(url(standin)).ask(str(f))
    assert answer.error == (
        "org.apache.tika.exception.EncryptedDocumentException: Unable to process: document is encrypted"
    )


def test_an_error_status(standin, tmp_path):
    standin.status = 422
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF")
    assert tika.Server(url(standin)).ask(str(f)).error.startswith("Tika answered 422")


def pdfs(tmp_path, n: int) -> dict[str, str]:
    out = {}
    for i in range(n):
        (tmp_path / f"{i}.pdf").write_bytes(b"%PDF")
        out[f"{i}.pdf"] = str(tmp_path / f"{i}.pdf")
    return out


@pytest.mark.parametrize(
    "address", ["http://127.0.0.1:{port}", "http://nonexistent.invalid:9998"]
)
def test_a_server_that_cannot_be_reached_is_tried_once(tmp_path, monkeypatch, address):
    # Refused, or a name that does not resolve: the server, not the file
    monkeypatch.setattr(tika, "WORKERS", 1)
    server = tika.Server(address.format(port=free_port()))
    tries = []
    real = server._connect
    monkeypatch.setattr(server, "_connect", lambda: tries.append(1) or real())
    answers = tika.ask_all(server, pdfs(tmp_path, 3))
    assert server.down and len(tries) == 1
    assert all(a.error.startswith("Tika not reached") for a in answers.values())


@pytest.mark.parametrize(
    "raw, error",
    [
        (b'{"a": 1}', "Tika's answer is not a list of objects"),
        (b"[]", "Tika's answer is not a list of objects"),
        (b"[1, 2]", "Tika's answer is not a list of objects"),
        (b"not json", "Tika's answer cannot be read: JSONDecodeError"),
        (b"[" * 100_000, "Tika's answer cannot be read: RecursionError"),
    ],
)
def test_an_answer_of_another_shape_is_an_error_of_that_file(
    standin, tmp_path, raw, error
):
    standin.raw = raw
    server = tika.Server(url(standin))
    (answer,) = tika.ask_all(server, pdfs(tmp_path, 1)).values()
    assert answer.error == error
    assert not server.down


def test_an_exception_without_text(standin, tmp_path):
    standin.answer = [{"Content-Type": "application/pdf", "tk:EXCEPTION:runtime": ""}]
    (answer,) = tika.ask_all(tika.Server(url(standin)), pdfs(tmp_path, 1)).values()
    assert answer.error == "" and answer.type == "application/pdf"


def test_long_values_and_text_are_cut(standin, tmp_path, monkeypatch):
    monkeypatch.setattr(tika, "MAX_TEXT", 10)
    standin.answer = [
        {"dc:title": "x" * 5000, "tk:content": "y" * 50, "list": list(range(2000))}
    ]
    (answer,) = tika.ask_all(tika.Server(url(standin)), pdfs(tmp_path, 1)).values()
    assert answer.metadata["dc:title"] == "x" * 4096 + "…"
    assert len(answer.metadata["list"]) == 1000
    assert answer.text == "y" * 10 + "…"


def test_an_answer_too_long(standin, tmp_path, monkeypatch):
    monkeypatch.setattr(tika, "MAX_ANSWER", 100)
    standin.answer = [{"tk:content": "z" * 1000}]
    (answer,) = tika.ask_all(tika.Server(url(standin)), pdfs(tmp_path, 1)).values()
    assert answer.error == "Tika's answer is over 100 bytes"


def test_a_slow_answer_is_an_error_of_that_file_only(standin, tmp_path, monkeypatch):
    # A byte every 0.2 s keeps any socket timeout from firing; the deadline per file does
    monkeypatch.setattr(tika, "TIMEOUT", 1.0)
    monkeypatch.setattr(tika, "WORKERS", 1)
    standin.trickle = 0.2
    server = tika.Server(url(standin))
    started = time.monotonic()
    answers = tika.ask_all(server, pdfs(tmp_path, 2))
    assert time.monotonic() - started < 6
    assert all(a.error == "Tika took longer than 1 s" for a in answers.values())
    assert not server.down  # the next file is still sent
    assert len(standin.received) == 2


def test_a_symlink_is_not_followed(standin, tmp_path):
    secret = tmp_path / "secret.key"
    secret.write_text("private")
    (tmp_path / "x.pdf").symlink_to(secret)
    answer = tika.Server(url(standin)).ask(str(tmp_path / "x.pdf"))
    assert answer.error.startswith("not sent to Tika")
    assert standin.received == []


def test_a_fifo_does_not_block(standin, tmp_path):
    os.mkfifo(tmp_path / "x.pdf")
    started = time.monotonic()
    answer = tika.Server(url(standin)).ask(str(tmp_path / "x.pdf"))
    assert time.monotonic() - started < 2
    assert answer.error.startswith("not sent to Tika")
    assert standin.received == []


def test_a_large_file_is_not_sent(standin, tmp_path, monkeypatch):
    monkeypatch.setattr(tika, "MAX_SIZE", 3)
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF")
    assert (
        tika.Server(url(standin)).ask(str(f)).error
        == "not sent to Tika: 4 bytes, over 3"
    )
    assert standin.received == []


@pytest.mark.parametrize("value", ["localhost:9998", "ftp://x", "http://"])
def test_a_url_that_is_not_one_fails(value):
    with pytest.raises(ValueError, match="MODAMA_FORMATS_TIKA_URL"):
        tika.Server(value)


def records(path, **env):
    return subprocess.run(
        [sys.executable, "-m", "modama_formats", "records", "--jsonl", str(path)],
        capture_output=True,
        check=False,
        timeout=120,
        env={**os.environ, **env},
    )


def test_records_with_tika(standin, tmp_path):
    (tmp_path / "a.pdf").write_bytes(PDF.read_bytes())
    (tmp_path / "b.txt").write_text("not for Tika\n")
    run = records(tmp_path, MODAMA_FORMATS_TIKA_URL=url(standin))
    assert run.returncode == 0, run.stderr
    recs = {r["path"]: r for r in map(json.loads, run.stdout.decode().splitlines())}
    assert recs["/a.pdf"]["tika"]["metadata"]["dc:title"] == "Apache Tika - Apache Tika"
    assert "tika" not in recs["/b.txt"]
    assert len(standin.received) == 1


def test_records_without_tika_has_no_tika_field(tmp_path):
    (tmp_path / "a.pdf").write_bytes(PDF.read_bytes())
    env = {k: v for k, v in os.environ.items() if k != "MODAMA_FORMATS_TIKA_URL"}
    run = subprocess.run(
        [sys.executable, "-m", "modama_formats", "records", "--jsonl", str(tmp_path)],
        capture_output=True,
        check=False,
        timeout=120,
        env=env,
    )
    assert run.returncode == 0, run.stderr
    (rec,) = map(json.loads, run.stdout.decode().splitlines())
    assert "tika" not in rec


def test_records_with_a_bad_url_fails(tmp_path):
    run = records(tmp_path, MODAMA_FORMATS_TIKA_URL="localhost:9998")
    assert run.returncode == 2
    assert b"MODAMA_FORMATS_TIKA_URL" in run.stderr and run.stdout == b""


def test_records_go_on_when_tika_is_down(tmp_path):
    (tmp_path / "a.pdf").write_bytes(PDF.read_bytes())
    run = records(tmp_path, MODAMA_FORMATS_TIKA_URL=f"http://127.0.0.1:{free_port()}")
    assert run.returncode == 0, run.stderr
    (rec,) = map(json.loads, run.stdout.decode().splitlines())
    assert rec["tika"]["error"].startswith("Tika not reached")
    assert rec["format"] == "common/pdf"  # our own extraction is there all the same
    assert b"WARNING Tika at" in run.stderr


@pytest.mark.skipif(
    not os.environ.get("MODAMA_FORMATS_TIKA_TEST_URL"),
    reason="MODAMA_FORMATS_TIKA_TEST_URL names no Tika server",
)
def test_a_real_tika():
    server = tika.Server(os.environ["MODAMA_FORMATS_TIKA_TEST_URL"])
    answer = server.ask(str(PDF))
    assert answer.type == "application/pdf"
    assert answer.metadata.get("dc:title") == "Apache Tika - Apache Tika"
    assert "Apache Tika" in answer.text
