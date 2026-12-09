# Writing a format collection

> **Out of date in parts.** This guide was written for Modama's prototype (branch
> `crawler` of modama-rdm/modama). The layout, the `Format` interface, the rules for
> what to read and keep, the fixtures and the checklist hold. What it says about the
> process does not yet: paths under `python/crawler/`, OpenSpec changes,
> `modama-chain browse` and the search stack, `dc:` fields (now the fields of
> `docs/record.md`), and "crawl" for what is now a walk by `modama-formats records` or
> an index. It will be rewritten with the new way of working.

A collection is a directory with this layout; copy it and rename:

```
<name>/
  __init__.py        # COLLECTION = Collection("<name>", [Format(), ...], mime_files=(HERE / "<name>.xml",))
  <name>.xml         # XDG shared-mime-info rules: globs, magic, sub-class-of (optional)
  tests/
    __init__.py
    test_fixtures.py # one line: from modama_formats.testing import test_coverage, test_fixture, test_manifest  # noqa: F401
    fixtures.toml    # provenance of every fixture: purpose, validity, licence, source, optional generator
    fixtures/<name>/ # fixture directories holding only wild files (or generated at test time)
    expected/        # recorded recognition results, one JSON per fixture, recorded on first run
    generate.py      # generators for fixtures that a real producer writes at test time (optional)
```

Register it in `pyproject.toml` under `[project.entry-points."modama.formats"]` as
`<name> = "<package>:COLLECTION"`; the collection's name must be unique.

`skeleton/` beside this file is that layout as a working collection: one made-up format
(a header with its frame file), its MIME rules, recognition, extraction, two fixtures
and one test per checklist rule it shows. It has no entry point, so no crawl enables
it, and the crawler's suite runs its tests, so it stays current. Copy it to start.
`modama_formats_common/structured` is a small real area to read next,
`modama_formats_em/dm` the most complete.

The workflow around this file (talking with the person about sample files, a spec,
building, an independent review, the hand-over) is the skill
`/.claude/skills/format-collection/SKILL.md`, a plain document too for those who do
not use skills.

## Core requirements

Each with the test that checks it.

A format:

1. Single-file types are rules in the XML; Python only says what the XML cannot (files
   that belong together, a folder that is one dataset). Test: `test_coverage`, every
   glob, magic rule and format of yours fires on a representative fixture.
2. Every fixture has a manifest entry with purpose, validity, licence and source
   ("Fixtures" below). Test: `test_manifest`.
3. Its recognition and extraction are recorded and reviewed. Test: `test_fixture`
   against `expected/<fixture>.json`.
4. A spec per format (`python/crawler/openspec/`, `formats/<area>/spec.md`) with
   scenarios, and one test per scenario, named after it.
5. Every item of the checklist at the end of this file, each with its test.

A library (a package of collections):

6. A package `modama-formats-<domain>`, imported as `modama_formats_<domain>`, its
   collection `<domain>`, its formats' ids `<domain>/<format>`, with the entry point
   above. One subpackage per area, each with its own `COLLECTION` for its tests; the
   package's `COLLECTION` joins their formats and MIME files (`PARTS` in
   `modama_formats_common/__init__.py`). Test: `modama-formats records --verbose` on
   a fixture names your ids.
7. Its readers are dependencies of the package, pinned exactly with a comment saying
   why that version, the current release looked up on PyPI (not recalled), with wheels
   for Python 3.14 (the crawler's image is `python:3.14-slim-trixie`). Every new
   dependency is named in the hand-over.
8. A README with one table row per format (what it is recognised as, what is
   extracted, an example summary line), a link to the "Values and units" principles of
   `python/modama-formats-em/README.md`, and the setup and test commands.
9. `LICENSE` for the package; `LICENSE.fixtures` beside fixtures under another
   licence, saying where each comes from and what was cut.
10. A `[test]` extra with what its tests need beyond the crawler's.
11. Tests that select their own collections. The plugin runs a collection's fixtures
    with its own definitions and the core's only. A test of yours that walks a tree
    passes `collection_tests.collection.formats`, not everything installed: otherwise
    another package that starts to claim the same files changes your results (the
    crawler's `tests/test_runs.py` counted extractions of whatever was installed,
    and changed when `common/text` began to extract `.txt` files).

## Step by step

**(a) A format in an existing library**, for example a new EM format in
`python/modama-formats-em`:

1. Talk with the person who has the files first: what they are, which program wrote
   them, how they belong together, which reader the field uses (the skill's first
   step). Look at real ones with `modama-chain browse` if the search stack runs.
2. Write the spec: an OpenSpec change in `python/crawler/openspec/changes/` with the
   scenarios (`AGENTS.md`, "OpenSpec").
3. Copy `skeleton/` to `src/modama_formats_em/<area>/`; rename the collection to the
   package's (`em`), the types, the format class, the fixtures; import the area in the
   package's `__init__.py` and add it to `PARTS`.
4. Find fixtures: the reader's own test files are often the best (check and record
   their licence), or generate them with the program that writes the format.
