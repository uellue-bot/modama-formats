"""A small data tree made up for tests and demos, with nothing private in it.

    python -m modama_formats_common.sampletree OUT

writes the tree into the empty or new folder OUT, and OUT/../sampletree.json beside
it, which says what is where. The tree has the shape of Modama's storage (project
folders with session folders) and holds what the search's test queries ask about
(modama: docs/search/examples.md): one person's decks on a topic in several versions,
NumPy files of 2025 by several people, sessions at an instrument, holography data, a
Python environment, a Zarr store, macOS AppleDouble files, notes and documents in other
words than the questions (German, abbreviations, prose); with modama-formats-em
installed also DM3 and DM4 images and a Merlin acquisition. The people are made up;
the file system's owner of every file is whoever runs this, so the people are named in
the files' own metadata (author fields, header lines) and in the folder names.

Files are written by the libraries that write them in practice (python-pptx,
python-docx, NumPy, tifffile, Pillow, nbformat, zarr, h5py) or copied from the test
files of the installed format collections. Every file and folder gets a fixed
modification time, so that the tree is the same on every run.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

VERSION = 3  # raised when the tree changes, so that recorded results can name it

ADA, BEN, CLEO = "Ada Example", "Ben Sample", "Cleo Test"
HERE = Path(__file__).parent


def stamp(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp()


class Tree:
    def __init__(self, root: Path):
        self.root = root
        self.entries: list[dict] = []
        self.times: dict[Path, float] = {}

    def path(self, rel: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def note(self, rel: str, when: str, what: str, person: str | None = None) -> None:
        entry = {"path": "/" + rel, "modified": when, "what": what}
        if person:
            entry["person"] = person
        self.entries.append(entry)
        self.times[self.root / rel] = stamp(when)

    def finish(self) -> None:
        """Fixed times on every file, and on every folder the newest time below it."""
        for p, t in self.times.items():
            os.utime(p, (t, t))
        folders = sorted(
            (p for p in self.root.rglob("*") if p.is_dir()),
            key=lambda p: len(p.parts),
            reverse=True,
        )
        for d in [*folders, self.root]:
            times = [os.stat(c).st_mtime for c in d.iterdir()] or [stamp("2024-01-01")]
            os.utime(d, (max(times), max(times)))


def deck(tree: Tree, rel: str, when: str, title: str, slides: list[str], person: str):
    from pptx import Presentation

    prs = Presentation()
    prs.core_properties.author = person
    prs.core_properties.title = title
    prs.core_properties.created = datetime.fromisoformat(when)
    prs.core_properties.modified = datetime.fromisoformat(when)
    prs.core_properties.last_modified_by = person
    first = prs.slides.add_slide(prs.slide_layouts[0])
    first.shapes.title.text = title
    first.placeholders[1].text = person
    for text in slides:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = text
        slide.placeholders[1].text = f"{text}: notes by {person}"
    prs.save(tree.path(rel))
    tree.note(rel, when, f"PowerPoint deck '{title}', {len(slides) + 1} slides", person)


def document(tree: Tree, rel: str, when: str, title: str, text: str, person: str):
    from docx import Document

    doc = Document()
    doc.core_properties.author = person
    doc.core_properties.title = title
    doc.core_properties.created = datetime.fromisoformat(when)
    doc.core_properties.modified = datetime.fromisoformat(when)
    doc.core_properties.last_modified_by = person
    doc.add_heading(title, 0)
    doc.add_paragraph(text)
    doc.save(tree.path(rel))
    tree.note(rel, when, f"Word document '{title}'", person)


def npy(tree: Tree, rel: str, when: str, shape: tuple, person: str, what: str):
    import numpy as np

    np.save(tree.path(rel), np.arange(np.prod(shape), dtype="float32").reshape(shape))
    tree.note(rel, when, f"NumPy array {shape}, {what}", person)


def tiff(tree: Tree, rel: str, when: str, description: str, person: str):
    import numpy as np
    import tifffile

    data = (np.arange(64 * 64, dtype="uint16") % 4096).reshape(64, 64)
    tifffile.imwrite(
        tree.path(rel), data, description=description, software="sampletree"
    )
    tree.note(rel, when, f"TIFF image: {description}", person)


def copy(
    tree: Tree, source: Path, rel: str, when: str, what: str, person: str | None = None
):
    shutil.copyfile(source, tree.path(rel))
    tree.note(rel, when, what, person)


def write(
    tree: Tree, rel: str, when: str, text: str, what: str, person: str | None = None
):
    tree.path(rel).write_text(text)
    tree.note(rel, when, what, person)


def build(root: Path) -> list[dict]:
    """Write the tree into root; returns what is where."""
    import nbformat
    import zarr
    from PIL import Image

    tree = Tree(root)
    fixtures = HERE

    # Ada Example's decks on the RDM challenge, three versions, and the rest of
    # that material in other formats (E1, E2, E3)
    rdm = "adhoc/rdm-challenge/ada-example"
    deck(
        tree,
        f"{rdm}/modama-gui/kickoff-v0.1.pptx",
        "2026-02-23T10:00:00",
        "Modama GUI project kickoff slides (v0.1)",
        ["Goals", "Plan", "Team"],
        ADA,
    )
    deck(
        tree,
        f"{rdm}/modama-gui/kickoff-v0.2.pptx",
        "2026-02-24T09:30:00",
        "Modama GUI project kickoff slides (v0.2)",
        ["Goals", "Plan", "Team", "Risks"],
        ADA,
    )
    deck(
        tree,
        f"{rdm}/modama-gui/midterm-review-v0.1.pptx",
        "2026-06-29T15:00:00",
        "Modama GUI midterm review (v0.1)",
        ["Status", "Demo", "Next steps"],
        ADA,
    )
    document(
        tree,
        f"{rdm}/modama-gui/final-report.docx",
        "2026-11-30T12:00:00",
        "Modama GUI: final report",
        "What the RDM challenge project built.",
        ADA,
    )
    copy(
        tree,
        fixtures / "office/tests/fixtures/pdf_info/testPDF.pdf",
        f"{rdm}/microscope_metadata_extraction/write-up.pdf",
        "2026-07-10T08:00:00",
        "PDF write-up (copied test file)",
        ADA,
    )
    Image.new("RGB", (32, 24), (40, 90, 160)).save(
        tree.path(f"{rdm}/images/overview.png")
    )
    tree.note(f"{rdm}/images/overview.png", "2026-02-20T11:00:00", "PNG image", ADA)
    # macOS AppleDouble files beside it: left out of the index on purpose (E12)
    tree.path(f"{rdm}/images/._overview.png").write_bytes(
        b"\x00\x05\x16\x07\x00\x02\x00\x00" + b"Mac OS X        " + bytes(10)
    )
    tree.note(
        f"{rdm}/images/._overview.png",
        "2026-02-20T11:00:00",
        "AppleDouble header (macOS Finder metadata)",
        ADA,
    )

    # NumPy files of 2025 and before, by several people (E7, E8)
    npy(
        tree,
        "projects/thin-films/ben-sample/2025/strain-map.npy",
        "2025-03-14T16:20:00",
        (8, 8),
        BEN,
        "strain map",
    )
    npy(
        tree,
        "projects/thin-films/ben-sample/2025/thickness.npy",
        "2025-11-02T09:05:00",
        (16,),
        BEN,
        "thickness profile",
    )
    npy(
        tree,
        "projects/thin-films/cleo-test/2025/fit-result.npy",
        "2025-07-21T13:45:00",
        (4, 3),
        CLEO,
        "fit result",
    )
    npy(
        tree,
        "projects/thin-films/cleo-test/2024/old-fit.npy",
        "2024-12-30T17:00:00",
        (4, 3),
        CLEO,
        "fit result of 2024",
    )
    npy(
        tree,
        "projects/thin-films/ada-example/2025/calibration.npy",
        "2025-01-08T08:00:00",
        (2, 2),
        ADA,
        "calibration",
    )

    # Sessions at the Spectra microscope (E9)
    for day, kind in (("2026-01-15", "STEM HAADF"), ("2026-03-02", "TEM bright field")):
        s = f"adhoc/spectra-300/session-{day}/raw"
        for n in (1, 2):
            tiff(
                tree,
                f"{s}/image_{n:03d}.tif",
                f"{day}T1{n}:00:00",
                f"Thermo Fisher Spectra 300, {kind}, 300 kV, operator {BEN}",
                BEN,
            )
        write(
            tree,
            f"adhoc/spectra-300/session-{day}/README.md",
            f"{day}T18:00:00",
            f"# Session {day}\n\nSpectra 300, {kind}. Operator: {BEN}.\n",
            "session description",
            BEN,
        )

    # Electron holography, two projects (E10)
    for project, day, person in (
        ("magnetic-skyrmions", "2025-03-04", CLEO),
        ("dopant-profiles", "2025-09-12", ADA),
    ):
        s = f"projects/{project}/holography-{day}/raw"
        for n in (1, 2, 3):
            tiff(
                tree,
                f"{s}/hologram_{n:03d}.tif",
                f"{day}T10:0{n}:00",
                f"off-axis electron hologram, biprism 120 V, Titan Holo, {person}",
                person,
            )
        write(
            tree,
            f"projects/{project}/holography-{day}/README.md",
            f"{day}T17:00:00",
            f"# Electron holography, {project}\n\nOff-axis holograms by {person}.\n",
            "session description",
            person,
        )

    # A series of frames: one acquisition, 12 files (to become one dataset once
    # series are recognised)
    for n in range(12):
        npy(
            tree,
            f"projects/thin-films/ben-sample/2025/scan/frame_{n:04d}.npy",
            "2025-05-05T12:00:00",
            (4, 4),
            BEN,
            f"frame {n} of a scan",
        )

    # A notebook, a Python environment, a Zarr store, NeXus
    nb = nbformat.v4.new_notebook()
    nb.cells = [
        nbformat.v4.new_markdown_cell("# Hologram reconstruction"),
        nbformat.v4.new_code_cell(
            "import numpy as np\nphase = np.angle(np.fft.ifft2(sideband))"
        ),
    ]
    nbformat.write(
        nb, tree.path("projects/magnetic-skyrmions/analysis/reconstruct.ipynb")
    )
    tree.note(
        "projects/magnetic-skyrmions/analysis/reconstruct.ipynb",
        "2025-04-01T14:00:00",
        "Jupyter notebook: hologram reconstruction",
        CLEO,
    )
    write(
        tree,
        "projects/magnetic-skyrmions/analysis/.venv/pyvenv.cfg",
        "2025-03-30T09:00:00",
        "home = /usr/bin\nversion = 3.14.0\n",
        "Python environment (collapsed into one dataset)",
        CLEO,
    )
    write(
        tree,
        "projects/magnetic-skyrmions/analysis/.venv/lib/python3.14/site-packages/x.py",
        "2025-03-30T09:00:00",
        "x = 1\n",
        "a file inside the environment",
        CLEO,
    )
    store = tree.path("projects/thin-films/ben-sample/2025/maps.zarr")
    zarr.create_array(store, shape=(4, 4), chunks=(2, 2), dtype="float32", fill_value=0)
    tree.note(
        "projects/thin-films/ben-sample/2025/maps.zarr",
        "2025-06-06T06:00:00",
        "Zarr array (one dataset)",
        BEN,
    )
    for f in store.rglob("*"):
        if f.is_file():
            tree.times[f] = stamp("2025-06-06T06:00:00")
    copy(
        tree,
        fixtures / "pydata/tests/fixtures/nexus_examples/example.h5",
        "projects/dopant-profiles/nexus/example.h5",
        "2025-10-10T10:10:00",
        "NeXus file (copied test file)",
        ADA,
    )

    other_words(tree)
    em(tree)
    tree.finish()
    return tree.entries


def other_words(tree: Tree) -> None:
    """Data in other words than the questions that look for it (E15 onwards): German, an
    abbreviation, a description of the content, prose about what went wrong."""
    write(
        tree,
        "projects/thin-films/ben-sample/2025/notizen/probenpraeparation.md",
        "2025-02-10T16:00:00",
        "# Probenpräparation NiO-Schicht\n\n"
        "FIB-Lamelle aus der NiO-Schicht geschnitten und mit Argon-Ionen auf etwa"
        " 50 nm gedünnt. Am rechten Rand ist die Lamelle gerissen; für die"
        " Holographie reicht der linke Teil.\n",
        "lab notes in German: sample preparation",
        BEN,
    )
    eels = "projects/thin-films/cleo-test/2026/eels-nio-mgo"
    write(
        tree,
        f"{eels}/README.md",
        "2026-04-20T17:30:00",
        "# EELS of the NiO/MgO interface\n\n"
        "Spectrum images across the interface, 0.25 eV per channel, O K and Ni L2,3"
        f" edges. Operator: {CLEO}.\n",
        "session description, with an abbreviation only",
        CLEO,
    )
    npy(
        tree,
        f"{eels}/si_001.npy",
        "2026-04-20T15:00:00",
        (4, 4, 8),
        CLEO,
        "spectrum image",
    )
    write(
        tree,
        "projects/catalysis/cleo-test/session-2026-05-12/README.md",
        "2026-05-12T18:00:00",
        "# Pt on CeO2\n\n"
        "HAADF-STEM of Pt nanoparticles on CeO2 after reduction at 400 °C; atomic"
        " columns resolved in the particles and in the support.\n",
        "session description, the content in its own terms",
        CLEO,
    )
    for n in (1, 2):
        tiff(
            tree,
            f"projects/catalysis/cleo-test/session-2026-05-12/raw/haadf_{n:03d}.tif",
            f"2026-05-12T1{n}:00:00",
            f"HAADF-STEM, Pt/CeO2, operator {CLEO}",
            CLEO,
        )
    document(
        tree,
        "projects/thin-films/ben-sample/2026/sputter-run-2026-02-03.docx",
        "2026-02-03T19:00:00",
        "Sputter run 2026-02-03",
        "The NiO target arced after 20 minutes. On cooling the substrate cracked,"
        " and the layer peeled off at the edges. Next run: lower power, slower"
        " cooling.",
        BEN,
    )


def em(tree: Tree) -> None:
    """Electron microscopy files, copied from modama-formats-em's test files when it is installed (E4, E5, E6)."""
    try:
        import modama_formats_em
    except ImportError:
        return
    fixtures = Path(modama_formats_em.__file__).parent
    dm = fixtures / "dm/tests/fixtures"
    ben = "projects/thin-films/ben-sample/2025/dm"
    copy(
        tree,
        dm / "cl_image_dm4/test-MonarcCL_mono-image.dm4",
        f"{ben}/cathodoluminescence.dm4",
        "2025-04-11T10:00:00",
        "Gatan DM4 image (copied test file)",
        BEN,
    )
    copy(
        tree,
        dm / "rgba_image_dm4/test-8.dm4",
        f"{ben}/overview-rgb.dm4",
        "2025-04-11T10:30:00",
        "Gatan DM4 image (copied test file)",
        BEN,
    )
    copy(
        tree,
        dm / "stem_image_dm3/test_STEM_image.dm3",
        "projects/thin-films/cleo-test/2024/stem.dm3",
        "2024-11-20T15:00:00",
        "Gatan DM3 image (copied test file)",
        CLEO,
    )
    merlin = fixtures / "merlin/tests/fixtures/single_frame"
    session = "adhoc/spectra-300/session-2026-03-02/merlin"
    for suffix in ("hdr", "mib"):
        copy(
            tree,
            merlin / f"Single_1_Frame_CounterDepth_6_Rows_256.{suffix}",
            f"{session}/scan_1.{suffix}",
            "2026-03-02T14:00:00",
            f"Merlin acquisition, {suffix} (copied test file)",
            BEN,
        )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    root = Path(args[0])
    if root.exists() and any(root.iterdir()):
        print(f"{root} is not empty", file=sys.stderr)
        return 2
    root.mkdir(parents=True, exist_ok=True)
    entries = build(root)
    manifest = root.parent / "sampletree.json"
    if manifest.exists():
        print(f"{manifest} is replaced", file=sys.stderr)
    try:
        import modama_formats_em  # noqa: F401

        em = True
    except ImportError:
        em = False
    licences = (
        "Made up for this tree: MIT. Copied test files keep their licence, stated beside"
        " them in modama-formats-common"
        + (
            " and modama-formats-em (the DM and Merlin files: RosettaSciIO's,"
            " GPL-3.0-or-later)"
            if em
            else ""
        )
        + "."
    )
    manifest.write_text(
        json.dumps(
            {
                "version": VERSION,
                "root": root.name,
                "with modama-formats-em": em,
                "licences": licences,
                "entries": entries,
            },
            indent=2,
        )
        + "\n"
    )
    print(
        f"{len(entries)} entries in {root}; what is where: {manifest}", file=sys.stderr
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
