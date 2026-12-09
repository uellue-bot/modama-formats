"""Asking a Tika server (tika.py), against a stand-in server in this process; one test against a real Tika if MODAMA_FORMATS_TIKA_TEST_URL names one."""

import json
import os
import socket
import subprocess
import sys
import threading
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
        body = json.dumps(self.server.answer).encode()
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def standin():
    server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
    server.answer, server.status, server.received = ANSWER, 200, []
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


def test_a_server_that_does_not_answer_is_asked_once(tmp_path):
    server = tika.Server(f"http://127.0.0.1:{free_port()}")
    files = {}
    for name in ("a.pdf", "b.pdf"):
        (tmp_path / name).write_bytes(b"%PDF")
        files[name] = str(tmp_path / name)
    answers = tika.ask_all(server, files)
    assert server.down
    assert all(a.error.startswith("Tika not reached") for a in answers.values())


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