5. Write the tests from the scenarios, then the code, until `pytest src` in the
   package passes. The first run records `expected/*.json` and fails: read them, then
   run again. A recorded `"error"` is right only for a fixture that is
   invalid-by-design; otherwise delete the file and fix the code first.
6. A row in the package's README; the dependency, if any, in its `pyproject.toml`;
   the format's item in `python/crawler/BACKLOG.md`, if it has one.
7. "Testing a format" below, all of it; then the review and the hand-over (the skill).

**(b) A new library**: as (a), but first the package: copy the layout of
`python/modama-formats-common` (`pyproject.toml` with the entry point and the
`[test]` extra, `src/modama_formats_<domain>/__init__.py` with an empty `PARTS`,
`README.md`, `LICENSE`), install it next to the crawler
(`uv pip install --python <venv>/bin/python -e "python/modama-formats-<domain>[test]"`),
and check that `modama-formats records --verbose` on any folder still runs. For the
search stack, a new package needs the same wiring as `em` and `common`: a build
context in `/prototypes/search-stack/docker-compose.yml` (services `crawler` and
`browse`), its install in `crawler.Dockerfile`, and its `src` mounted into `browse`,
so that the browser shows a change without a build.

## Rules first, Python second

Single-file types go into the XML, as valid shared-mime-info rules. Name a
type after one already used in the wild for the format (R25: an official one,
else an established unofficial one). Look it up by extension and by the
format's name in Debian's list (`grep -i '<ext>' /etc/mime.types`, package
`media-types`), in the types desktop applications declare
(https://wiki.debian.org/MimeTypesSupport/PackageList: Gwyddion's EM types, silx's
HDF5/NeXus/NumPy types and many more), and in shared-mime-info, vendored here as
`core/freedesktop.org.xml` (`modama-formats records --verbose` on a folder
with a sample file shows the type it gives today in `dc:format`); a hit may be
another format of the same extension (`.mrc` in Debian's list is
`application/marc`, library records). If none exists, use an unofficial
`application/x.<name>` type of our own (R25). Never leave a format on a
misleading generic type such as `text/plain` for a text header with
binary frames. Where a vendored upstream definition is wrong for us, curate it
in `core/er-c.xml` by forcing a content check (a tie), not by editing
`freedesktop.org.xml`. Python is
for what the XML can't say: several files that belong together, a directory
that is one dataset. A format is a class:

```python
from modama_formats.formats import DIRECTORY, Collection, Dataset, Directory, Format


class Pair(Format):
    type = "application/x.example"  # the MIME string of the datasets it produces
    display_name = "Example Pair"  # in dc:subject; default: the type's <comment>
    priority = 60  # 0..100, the XDG scale; higher runs first
    reacts_to = frozenset(
        {"application/x.example-header"}
    )  # MIME types present, or {DIRECTORY}
    collection = False  # True if it adopts child datasets (nesting)

    def recognize(self, d: Directory):
        # d.phase is "pre" (names and sizes only; return a collapsed dataset to stop the descent)
        # or "post" (entries with MIME types, d.children = datasets of subdirectories)
        for header in d.of_type("application/x.example-header"):
            data = d.read(header, 64 * 1024)  # the only I/O, counted per file
            raw = d.entry("the-name-the-header-says")  # a sibling, or None
            if raw is None:
                d.warn(
                    header.rel, "raw file missing"
                )  # reported, the header stays a single file
                continue
            yield Dataset(
                anchor=header.rel,
                members=(header.rel, raw.rel),
                basis="header names the raw file",
            )
```

Rules: claim only entries of `d` and whole child datasets (`parts=`); never
open files yourself; keep `recognize` fast: a call over 5 s per directory is
logged as slow (nothing stops a call that hangs yet).

### A file that is not of its name's type

