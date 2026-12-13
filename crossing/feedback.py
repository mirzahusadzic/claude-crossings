"""The past readings frame-loop keeps for a project, recalled as lines of fixed words.

frame-loop keeps a project's last readings outside the project, in the person's own folder. Crossings
reads that one file and imports none of frame-loop's code. A line it gives holds digests and the few
words named here, and nothing a model or a project wrote: no task, no explanation, no advice.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path

from crossing import record

INDEX = "recoil-v1.json"  # the readings, the newest last
WATCH = "watch.json"  # frame-loop's own record of its files, with the digest of each
TITLE = "Local check history from frame-loop. These are past readings only. They grant no approval."
LEVELS = ("yes", "no", "unclear", None)  # what a reader answered; nothing where that reading was not made
MOST = 128 * 1024  # bytes of the readings' file: more than that is not frame-loop's making
SWITCH = "switch"  # frame-loop's own on and off for the project, written at the person's command
SETTING = ("CLAUDE_RECOIL",)  # recoil's mode for a run, by each name a host gives it: the first one set
RECALLING = ("memory", "ask")  # the modes under which frame-loop keeps readings, and they may be recalled

_refused: set[str] = set()  # the folders whose readings were left out, each logged once a process


def folder(project: Path) -> Path:
    """Where frame-loop keeps what it knows of the project a folder stands in: under the person's own
    folder, named by the project's top (the nearest folder upward that holds `.git`, as frame-loop
    finds it) and a digest of that top's path. A session started below the top is given the same."""
    top = record._top(project.resolve())
    name = re.sub(r"[^a-z0-9-]+", "-", top.name.lower()).strip("-") or "project"
    return record.own() / ".frame" / "loop" / "claude" / f"{name}-{hashlib.sha256(str(top).encode()).hexdigest()[:16]}"


def _plain(root: Path, name: str, limit: int) -> bytes:
    """A file of that folder, read only where every step below the person's own folder is a real folder
    and the file is a plain one with no second name, no longer than `limit`. A link anywhere on the way
    raises OSError, and so does a file that is not there."""
    flags = os.O_RDONLY | os.O_NOFOLLOW
    directory = os.open(record.own(), flags | os.O_DIRECTORY)
    try:
        for part in root.relative_to(record.own()).parts:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        with os.fdopen(os.open(name, flags | os.O_NONBLOCK, dir_fd=directory), "rb") as stream:
            told = os.fstat(stream.fileno())
            if not stat.S_ISREG(told.st_mode) or told.st_nlink != 1 or told.st_size > limit:
                raise ValueError(f"{name} is not a plain file of its own, or is too long")
            return stream.read(limit)
    finally:
        os.close(directory)


def _line(row: dict) -> str:
    """One reading as a line: what was read, what was predicted of it and what the reading found, what
    the reader answered, and the run it came from. A row of any other shape raises ValueError."""
    if not (
        set(row) == {"claim", "source", "records", "kind", "predicted", "observed", "baseline", "repeat"}
        and re.fullmatch("[0-9a-f]{64}", row["claim"])
        and re.fullmatch("[0-9a-f]{32}", row["source"])
        and re.fullmatch("[0-9a-f]{64}", row["records"])
        and row["kind"] in ("task", "part")
        and row["predicted"] in ("fulfilled", "open")
        and row["observed"] in ("rests", "gap", "silent", "doubt")
        and row["baseline"] in LEVELS
        and row["repeat"] in LEVELS
    ):
        raise ValueError("a reading is not of the shape frame-loop writes")
    answered = [f"{name} {row[name]}" for name in ("baseline", "repeat") if row[name] is not None]
    read = [f"{row['kind']} {row['claim'][:12]}", f"{row['predicted']} → {row['observed']}"]
    return " · ".join([*read, *answered, f"runs/{row['source']}"])


def asked() -> bool:
    """Whether this run recalls: recoil is a setting of frame-loop's, off unless the run's environment
    sets it to `memory` or `ask`. A host may have a name of its own for it, and the first one set decides. A run
    that names no mode recalls nothing, whatever an earlier run kept."""
    return next((os.environ[name] for name in SETTING if os.environ.get(name)), "") in RECALLING


def recall(project: Path, limit: int = 8) -> str:
    """The last readings frame-loop kept for this project, under one line that says what they are; or
    nothing, where it kept none, where recoil is not set for this run (see `asked`), or where frame-loop
    is switched off for the project (its `switch` reads anything but `on`). What was kept stays on disk.

    The file is believed only as frame-loop wrote it: its digest is the one `watch.json` holds, it names
    this project's folder, and every reading asked for is of the one shape. One that fails any of these
    gives nothing, and the error log says so once a process. On Windows nothing is read: a file cannot be
    opened there one real folder at a time."""
    if record.WINDOWS or not asked():
        return ""
    root = folder(project)
    try:
        if _plain(root, SWITCH, 16) != b"on\n":
            return ""
        raw = _plain(root, INDEX, MOST)
    except FileNotFoundError:  # frame-loop is not there, was never switched on here, or kept no readings
        return ""
    except (OSError, ValueError) as err:
        return _left_out(root, err)
    try:
        if json.loads(_plain(root, WATCH, 8 << 20))["content"][INDEX] != hashlib.sha256(raw).hexdigest():
            raise ValueError("the readings are not the ones frame-loop's record holds")
        data = json.loads(raw)
        if data["version"] != 1 or data["project"] != root.name or not isinstance(data["rows"], list):
            raise ValueError("the readings are not this project's, or of another version")
        rows = [_line(row) for row in data["rows"][-limit:]]
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as err:
        return _left_out(root, err)
    return "\n".join([TITLE, *rows]) if rows else ""


def carried(text: str, project: Path, size: int) -> str:
    """A frame with the project's last two readings after it, where the frame left room for them within
    its size; else the frame as it is. Nothing the frame carries gives way to them. One empty line parts
    them from the frame's last line, and the frame ends as it ended: with its line break, where it had one."""
    past = recall(project, limit=2)
    if not past or len(text) + len(past) + 2 > size:
        return text
    body = text.rstrip("\n")
    return f"{body}\n\n{past}{text[len(body) :]}"


def _left_out(root: Path, err: Exception) -> str:
    """Nothing, and one line in the error log for this folder, once a process."""
    if root.name not in _refused:
        record.log(f"frame-loop's past readings in {root.name} were left out: {type(err).__name__}: {err}")
        _refused.add(root.name)
    return ""
