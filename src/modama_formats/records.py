"""The record of a dataset: what recognition and extraction found, as a JSON object.

The fields and their meaning are described in docs/record.md; SCHEMA names the
version. Values extracted from a file stay as the file has them (numbers as
numbers, nested tags as objects), so that an index can use them as they are.
"""

from __future__ import annotations

import json
import posixpath
import pwd
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from functools import cache

from .extraction import MAX_STRING
from .formats import Dataset, Format
from .mimedb import comment

SCHEMA = "modama-formats-record/1"


@cache
def owner_name(uid: int) -> str:
    """The owner's full name from the user database.

    The GECOS field up to its first comma (passwd(5); Debian's adduser writes ",,,"
    for a user without a name), else the login name, else the uid.
    """
    try:
        user = pwd.getpwuid(uid)
    except KeyError:
        return str(uid)
    return user.pw_gecos.split(",")[0].strip() or user.pw_name


def format_names(formats: Iterable[Format]) -> dict[str, str]:
    """Display name by format id: the format's own, else its MIME type's comment, else its id."""
    names = {}
    for f in formats:
        name = f.display_name or comment(f.type)
        names[f.id] = name if name != f.type else f.id
    return names


def size_text(size: int) -> str:
    """Decimal units with one digit after the point: 1234 -> "1.2 kB"."""
    if size < 1000:
        return f"{size} B"
    for unit in ("kB", "MB", "GB", "TB", "PB"):
        size /= 1000
        if size < 1000 or unit == "PB":
            return f"{size:.1f} {unit}"
    raise AssertionError("unreachable")


def description(dataset: Dataset) -> str:
    """One line for people: the extracted summary first, then type, files, size and folder.

    A dataset without members (a collapsed tree) has no file count or size:
    the walk did not count its files.
    """
    extracted = dataset.extraction.extracted if dataset.extraction else None
    folder = posixpath.dirname(dataset.anchor).strip("/")
    basic = [comment(dataset.type)]
    if dataset.members:
        n = len(dataset.members)
        basic.append(f"{n} file{'' if n == 1 else 's'}, {size_text(dataset.size)}")
    basic.append(f"in {folder}/" if folder else "in /")
    text = ", ".join(basic)
    if extracted is not None and extracted.summary:
        return ", ".join(extracted.summary) + "; " + text
    return text


def tags(dataset: Dataset) -> str:
    """The file's own tags as found, `values["original_metadata"]`, one `name: value` line each.

    Sorted by name. A string on one line as it is, any other value (a string
    with line breaks too) as its JSON text, cut to the extraction's limit for a
    string with "…" at the end; empty values left out.
    """
    extracted = dataset.extraction.extracted if dataset.extraction else None
    found = extracted.values.get("original_metadata") if extracted else None
    if not found:
        return ""
    lines = []
    for name, value in sorted(found.items()):
        if value in ("", []):
            continue
        if isinstance(value, str) and value.splitlines() == [value]:
            text = value
        else:
            # A string with line breaks as JSON text too, so that no line of
            # a value looks like a tag of its own (a block file's Note)
            text = json.dumps(value, ensure_ascii=False, sort_keys=True)
        if len(text) > MAX_STRING:
            text = text[:MAX_STRING] + "…"
        lines.append(f"{name}: {text}")
    return "\n".join(lines)


def text(dataset: Dataset) -> str:
    """The file's text as its format shows it, `values["text"]`, "" if there is none."""
    extracted = dataset.extraction.extracted if dataset.extraction else None
    found = extracted.values.get("text") if extracted else None
    return found if isinstance(found, str) else ""


def readable(dataset: Dataset) -> list[str]:
    """What the prototype's records described a dataset with: the line of description(), then its text or else its tags."""
    second = text(dataset) or tags(dataset)
    return [description(dataset), second] if second else [description(dataset)]


def subjects(dataset: Dataset, names: Mapping[str, str]) -> list[str]:
    """The format's display name and the extractor's subjects, de-duplicated, for extracted datasets only.

    `names` is format_names() of the enabled formats; a format missing from it
    is named by its id.
    """
    extracted = dataset.extraction.extracted if dataset.extraction else None
    if extracted is None:
        return []
    name = names.get(dataset.format, dataset.format)
    return list(dict.fromkeys([name, *extracted.subjects]))


def timestamp(seconds: float) -> str:
    """UTC, to the second, as ISO 8601 with a Z: 2024-06-01T12:00:00Z."""
    return datetime.fromtimestamp(int(seconds), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def record(dataset: Dataset, names: Mapping[str, str], tika=None) -> dict:
    """The record of one dataset; `names` is format_names() of the enabled formats.

    `tika` is what a Tika server said about the anchor (tika.Answer), if it was
    asked. Fields without content are left out, so that a record shows what was
    found.
    """
    rec: dict = {
        "schema": SCHEMA,
        "path": dataset.anchor,
        "type": dataset.type,
        "type_name": comment(dataset.type),
        "description": description(dataset),
    }
    if dataset.format:
        rec["format"] = dataset.format
        rec["format_name"] = names.get(dataset.format, dataset.format)
        rec["format_version"] = dataset.version
    if dataset.basis:
        rec["basis"] = dataset.basis
    rec["folder"] = posixpath.dirname(dataset.anchor) or "/"
    if dataset.members:
        rec["files"] = len(dataset.members)
        rec["size"] = dataset.size
    rec["modified"] = timestamp(dataset.mtime)
    rec["owner"] = {"uid": dataset.uid, "name": owner_name(dataset.uid)}
    if dataset.collapsed:
        rec["collapsed"] = True
    if dataset.parent:
        rec["parent"] = dataset.parent
    if dataset.parts:
        rec["parts"] = list(dataset.parts)
    if dataset.members and dataset.members != (dataset.anchor,):
        rec["members"] = list(dataset.members)
    extraction = dataset.extraction
    if extraction is not None:
        extracted = extraction.extracted
        if extracted is not None:
            if extracted.summary:
                rec["summary"] = list(extracted.summary)
            if extracted.subjects:
                rec["subjects"] = list(extracted.subjects)
            found = extracted.values.get("original_metadata")
            if found:
                rec["metadata"] = found
            text = extracted.values.get("text")
            if isinstance(text, str) and text:
                rec["text"] = text
            rest = {
                k: v
                for k, v in extracted.values.items()
                if k not in ("original_metadata", "text")
            }
            if rest:
                rec["values"] = rest
        rec["extraction"] = {
            "extractor": extraction.extractor,
            "identity": extraction.identity,
            "seconds": round(extraction.seconds, 3),
        }
        if extraction.error:
            rec["extraction"]["error"] = extraction.error
    if tika is not None:
        rec["tika"] = tika.as_record()
    if dataset.warnings:
        rec["warnings"] = list(dataset.warnings)
    return rec
