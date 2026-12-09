# modama-formats

Finds the datasets in a file tree, groups of files that belong together, such as a
detector's header with its raw files, a Zarr store or a Python environment, and
extracts their metadata. Part of [Modama](https://github.com/modama-rdm/modama), the
data management for research labs, where it feeds the search; usable on its own.

Status: early. The code comes from Modama's prototype of a file system crawler (branch
`crawler` of modama-rdm/modama) and is being reshaped here.

## Try it

```bash
pip install -e . -e 'common[test]'   # Python 3.14; the core, the common formats, and what the sample tree writes with
modama-formats records --verbose ~/data | less
```

`records` walks the tree below the path, recognises the datasets and prints one record
per dataset as JSON, indented and in path order. `--verbose` adds notes on how each
dataset was recognised and what went wrong, in the same stream, before the record they
concern, and keeps progress lines off the screen; without it they go to standard error,
so add `2>/dev/null` when you read the records in `less`. `--jsonl` prints one line per
record for programs. Nothing is written to the tree; a temporary MIME database is built
in the system's temporary folder and removed at the end. The record's fields are
described in [docs/record.md](docs/record.md).

```bash
modama-formats records ~/data 2>/dev/null | less
modama-formats records --jsonl ~/data | jq -r 'select(.format) | .path'
modama-formats records --select core,zarr ~/data   # only these collections
```

## What it knows

- **The core** (`src/modama_formats/`): the file types of
  [shared-mime-info](https://gitlab.freedesktop.org/xdg/shared-mime-info) with our own
  additions, the walk that groups files into datasets, worker processes with time and
  memory limits for reading files, and three collections of formats: `core` (MIME types),
  `collapse` (environments, caches and version control folders as one dataset each)
  and `zarr`.
- **The common formats** (`common/`, its own package `modama-formats-common`): images,
  Python data science (NumPy, HDF5, NeXus, HyperSpy, MATLAB, notebooks, Zarr), office
  documents and PDF, text and structured data.
- **Electron microscopy** is in
  [modama-formats-em](https://github.com/modama-rdm/modama-formats-em).

A collection of formats is a Python package that registers itself under the entry point
group `modama.formats`. How to write one: `src/modama_formats/formats/TEMPLATE.md`; a
working example to copy is `src/modama_formats/formats/skeleton/`.

## Settings

A TOML file given with `--config` or `MODAMA_FORMATS_CONFIG` selects formats
(`[formats] select`, `ignore`, `per-path-ignores`) and leaves paths out (`[crawl]
exclude`, gitignore syntax). Environment variables: `MODAMA_FORMATS_EXTRACT_WORKERS`
(worker processes), `MODAMA_FORMATS_EXTRACT_MEMORY` (MiB per worker),
`MODAMA_FORMATS_WALK_THREADS`. `modama-formats cpu-budget` shows what the workers
would be on this machine.

## Apache Tika

With `MODAMA_FORMATS_TIKA_URL` naming a [Tika](https://tika.apache.org/) server,
`records` also sends office documents and PDFs to it and adds its answer to the record
as `tika` (its type, metadata, text, or the error). Our own extraction stays as it is.
Without the setting, nothing is sent. A server that does not answer is reported once,
and the records come without it.

```bash
docker run -d --rm -p 127.0.0.1:9998:9998 apache/tika:4.3.0-full
MODAMA_FORMATS_TIKA_URL=http://127.0.0.1:9998 modama-formats records --verbose ~/data | less
```

The test against a real Tika server runs when `MODAMA_FORMATS_TIKA_TEST_URL` names
one; the other Tika tests use a stand-in.

## A sample data tree

```bash
python -m modama_formats_common.sampletree /tmp/sample/tree
modama-formats records /tmp/sample/tree | less
```

writes a small made-up data tree with nothing private in it: project and session
folders, one person's slide decks in several versions, NumPy files of several people,
microscope sessions, holography data, a Python environment, a Zarr store. Beside it,
`/tmp/sample/sampletree.json` says what is where. It is what the search's test queries
are tried on first, and the same on every run.

## Tests

```bash
pip install -e '.[test]' -e 'common[test]'
pytest
```

Some tests are skipped unless their prerequisite is there, and say which: modama-formats-em
installed (as in a deployment), `modama-formats` on `PATH`, a Tika server named by
`MODAMA_FORMATS_TIKA_TEST_URL`.

## Licence

MIT, see [LICENSE](LICENSE). `src/modama_formats/formats/core/freedesktop.org.xml` is
shared-mime-info's database, GPL-2.0-or-later
([its notice](src/modama_formats/formats/core/LICENSE.freedesktop.org.xml)). Test
files taken from other projects carry their licence next to them.
