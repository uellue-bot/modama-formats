"""The record of a dataset (records.py; docs/record.md)."""

import json
import os
import pwd
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from modama_formats.extraction import MAX_STRING
from modama_formats.formats import Dataset, Extracted, Extraction, Format
from modama_formats.records import (
    SCHEMA,
    description,
    format_names,
    owner_name,
    readable,
    record,
    size_text,
    subjects,
    tags,
    timestamp,
)


def extracted(**values) -> Extraction:
    found = Extracted(
        summary=["kind x", "lines 2"], subjects=["Spectroscopy"], values=values
    )
    return Extraction("col/fmt", "abc123", "stamp", found, seconds=0.12345)


def test_a_single_file():
    d = Dataset(
        anchor="/a/b.txt",
        members=("/a/b.txt",),
        basis="single file",
        type="text/plain",
        mtime=1717243200.9,
        uid=os.getuid(),
        size=1234,
    )
    rec = record(d, {})
    assert rec == {
        "schema": SCHEMA,
        "path": "/a/b.txt",
        "type": "text/plain",
        "type_name": "Plain text document",
        "description": "Plain text document, 1 file, 1.2 kB, in a/",
        "basis": "single file",
        "folder": "/a",
        "files": 1,
        "size": 1234,
        "modified": "2024-06-01T12:00:00Z",
        "owner": {"uid": os.getuid(), "name": owner_name(os.getuid())},
    }
    # Nothing a JSON encoder cannot write
    json.dumps(rec)


def test_a_multi_file_dataset_lists_its_members_and_format():
    d = Dataset(
        anchor="/acq/acq.skh",
        members=("/acq/acq.skh", "/acq/acq.skf"),
        basis="header names its frames",
        type="application/x.skeleton-header",
        format="skeleton/skeleton",
        version="1",
        size=226,
    )
    rec = record(d, {"skeleton/skeleton": "Skeleton acquisition"})
    assert rec["format"] == "skeleton/skeleton"
    assert rec["format_name"] == "Skeleton acquisition"
    assert rec["format_version"] == "1"
    assert rec["members"] == ["/acq/acq.skh", "/acq/acq.skf"]
    assert rec["files"] == 2


def test_a_collapsed_tree_has_no_file_count():
    d = Dataset(
        anchor="/venv", collapsed=True, type="inode/directory", basis="pyvenv.cfg"
    )
    rec = record(d, {})
    assert rec["collapsed"] is True
    assert "files" not in rec and "size" not in rec and "members" not in rec
    assert rec["folder"] == "/"


def test_the_extraction_keeps_the_values_as_found():
    d = Dataset(
        anchor="/x.dm4",
        members=("/x.dm4",),
        type="application/x.made-up-for-this-test",  # no collection names it
        extraction=extracted(
            original_metadata={
                "Voltage": 300000.0,
                "Mode": "STEM",
                "Size": [1920, 1792],
            },
            text="",
            calibrations={"x": 0.5},
        ),
    )
    rec = record(d, {})
    assert rec["summary"] == ["kind x", "lines 2"]
    assert rec["subjects"] == ["Spectroscopy"]
    assert rec["metadata"] == {
        "Voltage": 300000.0,
        "Mode": "STEM",
        "Size": [1920, 1792],
    }
    assert rec["values"] == {"calibrations": {"x": 0.5}}
    assert "text" not in rec  # empty
    assert rec["extraction"] == {
        "extractor": "col/fmt",
        "identity": "abc123",
        "seconds": 0.123,
    }
    assert rec["description"] == (
        "kind x, lines 2; application/x.made-up-for-this-test, 1 file, 0 B, in /"
    )


def test_a_failed_extraction_says_why():
    d = Dataset(
        anchor="/x.h5",
        type="application/x-hdf5",
        extraction=Extraction(
            "common/hdf5", "abc123", "stamp", None, error="timed out after 60 s"
        ),
        warnings=("cannot read the header",),
    )
    rec = record(d, {})
    assert rec["extraction"]["error"] == "timed out after 60 s"
    assert rec["warnings"] == ["cannot read the header"]
    assert "summary" not in rec and "metadata" not in rec


def test_text_and_tags_for_people():
    with_text = Dataset(
        anchor="/n.md", type="text/markdown", extraction=extracted(text="# Notes\n")
    )
    assert readable(with_text)[1] == "# Notes\n"
    assert record(with_text, {})["text"] == "# Notes\n"
    with_tags = Dataset(
        anchor="/i.tif",
        type="image/tiff",
        extraction=extracted(original_metadata={"b": "two\nlines", "a": 1, "e": ""}),
    )
    # Sorted by name, empty values left out, a value with line breaks as its JSON text
    assert tags(with_tags) == 'a: 1\nb: "two\\nlines"'
    assert readable(with_tags)[1] == tags(with_tags)
    plain = Dataset(anchor="/p", type="application/octet-stream")
    assert readable(plain) == [description(plain)]


def test_sizes_and_times():
    assert size_text(999) == "999 B"
    assert size_text(1234) == "1.2 kB"
    assert size_text(5 * 10**15) == "5.0 PB"
    assert timestamp(0.9) == "1970-01-01T00:00:00Z"


def test_an_unknown_owner_is_named_by_number():
    assert owner_name(2**31 - 7) == str(2**31 - 7)


# Ported from the prototype's tests of its Dublin Core records (branch crawler,
# python/crawler/tests/test_records.py): the owner's name, subjects, format names, tags


@pytest.fixture
def users(monkeypatch):
    """A user database of the test's own, {uid: (login name, GECOS)}, to fill."""
    passwd = {}

    def getpwuid(uid):
        login, gecos = passwd[uid]  # KeyError for an unknown uid, as pwd's
        return SimpleNamespace(pw_name=login, pw_gecos=gecos)

    monkeypatch.setattr(pwd, "getpwuid", getpwuid)
    owner_name.cache_clear()
    yield passwd
    owner_name.cache_clear()


