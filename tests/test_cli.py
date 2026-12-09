"""The records command (the oracle), run as a subprocess like a user would."""

import json
import os
import re
import shutil
import subprocess
import sys

import modama_formats_common  # noqa: F401 (installed: common/text claims text files here)
import pytest
from modama_formats.formats.zarr.tests import generate as zarr_fixtures
from modama_formats.records import SCHEMA


def records(*args, cwd=None, env=None):
    return subprocess.run(
        [sys.executable, "-m", "modama_formats", *args],
        check=False,
        capture_output=True,
        cwd=cwd,
        timeout=120,
        env=env,
    )


def shell(command_line: str):
    """A command line typed as a user would, with pipes and redirections, in bash."""
    return subprocess.run(
        command_line,
        shell=True,
        executable="/bin/bash",
        capture_output=True,
        check=False,
        timeout=120,
    )


def stream(out: bytes) -> list[dict]:
    """The JSON objects of the output, in order: records and notes."""
    text, objects, decoder, i = out.decode(), [], json.JSONDecoder(), 0
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        obj, i = decoder.raw_decode(text, i)
        objects.append(obj)
    return objects


def recs(out: bytes) -> list[dict]:
    return [o for o in stream(out) if "schema" in o]


def notes(out: bytes) -> list[str]:
    return [o["note"] for o in stream(out) if "note" in o]


def types_in(out: bytes) -> list[str]:
    """The types of the records, sorted."""
    return sorted(r["type"] for r in recs(out))


@pytest.fixture
def store(tmp_path):
    """A Zarr store with a text file beside it under store/; returns the tree."""
    zarr_fixtures.array(tmp_path / "store")
    return tmp_path


def test_default_invocation(tmp_path):
    (tmp_path / "notes.txt").write_text("hello\n")
    run = records("records", cwd=tmp_path)
    assert run.returncode == 0, run.stderr
    (rec,) = recs(run.stdout)
    assert rec["schema"] == SCHEMA
    assert rec["path"] == "/notes.txt"
    assert rec["type"] == "text/plain"
    assert rec["files"] == 1 and rec["size"] == 6
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", rec["modified"])
    assert rec["owner"]["uid"] == os.getuid()
    # Indented for people: one key per line
    assert b'\n  "path": "/notes.txt",\n' in run.stdout


def test_jsonl_is_one_line_per_record(tmp_path):
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text(name)
    run = records("records", "--jsonl", str(tmp_path))
    assert run.returncode == 0, run.stderr
    lines = run.stdout.decode().splitlines()
    assert [json.loads(line)["path"] for line in lines] == ["/a.txt", "/b.txt"]


def test_verbose_diagnostics_travel_with_the_records(store):
    zarr_fixtures.corrupt(store / "broken")
    # A file no format claims: binary, without a name rule (the store's notes.txt
    # is common/text's, the common collection being installed)
    (store / "store" / "frames").write_bytes(bytes(16))
    # Typed as the documentation shows it: the flag after the subcommand, through a pipe
    run = shell(f"{sys.executable} -m modama_formats records --verbose {store} | cat")
    assert run.returncode == 0, run.stderr
    objects = stream(run.stdout)
    paths = [o.get("path") or o["note"] for o in objects]

    def at(prefix):
        return next(i for i, p in enumerate(paths) if p.startswith(prefix))

    # The properties users rely on: a note per recognised dataset naming the path
    # and the format, directly before its record; a WARNING note before the record
    # it concerns; the counts at the end. Not the exact prose.
    note = at("/store/a.zarr: application/x-zarr by ")
    assert re.match(r"/store/a\.zarr: application/x-zarr by \S+/zarr ", paths[note])
    assert paths[note + 1] == "/store/a.zarr"
    assert at("/broken/broken.zarr: WARNING: ") < paths.index("/broken/broken.zarr")
    # A single file by its MIME type gets no note of its own
    assert not any(p.startswith("/store/frames:") for p in paths)
    warnings = sum(": WARNING: " in p for p in paths)
    assert re.fullmatch(
        rf"4 records \(1 single files by type\), {warnings} warnings, 0 skipped"
        r"(; extraction identity [0-9a-f]{12})?",
        paths[-1],
    )
    # Nothing to look for on standard error
    assert b"INFO" not in run.stderr and b"WARNING" not in run.stderr
    # Also accepted before the subcommand
    before = records("--verbose", "records", str(store))
    assert before.returncode == 0 and len(notes(before.stdout)) == len(
        notes(run.stdout)
    )


