"""A home's strike history: which home it is, and what was struck in it, in its order.

A strike takes a message out of a home for good, and a copy of the home made before the strike
still holds it. So that such a copy can be told from a later one, a line is kept outside every
project, beside the person's record of switches, each time a home's strikes change: the home's
folder, its identifier, how many strike tokens `struck.txt` holds, and a digest of them in their
order. Both are keyed with the home's own key (`said/runs.key`), so neither tells a token to
anyone without it, and a home that moved keeps its identifier.

The identifier is HMAC-SHA256 of ID under the key. The history begins as HMAC-SHA256 of BEGUN
under the key, and each token makes the next step: HMAC-SHA256 of the step before, followed by
the token as UTF-8, under the key. A step is 32 bytes, so where a token begins is never in doubt.

The file is read and written by more than one program, so its rules are strict. A line is one
JSON object of exactly the four KEYS. A file with any other line is not read at all, and is
never written over: what it held can no longer be told. A line is added by writing the file
whole, what it held byte for byte and the line after it, to a new name in its folder, and
renaming that into place, so that no reader ever meets half a line. Only store.py
calls this module, and holds the record's lock while it does.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from pathlib import Path

ID = b"crossings home id v1"
BEGUN = b"crossings strike history v1"
KEYS = ("home", "home_id", "strike_count", "strike_digest")
MOST = 32 * 1024 * 1024  # bytes of the file: a longer one is not read
HEX = re.compile(r"[0-9a-f]{64}")
LEFT = ".door-"  # how the name of this program's unfinished file begins; other programs have their own


class Unread(Exception):
    """The file is there and is not a strike history, whole: nothing is told from it, and it is left as it is."""


def identifier(key: bytes) -> str:
    """Which home this is, by its key alone: the same wherever the home lies."""
    return hmac.new(key, ID, hashlib.sha256).hexdigest()


def steps(key: bytes, tokens: list[str]) -> list[bytes]:
    """The history of these strike tokens in their order: its beginning, and one step a token."""
    made = [hmac.new(key, BEGUN, hashlib.sha256).digest()]
    for token in tokens:
        made.append(hmac.new(key, made[-1] + token.encode("utf-8"), hashlib.sha256).digest())
    return made


def line(home: str, key: bytes, tokens: list[str]) -> dict:
    """The line for a home as it stands: its folder, its identifier, and its strikes' count and digest."""
    return {
        "home": home,
        "home_id": identifier(key),
        "strike_count": len(tokens),
        "strike_digest": steps(key, tokens)[-1].hex(),
    }


def _once(pairs: list[tuple[str, object]]) -> dict:
    """A JSON object's keys, each once: one named twice is no line."""
    if len({name for name, _ in pairs}) != len(pairs):
        raise ValueError("a key named twice")
    return dict(pairs)


def _is_line(given: object) -> bool:
    return (
        isinstance(given, dict)
        and sorted(given) == sorted(KEYS)
        and isinstance(given["home"], str)
        and os.path.isabs(given["home"])
        and "\0" not in given["home"]
        and all(isinstance(given[name], str) and HEX.fullmatch(given[name]) for name in ("home_id", "strike_digest"))
        and type(given["strike_count"]) is int
        and 0 <= given["strike_count"] < 2**63
    )


def _held(path: Path) -> tuple[list[dict], bytes]:
    """The file's lines, in its order, and its bytes as they are; none where there is no file."""
    try:
        with open(path, "rb") as handle:
            data = handle.read(MOST + 1)
    except FileNotFoundError:
        return [], b""
    if len(data) > MOST:
        raise Unread
    try:
        found = [json.loads(each, object_pairs_hook=_once) for each in data.decode("utf-8").split("\n") if each.strip()]
    except ValueError:  # a byte that is no text, a line that is no JSON, a key named twice
        raise Unread from None
    if not all(_is_line(each) for each in found):
        raise Unread
    return found, data


def read(path: Path) -> list[dict]:
    """The file's lines, in its order; none where there is no file. A file that is too long, holds a
    byte that is no text or a line that is no line of a history, is Unread. One that cannot be
    opened raises OSError."""
    return _held(path)[0]


def missing(lines: list[dict], now: dict, made: list[bytes]) -> int:
    """How many of the home's strikes no line of its identifier holds: the count as it stands, less
    the longest count a line holds with the digest the home's own history has at that count."""
    held = [
        each["strike_count"]
        for each in lines
        if each["home_id"] == now["home_id"]
        and each["strike_count"] < len(made)
        and each["strike_digest"] == made[each["strike_count"]].hex()
    ]
    return now["strike_count"] - max(held, default=0)


def add(path: Path, now: dict) -> bool:
    """Add this line to the file, unless it holds the very line already; gives whether it was added.
    What the file held stays as it was, byte for byte: another program's lines are never spelled
    anew. The file is written whole, to a new name beside it for its owner alone, kept by the
    disk, and renamed into place. What an earlier write of this program left unfinished is taken
    away first; another program's is left to it. The caller holds the lock. A file that is no
    history is Unread, and is left as it is."""
    lines, data = _held(path)
    if now in lines:
        return False
    for left in sorted(path.parent.glob(f"{LEFT}*-{path.name}")):
        left.unlink()
    fresh = path.with_name(f"{LEFT}{os.getpid()}-{path.name}")
    line = json.dumps({name: now[name] for name in KEYS}, ensure_ascii=False) + "\n"
    whole = data + (b"\n" if data and not data.endswith(b"\n") else b"") + line.encode("utf-8")
    handle = os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(whole)
            out.flush()
            os.fsync(out.fileno())
        os.replace(fresh, path)
    except OSError:
        fresh.unlink(missing_ok=True)
        raise
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)
    return True
