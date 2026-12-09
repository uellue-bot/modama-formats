"""The record of a dataset (records.py; docs/record.md)."""

import json
import os

from modama_formats.formats import Dataset, Extracted, Extraction
from modama_formats.records import (
    SCHEMA,
    description,
    owner_name,
    readable,
    record,
    size_text,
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