A glob decides a type without reading the file, so a text file named like
your format's files gets your type. Your format can check the file's first
bytes and say it is not of that type (change `recognition-checks-content`):

```python
class Workspace(Format):
    type = "application/x.example-workspace"  # *.exw in the XML, a name rule only
    priority = 61  # above the formats that are to claim its files' new types
    reacts_to = frozenset({type})

    def recognize(self, d: Directory):
        for e in d.of_type(self.type):
            # The signature only, as a content rule would test it; never parse to decide
            if d.read(e, 4) != b"EXW1":
                # The file gets the type it has without its name rule, for the
                # formats after this one and as a single file; the reason goes
                # into its dataset's basis
                d.not_of_type(e, "no EXW1 header")
                continue
            yield Dataset(anchor=e.rel, basis="EXW1 header")
```

- Only a type that one name rule gave is dropped. A file typed by its content
  keeps its type, and the crawl warns: the content rule is too weak.
- Decide what is broken by the files around it before you check: K2IS groups
  a `.gtg` with its 8 sector files whatever the `.gtg` holds (a broken
  capture, reported at extraction), and checks only a `.gtg` without them.
- The core finds the new type with a read that does not count against your
  read limit. A read error there keeps the file's type and warns at it
  (`d.cannot_read`), and the directory is recognised again next crawl; your
  call goes on. Catch `OSError` around your own `d.read` of each file and
  call `d.cannot_read(e, error)`, then go on with the next file
  (`modama_formats_em.dm.header`, the skeleton): so one file's read error
  does not decide the others' outcome, and a read refused over your read
  limit (below) skips that file only. An exception out of `recognize`
  discards all of your datasets of the directory.
- A file of your type that is odd but kept (a variant nobody has seen yet)
  can be flagged for a person with `d.note(e, "file of interest: …")`: the
  note goes into its dataset's basis, its type stays.
- A file or child dataset that a format which ran earlier claimed is not
  offered to yours: it is not in `d.entries`, `d.of_type` or `d.entry`, nor
  in `d.children`. A file you name without them, and another format claimed,
  rejects your dataset with an "already claimed" warning.
- `d.claimed` maps the name of each such file to the format that claimed it.
  Where your dataset needs a companion (a raw file, a frame or sector file)
  that is not offered, look there before you call it missing, and if it is
  there, call `d.claimed_elsewhere(anchor_rel, name)`: it warns in the one
  fixed wording that ends in `two formats want it`, by which the cases are
  collected to develop rules for them (decision 344; `em/empad`, `em/merlin`,
  `em/k2is`).
- Order: a format that runs before yours does not see the new type. Give
  yours a higher priority than the formats that are to claim the new types.
