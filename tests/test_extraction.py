"""Running extractors after recognition (the `extraction` spec), with the stand-in formats of `standin.py`."""

import os
import sys

import pytest
import standin
from conftest import interrupted
from modama_formats import extraction
from modama_formats.records import readable
from modama_formats.walk import walk


def extract(root, calls, **kwargs):
    """Walk and extract, as a crawl does before storing; returns the result, the report and the datasets by anchor."""
    formats = standin.collection(calls).formats
    result = walk(root, formats)
    report = extraction.extract(result, formats, str(root), identity="h", **kwargs)
    return result, report, {d.anchor: d for d in result.datasets}


def description(dataset) -> str:
    (text,) = readable(dataset)
    return text


def test_a_format_with_an_extractor(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    (root / "a.stand").write_text("ok alpha")
    (root / "notes.txt").write_text("hello")
    result, report, by_anchor = extract(root, tmp_path / "calls")
    assert by_anchor["/a.stand"].extraction.extracted.values == {"word": "alpha"}
    assert description(by_anchor["/a.stand"]).startswith("word alpha")
    assert by_anchor["/notes.txt"].extraction is None
    assert "word" not in description(by_anchor["/notes.txt"])
    assert (report.run, report.reused, report.failed) == (1, 0, 0)
    assert result.all_warnings() == []


def test_an_extractor_raises_on_a_broken_file(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    (root / "broken.stand").write_text("raise")
    result, report, by_anchor = extract(root, tmp_path / "calls")
    broken = by_anchor["/broken.stand"]
    assert broken.extraction.error and broken.extraction.extracted is None
    assert description(broken).startswith("application/x.stand, 1 file, 5 B, in /")
    ((path, text),) = result.all_warnings()
    assert path == "/broken.stand" and "truncated file" in text
    assert report.failed == 1


INTERRUPTED_EXTRACTION = """
import sys, threading, time
from pathlib import Path
from modama_formats import extraction, mimedb, selection
from modama_formats.walk import walk

root, calls, tests, mime = sys.argv[1:]
sys.path.insert(0, tests)
import standin

def ready():
    while len(standin.calls(calls)) < 2:  # one extractor done, one hanging
        time.sleep(0.05)
    print("ready", flush=True)

mimedb.build(selection.discover().values(), Path(mime))
formats = standin.collection(calls).formats
threading.Thread(target=ready, daemon=True).start()
try:
    extraction.extract(walk(root, formats), formats, root, identity="h", workers=2)
except KeyboardInterrupt:
    sys.exit(130)
"""


def test_ctrl_c_during_extraction_is_quiet(tmp_path):
    # Graceful exit on Ctrl-C: no traceback from the extracting processes either
    root = tmp_path / "data"
    root.mkdir()
    (root / "a.stand").write_text("ok alpha")
    (root / "b.stand").write_text("hang")
    (tmp_path / "mime").mkdir()
    status, stderr = interrupted(
        INTERRUPTED_EXTRACTION,
        str(root),
        str(tmp_path / "calls"),
        os.path.dirname(__file__),
        str(tmp_path / "mime"),
    )
    assert (status, stderr) == (130, "")


def test_an_extractor_kills_its_process(tmp_path):
    # Not a scenario of its own; the requirement names a crashed process. The
    # other datasets in flight at the time are extracted all the same.
    root = tmp_path / "data"
    root.mkdir()
    (root / "crash.stand").write_text("kill")
    for name in "abc":
        (root / f"{name}.stand").write_text(f"ok {name}")
    result, report, by_anchor = extract(root, tmp_path / "calls", workers=2)
    assert [path for path, _ in result.all_warnings()] == ["/crash.stand"]
    assert "process" in result.all_warnings()[0][1]
    for name in "abc":
        assert by_anchor[f"/{name}.stand"].extraction.extracted.values == {"word": name}
    assert (report.run, report.failed) == (4, 1)


def test_an_extractor_hangs(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    (root / "slow.stand").write_text("hang")
    (root / "quick.stand").write_text("ok quick")
    # The quick task's time includes starting its process: a margin for a loaded runner
    result, _, by_anchor = extract(root, tmp_path / "calls", time_limit=10.0)
    ((path, text),) = result.all_warnings()
    assert path == "/slow.stand" and "timed out" in text
    assert description(by_anchor["/slow.stand"]).startswith("application/x.stand")
    assert by_anchor["/quick.stand"].extraction.extracted is not None


def test_an_extractor_runs_out_of_memory(tmp_path):
    # Not a scenario of its own: the memory budget per worker (review 2026-11-11, 5)
    root = tmp_path / "data"
    root.mkdir()
    (root / "greedy.stand").write_text("eat")
    (root / "modest.stand").write_text("ok modest")
    result, _, by_anchor = extract(root, tmp_path / "calls", memory=1 << 30)
    ((path, text),) = result.all_warnings()
    assert path == "/greedy.stand" and "MemoryError" in text
    assert by_anchor["/modest.stand"].extraction.extracted is not None


def test_report_after_a_crawl(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    (root / "a.stand").write_text("ok a")
    (root / "b.stand").write_text("raise")
    _, report, _ = extract(root, tmp_path / "calls")
    assert (report.run, report.reused, report.failed) == (2, 0, 1)
    assert str(report).startswith("extraction: 2 run, 0 reused, 1 failed")
    assert "t/stand " in str(report) and " s" in str(report)


# Change slow-extractions (@weber 352): the slowest extractions, a slow one flagged


def slow(d) -> list[str]:
    return [w for w in d.warnings if w.endswith("; slow extraction")]


def test_a_slow_extraction(tmp_path, monkeypatch):
    monkeypatch.setattr(extraction, "SLOW", 1.0)
    # every worker starts 1.5 s late, over the threshold: its imports do not count (review S3)
    monkeypatch.setenv("STANDIN_IMPORT_SLEEP", "1.5")
    root = tmp_path / "data"
    root.mkdir()
    (root / "slow.stand").write_text("sleep 1.5")
    (root / "quick.stand").write_text("ok quick")
    (root / "late.stand").write_text("hang")
    result, _, by_anchor = extract(root, tmp_path / "calls", time_limit=6.0)
    x = by_anchor["/slow.stand"].extraction
    assert 1.5 <= x.seconds < 3.0
    text = f"t/stand extraction took {x.seconds:.1f} s; slow extraction"
    assert slow(by_anchor["/slow.stand"]) == [text]
    assert ("/slow.stand", text) in result.all_warnings()
    late = by_anchor["/late.stand"]
    assert late.extraction.error and late.extraction.seconds > 1.0
    assert slow(late) == []  # warned as failed only
    quick = by_anchor["/quick.stand"]
    assert quick.extraction.seconds < 1.0 and slow(quick) == []


def test_the_slowest_extractions(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    for i in range(11):
        (root / f"{i:02}.stand").write_text(f"ok w{i:02}")
    (root / "late.stand").write_text("hang")  # fails after 2 s, the slowest (review S1)
    _, report, by_anchor = extract(root, tmp_path / "calls", time_limit=2.0)
    times = sorted(
        ((d.extraction.seconds, a) for a, d in by_anchor.items()), reverse=True
    )
    named = ", ".join(
        f"{a} t/stand {s:.1f} s"
        + (" (failed)" if by_anchor[a].extraction.error else "")
        for s, a in times[:10]
    )
    assert named.startswith("/late.stand t/stand 2.0 s (failed), ")
    assert report.lines()[1] == f"slowest extractions: {named}"


# Crawls into the database: unchanged directories and the extractor's identity (D3)

# Files opened by this process while the `opened` fixture watches
OPENED: list[str] = []


def _audit(event, args):
    if event == "open" and OPENED and isinstance(args[0], str | bytes):
        OPENED.append(os.fsdecode(args[0]))


sys.addaudithook(_audit)  # cannot be removed; costs a comparison per event


@pytest.fixture
def opened():
    """Paths this process opens from when the list is reset to ["<watching>"] (the audit hook's "open" event)."""
    yield OPENED
    OPENED.clear()



@pytest.fixture
def deep(tmp_path):
    """A tree with stand files at four depths, two of them side by side three levels down."""
    root = tmp_path / "data"
    (root / "a" / "b" / "c").mkdir(parents=True)
    (root / "top.stand").write_text("ok top")
    (root / "a" / "one.stand").write_text("ok one")
    (root / "a" / "b" / "two.stand").write_text("ok two")
    (root / "a" / "b" / "c" / "three.stand").write_text("ok three")
    (root / "a" / "b" / "c" / "sibling.stand").write_text("ok sibling")
    (root / "a" / "b" / "c" / "notes.txt").write_text("hello")
    return root


def test_the_audit_hook_sees_the_walk_open_files(deep, tmp_path, opened):
    # The check above would pass vacuously if the hook saw nothing
    opened[:] = ["<watching>"]
    walk(deep, standin.collection(tmp_path / "calls").formats)
    # *.stand matches no glob, so MIME detection reads its content
    assert str(deep / "a" / "b" / "c" / "three.stand") in opened


# "Extraction follows the identified extractor"


# "The crawl reports re-extraction and its cause"


# "Each crawl spot-checks a sample of what it reuses"


def test_the_same_seed_gives_the_same_sample():
    reused = {"em/dm4": [f"/x/{i:02}.dm4" for i in range(30)], "em/k2is": ["/k.gtg"]}
    one = extraction.sample(0x9F2C41D07A3BE815, reused)
    assert one == extraction.sample(0x9F2C41D07A3BE815, reused)
    assert len(one["em/dm4"]) == 20 and one["em/k2is"] == ["/k.gtg"]
    assert one != extraction.sample(0x1, reused)


# "A spot-check difference is reported, not spread"