def test_options_in_any_order(store):
    config = store / "config" / "modama.toml"
    config.parent.mkdir()
    config.write_text(
        "[formats]\nselect = ['core', 'zarr']\n[crawl]\nexclude = ['/config/**']\n"
    )
    run = records("records", "--config", str(config), str(store), "--verbose")
    assert run.returncode == 0, run.stderr
    run = records(
        "records",
        "--ignore",
        "zarr",
        "--verbose",
        str(store),
        "--jsonl",
        "--config",
        str(config),
    )
    assert run.returncode == 0, run.stderr
    assert types_in(run.stdout) == ["application/json", "text/plain"]
    assert notes(run.stdout)


def test_per_path_ignores_from_the_config(store):
    config = store / "config" / "modama.toml"
    config.parent.mkdir()
    config.write_text(
        '[formats.per-path-ignores]\n"/store/**" = ["zarr/zarr"]\n'
        "[crawl]\nexclude = ['/config/**']\n"
    )
    # The core's collections only: an installed package's Zarr format
    # (common/zarr) would collapse the store in zarr/zarr's place
    run = records(
        "records", "--select", "core,zarr", "--config", str(config), str(store)
    )
    assert run.returncode == 0, run.stderr
    # Walked and classified, but the Zarr format never ran on /store
    assert types_in(run.stdout) == ["application/json", "text/plain"]


def test_ignore_overrides_selection(store):
    # The core's collections only: an installed package's Zarr format
    # (common/zarr) would collapse the store with zarr ignored
    with_zarr = records("records", "--select", "core,zarr", str(store)).stdout
    without = records(
        "records", "--select", "core,zarr", "--ignore", "zarr", str(store)
    ).stdout
    assert types_in(with_zarr) == ["application/x-zarr", "text/plain"]
    assert types_in(without) == ["application/json", "text/plain"]
    only_core = records("records", "--select", "core", str(store)).stdout
    assert types_in(only_core) == ["application/json", "text/plain"]


def test_closed_pipe_ends_quietly(tmp_path):
    for i in range(300):
        (tmp_path / f"f{i}.txt").write_text(str(i))
    # Typed as a user would: the output piped into a reader that stops early
    run = shell(
        f"{sys.executable} -m modama_formats records {tmp_path} | head -c 200 >/dev/null; exit ${{PIPESTATUS[0]}}"
    )
    assert run.returncode == 0, run.stderr
    assert b"Broken pipe" not in run.stderr and b"Traceback" not in run.stderr


@pytest.mark.skipif(shutil.which("modama-formats") is None, reason="script not on PATH")
def test_documented_entry_point(tmp_path):
    # The documentation says `modama-formats records ...`; one run through the real script
    (tmp_path / "a.txt").write_text("a")
    assert b"--verbose" in shell("modama-formats records --help").stdout
    run = shell(
        f"cd {tmp_path} && modama-formats records | head -c 200 >/dev/null; exit ${{PIPESTATUS[0]}}"
    )
    assert run.returncode == 0 and b"Traceback" not in run.stderr


def test_missing_path_fails(tmp_path):
    run = records("records", str(tmp_path / "no" / "such" / "path"))
    assert run.returncode != 0
    assert b"no/such/path" in run.stderr
    assert run.stdout == b""


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read anything")
def test_unreadable_path_fails(tmp_path):
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0)
    try:
        run = records("records", str(locked))
    finally:
        locked.chmod(0o700)
    assert run.returncode != 0
    assert b"locked" in run.stderr and b"Traceback" not in run.stderr
    assert run.stdout == b""


@pytest.mark.parametrize(
    "setting",
    [
        "MODAMA_FORMATS_WALK_THREADS",
        "MODAMA_FORMATS_EXTRACT_MEMORY",
        "MODAMA_FORMATS_EXTRACT_WORKERS",
    ],
)
@pytest.mark.parametrize("value", ["0", "many", "-1", "²"])
def test_a_setting_that_is_not_a_positive_number_fails(tmp_path, setting, value):
    run = records("records", str(tmp_path), env={**os.environ, setting: value})
    assert run.returncode == 2
    assert setting.encode() in run.stderr
    assert b"Traceback" not in run.stderr and run.stdout == b""


