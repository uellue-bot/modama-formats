"""The sample data tree (sampletree.py): it builds, it is the same on every run, and the formats see in it what it is meant to show."""

import json
import os

import pytest
from modama_formats.walk import walk
from modama_formats_common import sampletree


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("sample") / "tree"
    assert sampletree.main([str(root)]) == 0
    manifest = json.loads((root.parent / "sampletree.json").read_text())
    return root, manifest


def listing(root):
    """Every file and folder with its modification time."""
    return sorted(
        (str(p.relative_to(root)), int(os.stat(p).st_mtime)) for p in root.rglob("*")
    )


def test_the_manifest_names_every_entry(built):
    root, manifest = built
    assert manifest["version"] == sampletree.VERSION
    for entry in manifest["entries"]:
        assert (root / entry["path"].lstrip("/")).exists(), entry
    people = {e.get("person") for e in manifest["entries"]}
    assert {sampletree.ADA, sampletree.BEN, sampletree.CLEO} <= people


def test_the_same_tree_on_every_run(built, tmp_path):
    root, _ = built
    again = tmp_path / "tree"
    assert sampletree.main([str(again)]) == 0
    assert listing(again) == listing(root)


def test_an_existing_folder_is_not_written_into(tmp_path):
    (tmp_path / "x").write_text("x")
    assert sampletree.main([str(tmp_path)]) == 2


def test_what_the_formats_see(built, mime_database):
    root, _ = built
    from modama_formats import selection

    formats = selection.enabled_formats(
        selection.discover().values(), selection.Config()
    )
    found = {d.anchor: d for d in walk(str(root), formats).datasets}
    decks = [a for a, d in found.items() if d.format == "common/pptx"]
    assert len(decks) == 3
    assert found["/projects/magnetic-skyrmions/analysis/.venv"].collapsed
    assert (
        found["/projects/thin-films/ben-sample/2025/maps.zarr"].type
        == "application/x-zarr"
    )
    assert (
        found["/adhoc/rdm-challenge/ada-example/images/._overview.png"].type
        == "multipart/appledouble"
    )
    npy_2025 = [
        a
        for a, d in found.items()
        if d.type == "application/x-npy" and "/2025/" in a and "/scan/" not in a
    ]
    assert len(npy_2025) == 4


def test_electron_microscopy_with_modama_formats_em(built, mime_database):
    pytest.importorskip("modama_formats_em")
    root, _ = built
    from modama_formats import selection

    formats = selection.enabled_formats(
        selection.discover().values(), selection.Config()
    )
    found = {d.anchor: d for d in walk(str(root), formats).datasets}
    assert sorted(a for a, d in found.items() if d.format == "em/dm4") == [
        "/projects/thin-films/ben-sample/2025/dm/cathodoluminescence.dm4",
        "/projects/thin-films/ben-sample/2025/dm/overview-rgb.dm4",
    ]
    merlin = found["/adhoc/spectra-300/session-2026-03-02/merlin/scan_1.hdr"]
    assert merlin.format == "em/merlin"
    assert len(merlin.members) == 2
