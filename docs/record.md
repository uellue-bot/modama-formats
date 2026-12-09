# The record of a dataset

`modama-formats records` prints one JSON object per dataset. This page describes its
fields. The version of this description is the value of `schema`:
`modama-formats-record/1`. A change that removes a field or changes its meaning raises
the number; a new field does not.

Fields without content are left out, so that a record shows what was found.

| Field | Type | Meaning |
|---|---|---|
| `schema` | string | `modama-formats-record/1` |
| `path` | string | The dataset's anchor: the file a person would open, or the folder of a dataset that is a folder; relative to the path given to `records`, starting with `/` |
| `type` | string | Its type, as a MIME type: an official one, else one that shared-mime-info uses, else our own (`application/x.dm4`) |
| `type_name` | string | The type for people (`Plain text document`) |
| `description` | string | One line for people: what extraction summarised, then type, number of files, size and folder |
| `format` | string | The format that recognised it, `collection/format` (`common/hdf5`); absent for a file known only by its type |
| `format_name` | string | That format for people |
| `format_version` | string | The format's version, raised when it recognises or extracts differently |
| `basis` | string | Why the files are this dataset (`single file`, `header names its frames`, …) |
| `folder` | string | The folder that holds the anchor |
| `files` | integer | Number of files that belong to it; absent for a collapsed folder, whose files were not counted |
| `size` | integer | Their size in bytes |
| `modified` | string | The newest modification time of its files, UTC, `2024-06-01T12:00:00Z` |
| `owner` | object | The anchor's owner: `uid`, and `name` from the user database (the full name where there is one) |
| `collapsed` | boolean | `true` for a folder taken as one dataset without looking inside (an environment, a Zarr store) |
| `parent` | string | The anchor of the dataset this one is part of |
| `parts` | list of strings | The anchors of the datasets that are part of this one |
| `members` | list of strings | Its files, when there is more than the anchor |
| `summary` | list of strings | Short phrases from extraction (`300 kV`, `STEM`), the start of `description` |
| `subjects` | list of strings | Short terms from extraction: technique, instrument |
| `metadata` | object | The file's own tags as found, with their values as the file has them |
| `text` | string | The file's text, as its format shows it (Markdown for office documents) |
| `values` | object | Anything else extraction found, by name |
| `extraction` | object | How extraction ran: `extractor` (the format), `identity` (of the installed code, see below), `seconds`, and `error` if it failed |
| `tika` | object | What a Tika server said about the anchor, when one was asked (`MODAMA_FORMATS_TIKA_URL`; office documents and PDF): `type`, `metadata` (its keys for the file, without its own `tk:` keys), `text`, `embedded` (number of embedded files), `error` |
| `warnings` | list of strings | What went wrong while recognising or reading it |

The `identity` is a digest of the installed code that extracted: this package, the
collections and the libraries they read with. When it changes, an index extracts again.

An illustration, shortened, not the output of a real file:

```json
{
  "schema": "modama-formats-record/1",
  "path": "/session1/image.dm4",
  "type": "application/x.dm4",
  "type_name": "Gatan DigitalMicrograph 4 image",
  "description": "STEM, 300 kV; Gatan DigitalMicrograph 4 image, 1 file, 8.4 MB, in session1/",
  "format": "em/dm4",
  "basis": "single file",
  "folder": "/session1",
  "files": 1,
  "size": 8388925,
  "modified": "2024-06-01T12:00:00Z",
  "owner": {"uid": 1000, "name": "A. User"},
  "summary": ["STEM", "300 kV"],
  "metadata": {"Microscope Info.Voltage": 300000.0},
  "extraction": {"extractor": "em/dm4", "identity": "1f3a…", "seconds": 0.041}
}
```
