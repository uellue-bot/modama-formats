"""Command line: `records` (the oracle) and `cpu-budget`. Configuration from an optional TOML file."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
from pathlib import Path

from . import cpus, extraction, identity, mimedb, selection, tika
from .formats import Format
from .records import format_names, record
from .walk import DEFAULT_THREADS, walk

log = logging.getLogger("modama_formats")

# Removed at interpreter exit; held here because the database must outlive configure
_mime_directory: tempfile.TemporaryDirectory | None = None


def configure(args) -> tuple[selection.Config, list[Format], str]:
    """The configuration, the enabled formats and the rule set's fingerprint, with the MIME database built and activated.

    `args` has `config`, `select` and `ignore`. Exits with status 2 and an error
    line when the configuration cannot be loaded or names a format that is not
    installed.
    """
    try:
        config = selection.load_config(args.config)
        collections = selection.discover()
        if args.select is not None:
            config.select = args.select
        if args.ignore is not None:
            config.ignore = args.ignore
        formats = selection.enabled_formats(collections.values(), config)
        definitions = selection.enabled_collections(collections.values(), config)
    except (OSError, ValueError) as e:
        log.error("%s", e)
        raise SystemExit(2) from e
    global _mime_directory
    _mime_directory = tempfile.TemporaryDirectory(prefix="modama-mime-")
    mimedb.build(definitions, Path(_mime_directory.name))
    log.info(
        "%d formats enabled, MIME definitions from %d of %d collections",
        len(formats),
        len(definitions),
        len(collections),
    )
    return config, formats, selection.fingerprint(formats, definitions, config)


def _ids(text: str) -> list[str]:
    """A comma-separated list of ids, as ruff takes its rule codes."""
    return [x.strip() for x in text.split(",") if x.strip()]


def _report(result) -> int:
    """Log every warning of the result; returns their number."""
    warnings = result.all_warnings()
    for path, text in warnings:
        log.warning("%s: %s", path, text)
    return len(warnings)


def _installed() -> tuple[str, dict]:
    """The installation's extractor identity and its ingredients; a warning per path install without source."""
    ingredients, warnings = identity.ingredients()
    for text in warnings:
        log.warning("%s", text)
    return identity.digest(ingredients), ingredients


def _workers() -> int | None:
    """MODAMA_FORMATS_EXTRACT_WORKERS, or None for the default; also the walk's matching processes.

    Exits with status 2 if it is set and not a positive integer."""
    value = os.environ.get("MODAMA_FORMATS_EXTRACT_WORKERS")
    if not value:
        return None
    if _positive(value) is None:
        log.error(
            "MODAMA_FORMATS_EXTRACT_WORKERS must be a positive integer: %r", value
        )
        raise SystemExit(2)
    return int(value)


def _positive(value: str) -> int | None:
    """The value as a positive integer of ASCII digits, else None ("²" is a digit to str.isdigit, not to int)."""
    if not (value.isascii() and value.isdigit()) or int(value) < 1:
        return None
    return int(value)


def _budget(usable: cpus.Usable) -> str:
    """The CPU budget as one line: worker processes, math threads, where the number came from."""
    workers = _workers()
    if workers:
        source = f"set by MODAMA_FORMATS_EXTRACT_WORKERS; {usable}"
    else:
        workers = extraction.default_workers()
        source = str(usable)
        if usable.cpus > extraction.MAX_WORKERS:
            source += f"; at most {extraction.MAX_WORKERS}"
    return f"CPU budget: {workers} worker processes, 1 math thread each; {source}"