def owner_of_a_file_of(uid: int) -> dict:
    d = Dataset(anchor="/x.txt", members=("/x.txt",), type="text/plain", uid=uid)
    return record(d, {})["owner"]


def test_the_owners_full_name(users):
    users[10001] = ("alice", "Alice Anderson")
    assert owner_of_a_file_of(10001) == {"uid": 10001, "name": "Alice Anderson"}


@pytest.mark.parametrize("gecos", ["", ",,,", " ,room 1"])
def test_an_owner_without_a_full_name(users, gecos):
    users[1000] = ("dev", gecos)
    assert owner_of_a_file_of(1000)["name"] == "dev"


def test_a_full_name_with_a_comma(users):
    # the GECOS convention cuts it; the loss is accepted
    users[20335] = ("weber", "Weber, Dieter")
    assert owner_of_a_file_of(20335)["name"] == "Weber"


def test_an_owner_not_in_the_user_database(users):
    assert owner_of_a_file_of(4242)["name"] == "4242"


def dm(extraction: Extraction) -> Dataset:
    return Dataset(
        anchor="/tem/scan.dm4",
        members=("/tem/scan.dm4",),
        type="application/octet-stream",
        format="em/dm",
        uid=os.getuid(),
        extraction=extraction,
    )


def test_subjects_of_an_extracted_record():
    d = dm(
        Extraction(
            "em/dm",
            "1",
            "",
            Extracted(
                ["voltage 300 kV"], ["Titan", "TEM", "Gatan Digital Micrograph"], {}
            ),
        )
    )
    # One per term, the format's display name first, no duplicates
    names = {"em/dm": "Gatan Digital Micrograph"}
    assert subjects(d, names) == ["Gatan Digital Micrograph", "Titan", "TEM"]
    # A format not among the enabled ones is named by its id
    assert subjects(d, {})[0] == "em/dm"


def test_a_failed_extraction_gives_no_subjects():
    d = dm(Extraction("em/dm", "1", "", None, "ValueError('truncated')"))
    assert subjects(d, {}) == []
    rec = record(d, {})
    assert "subjects" not in rec
    assert rec["description"].endswith("1 file, 0 B, in tem/")


def display_format(type: str, display_name: str = "") -> Format:
    fmt = Format()
    fmt.type, fmt.display_name, fmt.id = type, display_name, "t/f"
    return fmt


def test_a_formats_display_name():
    # Its own, else its MIME type's comment, else its id
    assert format_names([display_format("text/plain", "Notes")]) == {"t/f": "Notes"}
    assert format_names([display_format("text/plain")]) == {
        "t/f": "Plain text document"
    }
    assert format_names([display_format("application/x.no-such-type")]) == {
        "t/f": "t/f"
    }


def tagged(original_metadata) -> Dataset:
    return dm(
        Extraction(
            "em/dm",
            "1",
            "",
            Extracted(["300kV"], [], {"original_metadata": original_metadata}),
        )
    )


def test_tags_sorted_by_name():
    assert tags(tagged({"b.y": 2, "B.z": 3, "a.x": 1, "a w": 0})) == (
        "B.z: 3\na w: 0\na.x: 1\nb.y: 2"
    )


def test_tag_values_as_found():
    d = tagged(
        {
            "Acquisition.Device.Active Size (pixels)": [1920, 1792],
            "Microscope Info.Stage Position.Stage Alpha": -2.4043772802208405,
            "Acquisition.Parameters.High Level.Exposure Live Time": "inf",
            "Session Info.Specimen": "Au µm",
        }
    )
    assert tags(d).splitlines() == [
        "Acquisition.Device.Active Size (pixels): [1920, 1792]",
        "Acquisition.Parameters.High Level.Exposure Live Time: inf",
        "Microscope Info.Stage Position.Stage Alpha: -2.4043772802208405",
        "Session Info.Specimen: Au µm",
    ]
    # The record keeps them as values, not as text
    assert record(d, {})["metadata"]["Acquisition.Device.Active Size (pixels)"] == [
        1920,
        1792,
    ]


def test_a_dict_value_with_its_keys_sorted():
    assert tags(tagged({"Group": {"zz": 1, "a": 2}})) == 'Group: {"a": 2, "zz": 1}'


def test_a_very_long_value_is_cut():
    values = list(range(2000))
    text = json.dumps(values)
    assert len(text) > MAX_STRING
    assert (
        tags(tagged({"Huge.Array": values})) == "Huge.Array: " + text[:MAX_STRING] + "…"
    )


def test_a_string_with_line_breaks():
    # The block file fixture Stingray16bit_7_11.blo: its Note holds lines that
    # look like tags ("Detector: AVT Stingray F046B")
    em = pytest.importorskip("modama_formats_em")
    from modama_formats_em.blockfile import Blockfile

    stingray = Path(em.__file__).parent / "blockfile/tests/fixtures/stingray"
    found = Blockfile().extract(
        Dataset(anchor="/Stingray16bit_7_11.blo"), str(stingray)
    )
    note = found.values["original_metadata"]["blockfile_header.Note"]
    assert "\r\nDetector: AVT Stingray F046B\r\n" in note
    d = replace(tagged({}), extraction=Extraction("em/blockfile", "1", "", found))
    lines = tags(d).splitlines()
    assert len(lines) == len(found.values["original_metadata"])
    assert "blockfile_header.Note: " + json.dumps(note, ensure_ascii=False) in lines
    assert not [line for line in lines if line.startswith("Detector")]