- A reader has two forms, both within your format's read limit per file:
  1 MiB of each file in one call, however many files the folder holds, or
  more where the format declares it, `read_limit = 4 << 20` as a class
  attribute, an explicit number for review (`common/hdf5links`). Past
  64 KiB of one file through `d.read` the crawl warns
  `read more than 64 KiB`, for review; a read that would pass the limit is
  refused with an `OSError` (`BudgetExceeded`), warned
  `over its read limit`, and so is every later read of that file in the
  call (change read-limit-per-file). `d.read(e, n)` gives a file's first
  bytes. Where recognition needs a library to parse a
  file (h5py for an HDF5 file's links), `d.inspect(entries, fn)`
  runs `fn(f)` on each file in the crawl's worker processes, one folder at a
  time, with a time limit enforced from outside, and returns one outcome per
  file (`modama_formats.inspection`): `fn` is a module-level function that
  gets a read-only file object with the read limit per file, closes what it
  opens on it (`with h5py.File(f, "r", locking=False) as h5:`), and returns
  plain data. Both readers open a file only as a regular file, never through
  a symlink it may have become since the listing (`files.regular`). An
  inspection that fails, times out or kills its process leaves a warning
  with the marker `not inspected` and the directory is recognised again
  next crawl (decision 340); one over the read limit leaves a warning; a read
  the file system did not answer keeps the folder's stored datasets
  (`common/hdf5links`; change hdf5-links, design D5).
  The crawl warns when a format that ran earlier reacts to a dropped file's
  new type; it cannot tell for formats that react to `DIRECTORY`.
- A changed priority needs a new recognition `version`: priorities are not
  part of the rule set's fingerprint, and a directory taken over from the
  last crawl keeps the outcome of the old order, types included.

## Extracting metadata

To see what a format makes of real files while you write it: `modama-chain browse` in the search stack (`python/search-chain/README.md`, "browse"). Pick a file, and the page shows its dataset, the record and how the warehouse and Matchmaker will show it, computed by the checkout's code; an edit to the format shows on the next reload, without a build or a crawl. "Save for Claude" keeps a view, with a message, for a chat about it.

What to keep (@weber, decisions 129 and 230): what the file says, without editorializing. With a reader that maps metadata to standard names (RosettaSciIO), take its original metadata first, complete but for GUI settings and large arrays, and the mapped metadata as a second, labelled section; where they disagree, the original wins. Interpreting metadata across vendors is out of scope: the user makes their own sense of what the file says (`python/modama-formats-em/README.md`, "Values and units").

That strictness is for scientific data and measurements, where a mixed-up or reinterpreted value can mislead with real consequences. Office documents and other prose need not be as strict: their text may be rendered, for example converted to Markdown that keeps the title, headings, lists and emphasis, since a title shown wrongly or missing does little harm, and the transformation is plain text work (@weber, 2026-11-14, 369; decision log).

Keep every entry the file has, minus a skip list, never a list of wanted entries (@weber, 2026-11-12, for all formats: "we may encounter new and different tags in different files. So we don't keep a positive list, but a negative 'skip these' list"). A header with key/value lines keeps all its keys; a tag tree keeps all its tags; the skip list (GUI settings, placeholders, and content not suitable for text display: too large, such as long arrays and very long strings, or binary, such as raw bytes, unread arrays and text full of control characters) is one named list per format, documented in its spec with examples; the size and binary checks are the same for every format (`modama_formats.formats.values.textual`). A summary line's few chosen entries are the only positive list. Test it with an entry nobody has seen before: it must arrive in the values.

A format may also read metadata from its datasets' files, after recognition:

```python
from modama_formats.formats import Extracted


class Pair(Format):
    ...

    def extract(self, dataset, root):
        header = root + dataset.anchor  # a member's path on disk: root + member
        ...
        return Extracted(
            # "key value" phrases, the start of dc:description
            summary=["scan 256 x 256", "exposure 1 ms"],
            subjects=["4D-STEM"],  # short terms for dc:subject; required, [] if none
            values={"scan": [256, 256], "exposure_s": 0.001},  # stored, not rendered
        )
```

`extract` runs in a worker process with a time limit, without database
access; plain JSON values only. It may open the members itself, unbuffered
(`open(path, "rb", buffering=0)`), or with a 64 KiB buffer and readahead off
for a library that reads in tiny pieces (see the README's pitfalls). To use
the field's reader on what you read, never letting it open the file itself:
hand it your handle (`modama_formats_em.dm.parsed` gives RosettaSciIO's DM
reader class its own buffered handle, readahead off), or read the bounded
header unbuffered and hand it `io.BytesIO(data)` (`dm.parsed_from` on a
ZIP member in `em/dmwx`). It reads
the dataset's members only: a change to any other file would not bring it to
run again. The one exception is a collapsed dataset, which has no members:
its extractor reads below its anchor what its format's
`collapsed_state(path)` covers, a digest of those files' names, sizes and
times that goes into the dataset's stamp at every crawl, also when the
folder's listing is unchanged (`modama_formats_common.pydata.Zarr`: every
metadata file of a Zarr store, never a chunk; change `zarr-stores`). If it raises, crashes or runs over the limit, the dataset keeps a
basic description and the crawl reports a warning; the next crawl tries again.
Return `None` if there is nothing to extract. There is no version to raise
when the output changes: a change to the installed code (yours, or a library
it uses) changes the crawl's extractor identity, and the next crawl extracts
every dataset again. The fixture tests record each fixture's extraction next
to its recognition result, so a change of output shows as a diff to review.

## Fixtures

Every file-specific rule you write needs at least one *representative*
fixture: a realistic file as found in the wild, or one written at test time
by the software that writes the format in practice. Reproducers for invalid or
incomplete files are the only exception from realism. A broken or misnamed file is
a fixture of its own too, with `validity = "invalid-by-design: <why>"`
(`em/mrc`'s `misnamed`), not bytes built inside a test, so that its recorded result
is reviewed with the others. A wild file too large or
not to be published whole may be cut to the bytes your rules and extractor read,
with the cut in `validity` and the tool that cut it beside the manifest
(`modama-formats-em`'s K2IS `capture52`). A generated fixture must come out the
same on every run, or its recorded result changes from run to run: no times, random
ids or unseeded randomness in what the generator writes (fixed dates, fixed seeds;
`mrcfile.new` writes the time into a label, which the generator then overwrites).
Manifest entry:

```toml
[pair]
purpose = "representative"        # or "reproducer"
validity = "vendor-written"       # or "validated-by: <tool>", "second-reader: <library>", "parser-only", "invalid-by-design: <why>"
licence = "CC0"
source = "where it came from, or what generated it"
generator = "package.tests.generate:pair"   # optional: writes the fixture into the given directory
```

A sha256 in `source` says which file it is of: the download (an archive, a whole
file before the cut) or the fixture file as committed, each named
(`modama_formats_em/mrc/tests/fixtures.toml`).

Run `pytest <name>/tests` once: a fixture without a recorded result is recorded
and its test fails asking for a review; review `expected/*.json`, commit. From
then on `pytest` compares against them, checks the manifest both ways, and
fails if one of your globs, magic rules or formats never fires on a
representative fixture. After a rule change, `pytest --regen-expected
<name>/tests` rewrites the results and fails naming what changed, so that the
diff gets reviewed before it is committed. Your tests run with your definitions
and the core's only, whatever else is installed.

Try a directory by hand: `modama-formats records --verbose PATH`. A generated
fixture is not on disk in `fixtures/`; after `pytest --basetemp /var/tmp/<you>/pytest`
it is in `/var/tmp/<you>/pytest/test_fixture_<name>_0/<name>/`.

## Testing a format

In the package's folder, with the venv of the README's setup (in a worktree, a venv of
your own: `python/crawler/AGENTS.md`, "Parallel coding agents"):

```bash
pytest src                          # the fixtures, the manifest, the coverage rule, your tests
TZ=Europe/Berlin pytest src         # once more in another time zone: dates as the file writes them
pytest -s src/<package>/<area>      # with each description and the bytes read, where a test prints them
modama-formats records --verbose src/<package>/<area>/tests/fixtures
```

What the tests must hold, beyond the fixtures (the skeleton has one of each):

- **Bytes read**: a large generated file (a header padded to MiBs, a sparse data file
  of a GiB) and the bytes the extraction reads, `modama_formats.testing.bytes_read`
  (`rchar` of `/proc/self/io` before and after, less the read of it, exactly; run the
  extraction once before, so that imports do not count); the bound is what the format
  needs, not the file's size (`skeleton/tests/test_extract.py`). Use that helper, not a
  copy of your own. A library that claims to read lazily is measured, not trusted.
- **An entry nobody has seen**: add a made-up entry to a fixture; it must arrive in
  `original_metadata`.
- **The name lies**: a text file with your format's name gets the type it has without
  the name; a renamed copy without its extension is still recognised by its content,
  where you have a magic rule (the walk only reads a file whose name does not decide).
- **Before and after on real files**: `modama-formats records --verbose` on the real
  folder you were given, and `modama-chain browse` in the search stack, before your
  change and after it (`python/search-chain/README.md`, "browse").

Then the crawler's suite (`pytest` in `python/crawler`; its tests use every installed
package) and the lint as CI runs it, `uvx pre-commit run --all-files` from the
repository root, after `git add` of your new files (README, "Running tests").

## Lessons from the EM formats

A checklist for every new format, from what `modama-formats-em` taught (where each comes from in brackets; the decision log is `design/architecture.md`).

- [ ] **The established reader**: read each format with its field's standard library (Pillow or tifffile, h5py, zarr, nbformat, the office libraries, pypdf, PyYAML …), a dependency of your collection, pinned as `modama-formats-em` pins RosettaSciIO and flagged in the hand-over; a parser of your own only where no established reader exists. Where the reader fails on real files, work around it here, with a test from the real case, and record its bug in `python/crawler/BACKLOG.md`, "Sync with upstream", as *worked around here*. (@weber 2026-11-12: "new dependencies are no issue … don't build unusual things just to save on dependencies"; "if an upstream reader struggles with real world files … we 'get it done' somehow and take note"; decision log; dm, merlin, blockfile use RosettaSciIO, and the Merlin header is read in Latin-1 by us)
- [ ] **What the file says, without editorializing**: no rounding (a float32 header value goes out as the reader widens it to a Python float, `11.399999618530273` for a stored 11.4, as the DM reader's `18.325349807739258`), no unit guessed from a value's size or converted, no number from one entry joined with a unit from another; interpreting metadata across vendors is out of scope. (@weber 2026-11-11; decision log 2026-11-12, 230; `modama-formats-em` README, "Values and units")
- [ ] **`original_metadata`**: flat dotted names (`a.b[2].c`) to values as found, every entry the file has minus one skip list per format (GUI settings, placeholders, values not suitable for text), never a list of wanted entries; the skip list is named in code and in the spec, with examples. (decision log 2026-11-12, "minus a skip list per format"; decisions 129, 235)
- [ ] **`mapped_metadata`**: what we compute (frame count, scan size) or a reader maps to standard names, a second, labelled section; where it disagrees with the original, the original wins. (230; Merlin, EMPAD)
- [ ] **Not suitable for text** is one shared check: `modama_formats.formats.values.textual(value)` (more than 16 items, more than 1,000 characters, control characters, bytes, arrays that are not numbers). Don't write your own. (@weber 2026-11-12)
- [ ] **Credentials are skipped, best effort**: a value that `modama_formats.formats.values.credential(name, value)` flags (a name such as `password`, `token`, `api_key`, `DB_PASS`, `SMTP_PW`, or one that holds a URL with a password; a text such as `POSTGRES_PASSWORD=…`, `--requirepass …`, a URL with a password, `Basic …`, a private key's `-----BEGIN … PRIVATE KEY-----`, a token with a documented prefix: `ghp_`, `glpat-`, `xoxb-`, `AKIA` …) stays out of `original_metadata` and the summary line, counted in `mapped_metadata`; a record is seen by more people than the file. A file's text is checked line by line with `credential_line` (`modama_formats_common.written`). (review of change `common-structured`, 2026-11-12; review of change `text-as-written`, 2026-11-13)
- [ ] **Empty values are kept** in the values, as the file has them (`""`, `[]`). (decision 161; `test_extract.py` of Merlin, EMPAD, K2IS)
- [ ] **A test with an entry nobody has seen**: it must arrive in `original_metadata`. (the skip-list rule above)
- [ ] **The summary line**: a few chosen entries as found (Merlin's line of five: `Frames in Acquisition (Number) 1, frame 256, 256, Counter Depth (number) 6, Merlin Quad, 15/04/2021 14:43:23`), text bare, a number after its name (`Exposure Time (s) 2.0`), a 0 left out only where the format writes 0 for "no value" (GMS's `STEM Camera Length`, `dm` `test_a_placeholder_zero`; a block file's `Scan_rotation`), kept where 0 is a value (a mode or a code: MRC's `mode 0` is int8), decided per entry and named in the spec (the skeleton's `phrase` drops every 0, right for its made-up header only), no words or units of ours, with these exceptions: a number whose reader gives no unit says so, "(unit unknown)" (@weber, 2026-11-11; EM README, "Values and units"; EMPAD's exposure time); a document whose metadata can't be read because it is encrypted has the summary line "(encrypted)" (@weber, 2026-11-12, 242b; office: PDF, OpenDocument); an HDF5 file's links to other files are counted at the end of its line, `external_links 441, dangling 396` (also `virtual_sources`, `elsewhere`; 0 left out), and listed in its values as runs, `entry.data.data_000001 … data_000441.external_link: ["scan_00026_data_000001.h5 … scan_00026_data_000441.h5", "/entry/data/data"]`: the counts' names, the key's ` … ` and `external_link`/`virtual_sources` are ours, the names and paths as written (@weber, 2026-11-13, 331: "pointing out dangling ones is clearer"; change hdf5-links, `common/hdf5links`). It is the only positive list. (`dm.HEADLINE`; 228, 231)
- [ ] **The values become the record's second description**, one `name: value` line each, sorted by name, empty values left out there: names and values must read well that way. (234, change `tags-in-the-record`)
- [ ] **A text file that stands for itself gives its text instead** (`values["text"]`, through `modama_formats_common.written`: as written up to 4,096 characters, else head and tail, a line that may hold a credential left out); the record's second description is then the text, not the tag lines. (change `text-as-written`)
- [ ] **Read only what is needed**: headers, never a whole large file; the tree is on NFS, about 1.5 million files, some of hundreds of GB. Unbuffered reads, or a 64 KiB buffer with readahead off for a reader that reads in tiny pieces (README, "Pitfalls", F12, F14). `extract` runs with a time limit. Count the bytes read in a test (`modama_formats.testing.bytes_read`). (@weber 2026-11-12; block files: the header plus one buffer)
- [ ] **Recognition reads little of each file**: a header's first bytes, at most 64 KiB of one file (more is flagged, `read more than 64 KiB`), never past the read limit of 1 MiB unless the format declares a larger `read_limit`; every `d.read` in an `except OSError` that calls `d.cannot_read` and goes on with the next file, with a test that a file over the limit is skipped while the others are recognised. ("A file that is not of its name's type" above; change read-limit-per-file; `em/mrc`, the skeleton)
- [ ] **Time-zone independent output**: a date and time as the file writes it, without a reader's conversion to the local time zone, and a test under another `TZ`. (`modama_formats_em.blockfile`, `test_the_acquisition_time_as_written`)
- [ ] **Recognition by content where names lie**: a glob plus magic, a subtype (`sub-class-of`) where one exists, and `d.not_of_type` to fall back to the type the file has without its name rule. ("A file that is not of its name's type" above; DM by header whatever the name, `.blo` without `IMGBLO`)
- [ ] **Fixtures**: public test data with licence and source in `fixtures.toml`, or generated at test time by the software that writes the format; small (cut to what the rules and extractor read if need be, the cut in `validity`); no copyrighted content without a licence. (Fixtures above; @weber 2026-11-12: "Use publicly available test data")
- [ ] **One test per spec scenario**, named after it. (`tests/test_mime.py`; AGENTS.md, "Writing tests")
- [ ] **No version to raise**: any change to the installed code changes the extractor identity, and the next crawl extracts every dataset again. Expect that cost with every merge. (`identity.py`, "Extracting metadata" above)
- [ ] **Look at real files** with `modama-chain browse` before and after. (`python/search-chain/README.md`, "browse")

From the common formats (night of 2026-11-12; the reviews of the changes `common-*` in `python/crawler/openspec/changes/`):

- [ ] **"Read-only" libraries that read the whole file**: some readers read everything to parse a little: pypdf's recovery of a file without `%%EOF` at its end, openpyxl's shared strings, Pillow's EPS and WEBP readers. A reader's own bounded mode is measured too: mrcfile's `header_only` still reads, and first allocates, the whole extended header (909 kB in an EPU file), so `em/mrc` reads the bytes it needs itself and hands mrcfile an `io.BytesIO`. Found by measuring (`rchar`, strace: `python/crawler/benchmark/README.md`, "Profiling"), not by reading their code. Bound the input before you call such a reader, or leave the format without extraction and say so in the README. (`modama-formats-common` README, PDF, Office Open XML, EPS, WEBP rows)
- [ ] **YAML 1.1**: PyYAML reads `10:30` as 630, `NO` as False and a timestamp as a date in another zone. Use the package's loader that keeps plain values as written (`modama_formats_common/yamldoc.py`), never the full loader.
- [ ] **No encoding detector**: decide a text's encoding from a byte order mark, then ASCII, then UTF-8, else the one fixed fallback; a statistical detector named one in nine short German notes wrongly. (`modama_formats_common/text/head.py`)
- [ ] **Never read outside the file**: no link, include or reference followed to another file (HDF5 external storage, virtual datasets and external links; XML entities, through defusedxml; reStructuredText includes). A record is seen by more people than the file, and the crawl must not depend on other files. A link may be listed as written (its name, the target's name and path), never followed; a file a link names is read only as a member of your dataset, opened by its own path, and a name from a file's content is only compared with the folder's names, never joined into a path that is opened. Open files through `files.regular` (no symlink, regular files only), and an HDF5 file through a file object of it, never by path with HDF5's own driver, which opens an absolute external link's target if anything dereferences it. (the review's blocker in change `common-pydata`, its proposal, "Applied"; change hdf5-links, design D4; `modama_formats_common/pydata/hdf5.py`, `links.py`)
- [ ] **Untrusted content**: no pickle loaded, no code run, no network; sizes checked before a ZIP member or an XML document is read (decompression and entity bombs).
- [ ] **Priorities**: domain formats (EM, office, pydata) at 60 and above, one that drops a type at 61 or more, so that it runs before the formats that are to claim the new type; images at 50; the generic structured formats at 21 and plain text at 20, after everything that may claim a text file as a member. (`modama_formats_common/structured/__init__.py`, `text/__init__.py`)