def cmd_cpu_budget(args) -> int:
    """Print the CPU budget and its inputs, without reading any files."""
    usable = cpus.usable()
    if not usable.cgroup_v2:
        quota = "not read (no cgroup v2)"
    elif usable.quota is None:
        quota = "none"
    elif usable.quota == int(usable.quota):
        quota = f"{usable.quota:g} CPUs (cpu.max of the own cgroup)"
    else:  # the pools are I/O-bound: a fractional quota counts up
        quota = f"{usable.quota:g} CPUs (cpu.max of the own cgroup): {usable.cpus} for I/O (rounded up)"
    value = os.environ.get("MODAMA_FORMATS_EXTRACT_WORKERS")
    print(_budget(usable))
    print(f"  logical CPUs of the affinity: {usable.affinity}")
    print(f"  cgroup v2: {'yes' if usable.cgroup_v2 else 'no'}; CPU quota: {quota}")
    print(
        f"  override: MODAMA_FORMATS_EXTRACT_WORKERS={value}"
        if value
        else "  override: none"
    )
    print(
        "  MODAMA_FORMATS_EXTRACT_WORKERS=N in the environment sets the matching and extraction"
        " processes in place of the count, also above the CPUs (for measurements)"
    )
    return 0


def _memory() -> int:
    """MODAMA_FORMATS_EXTRACT_MEMORY, in MiB, as bytes; or the default."""
    value = os.environ.get("MODAMA_FORMATS_EXTRACT_MEMORY")
    if not value:
        return extraction.MEMORY
    if _positive(value) is None:
        log.error(
            "MODAMA_FORMATS_EXTRACT_MEMORY must be a positive number of MiB: %r", value
        )
        raise SystemExit(2)
    return int(value) << 20


def _threads() -> int:
    """MODAMA_FORMATS_WALK_THREADS, or the walk's default; exits with status 2 if it is not a positive integer."""
    value = os.environ.get("MODAMA_FORMATS_WALK_THREADS")
    if value is None:
        return DEFAULT_THREADS
    try:
        threads = int(value)
    except ValueError:
        threads = 0
    if threads < 1:
        log.error("MODAMA_FORMATS_WALK_THREADS must be a positive integer: %r", value)
        raise SystemExit(2)
    return threads


def _dump(obj, compact: bool) -> str:
    """One record or note as JSON text: indented for people, one line with --jsonl."""
    if compact:
        return json.dumps(obj, ensure_ascii=False, default=str)
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)