def test_comma_separated_ids(store):
    venv = store / "venv"
    venv.mkdir()
    (venv / "pyvenv.cfg").write_text("home = /usr\n")
    (venv / "x.py").write_text("x")
    # The core's collections only: an installed package's Zarr format
    # (common/zarr) would collapse the store with zarr ignored
    only = ("--select", "core,collapse,zarr")
    commas = records("records", *only, "--ignore", "collapse,zarr", str(store)).stdout
    repeated = records(
        "records", *only, "--ignore", "collapse", "--ignore", "zarr", str(store)
    ).stdout
    assert types_in(commas) == types_in(repeated)
    assert "text/x-python" in types_in(commas)  # the venv was not collapsed
    assert "application/x-zarr" not in types_in(commas)


def test_unknown_format_id_fails(tmp_path):
    (tmp_path / "a.txt").write_text("a")
    run = records("records", "--select", "nosuch", str(tmp_path))
    assert run.returncode != 0
    assert b"nosuch" in run.stderr and b"Traceback" not in run.stderr
    assert run.stdout == b""
    config = tmp_path / "modama.toml"
    config.write_text("[formats]\nignore = ['collapse/vnev']\n")
    run = records("records", "--config", str(config), str(tmp_path))
    assert run.returncode != 0
    assert b"collapse/vnev" in run.stderr and run.stdout == b""


def test_missing_config_file_fails(tmp_path):
    run = records(
        "records", "--config", str(tmp_path / "no" / "such.toml"), str(tmp_path)
    )
    assert run.returncode != 0
    assert b"no/such.toml" in run.stderr and b"Traceback" not in run.stderr
    assert run.stdout == b""


def test_help_lists_every_option():
    run = records("records", "--help")
    assert run.returncode == 0
    for option in (b"--verbose", b"--config", b"--select", b"--ignore", b"--jsonl"):
        assert option in run.stdout


def test_dataset_warnings_are_reported_without_verbose(tmp_path):
    store = tmp_path / "broken.zarr"
    store.mkdir()
    (store / "zarr.json").write_text("{not json")
    # The core's collections only: an installed package's Zarr format with an
    # extractor (common/zarr) would claim the store and add its extraction's failure
    run = records("records", "--select", "core,zarr", str(tmp_path))
    assert run.returncode == 0, run.stderr
    assert b"WARNING /broken.zarr: zarr.json cannot be parsed" in run.stderr
    assert b"1 records, 1 warnings" in run.stderr
    (rec,) = recs(run.stdout)
    assert any("zarr.json cannot be parsed" in w for w in rec["warnings"])
    # On a terminal the warnings and the summary come after the records, where the eye lands
    merged = shell(
        f"{sys.executable} -m modama_formats records --select core,zarr {tmp_path} 2>&1"
    ).stdout
    assert (
        merged.rindex(b"}")
        < merged.index(b"WARNING")
        < merged.index(b"1 records, 1 warnings")
    )
    # With --verbose the warning is a note of its own, before the store's recognition note
    verbose = notes(
        records("records", "--verbose", "--select", "core,zarr", str(tmp_path)).stdout
    )
    warning = next(
        i for i, n in enumerate(verbose) if n.startswith("/broken.zarr: WARNING: ")
    )
    recognised = next(
        i
        for i, n in enumerate(verbose)
        if n.startswith("/broken.zarr: application/x-zarr by zarr/zarr")
    )
    assert warning < recognised


# With modama-formats-em installed too, as in a deployment


def test_a_dropped_type_claimed_by_another_collection(tmp_path):
    # em/k2is drops the name's type of a text notes.gtg, and common/text, after it,
    # claims the file with em's reason in its basis
    pytest.importorskip("modama_formats_em")
    (tmp_path / "notes.gtg").write_text("hello\n")
    run = records("records", "--verbose", str(tmp_path))
    assert run.returncode == 0, run.stderr
    assert notes(run.stdout)[0] == (
        "/notes.gtg: text/plain by common/text 1, basis: single file, typed by "
        "its content; em/k2is: not application/x.dm-gtg, no DM header"
    )


def test_the_records_command_shows_the_tags(tmp_path):
    em = pytest.importorskip("modama_formats_em")
    from pathlib import Path

    capture52 = Path(em.__file__).parent / "k2is/tests/fixtures/capture52"
    shutil.copytree(capture52, tmp_path / "k2is")
    run = shell(f"{sys.executable} -m modama_formats records {tmp_path / 'k2is'} | cat")
    assert run.returncode == 0, run.stderr
    (rec,) = recs(run.stdout)
    assert rec["description"].startswith("IMAGING, SCANNING, STEM NANOPROBE, 300kV")
    assert rec["metadata"]["Acquisition.Device.Active Size (pixels)"] == [1920, 1792]
    assert rec["files"] == 9  # the tag file and its 8 sector files