def cmd_records(args) -> int:
    """Print the record of every dataset below a path, as JSON, without an index.

    The records come in path order. With --verbose the diagnostics travel in
    the same stream, as `{"note": ...}` objects directly before the record they
    concern, so that `records --verbose | less` shows both and the stream stays
    JSON; standard error then carries only errors. Without it, warnings and the
    summary follow on standard error, so that they are the last thing on a bare
    terminal.
    """
    if args.verbose:
        logging.getLogger("modama_formats").setLevel(logging.ERROR)
    try:
        tika_server = tika.from_environment()
    except ValueError as e:
        log.error("%s", e)
        return 2
    threads = _threads()
    config, formats, _ = configure(args)
    log.info("%s", _budget(cpus.usable()))
    # the same identity an index of this installation records
    current = _installed()[0] if any(f.has_extractor for f in formats) else ""
    with cpus.set_num_threads_env(1):  # the worker processes' math threads
        try:
            result = walk(
                args.path,
                formats,
                exclude=config.exclude,
                per_path_ignores=config.per_path_ignores,
                threads=threads,
                processes=_workers() or extraction.default_workers(),
            )
        except OSError as e:
            log.error("cannot read %s: %s", e.filename or args.path, e.strerror)
            return 2
        report = extraction.extract(
            result,
            formats,
            os.path.abspath(args.path),
            identity=current,
            workers=_workers(),
            memory=_memory(),
        )
    answers: dict[str, tika.Answer] = {}
    if tika_server is not None:
        root = os.path.abspath(args.path)
        files = {
            d.anchor: os.path.join(root, d.anchor.lstrip("/"))
            for d in result.datasets
            if not d.collapsed
            and d.members in ((), (d.anchor,))
            and tika.wanted(d.type)
        }
        answers = tika.ask_all(tika_server, files)
    warnings = result.all_warnings()
    # Everything in path order: one note per skipped entry and per warning, a note and a record per dataset
    NOTE, RECORD = 0, 1
    events: list[tuple[str, int, object]] = [
        (path, NOTE, f"{path}: SKIPPED: {reason}") for path, reason in result.skipped
    ] + [(path, NOTE, f"{path}: WARNING: {text}") for path, text in warnings]
    count = plain = 0
    names = format_names(formats)
    for d in result.datasets:
        if d.format:
            note = f"{d.anchor}: {d.type} by {d.format} {d.version}, basis: {d.basis}"
        elif d.basis != "single file":  # a format dropped its name type
            note = f"{d.anchor}: {d.type}, basis: {d.basis}"
            plain += 1
        else:  # a single file by its MIME type: routine, counted, not noted
            note = None
            plain += 1
        events.append(
            (d.anchor, RECORD, (note, record(d, names, answers.get(d.anchor))))
        )
        count += 1
    events.sort(key=lambda e: (e[0], e[1]))
    out = sys.stdout
    for _, kind, payload in events:
        if kind == NOTE:
            if args.verbose:
                out.write(_dump({"note": payload}, args.jsonl) + "\n")
        else:
            note, rec = payload
            if args.verbose and note:
                out.write(_dump({"note": note}, args.jsonl) + "\n")
            out.write(_dump(rec, args.jsonl) + "\n")
    if args.verbose:
        summary = (
            f"{count} records ({plain} single files by type), "
            f"{len(warnings)} warnings, {len(result.skipped)} skipped"
            + (f"; extraction identity {identity.short(current)}" if current else "")
            + (
                f"; Tika at {tika_server.url}: {len(answers)} files"
                + (f", not reached ({tika_server.down})" if tika_server.down else "")
                if tika_server is not None
                else ""
            )
        )
        out.write(_dump({"note": summary}, args.jsonl) + "\n")
    out.flush()
    _report(result)
    log.info("%s", report)
    log.info("%d records, %d warnings", count, len(warnings))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="modama-formats",
        description="Recognise the datasets below a path and extract their metadata.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="TOML file with [formats] and [crawl] sections; default: MODAMA_FORMATS_CONFIG",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="records: diagnostics as notes in the stream of records",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def selection_args(p):
        # The global --config again, so that it is accepted after the subcommand too
        p.add_argument(
            "--config",
            type=Path,
            default=argparse.SUPPRESS,
            help="TOML file with [formats] and [crawl] sections; default: MODAMA_FORMATS_CONFIG",
        )
        p.add_argument(
            "--select",
            action="extend",
            type=_ids,
            metavar="ID[,ID...]",
            help="enable collection or collection/format (repeatable)",
        )
        p.add_argument(
            "--ignore",
            action="extend",
            type=_ids,
            metavar="ID[,ID...]",
            help="disable collection or collection/format (repeatable)",
        )

    records = sub.add_parser(
        "records",
        help="print the record of every dataset below a path, as JSON",
    )
    records.add_argument("path", nargs="?", default=".")
    records.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        default=argparse.SUPPRESS,
        help="diagnostics as notes in the stream of records",
    )  # accepted after the subcommand too
    records.add_argument(
        "--jsonl",
        action="store_true",
        help="one line per record (JSON Lines), for programs; default: indented, for people",
    )
    selection_args(records)
    records.set_defaults(func=cmd_records)
    budget = sub.add_parser(
        "cpu-budget",
        help="print the worker processes and threads, and where they come from",
    )
    budget.set_defaults(func=cmd_cpu_budget)

    args = parser.parse_args(argv)
    if args.config is None and os.environ.get("MODAMA_FORMATS_CONFIG"):
        args.config = Path(os.environ["MODAMA_FORMATS_CONFIG"])
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(levelname)s %(message)s",
    )
    try:
        status = args.func(args)
        sys.stdout.flush()
    except BrokenPipeError:
        # The reader went away (records | less, quit early): end quietly. Point
        # stdout at /dev/null so the interpreter's final flush has nowhere to fail.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except KeyboardInterrupt:
        return 130
    return status
