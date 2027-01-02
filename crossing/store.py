"""The store: what was said, kept in plain files, and a database made from them that can be searched.

Three things live in a home (a project's `crossings/` folder; or, for a project that has none,
a folder outside it; or the one on this computer that is the person's and the session's):

  said/<session>.jsonl   the archive: every message of either voice, word for word, under its id.
                         The harness deletes transcripts after a month by default, so this is the
                         record that is kept.
  said/<session>.asked   the answered dialogs: each question a session put to the person in the harness's
                         question dialog, with the answer it was given, under one id. A file of its own
                         beside the pages, so that they read as they always did.
  hand-over.md, labels/  the label pages: a sentence or two about a stretch, and the ids it rests on,
                         which are messages or, for a stack, other labels of its kind.
  models.txt             which model wrote a label, by its key and its sentence's digest, beside
                         the pages so that they read as they always did. A message of the session's
                         keeps the model that said it in its own line of the archive.
  there.txt, calling.txt which model a session runs now, and which model is behind a call of the
                         door's server: see crossing/layer.py. Neither says who wrote a line.
  markers.jsonl          how far each transcript was read, so that the next archive reads only what
                         was added to it since.
  unattended.txt         the ids of what sessions no person sat in held, by the hooks of those
                         sessions: never archived, from their own transcript or from any other.
  struck.txt             what was struck: a message by its whole id, a label by its key, a session by
                         its id, to which its strike adds the whole id of each message it took. Every
                         build obeys it, so nothing struck comes back.
  flagged.txt            the ids of messages of the person's that look like they hold a key or a
                         password, by id alone: the person's `status` and `look` say so until each
                         is struck. The message itself is kept: the archive keeps what was said.
  archive.lock           held by one archive, mark, strike, layering or switch at a time, from what
                         it reads to the last file it writes.
  labelled.txt,          every label the home has met, by key and digest; and those a build found that
  arrived.txt            came by no mark through the door, for the person's next `status`. What the
                         door wrote is believed only from outside the home (see RECEIPTS).
  collided.txt           ids of eight characters that two messages share, for the person's next `status`.
  off.txt                when the person's switch was off: a line a span, its two moments in UTC.
                         Nothing said inside a span is archived, from any transcript (see crossing/off.py).
  reached.jsonl          what was pulled through the door, one line a pull: when, how, which ids.
  store.db               SQLite, made from the files above and from nothing else. It may be deleted
                         at any time; `build` makes it again, and with it which label stands beneath
                         which and the state each is in. What an archive keeps is added to it where
                         nothing else changed since it was made (see `refresh`).

No model is called anywhere here. Only what the person wrote and what the session answered is
ever read from a transcript, through the same reader as the rest of the plugin.
"""

from __future__ import annotations

import contextlib
import datetime
import difflib
import hashlib
import itertools
import json
import os
import re
import secrets
import sqlite3
import stat
import sys
import threading
import time
import unicodedata
from pathlib import Path
from typing import Callable

try:
    import fcntl
except ImportError:  # Windows: the lock is a file made only where none is there (see `_locked`)
    fcntl = None

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crossing import history, off, record, transcript  # noqa: E402
from crossing.handover import MOST as SAID_MOST  # noqa: E402  (a words page's bound for one message)
from crossing.handover import named  # noqa: E402
from crossing.record import Linked, within  # noqa: E402,F401  (every file of a home is reached through `within`)

HIS, OWN, PASTED = "his", "session", "pasted"
# An answered dialog is neither voice's message: the index keeps it in a table of its own, and where it is given
# beside messages, as by `thread`, this is the voice it is given under.
ASKED = "asked"
# The person's side is kept as HIS in every file of a home (the voice of the archive's lines, the whose cell of a
# label's row) and in the index, as every make has written it, so that each make reads every home as the others do;
# it is never shown. A session is offered THEIR for it, and HIS is still taken, meaning the same (see `kept_as`);
# where a label's owner is printed, the person's is THEIRS (see `owner`).
THEIR, THEIRS = "their", "theirs"
SIDE = (THEIR, HIS)  # the words taken for the person's side, the one offered first
# A label's key says its kind: R a standing line about the two of them, W about the work, N a
# line the session left at the door for the one who wakes after the next cut, X something the
# session declined, resting on the message that asked for it, its sentence the session's reason,
# and S a silencing, which puts a refusal to rest, resting on its key and on the message where the
# reason was said, its sentence the comment.
KINDS = {"R": "relation", "W": "work", "N": "next", "X": "refused", "S": "silenced"}
LETTER = {kind: letter for letter, kind in KINDS.items()}
FAMILY = ("refused", "silenced")  # the kinds of a refusal's run: the refusal, each judgment of it, each silencing
ROW = re.compile(r"^\|\s*([RWNXS]\d+)\s*\|\s*(.+?)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*$")
KEY = re.compile(r"[RWNXS]\d+")
# A label may rest on other labels of its kind, which makes it a stack and them the lines beneath
# it. A stack's row names each line by its key and six characters of the digest of the line's
# sentence as it stood when the stack was marked: `R13@1a2b3c`. Six, because a message's id has
# eight, so that neither is ever read as the other. A refusal names the refusal it judges again
# in the same form, and so does a silencing, and neither is a stack (see `_stood`): only their rows
# are read for such a key. In every other row it is no line, and is passed over as it always was
# (STACKED).
BENEATH = re.compile(r"\b([RWXS]\d+)(?:@([0-9a-f]{6})|(?!@))\b")
STACKED = re.compile(r"\b([RW]\d+)@([0-9a-f]{6})\b")
# What a build finds each label to be. Carried: it stands by itself, or is the top of a stack.
# Cooled: it stands beneath a stack that is sound, which is carried in its place. Misaligned: a
# stack with a line beneath it gone, or changed since the stack was marked, so that it no longer
# stands for its lines. Unresolved: it rests on a message the archive does not hold, or on nothing.
# Of a refusal, the judgments and the silencings of it (its family), the newest sound one is carried
# and the others are cooled beneath it: where that one is a silencing, the family is silenced.
STATES = ("carried", "cooled", "misaligned", "unresolved")
# A pasted text's id, as an anchor is written: its message's id and a number, between backticks.
SPECIAL_ID = re.compile(r"`([0-9a-f]{8}\+\d+|=[A-Za-z0-9_-]{1,128}(?:\+\d+)?)`")
MADE = 13  # the make of the database: one of another make is built again before it is read (5: anchors by label;
# 6: a paste ends at the closing tag of its own id; 7: a label of the kind refused, which an older make never read;
# 8: a label of the kind silenced; 9: each anchor with the message it rests on; 10: exact anchors; 13: the answered
# dialogs, in a table of their own)
# Which model wrote a label is kept beside the pages, not in them, so that every page reads as it did.
MODELS = "models.txt"
SIGNED = re.compile(r"^([RWNXS]\d+)@([0-9a-f]{6})\s+(\S+)$")
LINE_TO_ID = re.compile(r"^\|\s*(\d{3,})\s*\|\s*`([0-9a-f]{8})`\s*\|")
# Word stems, so that "paint" finds "painted".
TOKENS = "porter unicode61 remove_diacritics 2"
TERM = re.compile(r'"([^"]*)"|(\w+\*?)')  # a phrase in quotes, or a word, which a * may end
NEAR = 500  # characters of a neighbour shown in a thread
AROUND = 50  # messages before and after the one a thread is about, at most
TRIED = 5  # words of a miss whose nearest words are looked for: the answer names five at most
WHOLE = 6000  # characters of the message a thread is about
PAIRED = 12000  # characters of the texts of one pair the door shows, together; each is still cut at WHOLE


def place(cwd: Path) -> tuple[Path, Path | None]:
    """The home of the project `cwd` stands in, with the project's folder where the home lies
    outside it (see record.place); or the folder CROSSING_HOME names, for a harness that has
    no project of its own to be found. A home named outright is believed, as any other, only
    where the person's record names it for this project (see `kept`).

    Where the record names a home outside the project and a `crossings/` folder the record does
    not name now stands in the project (one a repository brought since), the home outside is
    still the project's: a folder that arrived is not let hide the one the person switched on
    (see `passed_over`)."""
    named = os.environ.get("CROSSING_HOME")
    if named:
        return Path(named), None
    folder, top, out = record.located(cwd)
    own = _own(cwd, folder, top, out)
    if own is not None:  # a folder below its project's that the person gave a home of its own
        return own, Path(spelled(cwd))
    if not out and not believed(top, folder):
        away = record.outside(top)
        if away.is_dir() and believed(top, away):
            return away, top
    return folder, top if out else None


def _owner(folder: Path, top: Path, out: bool) -> Path:
    """The folder a home found for a folder belongs to: the project's top, for a home outside it, or
    the folder that holds the home, for a `crossings/` folder."""
    return top if out else folder.parent


def _own(cwd: Path, folder: Path, top: Path, out: bool) -> Path | None:
    """The home of its own the person gave a folder that lies below the folder its home belongs to
    (`switch here`): outside the project, as the home of a project with no `crossings/` folder is,
    named by the folder's own path, and believed where the person's record names it for this folder
    as a project of its own. Nothing otherwise."""
    spot = Path(spelled(cwd))
    if record._same(spot, _owner(folder, top, out)):
        return None
    away = record.outside(spot)
    return away if believed(spot, away) else None


def spelled(path: Path) -> str:
    """A folder as the person's record names it: resolved, and spelled as the disk spells it (see
    record.spelled), so that one folder is named one way by whichever spelling it was reached."""
    return str(record.spelled(path.resolve()))


def believed(top: Path, folder: Path) -> bool:
    """Whether the person's record names this home for the project whose top this is: by the same
    text, or, for a line written with another spelling of the same folders, by the files themselves
    (os.path.samefile). A home that is no longer there is named by no line."""
    held = consented()
    if (str(top), spelled(folder)) in held:
        return True
    return any(record._same(Path(project), top) and record._same(Path(home_), folder) for project, home_ in held)


def linked(cwd: Path) -> Path | None:
    """The project's own `crossings` where it is a link, to a folder or to nothing: found as the
    project's home (see record.located), and neither believed nor switched on, so that nothing is
    kept, read or located through it. A home named outright (CROSSING_HOME) is not asked about."""
    if os.environ.get("CROSSING_HOME"):
        return None
    folder, _, out = record.located(cwd)
    return folder if not out and folder.is_symlink() else None


def passed_over(cwd: Path) -> Path | None:
    """The `crossings/` folder in the project `cwd` stands in that was passed over because the
    person's record names a home outside the project (see `place`); or nothing."""
    if os.environ.get("CROSSING_HOME"):
        return None
    folder, _, out = record.located(cwd)
    return folder if not out and place(cwd)[0] != folder else None


PASSED = "passed-over.txt"  # the `crossings/` folders the person was told were passed over, by who told them
PASSING = (
    "A crossings/ folder in this project was passed over: Crossings goes on keeping this project's home "
    "where you switched it on, outside the project."
)


def passed_note(cwd: Path, folder: Path, by: str) -> str | None:
    """Where a `crossings/` folder in the project was passed over for the home the person switched
    on outside it (see `passed_over`): the sentence that says so, once for each of the hooks and
    `status` (`by`), kept in the home's `passed-over.txt`; or nothing."""
    found = passed_over(cwd)
    return PASSING if found is not None and once(folder, PASSED, f"{by} {found.resolve()}") else None


def here(cwd: Path) -> Path:
    """Where the home of the project `cwd` stands in lies, believed or not: see `kept`, which is
    how the hooks, the door and its server come to a project's home."""
    return place(cwd)[0]


def switched() -> Path:
    """The person's own record of the projects they switched Crossings on in: a file in their
    own folder, outside every project, so that no repository can hold it. CROSSING_SWITCHED
    names another, for a test."""
    return Path(os.environ.get("CROSSING_SWITCHED") or record.own() / ".claude" / "crossing" / "switched")


def _record_objects() -> list[dict]:
    """The lines of the person's record that are objects, in its order. A line that is not one
    is passed over, and so is one whose home or project holds a NUL, which names no folder."""
    try:
        lines = record.lines_in(switched())
    except OSError:
        return []
    found = []
    for line in lines:
        try:
            given = json.loads(line)
        except ValueError:
            continue
        if (
            isinstance(given, dict)
            and isinstance(given.get("home"), str)
            and not any(
                isinstance(given.get(name), str) and "\0" in given[name] for name in ("home", "project", "joined")
            )
        ):
            found.append(given)
    return found


def _record_lines() -> list[dict]:
    """The lines of the person's record that switch a project on: a project's top and its home."""
    return [given for given in _record_objects() if isinstance(given.get("project"), str)]


def consented() -> set[tuple[str, str]]:
    """Each line of the record, as the resolved path of a project's top and of its home. A line
    that is not one is passed over."""
    return {(given["project"], given["home"]) for given in _record_lines()}


# The person's record also keeps, for a folder below the folder its home belongs to, that they shared
# that home from it (`switch join`): a line {"home": ..., "joined": <the folder>} beside the project's
# own, which names no project and so switches nothing on, and which an earlier make passes over.


def joined(cwd: Path, folder: Path) -> bool:
    """Whether the person shared this home from the folder `cwd` (see `_found`): by the same text, or,
    for a line written with another spelling of the same folders, by the files themselves."""
    spot, home_ = spelled(cwd), spelled(folder)
    held = {(given["joined"], given["home"]) for given in _record_objects() if isinstance(given.get("joined"), str)}
    if (spot, home_) in held:
        return True
    return any(record._same(Path(each), Path(spot)) and record._same(Path(made), folder) for each, made in held)


def join(cwd: Path, folder: Path) -> None:
    """Keep in the person's record that they shared this home from the folder `cwd`, once: a second join
    asked at the same moment, which found the folder not joined before the first wrote, writes nothing."""
    with _recording():
        if not joined(cwd, folder):
            line = {"home": spelled(folder), "joined": spelled(cwd)}
            record.add(switched(), json.dumps(line, ensure_ascii=False) + "\n")


def consent(cwd: Path, given: tuple[Path, Path] | None = None) -> None:
    """Keep in the person's record that they switched Crossings on in the project `cwd` stands
    in, for the home it has (see `place`: a home named outright by CROSSING_HOME too); or, `given`,
    for that home and that project, as a folder given a home of its own is (`switch here`). `switch`
    is the one act that calls this."""
    folder, top = given if given is not None else (place(cwd)[0], record.located(cwd)[1])
    with _recording():
        if believed(top, folder):
            return
        record.add(switched(), json.dumps({"project": str(top), "home": spelled(folder)}, ensure_ascii=False) + "\n")


@contextlib.contextmanager
def _recording():
    """The person's record of switches, held by one writer at a time: a line `consent` appends
    and the record `_spans_kept` writes whole would otherwise be read and written at once, and
    the one line lost. The lock is a file beside the record (`switched.lock`); one not had within
    WAIT seconds is said as an OSError, which the switch says to the person."""
    switched().parent.mkdir(parents=True, exist_ok=True)
    held = _held_at(switched().with_name(switched().name + ".lock"))
    if held is None:
        raise OSError(f"the person's record of switches was held by another switch for {WAIT:.0f} seconds")
    try:
        yield
    finally:
        _let_go(switched().with_name(switched().name + ".lock"), held)


# The person's record also keeps, for a home that has a record of when Crossings was off, how many
# lines that record had when the switch last wrote it: a line {"home": ..., "spans": N} beside the
# project's own, which names no project and so switches nothing on. Beside it, as an optional field
# (`held`), it keeps what the three files of that record held then: how many spans `off.txt` held,
# how many ids `unsaid.txt` held, and how many places `off-places.jsonl` held. A file that then holds
# fewer, or is missing where it held any, or cannot be read, was taken away, cut or damaged by
# something other than the switch (a session, a checkout or a clean of a home inside a repository),
# and what it said can no longer be told: nothing is archived for that home until the person
# switches it on. So too where a line of `off.txt` is damaged, so that it is no span. Beside the
# counts, as an optional field (`sealed`), it keeps a digest of what each file held then, in its order:
# a file whose first spans, ids or places are no longer those, though as many, had one changed for
# another (a sync, a pull, another program), and is read as one that holds fewer. A line written by an
# earlier make has no `held`, and its count of lines is read as it always was; one with `held` and no
# `sealed` is read by its counts alone.


def spanned(folder: Path) -> int:
    """How many lines the home's record of when Crossings was off had when the switch last wrote
    it, as the person's record keeps it; nought where it keeps none."""
    found = _spans_line(folder)
    count = found.get("spans")
    return count if type(count) is int and count >= 0 else 0


def _spans_line(folder: Path) -> dict:
    """The person's record's last line of counts for this home (see `spanned`), or nothing: named
    by its folder as the record names it, or by another spelling of the same folder."""
    home = spelled(folder)
    lines = [
        given
        for given in _record_objects()
        if "spans" in given and (given["home"] == home or record._same(Path(given["home"]), folder))
    ]
    return lines[-1] if lines else {}


def steadied(folder: Path) -> float | None:
    """The steady clock's reading (see off.steady) as the switch kept it in the person's record when
    it last switched this home off; nothing where none was kept."""
    found = _spans_line(folder).get("steady")
    return float(found) if type(found) in (int, float) else None


def _held(folder: Path) -> dict | None:
    """What the three files of the home's record of when Crossings was off held as the switch last
    wrote it (see `_spans_kept`): spans, ids and places, each a count; nothing where the person's
    record keeps none, as a line an earlier make wrote keeps none."""
    found = _spans_line(folder).get("held")
    if not isinstance(found, dict):
        return None
    return {name: found[name] if type(found.get(name)) is int and found[name] >= 0 else 0 for name in HELD}


HELD = ("spans", "unsaid", "places")


def _sealed_line(folder: Path) -> dict:
    """The digests the person's record keeps of what the three files held as the switch last wrote
    them (see `_spans_kept`), by name; none where it keeps none, as a line an earlier make wrote."""
    found = _spans_line(folder).get("sealed")
    if not isinstance(found, dict):
        return {}
    return {name: found[name] for name in HELD if isinstance(found.get(name), str)}


def _sealed(items: list[str]) -> str:
    """A digest of what a file of the record of when Crossings was off holds, in its order."""
    return hashlib.sha256("\n".join(items).encode("utf-8", "surrogateescape")).hexdigest()


def _held_items(folder: Path, lines: list[str]) -> dict[str, list[str]]:
    """What the three files hold now, each in its order: the spans of `off.txt` (its `lines`), the
    ids of `unsaid.txt` and the places of `off-places.jsonl`. One that is there and cannot be read
    is said so (OSError)."""
    return {"spans": off.held_spans(lines), "unsaid": off.unsaid_ids(folder), "places": _places_listed(folder)}


def _spans_kept(folder: Path, steady: float | None = None) -> None:
    """Keep in the person's record how many lines the home's record of when Crossings was off has
    now, and what its three files hold now (`held`: the spans of `off.txt`, the ids of `unsaid.txt`
    and the places of `off-places.jsonl`); and, as the switch turns it off, the steady clock's
    reading at that moment (`steady`, see off.closed). The switch calls this once it has written
    those files, and once the project's own line is in the record. The record is written whole
    beside itself and put in its place, under its lock (see `_recording`); its other lines stay as
    they are."""
    home = spelled(folder)
    lines = lines_of(within(folder, off.FILE).read_text(encoding="utf-8", errors="surrogateescape"))
    count = len(lines)
    items = {"spans": off.held_spans(lines)}
    for name, listing in (("unsaid", off.unsaid_ids), ("places", _places_listed)):
        try:
            items[name] = listing(folder)
        except OSError:  # a file that cannot be read now holds nothing that can be told: `lost` says so
            items[name] = []
    held = {name: len(items[name]) for name in HELD}
    sealed = {name: _sealed(items[name]) for name in HELD}
    with _recording():
        kept = []
        for line in lines_of(switched().read_text(encoding="utf-8", errors="surrogateescape")):
            try:
                given = json.loads(line)
            except ValueError:
                given = None
            if not (
                isinstance(given, dict)
                and isinstance(given.get("home"), str)
                and "spans" in given
                and "project" not in given
                and (given["home"] == home or record._same(Path(given["home"]), folder))
            ):
                kept.append(line)  # all but the count written before this one
        kept.append(
            json.dumps(
                {
                    "home": home,
                    "spans": count,
                    **({"steady": steady} if steady is not None else {}),
                    "held": held,
                    "sealed": sealed,
                },
                ensure_ascii=False,
            )
        )
        fresh = switched().with_name(switched().name + ".new")
        fresh.write_text("".join(line + "\n" for line in kept), encoding="utf-8", errors="surrogateescape")
        os.replace(fresh, switched())


def lost(folder: Path) -> bool:
    """Whether what the home's record of when Crossings was off held can no longer be told: any of
    its three files holds fewer than the person's record keeps it held when the switch last wrote it
    (see `_held`): fewer spans in `off.txt`, fewer ids in `unsaid.txt`, fewer places in
    `off-places.jsonl`, one of them missing where it held any; or as many, of which those it held
    then are no longer the same, in the same order (see `_sealed_line`); or one of them is there and cannot be
    read; or `off.txt` holds a line that is no span since the switch last kept everything before
    that moment off (see off.untold). Where the record keeps only how many lines `off.txt` had (a
    line an earlier make wrote, see `spanned`), fewer lines are what is missed. Nothing is then
    archived for it, nor counted, nor given on a words page, until the person switches Crossings on
    again. A file that is not there because nothing was ever kept in it is no loss."""
    was, held = spanned(folder), _held(folder)
    try:
        lines = lines_of(within(folder, off.FILE).read_text(encoding="utf-8", errors="surrogateescape"))
    except FileNotFoundError:
        if was or (held and held["spans"]):
            return True
        lines = []
    except OSError:
        return True
    if off.untold(lines):
        return True
    if held is None and len(lines) < was:
        return True
    try:
        now = _held_items(folder, lines)
    except OSError:  # one of them is there and cannot be read
        return True
    if held is None:
        return False
    sealed = _sealed_line(folder)
    return any(
        len(now[name]) < held[name] or (name in sealed and _sealed(now[name][: held[name]]) != sealed[name])
        for name in HELD
    )


def kept(cwd: Path) -> Path | None:
    """The home of the project `cwd` stands in, where the person switched Crossings on there; or
    nothing. A home is believed only where the person's record names it for this project: a
    folder a repository ships, or one put in a home's place since, is no home, and the project is
    one where Crossings was never switched on. A project's own `crossings` that is a link is no
    home either, wherever it leads and whatever the record names (see `linked`). A home named
    outright (CROSSING_HOME) is believed by the same rule: only where the record holds a line for
    this project that names it, which `switch on` writes while that setting stands. Another
    project's home, whose name can be told from its path, is not opened by naming it."""
    folder, beneath = _found(cwd)
    return None if beneath else folder


def belongs(cwd: Path) -> Path:
    """The folder the home found for `cwd` belongs to: the project's top for a home outside it, else
    the folder that holds the home (see `_found`)."""
    folder, project = place(cwd)
    return project if project is not None else folder.parent


def waiting(cwd: Path) -> Path | None:
    """The home believed for the project `cwd` stands in, where `cwd` lies below the folder that home
    belongs to and the person has not yet answered for it (see `kept`); nothing otherwise."""
    folder, beneath = _found(cwd)
    return folder if beneath else None


def _found(cwd: Path) -> tuple[Path | None, bool]:
    """The home believed for the project `cwd` stands in, or nothing; and whether `cwd` lies below the
    folder that home belongs to, unanswered: neither joined to it (`switch join`) nor given a home of its
    own (`switch here`). A session that starts below another's home is not taken into it by finding it
    on the way up: what it says is kept, and what that home holds is read, only from the person's
    answer for that folder on. A home named outright (CROSSING_HOME) is the person's own choice, and is
    never below."""
    if record.astray(cwd):  # a setting that names a place inside the project is not followed
        return None, False
    folder, project = place(cwd)
    if folder.is_symlink() and folder == linked(cwd):  # a project's crossings that is a link is no home
        return None, False
    top = project if project is not None else record.located(cwd)[1]
    if not (folder.is_dir() and believed(top, folder)):
        return None, False
    if os.environ.get("CROSSING_HOME"):
        return folder, False
    return folder, not record._same(Path(spelled(cwd)), belongs(cwd)) and not joined(cwd, folder)


def offered(cwd: Path) -> Path | None:
    """The home on this computer (see `ours`), as the project `cwd` stands in may reach it: only
    where the person switched Crossings on there and its switch is on. Any other project is one
    where Crossings was never switched on, and the home that is the whole computer's is no more
    open to it than its own."""
    folder = kept(cwd)
    return ours() if folder is not None and active(folder) else None


def ours() -> Path:
    """The home on this computer that belongs to the person and the session, reached only from a
    project where Crossings is switched on and on (see `offered`)."""
    return Path(os.environ.get("CROSSING_OURS") or record.own() / ".claude" / "crossing" / "ours")


def home(cwd: Path, which: str = "here") -> Path:
    return ours() if which == "ours" else here(cwd)


# --- the person's switch --------------------------------------------------------------------


def word(folder: Path, name: str) -> str:
    """One of a home's plain files of one word (`switch`, `mode`, `carry`)."""
    try:
        return "\n".join(record.lines_in(within(folder, name))).strip().lower()
    except OSError:
        return ""


def active(folder: Path) -> bool:
    """Whether Crossings keeps anything in this home: the folder is there, and its switch does
    not say off. A project whose home was never made is one where Crossings was never switched
    on; nothing is kept for it, and no folder is made by looking."""
    return folder.is_dir() and word(folder, "switch") != "off"


SETTINGS = ("mode", "carry", "frame-size", "copy")  # the setting files `unclaimed` names by name


def unclaimed(cwd: Path) -> dict | None:
    """Where the home of the project `cwd` stands in is there already, holds any file but a
    `.gitignore`, and the person's record has no line for it: a `crossings/` folder that came with
    a repository, or a home made by hand. What it holds, and where; or nothing. Beside its messages
    and labels: whether it holds an index (`store.db`), a hand-over page, which setting files of
    SETTINGS, whether `models.txt`, and how many other files. A home named outright
    (CROSSING_HOME) is asked about as any other."""
    folder, project = place(cwd)
    return _unclaimed_at(folder, project if project is not None else record.located(cwd)[1])


def _unclaimed_at(folder: Path, top: Path) -> dict | None:
    """`unclaimed`, for this home of the project whose top this is."""
    if not folder.is_dir() or believed(top, folder):
        return None
    record.sound(folder)
    files = [path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()]
    files = [name for name in files if name != ".gitignore"]
    if not files:
        return None
    named = {"store.db", "hand-over.md", MODELS, *SETTINGS}
    held = {
        "folder": folder,
        "messages": len(_archived(folder)),
        "labels": len(labels(folder)),
        "index": "store.db" in files,
        "page": "hand-over.md" in files,
        "settings": [name for name in SETTINGS if name in files],
        "models": MODELS in files,
    }
    kept = {f"said/{page.name}" for page in said_pages(folder)} | {
        f"labels/{page.name}" for page in pages(folder) if page.parent.name == "labels"
    }
    held["others"] = sum(1 for name in files if name not in named and name not in kept)
    return held


def empty(folder: Path) -> bool:
    """Whether a home's folder holds nothing yet: no folder, and no file but those whose names
    begin with a dot (`.DS_Store`, `.gitkeep`, `.gitignore`), which a system, a repository or the
    person's tools leave and which say nothing of how the home is to be set. The one such file
    the plugin writes is `.gitignore` (see `ignored`), and only once a home is switched on."""
    return all(entry.is_file() and entry.name.startswith(".") for entry in folder.iterdir())


def switch(cwd: Path, to: str) -> str:
    """Turn the person's switch for the project `cwd` stands in: `on`, `off`, or `toggle` to
    turn it over; or `adopt`, which switches on a home that holds what this computer has no
    record of switching on. Gives how it now stands: on, off, or never, where a project the
    person never switched on was to be switched off, which changes nothing and writes nothing;
    `unclaimed`, where switching on was asked of such a home (see `unclaimed`), which is then
    not switched on, and nothing is written; or `astray`, where a setting names a place inside
    the project (see record.astray), and nothing is written either; or `linked`, where switching
    on was asked and the project's own `crossings` is a link (see `linked`): nothing is written,
    in it, where it leads, or outside the project.

    Switching on is the one act that makes a home, and the one that keeps in the person's
    record (see `switched`) that this project's home is believed. A project with no `crossings/`
    folder gets one outside it, set to cut beside the harness's summary and to carry the frame as
    a note, with a plain file `project` that holds the path of the project it belongs to, so that
    a person can tell the homes apart. A home that is there and holds nothing yet (see `empty`),
    a project's own `crossings/` folder among them, is set the same way as it is switched on; one
    inside the project is given no `project` file. A home that holds anything is only switched,
    and nothing else in it is changed: what it holds is its person's. Once switched on it holds
    its switch, so switching it off and on again never writes `mode` or `carry` anew.

    Switching off keeps the line in the record and turns the home's own switch, and keeps the
    moment in the home's `off.txt`: a span opens, which switching on again closes (see
    crossing/off.py). Nothing said inside a span is ever archived. The span is opened before the
    switch is turned off, and closed only after it is turned on: an act cut short between the
    two leaves the span the wider. Switching on gives `again` where it closed a span. Switching
    off also keeps the steady clock's reading in the person's record, so that what was said while
    it was off is kept off where the clock was set back meanwhile (see off.closed).

    The person's record keeps what `off.txt`, `unsaid.txt` and `off-places.jsonl` hold each time the
    switch writes them (see `lost`). Where one of them since holds fewer, is missing where it held
    any, or cannot be read, or `off.txt` holds a line that is no span (see off.untold), switching on
    keeps everything before this moment as off the record, by a span from the first moment there is
    to now, and, in every transcript the archive knows, by the id of each message it does not hold,
    whatever time that bears (see `_unsaid_by_id`); archiving goes on from here; it gives `restored`.

    Where the home lies inside a repository and holds no ignore file, switching on writes one
    (see `ignored`).

    A folder below the folder its home belongs to switches nothing of that home until the person
    answers for it (see `_found`): any word but these gives `below`, and nothing is written. `join`
    shares the home from that folder, kept in the person's record (see `join`), and gives `joined`;
    asked where nothing waits on the folder, it gives `joined` where it was shared already, `alone`
    where the folder is its home's own, and `never` where nothing is switched on. `here` gives the
    folder a home of its own, outside the project and named by the folder's path, and switches that
    on as `on` does, as a project of its own; one that holds what this computer has no record of
    switching on gives `occupied`, and nothing is written. Anywhere else `here` is `on`. Switching on
    a project's home from a folder below it, where none was believed, shares it from that folder too."""
    if record.astray(cwd):
        return "astray"
    above = waiting(cwd)
    if above is not None and to == "join":
        join(cwd, above)
        return "joined"
    if above is not None and to != "here":
        return "below"  # a folder below another's home switches nothing of it until the person answers for it
    folder, project = place(cwd)
    trusted = kept(cwd) is not None
    if to == "join":  # nothing waits on this folder: it is its home's own, joined already, or never switched on
        if not trusted:
            return "never"
        return "joined" if joined(cwd, folder) else "alone"
    given = None
    if to == "here":  # a folder of its own, where it lies below the folder its home belongs to; else as `on`
        located, top, out = record.located(cwd)
        spot = Path(spelled(cwd))
        if not os.environ.get("CROSSING_HOME") and not record._same(spot, _owner(located, top, out)):
            folder, project = record.outside(spot), spot
            trusted = folder.is_dir() and believed(spot, folder)
            given = (folder, spot)
            if _unclaimed_at(folder, spot) is not None:
                return "occupied"  # what was made there before is not taken with no word said
    on = to in ("on", "adopt", "here") or (to == "toggle" and not (trusted and active(folder)))
    if not on and not trusted:
        return "never"
    if on and folder.is_symlink() and folder == linked(cwd):
        return "linked"  # nothing is located, made or switched on through it
    record.sound(folder)  # nothing is switched in a home with a link in it
    adopted = on and given is None and unclaimed(cwd) is not None
    if adopted and to != "adopt":
        return "unclaimed"  # content someone else made is not trusted with no word said
    if not folder.is_dir() or (on and empty(folder)):  # judged before the switch writes a file of its own
        folder.mkdir(parents=True, exist_ok=True)  # two sessions may switch one project on at the same moment
        within(folder, "mode").write_text("beside\n", encoding="utf-8")
        within(folder, "carry").write_text("note\n", encoding="utf-8")
        if project is not None:
            within(folder, "project").write_text(f"{project}\n", encoding="utf-8")
    # The span and the switch file are written with the home's lock held, as an archive reads them
    # (see `archive`): an archive under way as the switch turns has read the spans as they now stand.
    # One lock order for every act: the home's lock first, then the person's record's (`_recording`,
    # which `consent` and `_spans_kept` take within it); nothing takes them the other way about.
    held = _locked(folder)
    if held is None:
        raise OSError(f"the home was held by another act for {WAIT:.0f} seconds")
    try:
        state = _switched(cwd, folder, on, adopted, fresh=on and not trusted, given=given)
    finally:
        _unlocked(folder, held)
    if on and given is None and waiting(cwd) is not None:  # switched on from a folder below it: shared from there
        join(cwd, folder)
    return state


def _switched(
    cwd: Path, folder: Path, on: bool, adopted: bool = False, fresh: bool = False, given: tuple | None = None
) -> str:
    """`switch`, from its span on, with the home's lock held. A home `adopted` has met no line of
    its `models.txt` and no label of its pages: none of them was signed or marked through the door
    (see `_signs_unmet` and `_labels_unmet`), and each is noted as come by no other way, for the
    person's next `status`. A home not believed until now (`fresh`) keeps no receipt of an earlier
    time (see `_receipts_begun`)."""
    if fresh:
        _receipts_begun(folder, met_none=adopted)
    if adopted and (_signs_unmet(folder) | _labels_unmet(folder)):  # both are asked, and either may note
        _noticed(folder)
    if not on:
        reached = _reached_now(folder)  # where each transcript the archive knows stands, before the span opens
        if off.opened(folder) or not within(folder, PLACES).exists():  # from this moment nothing said is kept
            _places_kept(folder, reached)
        _spans_kept(folder, steady=off.steady())
    within(folder, "switch").write_text("on\n" if on else "off\n", encoding="utf-8")
    if not on:
        return "off"
    consent(cwd, given)
    ignored(folder)
    was_lost = lost(folder)  # a home adopted with a damaged record is restored as it is switched on, too
    closed = off.closed(folder, since=steadied(folder))
    placed = list(_places(folder)) if was_lost else []  # the transcripts it knew as it was turned off
    _unsaid_by_place(folder)  # what the transcripts it knew gained meanwhile is off, by its place, whatever its time
    if was_lost:
        _unsaid_by_id(folder, placed)  # in a transcript it knows, what it does not hold is off by its id, too
        off.everything_before(folder)  # what the missing record may have held is kept off, all of it
    if closed or was_lost or within(folder, off.FILE).exists():
        _spans_kept(folder)
    if within(folder, "store.db").exists():  # whatever index the folder held, it is made anew from the plain files
        if searchable():
            build(folder)
        else:  # it cannot be made here, and one that came from elsewhere is not read: it goes, as it may at any time
            within(folder, "store.db").unlink()
    if adopted:  # known from its first moment here, where it came with strikes or a key
        strikes_kept(folder, first=True)
    return "restored" if was_lost else "again" if closed else "on"


# Where each transcript the archive knows stood as the switch was turned off: one line a transcript,
# by its resolved path as its marker names it, the byte just after its last whole line then and the
# digest of the bytes before it (as `markers`). Switching on again keeps off, by id in unsaid.txt,
# every row those transcripts gained between that place and the place they stand at then, whatever
# time a row bears: a clock set forward and back while it was off moves no row out of the span. A
# transcript the archive never met is judged by its rows' times alone (see off.judged).
PLACES = "off-places.jsonl"


def _reached(handle) -> int:
    """The byte just after the last whole line of an open transcript as it stands."""
    end = os.fstat(handle.fileno()).st_size
    while end > 0:
        start = max(0, end - 65536)
        handle.seek(start)
        at = handle.read(end - start).rfind(b"\n")
        if at >= 0:
            return start + at + 1
        end = start
    return 0


def _reached_now(folder: Path) -> dict[str, dict]:
    """Where each transcript the home's markers name stands now (see PLACES), by its path."""
    found = {}
    for key in markers(folder):
        name = key[: -len("#unattended")] if key.endswith("#unattended") else key  # a session no person sat in
        try:
            with open(name, "rb") as handle:
                at = _reached(handle)
                found[name] = {"offset": at, "check": _check(handle, at)}
        except (OSError, ValueError):  # a transcript that is gone, or a path that names none: nothing is said in it
            continue
    return found


def _places_kept(folder: Path, reached: dict[str, dict]) -> None:
    """Keep PLACES whole, written beside itself and put in its place; where the archive knows no
    transcript, no file is made."""
    if not reached:
        return
    fresh = within(folder, PLACES + ".new")
    fresh.write_text(
        "".join(json.dumps({"path": name, **at}, ensure_ascii=False) + "\n" for name, at in reached.items()),
        encoding="utf-8",
    )
    os.replace(fresh, within(folder, PLACES))


def _places(folder: Path) -> dict[str, dict]:
    """The places PLACES keeps, by path. A line that is not one is passed over, and so is one whose
    path holds a NUL, which names no file."""
    try:
        return _places_in(folder)
    except OSError:
        return {}


def _places_listed(folder: Path) -> list[str]:
    """The places PLACES holds (see `_places`), each as one line of its path, offset and check, in the
    file's order: none where there is no file; a file that is there and cannot be read is said so
    (OSError). The person's record keeps how many and a digest of them each time the switch writes
    the record of the spans (see `lost`)."""
    try:
        found = _places_in(folder)
    except FileNotFoundError:
        return []
    return [json.dumps([path, at["offset"], at["check"]], ensure_ascii=False) for path, at in found.items()]


def _places_in(folder: Path) -> dict[str, dict]:
    lines = record.lines_in(within(folder, PLACES))
    found = {}
    for line in lines:
        try:
            at = json.loads(line)
        except ValueError:
            continue
        if (
            isinstance(at, dict)
            and isinstance(at.get("path"), str)
            and "\0" not in at["path"]
            and type(at.get("offset")) is int
            and at["offset"] >= 0
            and isinstance(at.get("check"), str)
        ):
            found[at["path"]] = {"offset": at["offset"], "check": at["check"]}
    return found


def _unsaid_by_place(folder: Path) -> None:
    """As the switch turns on: keep in unsaid.txt the id of every message, of either voice, that a
    transcript PLACES names gained since the switch was turned off, up to its last whole line now;
    then PLACES goes. A transcript that is shorter now, or whose bytes before its place are not
    those that were there, is another one, and its rows are judged by their times alone."""
    ids = []
    for name, at in _places(folder).items():
        try:
            with open(name, "rb") as handle:
                end = _reached(handle)
                if end < at["offset"] or _check(handle, at["offset"]) != at["check"]:
                    continue  # another transcript in its place: its rows are judged by their times alone
            ids += _said_ids(name, at["offset"], end)
        except (OSError, ValueError):  # gone since, or a path that names none: nothing more is said in it
            continue
    off.keep_unsaid(folder, ids)
    try:
        within(folder, PLACES).unlink()
    except FileNotFoundError:
        pass


def _said_ids(name: str, start: int, end: int) -> list[str]:
    """The ids of the messages, of either voice, a transcript holds from the byte `start` up to the
    byte `end`, a line's end: those a reading would take as said, by id alone."""
    gained = itertools.takewhile(lambda item: item[0] <= end, transcript.appended(Path(name), start))
    return [
        uuid
        for _, row in gained
        for uuid in [str(row.get("uuid") or "") if row is not None else ""]
        if record.nameable(uuid)
        and (transcript.person(row, whole=True) or transcript.session(row, whole=True) or transcript.passed(row))
    ]


def _unsaid_by_id(folder: Path, placed: list[str]) -> None:
    """As a home whose record of when Crossings was off was lost is switched on (see `lost`): keep in
    unsaid.txt the id of every message, of either voice, that a transcript the archive knows holds up
    to its last whole line now and the archive does not hold, whatever time it bears. A transcript
    is known by its marker (one a session no person sat in has as well) and by `placed`, the paths
    PLACES named; a row whose clock was set forward is then kept off by its id, as the span from
    FIRST keeps the rest off by its time. A transcript the archive never met is judged by its rows'
    times alone, as before."""
    names = [key[: -len("#unattended")] if key.endswith("#unattended") else key for key in markers(folder)]
    held = {row["uuid"] for row in _archived(folder)}
    ids = []
    for name in dict.fromkeys(names + placed):
        try:
            with open(name, "rb") as handle:
                end = _reached(handle)
            ids += [uuid for uuid in _said_ids(name, 0, end) if uuid not in held]
        except (OSError, ValueError):  # gone, or a path that names none: nothing more is said in it
            continue
    off.keep_unsaid(folder, ids)


# What a home inside a repository is given as its ignore file, where it has none: everything in it
# is ignored but the label pages, the pages of the cuts and the file itself, which the person may
# want read beside the work. The words in said/, the database and every small file of ids, spans,
# markers, signatures and flags stay out of the repository.
IGNORE = """# Written by Crossings as it was switched on: what was said stays out of the repository.
# Only the label pages, the pages of the cuts and this file may be kept beside the work.
*
!.gitignore
!hand-over.md
!labels/
!labels/*.md
!*-cut-*.md
"""
IGNORED_TOLD = "ignore-told.txt"  # that `status` said, once, that an ignore file there leaves said/ in


def repository(folder: Path) -> Path | None:
    """The top of the repository a folder lies in (one that holds `.git`), looked for upward from
    it and no further than the person's own folder; or nothing."""
    house = record.own().resolve()
    for each in (folder.resolve(), *folder.resolve().parents):
        if (each / ".git").exists():
            return each
        if each == house:
            break
    return None


def ignored(folder: Path) -> bool:
    """Write the home's ignore file (IGNORE) where the home lies inside a repository and has none.
    An ignore file that is there is left as it is. Gives whether one was written."""
    path = within(folder, ".gitignore")
    if path.exists() or repository(folder) is None:
        return False
    path.write_text(IGNORE, encoding="utf-8")
    return True


def leaves_said(folder: Path) -> bool:
    """Whether the home lies inside a repository and its ignore file, there already, does not
    cover `said/` by any plain line of its own with no later line that takes it back.

    A line covers the folder itself (`*`, `**`, `said`, `said/`, `/said`, `/said/`), and then only a
    later line that takes that folder back (`!said/` and the like) uncovers it, since git looks into
    no folder it leaves out; or a line covers what the folder holds (`said/*`, `said/**`, and `*` and
    `**` too), and then any later line that could take back a page of it uncovers it: one that begins
    with `said/`, or one with no `/` but at its end that holds a wildcard, ends in `.jsonl` or names
    `runs.key`, as git reads such a line in every folder. A rule made of other patterns is not read,
    and is taken as not covering it."""
    path = within(folder, ".gitignore")
    if repository(folder) is None or not path.is_file():
        return False
    folder_out = pages_out = False
    for line in lines_of(path.read_text(encoding="utf-8", errors="replace")):
        line = line.strip()
        back = line.startswith("!")
        bare = line.lstrip("!").lstrip("/")
        name = bare.rstrip("/")
        if name in ("*", "**", "said"):
            folder_out = not back
        if name in ("*", "**", "said/*", "said/**"):
            pages_out = not back
        elif back and (
            bare.startswith("said/")
            or ("/" not in name and (any(ch in name for ch in "*?[") or name.endswith(".jsonl") or name == "runs.key"))
        ):
            pages_out = False
    return not (folder_out or pages_out)


# --- what was struck -------------------------------------------------------------------------


def struck(folder: Path) -> set[str]:
    return set(_strike_lines(folder))


def _strike_lines(folder: Path) -> list[str]:
    """What struck.txt names: the token of each line, before any `#` and its reason. A line whose
    reason holds a byte that is no text still strikes its token; one whose token is no text is
    passed over, with a line in the log (see record.decoded)."""
    path = within(folder, "struck.txt")
    try:
        lines = lines_of(path.read_bytes().decode("utf-8", errors="surrogateescape"))
    except OSError:
        return []
    found = []
    for line in lines:
        token = line.split("#")[0].strip()
        try:
            token.encode("utf-8")
        except UnicodeEncodeError:
            record.passed(path)
            continue
        found += [token] if token else []
    return found


def _is_struck(row: dict, gone: set[str]) -> bool:
    return bool(gone) and (row["id"] in gone or row["uuid"] in gone or f"session:{row['session']}" in gone)


def kept_out_ids(folder: Path) -> set[str]:
    """The ids, by their first eight characters, of the messages this home keeps out of all it
    gives by id: struck, said while Crossings was off (`unsaid.txt`), and held by a session no
    person sat in (`unattended.txt`). A hand-over's words page that names one is not given."""
    named = struck(folder) | off.unsaid(folder) | unheld(folder)
    return {each[:8] for each in named if re.match(r"[0-9a-f]{8}(?![0-9a-f])", each)}


# --- the archive ------------------------------------------------------------------------------


def said_pages(folder: Path) -> list[Path]:
    """The archive's files, each one reached through `within`: the pages alone, by their names' end. A file of
    answered dialogs lies beside them under another (see `asked_pages`) and is none of them, and an answered dialog
    adds no line to a page. So a make that reads the pages alone, as every make before the answered dialogs did,
    reads from a home what it always read, and shows no answered dialog."""
    return [within(folder, "said", page.name) for page in sorted(within(folder, "said").glob("*.jsonl"))]


def asked_pages(folder: Path) -> list[Path]:
    """The files of answered dialogs, a session each, beside the archive's pages: each one reached through `within`.
    They are files of their own, so that every page of the archive reads as it always did, and a make that knows
    nothing of them reads the home as it did before: it shows no answered dialog."""
    return [within(folder, "said", page.name) for page in sorted(within(folder, "said").glob("*.asked"))]


def _asked(row) -> bool:
    """Whether a line of a file of answered dialogs is one as an archive writes it: an object whose id, whole id
    and session are strings, its time, where it has one, a string too, and that holds a question with its answer or
    what was typed in place of an answer. A question may stand with no answer of its own, as one a response was
    typed to; a line of such questions alone holds nothing of the person's, and is none. Any other line is passed
    over wherever the file is read."""
    if not isinstance(row, dict):
        return False
    get = row.get
    asked, typed = get("asked"), get("response", "")
    return (
        isinstance(get("uuid"), str)
        and isinstance(get("id"), str)
        and isinstance(get("session"), str)
        and isinstance(get("at", ""), str)
        and isinstance(typed, str)
        and isinstance(asked, list)
        and all(
            isinstance(each, dict)
            and isinstance(each.get("question"), str)
            and isinstance(each.get("answer", ""), str)
            and isinstance(each.get("note", ""), str)
            for each in asked
        )
        and bool(typed.strip() or any(each.get("answer") for each in asked))
    )


def exchanged(row: dict) -> str:
    """An answered dialog in words, a line each: every question with the answer it was given and the note typed
    beside it, and what was typed in place of an answer. It is how the index holds one, how the door gives it, and
    what a search finds it by. No option that was not picked is in it: none is kept.

    A question that got no answer of its own says so, and what was typed in place of an answer says that it was
    typed to the dialog as a whole: it stands after the questions, and is read as the answer to none of them."""
    lines = []
    for each in row["asked"]:
        if each.get("answer"):
            lines += [f"Asked: {each['question']}", f"Answered: {each['answer']}"]
            lines += [f"Noted beside it: {each['note']}"] if each.get("note") else []
        else:
            lines += [f"Asked, with no answer of its own: {each['question']}"]
    typed = row.get("response")
    return "\n".join(lines + ([f"Typed in place of an answer, to the dialog as a whole: {typed}"] if typed else []))


def dialogs(folder: Path) -> tuple[list[dict], int]:
    """Every answered dialog the home holds, each with its line's number in its file, its words (see `exchanged`)
    and ASKED for its voice, so that it is ordered and named as a message is and is taken for none; and how many
    lines of those files are no answered dialog and were passed over (an empty line is not counted)."""
    rows, unread = [], 0
    for page in asked_pages(folder):
        for n, line in enumerate(record.decoded(page.read_bytes(), page)):
            line = line.strip(" \t\r\n")
            try:
                row = json.loads(line)
            except ValueError:
                row = None
            if _asked(row):
                rows.append({**row, "_n": n, "voice": ASKED, "text": exchanged(row)})
            elif line:
                unread += 1
    return rows, unread


def _said(row) -> bool:
    """Whether a line of the archive is a message as the archive writes one: an object whose id,
    session, voice and text are strings, its voice one of the two, and its time and model, where
    it has them, strings too. Any other line is passed over wherever the archive is read."""
    if not isinstance(row, dict):
        return False
    get = row.get  # read once a message, for every message the archive holds: kept plain, as it is often run
    return (
        isinstance(get("uuid"), str)
        and isinstance(get("id"), str)
        and isinstance(get("session"), str)
        and isinstance(get("text"), str)
        and get("voice") in (HIS, OWN)
        and isinstance(get("at", ""), str)
        and isinstance(get("model", ""), str)
    )


def _kept(folder: Path, stood: dict | None = None) -> tuple[list[dict], int]:
    """Every message the archive holds, each with its line's number in its page; and how many
    lines of it are no message and were passed over (an empty line is not counted). Where
    `stood` is given, how each page stood as it was read goes into it (see `_since`)."""
    rows, unread = [], 0
    for page in said_pages(folder):
        with open(page, "rb") as handle:
            seen = os.fstat(handle.fileno())  # before it is read: a page changed after this is changed for the record
            data = handle.read()
        lines = record.decoded(data, page)  # a line that is no text is passed over, and costs that line alone
        if stood is not None:
            stood[f"said/{page.name}"] = (len(data), seen.st_mtime_ns, len(lines), _tail(data))
        more, passed = _read(lines)
        rows += more
        unread += passed
    return rows, unread


lines_of = record.lines_of  # a plain file's lines, broken at line feeds alone: the one rule, record's


def _read(lines: list[str], first: int = 0) -> tuple[list[dict], int]:
    """The messages among these lines of a page, each with its line's number, the first being
    `first`; and how many of the lines are no message (an empty line is not counted)."""
    rows, unread = [], 0
    # Reuse the decoder across the page, still requiring a single complete value per line.
    decode = json.JSONDecoder().raw_decode
    for n, line in enumerate(lines, first):
        line = line.strip(" \t\r\n")
        try:
            row, end = decode(line)
        except ValueError:
            row = None
        if _said(row) and end == len(line):
            row["_n"] = n
            rows.append(row)
        elif line.strip():
            unread += 1
    return rows, unread


def _tail(data: bytes) -> str:
    """The digest of the last bytes of a page as it was read, up to CHECKED of them."""
    return hashlib.sha256(data[-CHECKED:]).hexdigest()


def _archived(folder: Path) -> list[dict]:
    return _kept(folder)[0]


def _twinned(folder: Path, ids: list[str]) -> None:
    """Keep in COLLIDED the ids of eight characters that a message just archived shares with
    another the archive holds: each once, by id alone, for the person's next `status`."""
    there = set(collided(folder))
    new = [each for each in dict.fromkeys(ids) if each not in there and record.nameable(each)]
    if new:
        record.add(
            within(folder, COLLIDED),
            "".join(each + "\n" for each in new),
            head="# Ids of eight characters that two messages share, by id alone: status says them.\n",
        )


COLLIDED = "collided.txt"


def collided(folder: Path) -> list[str]:
    """The ids kept in COLLIDED, each once, in its order. A line that is no such id is passed over."""
    try:
        lines = record.lines_in(within(folder, COLLIDED))
    except OSError:
        return []
    return list(dict.fromkeys(line.strip() for line in lines if re.fullmatch(r"[0-9a-f]{8}", line.strip())))


def _text(path: Path) -> str:
    """A file of the home as it stands, for an act that writes it again: a byte that is no text is
    kept as it is (surrogateescape), and written back as it was read (see `_replaced`)."""
    return path.read_bytes().decode("utf-8", errors="surrogateescape")


def _whole(line: str) -> bool:
    """Whether a line read by `_text` is text throughout: no byte of it was kept as it was."""
    try:
        line.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _replaced(folder: Path, path: Path, text: str) -> None:
    """A file of the home written whole beside itself and then put in its place, so that no reader
    ever finds it half written and an act cut short leaves it as it was. Bytes that were no text
    are written back as they were read (see `_text`)."""
    fresh = within(folder, *path.relative_to(folder).parts[:-1], path.name + ".new")
    fresh.write_text(text, encoding="utf-8", errors="surrogateescape")
    os.replace(fresh, path)


# How far each transcript was read, so that the next archive reads only what was added since: a
# plain file of the home, one line a transcript, by its resolved path, as JSON.
MARKERS = "markers.jsonl"
CHECKED = 4096  # bytes before the marker whose digest says the file is still the one that was read


def markers(folder: Path) -> dict[str, dict]:
    """Each transcript's marker: the byte just after the last whole line read (`offset`), and the
    SHA-256 of the bytes before it, up to CHECKED of them (`check`). A line that is not one is
    passed over, and the transcript it was for is read from its first line again."""
    try:
        lines = record.lines_in(within(folder, MARKERS))
    except OSError:
        return {}
    found = {}
    for line in lines:
        try:
            mark = json.loads(line)
        except ValueError:
            continue
        if (
            isinstance(mark, dict)
            and isinstance(mark.get("path"), str)
            and type(mark.get("offset")) is int
            and mark["offset"] >= 0
            and isinstance(mark.get("check"), str)
        ):
            found[mark["path"]] = {"offset": mark["offset"], "check": mark["check"]}
            if isinstance(mark.get("at"), str) and mark["at"]:  # the time of the last row read that had one
                found[mark["path"]]["at"] = mark["at"]
    return found


def _check(handle, offset: int) -> str:
    """The digest of the bytes of an open transcript just before `offset`."""
    handle.seek(max(0, offset - CHECKED))
    return hashlib.sha256(handle.read(offset - max(0, offset - CHECKED))).hexdigest()


def _resume(path: Path, mark: dict | None) -> int:
    """Where to read a transcript from: its marker's offset, where the file is at least that long
    and the bytes before it are those that were read; otherwise its first byte."""
    if mark is None:
        return 0
    with open(path, "rb") as handle:
        if os.fstat(handle.fileno()).st_size < mark["offset"] or _check(handle, mark["offset"]) != mark["check"]:
            return 0
    return mark["offset"]


def _moved(folder: Path, key: str, path: Path, offset: int, at: str = "") -> None:
    """Keep the marker of the transcript at `path` at `offset`, with `at`, the time of the last
    row read that had one, where there was one (see off.last). The file is written whole beside
    itself and put in its place, so that a marker file is never left half written."""
    with open(path, "rb") as handle:
        check = _check(handle, offset)
    held = markers(folder)
    held.pop(key, None)
    held[key] = {"offset": offset, "check": check, **({"at": at} if at else {})}
    _write_markers(folder, held)


def _write_markers(folder: Path, held: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    fresh = within(folder, MARKERS + ".new")
    fresh.write_text(
        "".join(json.dumps({"path": name, **mark}, ensure_ascii=False) + "\n" for name, mark in held.items()),
        encoding="utf-8",
    )
    os.replace(fresh, within(folder, MARKERS))


UNANSWERED = "unanswered.txt"
UNHELD = "unattended.txt"
# One archive at a time in a home: two at once (a door call's hook and a session's end) would each
# read what is held before the other appended, and keep a message twice. The lock is held from
# that read until the append and the marker's move are done; one that is not had within WAIT
# seconds does nothing this time, and the next reads on from its marker. Where there is no flock
# (Windows), the lock is a file made only where none is there, and one older than STALE seconds
# was left by a process that ended before it could remove it.
LOCK = "archive.lock"
WAIT = 5.0
STALE = 120.0


def _locked(folder: Path):
    """The home's lock, held; or nothing, where another process held it for WAIT seconds. Held by
    an archive, a reading for a session no person sits in (`unattended`), a mark, a signing, a
    strike, `layered`, the switch and a build of the index (see `_built`), each from what it reads
    to the last file it writes. It is taken before the person's record's
    lock (`_recording`), never after it."""
    held = _held_at(within(folder, LOCK))
    if held is not None:
        _locks_here().add(_lock_name(folder))
    return held


@contextlib.contextmanager
def locked(folder: Path):
    """Hold the home for a read and its matching write, or raise without changing it."""
    held = _locked(folder)
    if held is None:
        raise TimeoutError(f"the home was held by another act for {WAIT:.0f} seconds")
    try:
        yield
    finally:
        _unlocked(folder, held)


def _unlocked(folder: Path, held) -> None:
    _locks_here().discard(_lock_name(folder))
    _let_go(within(folder, LOCK), held)


# The homes whose lock this thread holds, by the lock's path: a build asked for under it (an archive's,
# a mark's, a strike's) is made without waiting for the lock it holds itself.
_held_here = threading.local()


def _locks_here() -> set[str]:
    if not hasattr(_held_here, "names"):
        _held_here.names = set()
    return _held_here.names


def _lock_name(folder: Path) -> str:
    return os.path.realpath(within(folder, LOCK))


def _held_at(path: Path):
    """A lock file, held (see LOCK); or nothing, where another process held it for WAIT seconds."""
    until = time.monotonic() + WAIT
    if fcntl is not None:
        handle = open(path, "a")
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return handle
            except OSError:
                if time.monotonic() >= until:
                    handle.close()
                    return None
                time.sleep(0.02)
    while True:
        try:
            return os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if not _left(path):
                if time.monotonic() >= until:
                    return None
                time.sleep(0.02)


def _left(path: Path) -> bool:
    """Whether a lock file is no longer held: gone already, or older than STALE seconds, and then
    taken away."""
    try:
        if time.time() - path.stat().st_mtime <= STALE:
            return False
        path.unlink()
    except FileNotFoundError:
        pass
    return True


def _let_go(path: Path, held) -> None:
    if fcntl is not None:
        fcntl.flock(held.fileno(), fcntl.LOCK_UN)
        held.close()
    else:
        os.close(held)
        path.unlink()


# What a message of the person's may hold that is a key or a password. Few and specific, so that
# talk about passwords is not taken for one: the archive keeps the message all the same, and only
# its id is noted, for the person to strike it.
SECRETS = (
    re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pos]_[A-Za-z0-9]{36,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{82,}"),
    re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bAuthorization:\s*Bearer\s+[A-Za-z0-9._~+/-]{8,}", re.I),
    re.compile(r"\b(?:password|passwd|api[_-]?key)\s*[:=]\s*[\"']?[^\s\"'`]{8,}", re.I),
)
FLAGGED = "flagged.txt"


def secret(text: str) -> bool:
    """Whether a text looks like it holds a key or a password (see SECRETS)."""
    return any(pattern.search(text) for pattern in SECRETS)


def flagged(folder: Path) -> list[str]:
    """The ids noted in `flagged.txt`, in its order, each once. A line that is no id is passed over."""
    try:
        lines = record.lines_in(within(folder, FLAGGED))
    except OSError:
        return []
    return list(dict.fromkeys(line.strip() for line in lines if re.fullmatch(r"[0-9a-f]{8}", line.strip())))


def unheld(folder: Path) -> set[str]:
    """The ids of the messages sessions no person sat in held, as their hooks kept them (see
    `unattended`). A line that is no id is passed over."""
    try:
        lines = record.lines_in(within(folder, UNHELD))
    except OSError:
        return set()
    return {line.strip() for line in lines if line.strip() and not line.startswith("#")}


def unattended(path: Path, folder: Path) -> int:
    """Keep, by their ids alone, the messages the transcript at `path` holds, for a session no
    person sits in (see record.attended): what its prompts said is not the person's, and no
    archive takes it, from this transcript or from a fork or a resume that repeats it under the
    same ids. Nothing of what was said is written. The transcript is read from where the last
    such reading stopped, by a marker of its own. Gives how many ids were added. The result of a
    question dialog there is kept by its id in the same way: a tool answered it, and no person.
    Only the result of a question dialog's own call is: another tool's result of the same shape
    is nobody's words, and leaves no id.

    It holds the home's lock, as an archive does, from its read of the markers to its move of its
    own: a marker file written whole by it and by an archive at once would keep only one of the two
    moves, and a transcript whose marker was lost so names no place as the switch turns it off. One
    not had within WAIT seconds reads nothing this time, and the next reads on from its marker."""
    held = _locked(folder)
    if held is None:
        return 0
    try:
        return _unattended(path, folder)
    finally:
        _unlocked(folder, held)


def _unattended(path: Path, folder: Path, whole: bool = False) -> int:
    """`unattended`, with the home's lock held. With `whole`, the transcript is read from its first line: a result
    of the dialog's shape whose call stands before where this reading began is read again with that call, once,
    so that a question dialog's own result is told from another tool's however the reading was split."""
    key = str(path.resolve()) + "#unattended"
    stored = markers(folder).get(key)
    start = 0 if whole else _resume(path, stored)
    listed: set[str] | None = None
    new, end = [], start
    calls: dict[str, list[str]] = {}  # the question dialogs called in what is read, each by its call's id
    for offset, row in transcript.appended(path, start):
        end = offset  # how far the reading got: the marker is moved there, after the loop
        uuid = str(row.get("uuid") or "") if row is not None else ""
        if not record.nameable(uuid):
            continue  # an id that is no name is no line of the file, and is archived by no reading either
        calls.update(transcript.asking(row))
        if start and transcript.unpaired(row, calls):
            return _unattended(path, folder, True)
        if not (
            transcript.person(row, whole=True)
            or transcript.session(row, whole=True)
            or transcript.passed(row)
            or transcript.answering(row, calls)
        ):
            continue  # nobody's words: another tool's result of the dialog's shape is among them
        if listed is None:
            listed = unheld(folder)
        if uuid not in listed:
            new.append(uuid)
            listed.add(uuid)
    if new:
        record.add(
            within(folder, UNHELD),
            "".join(uuid + "\n" for uuid in new),
            head="# What sessions no person sat in held, by id: never archived.\n",
        )
    if end != start or (stored or {}).get("offset") != end:
        _moved(folder, key, path, end)
    return len(new)


def transcript_outside(path: Path, cwd: Path) -> bool:
    """For the person's build, and for the other transcripts a start reads on from, the first folder
    names the project. The shell can move later. The transcript the harness hands a hook is not judged."""
    for _, row in transcript.appended(path):
        where = row and row.get("cwd")
        if isinstance(where, str) and where:
            top = place(cwd)[1] or record.located(cwd)[1]
            try:
                return not Path(where).is_absolute() or not record.lies_in(Path(where), top)
            except (OSError, ValueError, RuntimeError):
                return True
    return False


def archive(
    path: Path, folder: Path, whole: bool = False, taken: bool = False, starting: bool = False, cwd: Path | None = None
) -> int:
    """Append to the archive what the transcript at `path` holds and the archive does not.

    A fork or a resume writes a new transcript that repeats earlier messages under the same
    ids; a message already archived, from any session, is not written twice.

    A transcript only grows, so it is read from where the last archive of it stopped (see
    `markers`), and only whole lines: one still being written is read the next time. `whole`
    reads it from its first line, as a session's end does, so that no message is passed over
    for good. What the archive holds is read only where the transcript gave a message to keep.

    A message a session no person sat in held is not archived (see `unattended`), unless the
    transcript was `taken`: handed to the door by its path, from a shell, by the person.

    Nothing said while the person's switch was off is archived, however the transcript comes:
    a message of either voice, and what was pasted in it, whose own time falls inside a span
    of the home's `off.txt` (see crossing/off.py), or which has no time and may have been said
    in one, is passed over, and the marker moves past it all the same. Where that file is there
    and cannot be read, nothing is archived and no marker moves. The ids of the rows a reading
    finds inside a span are kept in the home's `unsaid.txt` (see off.UNSAID), and no row whose id
    is there is ever archived, whether `off.txt` is there or not. Where the person's record says
    `off.txt`, `unsaid.txt` or `off-places.jsonl` held more than it holds now, or one of them cannot
    be read (see `lost`), nothing is archived at all, until the person switches Crossings on again.

    The archive's page is named by the transcript's, as a session is: a name that cannot name a
    file is refused (record.ident). One archive at a time is made in a home (see `_locked`): one
    that cannot have the lock in time does nothing, with a line in the log.

    A message of the person's that looks like it holds a key or a password (see SECRETS) is kept
    as any other, and its id, and nothing of it, is noted in `flagged.txt`.

    One part of a transcript's tool traffic is kept, and no other: an answered dialog, the question
    the session put to the person in the harness's question dialog with the answer the person gave
    it (see transcript.answered). It goes into a file of its own beside the session's page (see
    `asked_pages`), under the id of the row that holds the answer, and is neither voice's message.
    Every rule above holds for it as for a message: off is off, by the moment of the question and
    by that of the answer, nothing of a session no person sat in is kept, a strike keeps it out,
    and one whose words look like they hold a key is noted in `flagged.txt`. Gives how many
    messages and answered dialogs it kept."""
    session = "" if starting else record.ident(path.stem[:8])
    folder.mkdir(parents=True, exist_ok=True)
    held = _locked(folder)
    if held is None:
        record.log(f"busy: another archive held {folder} for {WAIT:.0f} seconds, so {path.name} was not read this time")
        return 0
    try:
        # Read with the lock held, which the switch holds too (see `switch`): a span opened while an
        # archive is under way is opened before it reads them, or after it has appended.
        if lost(folder):  # what the record of the spans held cannot be told: nothing is kept
            return 0
        try:
            kept_off, _ = off.spans(folder)
        except OSError:
            return 0
        if starting:
            return _previous(folder, path, kept_off, cwd)
        return _archive(path, folder, whole, taken, kept_off, session)
    finally:
        _unlocked(folder, held)


def _previous(folder: Path, path: Path, kept_off: list, cwd: Path | None = None) -> int:
    """Finish every attended transcript the home knows that is not as long as its marker says, and
    remember this start, even before its first row. A session killed before any hook ran is caught
    up at the next start, whichever session was archived after it. A transcript as long as its
    marker says is not opened. One whose first folder lies outside the project `cwd` stands in is left:
    it was brought in by hand, and what its session said since was said elsewhere. A marker supplies an
    id, never permission to open an arbitrary path from a page."""
    held = markers(folder)
    current = str(path.resolve()) if path.name else ""
    beside = path.parent.resolve() if current else None
    added = 0
    for earlier in [key for key in held if key != current and not key.endswith("#unattended")]:
        previous = Path(earlier)
        if not record.nameable(previous.stem) or earlier + "#unattended" in held:
            continue
        # Which transcripts are this harness's, and how a session is named, is the reader's to say.
        if not (transcript.known(previous, beside, record.own) and _unread(previous, held[earlier]["offset"])):
            continue
        try:
            if cwd is None or not transcript_outside(previous, cwd):
                session = record.ident(transcript.session_id(previous))
                added += _archive(previous, folder, False, False, kept_off, session)
        except OSError as err:  # one that cannot be read keeps no start from the others, or from its frame
            record.log(f"unread: {previous.name} could not be read on from at a start ({type(err).__name__})")
    if not current:
        return added
    held = markers(folder)
    if current != next((key for key in reversed(held) if not key.endswith("#unattended")), ""):
        held[current] = held.pop(current, {"offset": 0, "check": hashlib.sha256(b"").hexdigest()})
        _write_markers(folder, held)
    return added


def _unread(path: Path, offset: int) -> bool:
    """Whether a transcript that still stands, and is no link, is of another length than its marker read to."""
    try:
        held = path.lstat()
    except OSError:
        return False
    return stat.S_ISREG(held.st_mode) and held.st_size != offset


def its_time(row: dict) -> str:
    """A row's time as the archive keeps it: as the transcript wrote it, where it has the shape of a
    moment (off.SHAPE); else no time, as for a row that gives none."""
    at = row.get("timestamp")
    return at if isinstance(at, str) and off.SHAPE.fullmatch(at) else ""


def count_pages(folder: Path) -> list[Path]:
    """The counts beside the archive, never read as messages."""
    return [within(folder, "said", page.name) for page in sorted(within(folder, "said").glob("*.counts"))]


def _counts(folder: Path):
    gone = struck(folder)
    for page in count_pages(folder):
        if f"session:{page.stem}" not in gone:
            for line in record.lines_in(page):
                match = re.fullmatch(r"(message|notice) ([1-9][0-9]{0,15}) (\S+) (\S+)", line)
                if match:
                    kind, count, first, last = match.groups()
                    if all(at == "-" or off.moment(at) for at in (first, last)):
                        yield kind, int(count), first


def _archive(path: Path, folder: Path, whole: bool, taken: bool, kept_off: list, session: str) -> int:
    """`archive`, with the home's lock held."""
    key = str(path.resolve())
    stored = markers(folder).get(key)
    start = 0 if whole else _resume(path, stored)
    before = off.moment((stored or {}).get("at")) if start else None  # the last row with a time, before the marker
    known: set[str] | None = None  # the ids no person's session held, and those added this time
    holds, shares, index = None, None, None
    gone = struck(folder)
    unsaid = off.unsaid(folder)  # what a reading found said while the switch was off, spans file or no
    new, end, at, offs, twins = [], start, before, [], []
    seen_ids = set()
    counts: list[list] = []
    running = False
    counting = active(folder) and f"session:{session}" not in gone
    calls: dict[str, list[str]] = {}  # the question dialogs called in what is read, each by its call's id
    asked: list[dict] = []  # the answered dialogs to keep
    answered: set[str] | None = None  # the whole ids of those the home holds, and of those added this time
    unsat: set[str] = set()  # the ids no person's session held, as an answered dialog is asked of them
    try:
        for offset, row, its, inside in off.judged(transcript.appended(path, start), kept_off, before):
            end = offset  # how far the reading got: the marker is moved there, after the loop
            at = its or at
            uuid = str(row.get("uuid") or "") if row is not None else ""
            if not record.nameable(uuid) or uuid in unsaid:
                continue  # an id that is no name could be noted in no small file, and so is not kept at all
            his, own = transcript.person(row, whole=True), transcript.session(row, whole=True)
            kind = transcript.passed(row) if counting else ""
            asks, dialog = transcript.asking(row), transcript.answered(row, calls)
            again = dialog is None and transcript.unpaired(row, calls)  # its call may stand before this reading
            if not (his or own or kind or asks or dialog or again):
                continue
            # Read whole, once, so that the call this result answers is read with it: before it is judged as said
            # while the switch was off, so that an answer kept out is known for one however the reading was split.
            if again and start:
                return _archive(path, folder, True, taken, kept_off, session)
            if inside:  # said while the person's switch was off: never kept; by its own time, its id is noted
                # One with no time may be decided again later. A result that answers no call of the question dialog
                # is another tool's, or the answer to a question asked while off, whose call is noted: no id of it.
                offs += [uuid] if its is not None and (his or own or kind or asks or dialog) else []
                continue
            calls.update(asks)  # never those of a question asked while the switch was off: its words are not kept
            if dialog:
                if answered is None:
                    answered = {each["uuid"] for each in dialogs(folder)[0]}
                    unsat = set() if taken else unheld(folder)
                kept = {"uuid": uuid, "id": uuid[:8], "session": session, "at": its_time(row), **dialog}
                if not (uuid in answered or uuid in unsat or _is_struck(kept, gone)):
                    answered.add(uuid)
                    asked.append(kept)
            if not (his or own or kind):
                continue
            if holds is None:
                holds, shares, index = _holding(folder)
                known = set() if taken else unheld(folder)
            if kind:
                # The counts keep no row ids. Read whole on a new notice so that a retry before
                # the marker moved cannot count it twice, and a run across reads stays one run.
                if start:
                    return _archive(path, folder, True, taken, kept_off, session)
                if uuid not in known:
                    stamp = off.said_at(its) if its else "-"
                    if running and counts[-1][0] == kind and counts[-1][2][:10] == stamp[:10]:
                        counts[-1][1] += 1
                        counts[-1][3] = stamp
                    else:
                        counts.append([kind, 1, stamp, stamp])
                    running = True
                    known.add(uuid)
            else:
                running = False
            if uuid in known or holds(uuid):
                continue
            said = {
                "uuid": uuid,
                "id": uuid[:8],
                "session": session,
                "voice": HIS if his else OWN,
                "at": its_time(row),
                "text": "\n\n".join(his or own),
            }
            if own and transcript.model(row):  # which model spoke; a row that names none keeps none
                said["model"] = transcript.model(row)
            if not _is_struck(said, gone):
                twins += [said["id"]] if shares(said["id"]) or said["id"] in seen_ids else []
                seen_ids.add(said["id"])
                new.append(said)
                known.add(uuid)
    finally:
        if index is not None:
            index.close()
    if new:
        page = within(folder, "said", f"{session}.jsonl")
        page.parent.mkdir(parents=True, exist_ok=True)
        record.add(
            page, "".join(json.dumps(said, ensure_ascii=False) + "\n" for said in new)
        )  # a last line cut short is ended first
        _twinned(folder, twins)
    if asked:  # in a file of its own: the session's page reads as it always did
        page = within(folder, "said", f"{session}.asked")
        page.parent.mkdir(parents=True, exist_ok=True)
        record.add(page, "".join(json.dumps(each, ensure_ascii=False) + "\n" for each in asked))
    noted = [
        said["id"] for said in new if theirs(said["voice"]) and secret(said["text"]) and record.nameable(said["id"])
    ] + [each["id"] for each in asked if secret(exchanged(each)) and record.nameable(each["id"])]
    if noted:  # by id alone: nothing of what the message or the answered dialog holds is copied
        record.add(
            within(folder, FLAGGED),
            "".join(said + "\n" for said in noted),
            head="# Messages kept that look like they hold a key or a password, by id alone: "
            "door.py strike <id> removes one.\n",
        )
    if counts:
        page = within(folder, "said", f"{session}.counts")
        page.parent.mkdir(parents=True, exist_ok=True)
        _replaced(folder, page, "".join(f"{kind} {n} {first} {last}\n" for kind, n, first, last in counts))
    off.keep_unsaid(folder, offs)  # by id alone: nothing of what was said then is written
    # The marker moves only once what it steps over is in the archive: cut short before this,
    # the next archive reads those lines again, and what it holds already is not written twice.
    if end != start or (stored or {}).get("offset") != end:
        _moved(folder, key, path, end, off.last(at, kept_off))
    return len(new) + len(asked)


# --- the label pages ----------------------------------------------------------------------------

# What a label is for, said in the welcome (hook.welcome) and in the door's own description of `mark`
# (crossing/serve.py): the same tool, used to keep what lands on someone, would be a tool for the harm
# it is meant to spare.
FOR = (
    "A label holds what the person tells and asks, and where the work stands; it is never a record of how "
    "they seem, of what works on them or of how to move them."
)


def pages(folder: Path) -> list[Path]:
    """The label pages, each one reached through `within`."""
    found = [within(folder, "hand-over.md")] if within(folder, "hand-over.md").exists() else []
    return found + [within(folder, "labels", page.name) for page in sorted(within(folder, "labels").glob("*.md"))]


def digest(sentence: str) -> str:
    """Six characters that change when a sentence does. A stack keeps them beside each line it
    stands over, so that a build can tell a line that was reworded since from one that was not."""
    return hashlib.sha256(sentence.encode("utf-8")).hexdigest()[:6]


def _is_text(value: str) -> bool:
    """Whether a string can be written into a plain file as UTF-8: it holds no lone surrogate."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def plain(text: str) -> str:
    """A label's sentence as its row holds it: on one line, with no bar that would end its cell."""
    return re.sub(r"\s+", " ", text.replace("|", "/")).strip()


def clean(text: object, lines: bool = False) -> str:
    """A text as the door and the frame show it, to the person or to a session: no control
    character (a line break and a tab are kept where `lines` asks for a text shown on lines), no
    line or paragraph separator (U+2028, U+2029), and no format character, which holds every
    direction mark, override and isolate (U+200E, U+200F, U+061C, U+202A to U+202E, U+2066 to
    U+2069) and the other invisible ones. A label's sentence and a message's words can be written
    by anyone who can write a page or a transcript, and such a character reorders or hides what
    is read beside it. The plain pages are left as they are: only what is shown is cleaned."""
    kept = "\n\t" if lines else ""
    return "".join(ch for ch in str(text) if ch in kept or unicodedata.category(ch) not in ("Cc", "Cf", "Zl", "Zp"))


def one_line(text: str) -> str:
    """Keep words on either side of a break apart, even where clean would remove the break."""
    return " ".join(clean(" ".join(text.splitlines()), lines=True).split())


def models(folder: Path) -> dict[tuple[str, str], str]:
    """Which model wrote each label, from the home's `models.txt`, by the label's key and the
    digest of its sentence (`W2@1a2b3c claude-…`). The pages are left as they were: a label with
    no line here, or one reworded since its line was written, is of a model not known. Where a
    label has two lines, the later one stands."""
    try:
        lines = record.lines_in(within(folder, MODELS))
    except OSError:
        return {}
    return {
        (m.group(1), m.group(2)): m.group(3) for m in (SIGNED.match(line.split("#")[0].strip()) for line in lines) if m
    }


def _signed(folder: Path, key: str, text: str, model: str) -> None:
    """One line in `models.txt`: this label, as its sentence stands now, was written by this model.
    Written so, by the door's signing or the person's `layer`, the line is one the home has met
    (see SIGNS_MET): no build takes it for one that arrived."""
    _signed_all(folder, [(key, text)], model)


def _signed_all(folder: Path, signed: list[tuple[str, str]], model: str) -> None:
    """A line in `models.txt` for each of these labels, as (key, sentence), all written by this
    model, as `_signed` writes one: SIGNS_MET is read once for them all, both files are appended to
    once, and so are the receipts kept outside every project (see RECEIPTS)."""
    lines = [f"{key}@{digest(text)} {model}" for key, text in signed]
    if not lines:
        return
    _signs_known(folder, lines)
    _receipted(folder, signs=lines)
    record.add(
        within(folder, MODELS),
        "".join(line + "\n" for line in lines),
        head="# Which model wrote each label: its key, six characters of its sentence's digest, the model.\n",
    )


def newest(folder: Path, session: str) -> dict:
    """The newest message of the session's own voice that the archive holds of this session, or
    nothing where there is none: its time and its model, as the index holds them, in the order a
    build numbers messages (their time, then their line). The index is read, not the archive's
    pages: a hook asks this before every call of `mark`, and the hook brought the index up to that
    moment just before. Where there is no index of this make, one is made in memory (see `_open`)."""
    db = _open(folder)
    found = db.execute(
        "select at, model from said where session = ? and voice = ? order by seq desc limit 1", (session, OWN)
    ).fetchone()
    db.close()
    return dict(found) if found is not None else {}


def spoke(folder: Path, session: str) -> str:
    """The model of the newest message of the session's own voice that the archive holds of this
    session, or nothing where that message names none or there is no such message."""
    return str(newest(folder, session).get("model") or "")


def moved_on(folder: Path, session: str, path: Path | None = None) -> bool:
    """Whether the archive holds a message of another session that is newer than this session's
    own newest: another session has been working in the home since this one last spoke. A
    session's own messages are those archived under its name; a resume written into a transcript
    of its own repeats them under their ids, so where none is archived under its name they are
    the ones its transcript at `path` holds. Where it has none at all, there is no moment for
    anything to be newer than, and nothing is said."""
    gone = struck(folder)
    rows = [row for row in _archived(folder) if not _is_struck(row, gone)]
    own = {row["uuid"] for row in rows if row["session"] == session}
    if not own and path is not None and path.is_file():
        held = {row["uuid"] for row in rows}
        own = {str(row.get("uuid") or "") for _, row in transcript.appended(path) if row is not None} & held
    last = max((row.get("at") or "" for row in rows if row["uuid"] in own), default="")
    return bool(last) and any(row["uuid"] not in own and (row.get("at") or "") > last for row in rows)


# --- layers ---------------------------------------------------------------------------------------
#
# Every line of the session's voice belongs to the layer of the model that made it: a message by
# its own `model`, a label by its line in `models.txt`. The person's own words, and a plain label
# whose `whose` is the person's, belong to no layer and are there for whichever model faces the
# person. A stack is the sentence of the model that wrote it, whoever it is about. A line whose
# model is not known is of no known layer, and is read as every line was before layers.


def theirs(word: object) -> bool:
    """Whether a label's `whose`, or a message's voice, as a home keeps it, is the person's side: the one test of it,
    as every make has read it (HIS)."""
    return word == HIS


def kept_as(word: str) -> str:
    """A `whose` or a voice as it is given, in the word a home keeps: the person's side, in either spelling it is
    taken in (SIDE), as HIS; any other as it is given."""
    return HIS if word in SIDE else word


def offered_as(word: str) -> str:
    """A `whose` or a voice as it is given, in the word a session is offered: the person's side, in either spelling
    it is taken in (SIDE), as THEIR; any other as it is given."""
    return THEIR if word in SIDE else word


def owner(whose: str) -> str:
    """Whose a label is, as it is printed: the person's as THEIRS, never in the word a home keeps; any other as its
    row holds it, cleaned (`clean`)."""
    return THEIRS if theirs(whose) else clean(whose)


def persons(label: dict) -> bool:
    """Whether a label is the person's: theirs by its `whose`, and no stack."""
    return theirs(label.get("whose")) and not label.get("beneath")


def foreign(label: dict, model: str) -> bool:
    """Whether a label is of another model's layer than `model`'s: written by a known model other
    than it, and not the person's. Where `model` is not known, no label is. A silencing that is the
    person's, alone or with the session, is of no model's layer: it puts its refusal to rest for
    every model, whichever model's session wrote it down (see `quiets_all`)."""
    return bool(
        model and label.get("model") and label["model"] != model and not persons(label) and not quiets_all(label)
    )


def quiets_all(label: dict) -> bool:
    """Whether a label is a silencing that is the person's side's, alone (HIS) or with the session's (`both`)."""
    return label.get("kind") == "silenced" and label.get("whose") in (HIS, "both")


def known(folder: Path) -> list[str]:
    """Every model this home knows a line of: a label's writer, or the model of a message of the
    session's voice."""
    db = _open(folder)
    found = sorted(
        {
            r[0]
            for r in db.execute(
                "select model from label where model != '' union "
                "select model from said where voice = 'session' and model != ''"
            )
        }
    )
    db.close()
    return found


def layered(folder: Path, model: str) -> tuple[int, int] | None:
    """Sign as made with `model` every label and every message of the session's voice in this home
    that has no model: what was kept before models were. One that has a model is never changed,
    nor is a line of the archive that is no text. Gives how many labels and how many messages were
    signed; nothing, where another act held the home's lock for WAIT seconds (see `_locked`), and
    then nothing is signed. The person's verb, from a shell."""
    held = _locked(folder)
    if held is None:
        return None
    try:
        return _layered(folder, model)
    finally:
        _unlocked(folder, held)


def _layered(folder: Path, model: str) -> tuple[int, int]:
    """`layered`, with the home's lock held."""
    by, gone = models(folder), struck(folder)
    unsigned = [
        (label["id"], label["text"])
        for label in labels(folder)
        if label["id"] not in gone and (label["id"], digest(label["text"])) not in by
    ]
    _signed_all(folder, unsigned, model)  # the lines met read once for the whole batch, not once a label
    signed = len(unsigned)
    spoken = 0
    for page in said_pages(folder):
        lines = lines_of(_text(page))
        out = []
        for line in lines:
            try:
                row = json.loads(line) if _whole(line) else None
            except ValueError:
                row = None
            if _said(row) and row["voice"] == OWN and not row.get("model"):
                line = json.dumps({**row, "model": model}, ensure_ascii=False)
                spoken += 1
            out.append(line)
        if out != lines:  # written whole beside itself and put in its place, so that no page is left half written
            _replaced(folder, page, "".join(line + "\n" for line in out))
    if signed or spoken:
        build(folder)
    return signed, spoken


def sign(folder: Path, key: str, sentence: str, model: str) -> bool:
    """Keep beside a label which model wrote it, where that was not kept when it was marked: the
    door's server is not told which session calls it, and a hook that is told signs the label
    after it. Only the label of that key and that sentence is signed, and only once.

    It holds the home's lock, as a mark does: a strike writes `models.txt` again whole, and a line
    signed while it did so would be written over. One not had within WAIT seconds signs nothing."""
    held = _locked(folder)
    if held is None:
        return False
    try:
        return _sign(folder, key, sentence, model)
    finally:
        _unlocked(folder, held)


def _sign(folder: Path, key: str, sentence: str, model: str) -> bool:
    """`sign`, with the home's lock held."""
    label = next((each for each in labels(folder) if each["id"] == key), None)
    if not model or label is None or label["text"] != plain(sentence) or (key, digest(label["text"])) in models(folder):
        return False
    before = _sources(folder)
    _signed(folder, key, label["text"], model)
    # The index follows the line just written, as a build would make it: with the record of models.txt
    # where it stood for the plain files before (see `_current`), so that what is archived next is added;
    # else as before, and the next archive finds models.txt changed and makes the index whole.
    db = _current(folder, before)
    current = db is not None
    db = db if current else _open(folder)
    try:
        db.execute("update label set model = ? where id = ?", (model, key))
        if current:
            _restood(folder, db, before)
        db.commit()
    finally:
        db.close()
    return True


def _current(folder: Path, before: dict) -> sqlite3.Connection | None:
    """The index on disk, held for one change (begin immediate), where it stood for the plain files
    as they were `before` this act wrote any: of this make, made with their record, the label
    pages, `models.txt`, `struck.txt`, `off.txt` and `flagged.txt` as it recorded them, and the
    archive's pages as they were. Nothing otherwise, or where it cannot be opened."""
    made = within(folder, "store.db")
    within(folder, "store.db-journal")
    if not made.exists():
        return None
    stood = os.stat(made).st_ino
    db = sqlite3.connect(made, timeout=WAIT)
    try:
        db.execute("begin immediate")
        recorded = (
            {
                r[0]: (r[1], r[2])
                for r in db.execute("select name, size, changed from source where name not like 'said/%'")
            }
            if _trusted(db) and _believed_index(db, folder)
            else None
        )
        found = _since(folder, db) if recorded == before else None
        if os.stat(made).st_ino == stood and found is not None and not found[0] and not found[2]:
            return db
    except (sqlite3.Error, OSError, ValueError):
        pass
    db.close()
    return None


def _stands(folder: Path) -> bool:
    """Whether what a read of the index finds is what the plain files hold now: the index on disk
    stands for them as they are (see `_current`), or there is none, and a read makes one in memory
    from them (see `_open`)."""
    if not within(folder, "store.db").exists():
        return True
    db = _current(folder, _sources(folder))
    if db is None:
        return False
    db.close()  # held for no change: what it began is let go
    return True


def _restood(folder: Path, db: sqlite3.Connection, before: dict) -> None:
    """Keep in the index's record how the plain files that this act changed stand now."""
    db.executemany(
        "insert or replace into source values (?,?,?,?,?)",
        [(name, *was, None, None) for name, was in _sources(folder).items() if before.get(name) != was],
    )


def _label_added(folder: Path, before: dict, key: str) -> bool:
    """Add a label just marked to the index, as archiving adds messages: where the index stood for
    the plain files as they were before the mark (see `_current`), the label takes no stack's
    place and is named beneath none, and it is the last label of the last page,
    so that a whole build numbers it as it is numbered here. Its row, its full-text row and its
    anchors go in, with the record of the page and of `models.txt` as they now stand, in one
    transaction. Gives whether it was added; where it was not, the caller makes the index whole."""
    db = _current(folder, before)
    if db is None:
        return False
    try:
        gone = struck(folder)
        kept = [label for label in labels(folder) if label["id"] not in gone]
        label = kept[-1] if kept else {}
        changed = {name for name, was in _sources(folder).items() if before.get(name) != was}
        if (
            label.get("id") != key
            or not changed <= {f"labels/{label['page']}", MODELS}
            or db.execute("select 1 from beneath where line = ?", (key,)).fetchone()
            or db.execute("select 1 from label where id = ?", (key,)).fetchone()
        ):
            return False
        # What each anchor rests on, as a whole build finds it: the one message that holds its id, where no struck
        # message's whole id begins with it too; any other is left to a whole build (see `_rested`).
        found = {
            each: db.execute(
                "select uuid from said where id = ? or uuid = ?",
                (each, each.removeprefix("=") if each.startswith("=") else None),
            ).fetchall()
            for each in label["anchors"]
        }
        eights = {each.partition("+")[0] for each in label["anchors"]}
        if any(len(rows) > 1 for rows in found.values()) or eights & _struck_eights(struck(folder)):
            return False
        held = all(found.values())
        n = db.execute("select coalesce(max(n), 0) from label").fetchone()[0] + 1
        db.execute(
            "insert into label values (?,?,?,?,?,?,?,?,?,?)",
            (
                n,
                key,
                label["kind"],
                label["whose"],
                label["text"],
                label["page"],
                None,
                folder.name,
                "carried" if (label["anchors"] or label["beneath"]) and held else "unresolved",
                models(folder).get((key, digest(label["text"])), ""),
            ),
        )
        db.execute("insert into label_fts(rowid, text) values (?,?)", (n, label["text"]))
        db.executemany(
            "insert into anchor values (?,?,?,?)",
            [(key, each, rows[0][0] if rows else None, 0) for each, rows in found.items()],
        )
        if label["beneath"]:
            db.executemany("insert into beneath values (?,?,?)", [(key, k, d) for k, d in label["beneath"]])
            # Use the same rule as a build, including lines with trouble of their own and
            # families whose newest judgment changes the parent of every earlier member.
            anchors = list(db.execute("select label, said, uuid from anchor"))
            parent, state = _stood(kept, {a for _, a, _ in anchors}, {(k, a) for k, a, u in anchors if u is None})
            db.executemany(
                "update label set parent = ?, state = ? where id = ?",
                [
                    (parent.get(k), state[k], k)
                    for k, p, s in db.execute("select id,parent,state from label")
                    if (p, s) != (parent.get(k), state[k])
                ],
            )
        _restood(folder, db, before)
        db.commit()
        return True
    except (sqlite3.Error, OSError, ValueError):
        return False
    finally:
        db.close()


def labels(folder: Path) -> list[dict]:
    """Every label of every page, in the pages' order: key, kind, whose, its sentence, the
    messages it rests on (`anchors`) and the lines stacked beneath it, each with the digest its
    row gives (`beneath`)."""
    found, seen = [], set()
    for page in pages(folder):
        lines = record.lines_in(page)  # a row that is no text is passed over, and the rest read as before
        by_line = {m.group(1): m.group(2) for m in map(LINE_TO_ID.match, lines) if m}
        for line in lines:
            m = ROW.match(line)
            if not m or m.group(1) in seen:
                continue
            key, text, whose, cell = m.groups()
            beneath: dict[str, str] = {}
            lined = BENEATH if key[0] in "XS" else STACKED  # a refusal's key is a line of a refusal's run alone
            for line_key, was in lined.findall(cell):
                beneath.setdefault(line_key, was)  # a line named twice is beneath once
            # The lines beneath are taken out first. What is left of the cell names messages, and a
            # digest of digits alone is then no line's number in an early page's table.
            # A pasted text's id is read whole and in its place. Read as its message's id, the label
            # would rest on the message; and where that id has no letter in it, it would not be read
            # at all, so that a label marked on such a paste would rest on nothing.
            # what lies between pasted texts' ids, and those ids, in turn
            parts = SPECIAL_ID.split(lined.sub(" ", cell))
            cell = " ".join(parts[::2])
            ids = [each for n, part in enumerate(parts) for each in ([part] if n % 2 else named(part))]
            # an early page named its anchors by line and gave a table from line to id
            anchors = list(dict.fromkeys(ids + [by_line[n] for n in re.findall(r"\b\d{3,}\b", cell) if n in by_line]))
            seen.add(key)
            found.append(
                {
                    "id": key,
                    "kind": KINDS[key[0]],
                    "whose": whose.strip(),
                    "text": text.strip(),
                    "anchors": anchors,
                    "beneath": list(beneath.items()),
                    "page": page.name,
                }
            )
    return found


def overtaken(folder: Path, key: str) -> bool:
    """Whether a work label just marked is the first marked after the newest line left at the door, in the
    pages' order, which is the order of writing: the moment that line may have been overtaken by the work.
    Said once a line, on that first label alone, since a session marks often and leaves lines rarely."""
    gone = struck(folder)
    kept = [label for label in labels(folder) if label["id"] not in gone]
    at = max((n for n, label in enumerate(kept) if label["kind"] == "next"), default=None)
    if at is None:
        return False
    return [label["id"] for label in kept[at + 1 :] if label["kind"] == "work"] == [key]


def rests(label: dict) -> str:
    """What a label rests on, as its brackets give it: the lines stacked beneath it by their
    keys, then the ids of messages, each as `shown` gives it where the label holds that (see
    `_shown`)."""
    shown = label.get("shown") or {}
    return ", ".join(
        [*label.get("beneath", ()), *(shown.get(each, each.removeprefix("=")) for each in label["anchors"])]
    )


def some(keys: list[str], most: int = 24) -> str:
    """Keys in a row, for a line that names labels and recites none. A long row is cut short
    and says how many more there are: the line stands in a frame or an outline, which stay small
    however many labels it has to name."""
    return ", ".join(keys[:most]) + (f" and {len(keys) - most} more" if len(keys) > most else "")


# --- the database ---------------------------------------------------------------------------------


def _voices(row: dict) -> list[dict]:
    """An archived message as the store holds it. What the person pasted into a message is not
    what the person said: it becomes a row of its own beside the message, under the message's
    id with a number, and the message keeps a note of how much was pasted. Held as the person's,
    a paste would be counted and quoted as theirs."""
    if not theirs(row["voice"]):
        return [row]
    typed, pastes = transcript.unpasted(row["text"])
    if not pastes:
        return [row]
    own = {**row, "text": re.sub(r"\n{3,}", "\n\n", typed).strip()}
    return [own] + [
        {**row, "uuid": f"{row['uuid']}+{n}", "id": f"{row['id']}+{n}", "voice": PASTED, "text": paste}
        for n, paste in enumerate(pastes, 1)
    ]


def _stood(kept: list[dict], held: set[str], lost: set = frozenset()) -> tuple[dict[str, str], dict[str, str]]:
    """Which stack each line stands beneath, and the state of every label, from the pages'
    rows and the ids the archive holds. See STATES. An anchor among `lost`, by the label's key
    and the anchor, rests on no message the archive still holds, though its id is held: the
    twin it rests on was struck (see `_rested`).

    A stack stands over a line that is there, of its own kind and older than itself. The door
    marks no other; a page edited by hand may name one, and a ring of labels that each stood
    for the other would hide them all, so a build takes no such line for one beneath. Where
    two stacks name a line, the first in the pages is the one above it.

    A stack that is misaligned or unresolved is not sound, and what stands beneath it is
    carried: a stack that is not carried itself must not keep its lines from being carried.
    A label's own trouble is said before its place: one that is misaligned or unresolved is
    called so though it stands beneath a sound stack.

    A refusal, the refusals that judge it again and the silencings of it are a family (see
    `families`), and no stack: of a family the newest that is sound, in the order of writing, is
    carried, the others are cooled beneath it, and no rule of a stack's depth applies. A family is
    one whether or not its first refusal is still there. One of the run whose row names what no
    family is (see `_kin`) is misaligned."""
    by_key = {label["id"]: label for label in kept}

    def under(stack: dict, key: str) -> bool:
        line = by_key.get(key)
        return line is not None and line["kind"] == stack["kind"] and int(key[1:]) < int(stack["id"][1:])

    parent: dict[str, str] = {}
    for stack in kept:
        if stack["kind"] in FAMILY:
            continue  # a judgment or a silencing is no stack: see below
        for key, _ in stack["beneath"]:
            if under(stack, key):
                parent.setdefault(key, stack["id"])
    # Only older lines of the same kind make a level. A ring has a broken link.
    stacks = {row["id"] for row in kept if any(under(row, k) for k, _ in row["beneath"])}
    over_stacks = {row["id"] for row in kept if any(k in stacks and under(row, k) for k, _ in row["beneath"])}
    first, astray = _kin(kept)
    wrong: dict[str, str] = {}
    for label in kept:
        # A judgment's sentence is the wording that stands now, not an account of the one it judges: a refusal
        # reworded since, or struck, is judged all the same. It judges one refusal alone.
        if label["kind"] in FAMILY:
            askew = label["id"] in astray
        else:
            askew = not all(
                k not in over_stacks and under(label, k) and digest(by_key[k]["text"]) == was
                for k, was in label["beneath"]
            )
        if askew:
            wrong[label["id"]] = "misaligned"
        elif (
            not (label["anchors"] or label["beneath"])
            or not held.issuperset(label["anchors"])
            or any((label["id"], anchor) in lost for anchor in label["anchors"])
        ):
            wrong[label["id"]] = "unresolved"
    # Of each family, the newest that is sound stands; the others are cooled beneath it.
    for members in _members(first).values():
        sound = [key for key in members if key not in wrong]
        for key in sound[:-1]:
            parent[key] = sound[-1]
    state = {
        key: wrong.get(key) or ("cooled" if key in parent and parent[key] not in wrong else "carried") for key in by_key
    }
    return parent, state


def _rested(folder: Path, kept: list[dict], said: list[dict], gone: set[str]) -> dict[tuple[str, str], tuple]:
    """What each label's anchor rests on, by the label's key and the anchor: the whole id of the message the record
    proves it was marked on; "" where the record cannot tell which of the messages its id names that was; and None
    where none the archive still holds can be it. Beside it, 1 where a message struck by its whole id may be it.

    An anchor names every message whose id is its eight characters, and a mark takes one only where the archive holds
    one message so named; a second that came after is a twin. A twin said after the label was marked is not what it
    rests on: the mark's moment is the one the log of what was pulled keeps for the label's key (see `_marked_at`),
    and else the end of the day of the label's page (see `_page_ends`). A twin struck by its whole id has no time left
    in the record, and may be it. Of those left, the one the archive holds is what it rests on; one struck leaves it
    resting on what the archive no longer holds; several, or none, leave it on none of them: it is carried by its
    sentence, and rests on neither twin, also once one of them is struck."""
    by_id: dict[str, list[dict]] = {}
    for row in said:
        by_id.setdefault(row["id"], []).append(row)
        by_id["=" + row["uuid"]] = [row]
    struck_by: dict[str, list[str]] = {}  # the whole ids struck, by their first eight characters, found in one step
    for whole in _struck_wholes(gone):
        struck_by.setdefault(whole[:8], []).append(whole)
    marked: dict | None = None  # read only where a twin asks for it
    found: dict[tuple[str, str], tuple] = {}
    for label in kept:
        for anchor in label["anchors"]:
            held = by_id.get(anchor, [])
            base = anchor.partition("+")[0]
            lost = [whole for whole in struck_by.get(base[:8], []) if whole.startswith(base) and whole != base]
            if not held:
                found[label["id"], anchor] = (None, int(bool(lost)))
                continue
            if len(held) == 1 and not lost:
                found[label["id"], anchor] = (held[0]["uuid"], 0)
                continue
            if marked is None:
                marked = _marked_at(folder)
            bound = marked.get(label["id"]) or _page_ends(label["page"])
            left = [row for row in held if not _said_after(row, bound)]
            if len(left) + len(lost) == 1:
                found[label["id"], anchor] = (left[0]["uuid"], 0) if left else (None, 1)
            elif lost and not left:
                found[label["id"], anchor] = (None, 1)
            else:
                found[label["id"], anchor] = ("", int(bool(lost)))
    return found


def _said_after(row: dict, bound) -> bool:
    """Whether a message was said at or after this moment, as its own time shows; not where either is not known."""
    at = off.moment(row.get("at"))
    return bound is not None and at is not None and at >= bound


def _marked_at(folder: Path) -> dict:
    """The moment each label was marked by, by its key, as the log of what was pulled keeps it (see `reached`): the
    first line of the verb `mark` that names the key first. The log keeps the second it was written in, after the
    mark: the moment is the end of that second."""
    found: dict = {}
    try:
        lines = record.lines_in(within(folder, "reached.jsonl"))
    except OSError:
        return found
    for line in lines:
        pull = _pull(line)
        if pull is None or pull.get("verb") != "mark" or not pull["ids"]:
            continue
        at = off.moment(pull.get("at"))
        if at is not None:
            found.setdefault(pull["ids"][0], at + datetime.timedelta(seconds=1))
    return found


def _page_ends(page: str):
    """The latest moment a label on the page of this day can have been marked: the day is the marking computer's own,
    and ends at most 36 hours after it began in UTC. Nothing for a page named by no day (`hand-over.md`)."""
    day = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)\.md", page)
    try:
        begun = datetime.datetime(*map(int, day.groups()), tzinfo=datetime.timezone.utc) if day else None
    except ValueError:
        return None
    return begun + datetime.timedelta(hours=36) if begun else None


def _struck_wholes(gone: set[str]) -> list[str]:
    """The whole ids among what was struck: of a message struck by its whole id, and of every message of a session
    struck whole. Each names a message the archive no longer holds, whose time is not kept."""
    return sorted(
        token
        for token in gone
        if len(token) > 8 and not token.lower().startswith("session:") and not KEY.fullmatch(token.upper())
    )


def _struck_eights(gone: set[str]) -> set[str]:
    """The first eight characters of the messages struck by their whole ids (see `_struck_wholes`)."""
    return {whole[:8] for whole in _struck_wholes(gone)}


def outlived(folder: Path) -> set[str]:
    """The ids of eight characters of the messages struck by their whole ids: where the archive still holds a message
    of such an id, it is the twin of one struck, and an anchor of that id may have been marked on either (see
    `_rested`). The frame quotes nothing under such an id, as under one two messages share."""
    return _struck_eights(struck(folder))


def _kin(found: list[dict]) -> tuple[dict[str, str], set[str]]:
    """Each refusal's family (see `families`), and the keys of those of the run whose rows name what no family is,
    which a build finds misaligned: a key not written before theirs, other than that of a refusal no longer there
    (one numbered below a refusal written by then); a key of another kind; refusals of two families; or, for a
    silencing, no refusal at all. `found` are in the order of writing."""
    there = {label["id"] for label in found if label["kind"] in FAMILY}
    first: dict[str, str] = {}
    astray: set[str] = set()
    highest = 0  # the highest number of a refusal written so far: a refusal gone has a lower one, as keys are given
    for label in found:
        if label["kind"] not in FAMILY:
            continue
        highest = max(highest, int(label["id"][1:])) if label["kind"] == "refused" else highest
        named = list(dict.fromkeys(k if isinstance(k, str) else k[0] for k in label["beneath"]))
        gone = [k for k in named if k[:1] == "X" and k not in there and int(k[1:]) < highest]
        known = [k for k in named if k in first or k in gone]  # one written before it, or a refusal gone
        roots = {first.get(k, k) for k in known}
        first[label["id"]] = next(iter(roots)) if len(roots) == 1 else label["id"]
        if (
            known != named
            or len(roots) > 1
            or first[label["id"]][:1] != "X"
            or (label["kind"] == "silenced" and not named)
        ):
            astray.add(label["id"])
    return first, astray


def families(found: list[dict]) -> dict[str, str]:
    """Each refusal's family, by the key its rows name as the first refusal, whether that label is still there or
    not: a refusal that names no refusal written before it is the first of its own, and a judgment or a silencing,
    which names one, is of that one's family, however many lie between them. One that names refusals of two
    families is of its own. `found` are labels as `labels` gives them or as the index holds them, in the order of
    writing: their lines beneath are keys, or keys with the digest a row gives."""
    return _kin(found)[0]


def _members(first: dict[str, str]) -> dict[str, list[str]]:
    """The keys of each family (see `families`), by the key of its first refusal, in the order of writing."""
    found: dict[str, list[str]] = {}
    for key in first:
        found.setdefault(first[key], []).append(key)
    return found


def build(folder: Path) -> dict:
    """Make the database again from the plain files, whole. Returns what it now holds."""
    _built(folder)
    return status(folder)


def _built(folder: Path) -> None:
    """`build`, without what it gives back: made, put in its place, marked (see MINTED), and with
    the labels and the lines of models.txt that arrived noted. One build at a time is made in a home,
    under its lock: two reads that each make a stale index again (see `_open`), or two sessions'
    hooks, would otherwise write one `store.db.new` at once. Where this thread holds the lock
    already, the build is made under it; where another holds it for WAIT seconds, it is said as a
    TimeoutError, and nothing is written."""
    folder.mkdir(parents=True, exist_ok=True)
    if _lock_name(folder) in _locks_here():
        _made(folder)
        return
    with locked(folder):
        _made(folder)


def _made(folder: Path) -> None:
    """`_built`, with the home's lock held."""
    fresh, made = within(folder, "store.db.new"), within(folder, "store.db")
    if fresh.exists():
        fresh.unlink()
    db = sqlite3.connect(fresh)
    minted = secrets.token_hex(16)
    try:
        _index(folder, db)
        db.execute("create table minted(mark text)")
        db.execute("insert into minted values (?)", (minted,))
        db.commit()
    finally:
        db.close()
    _put(fresh, made)
    _mint(folder, minted)
    _noticed(folder)


# Which index a home's builds made is kept outside every project, beside the person's record (see
# `switched`): a line a home, {"home": ..., "index": <mark>}, and the same mark in the index itself
# (its table `minted`). An index whose mark is not the one kept there did not come from a build on
# this computer (a pull into a home that lies in a repository, a copy, a hand): it is not believed,
# and is made again before it is read. An index an older make wrote has no mark, and is made again
# once.
MINTED = "indexes"


def _minted_path() -> Path:
    return switched().with_name(switched().name + "." + MINTED)


def _minted_lines() -> list[dict]:
    try:
        lines = record.lines_in(_minted_path())
    except OSError:
        return []
    found = []
    for line in lines:
        try:
            given = json.loads(line)
        except ValueError:
            continue
        if isinstance(given, dict) and isinstance(given.get("home"), str) and isinstance(given.get("index"), str):
            found.append(given)
    return found


def _kept_mark(folder: Path) -> str:
    """The mark kept for this home's index, by its folder as the record names it or by another
    spelling of the same folder; nothing where none is kept."""
    home = spelled(folder)
    marks = [
        given["index"]
        for given in _minted_lines()
        if given["home"] == home or record._same(Path(given["home"]), folder)
    ]
    return marks[-1] if marks else ""


# The homes whose index this process made and could not keep the mark of, with the mark the index
# bears: this process believes that index, so that a read does not make it again at every call, and
# the log says once that the mark could not be kept. Another process makes it again, once.
_unkept_marks: dict[str, str] = {}


def _mint(folder: Path, mark: str) -> None:
    """Keep the mark of the index just made for this home, under the record's lock (see
    `_recording`, taken after the home's); its other lines stay as they are. Where it cannot be
    written, the log says so, once a process, and the index is made again at its next reading in
    another process (see `_unkept_marks`)."""
    home = spelled(folder)
    try:
        with _recording():
            lines = [
                json.dumps(given, ensure_ascii=False)
                for given in _minted_lines()
                if not (given["home"] == home or record._same(Path(given["home"]), folder))
            ]
            lines.append(json.dumps({"home": home, "index": mark}, ensure_ascii=False))
            fresh = _minted_path().with_name(_minted_path().name + ".new")
            fresh.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
            os.replace(fresh, _minted_path())
        _unkept_marks.pop(home, None)
    except OSError as err:
        if home not in _unkept_marks:
            record.log(f"the mark of a home's index could not be kept: {err}")
        _unkept_marks[home] = mark


def _believed_index(db: sqlite3.Connection, folder: Path) -> bool:
    """Whether an index is the one this computer's last build of the home made: its mark is the one
    kept beside the person's record (see MINTED), or the one this process made where that could not
    be kept (see `_unkept_marks`)."""
    try:
        found = db.execute("select mark from minted").fetchone()
    except sqlite3.Error:
        return False
    return (
        found is not None
        and bool(found[0])
        and (found[0] == _kept_mark(folder) or found[0] == _unkept_marks.get(spelled(folder)))
    )


def _put(fresh: Path, made: Path) -> None:
    """Put a database made whole in the place of the one there, once no addition is being made to
    that one (see `refresh`): an addition keeps its change in `store.db-journal` beside it, which
    would be read as the new one's, so the old one is held while it is replaced. A journal left by
    an addition that was cut short is put back into the old one as it is held. Where it cannot be
    held within WAIT seconds, or is no database, it is replaced all the same."""
    held = sqlite3.connect(made, timeout=WAIT) if made.exists() else None
    if held is not None:
        try:
            held.execute("begin exclusive")
        except sqlite3.Error:
            held.close()
            held = None
    try:
        os.replace(fresh, made)
    finally:
        if held is not None:
            held.close()


def refresh(folder: Path) -> bool:
    """Bring the database up to what the plain files hold, after an archive kept new messages:
    by adding them to it, where nothing else of the home changed since it was made; otherwise
    by making it again whole (see `build`). Either gives the same database. Gives whether it was
    added to (and so also where there was nothing to add); False where it was made whole.

    Added to only where all of this holds: the index is there, of this make, and was made with a
    record of the plain files as they stood (the table `source`); no label page, `models.txt`,
    `struck.txt`, `off.txt` or `flagged.txt` is there, gone or changed since, by its size and the
    time it last changed; every page of the archive is as it was or only grew, with the bytes
    before its old end those that were read and that end the end of a line, and none is gone,
    shorter, or older than its record (see `_since`); no new message is one the index holds
    already, or would stand before its newest in the order of time (`_order`), or is named by a
    label as an anchor, whose state would change; and the addition, in one transaction, does not
    fail. Nothing of this is guessed at: where any one fails, the whole is made again."""
    made = within(folder, "store.db")
    within(folder, "store.db-journal")  # where the addition keeps its change while it is made
    db = None
    try:
        if made.exists():
            stood = os.stat(made).st_ino
            db = sqlite3.connect(made, timeout=WAIT)
            db.execute("begin immediate")  # one addition at a time, and a build waits for it (see `_put`)
            # A build that put another database in its place since it was opened: this one is no longer the index.
            if os.stat(made).st_ino == stood and _trusted(db) and _believed_index(db, folder) and _add(folder, db):
                db.commit()
                return True
    except (sqlite3.Error, OSError, ValueError):
        pass  # an addition that fails is made whole, as one that could not be trusted
    finally:
        if db is not None:
            db.close()  # what was not committed is rolled back
    try:
        build(folder)
    except sqlite3.OperationalError as err:  # no FTS5 here: the archive stands, and the index waits for it
        if not unsearchable(err):
            raise
    return False


def _trusted(db: sqlite3.Connection) -> bool:
    """Whether the database is of this make and was made with the record of its plain files."""
    named = {r[0] for r in db.execute("select name from sqlite_master where type = 'table'")}
    return db.execute("pragma user_version").fetchone()[0] == MADE and {"source", "ordered"} <= named


def _order(row: dict) -> tuple:
    """Where a message stands in the database: by its time, its session, and its line in its page."""
    return (row.get("at") or "", row["session"], row["_n"])


def _sources(folder: Path) -> dict[str, tuple[int, int]]:
    """The plain files besides the archive's pages that a build reads, or that the store reads
    beside the database: the label pages, the files of answered dialogs, `models.txt`, `struck.txt`,
    `off.txt` and `flagged.txt`, each that is there by its size and the time it last changed (in
    nanoseconds), as they stand before they are read. An answered dialog is so never added to an
    index: the one that holds it is made whole."""
    found = {}
    others = [within(folder, name) for name in (MODELS, "struck.txt", off.FILE, FLAGGED)]
    for path in pages(folder) + asked_pages(folder) + others:
        try:
            seen = path.stat()
        except FileNotFoundError:
            continue
        found[path.relative_to(folder).as_posix()] = (seen.st_size, seen.st_mtime_ns)
    return found


def _since(folder: Path, db: sqlite3.Connection) -> tuple[list[dict], int, dict] | None:
    """What the archive's pages hold beyond what the database was made from: the messages on the
    lines added since, each with its line's number, how many added lines are no message, and how
    each page that grew stands now. A page the record does not name is new, and is read whole.

    Nothing where the record cannot be trusted to stand for the pages: a page gone, shorter than
    its record, changed in place (the same size, another time), older than its record, or one
    whose bytes before the record's end are not those that were read, or do not end a line."""
    record_of = {
        r[0]: r[1:]
        for r in db.execute("select name, size, changed, lines, tail from source where name like 'said/%.jsonl'")
    }
    rows, unread, stood, there = [], 0, {}, set()
    for page in said_pages(folder):
        name = f"said/{page.name}"
        there.add(name)
        was = record_of.get(name)
        with open(page, "rb") as handle:
            seen = os.fstat(handle.fileno())
            if was is None:
                size, lines, before = 0, 0, b""
            else:
                size, changed, lines, tail = was
                if (seen.st_size, seen.st_mtime_ns) == (size, changed):
                    continue
                if seen.st_size <= size or seen.st_mtime_ns < changed:
                    return None
                handle.seek(max(0, size - CHECKED))
                before = handle.read(size - max(0, size - CHECKED))
                if hashlib.sha256(before).hexdigest() != tail or (size and not before.endswith(b"\n")):
                    return None
            added = handle.read()
        text = record.decoded(added, page)
        more, passed = _read(text, lines)
        rows += more
        unread += passed
        stood[name] = (size + len(added), seen.st_mtime_ns, lines + len(text), _tail(before + added))
    return (rows, unread, stood) if there >= set(record_of) else None


def _add(folder: Path, db: sqlite3.Connection) -> bool:
    """Add to the database what the archive's pages hold beyond it (see `refresh`), inside the
    transaction the caller holds; or nothing, where the result would not be what a build gives."""
    recorded = {
        r[0]: (r[1], r[2])
        for r in db.execute("select name, size, changed from source where name not like 'said/%.jsonl'")
    }
    if _sources(folder) != recorded:
        return False
    found = _since(folder, db)
    if found is None:
        return False
    rows, unread, stood = found
    gone = struck(folder)
    passed = sum(1 for row in rows if _is_struck(row, gone))
    once: dict[str, dict] = {}
    for row in rows:  # as a build reads them: a message kept twice is the first of its rows
        if not _is_struck(row, gone):
            once.setdefault(row["uuid"], row)
    if any(db.execute("select 1 from said where uuid = ?", (uuid,)).fetchone() for uuid in once):
        return False  # which of the two a build keeps depends on the pages' order, which the index does not keep
    fresh = sorted(once.values(), key=_order)
    newest = db.execute("select at, session, line from ordered").fetchone()
    if fresh and newest[0] is not None and _order(fresh[0]) <= tuple(newest):
        return False  # it would stand among what is there: a build numbers every message again
    voiced = [each for row in fresh for each in _voices(row)]
    if (
        voiced
        and db.execute(
            f"select 1 from anchor where said in ({','.join('?' * (2 * len(voiced)))}) limit 1",
            [each["id"] for each in voiced] + ["=" + each["uuid"] for each in voiced],
        ).fetchone()
    ):
        return False  # a label resting on it would change its state
    last = db.execute("select coalesce(max(seq), 0) from said").fetchone()[0]
    for seq, row in enumerate(voiced, last + 1):
        _said_row(db, seq, row)
        db.executemany(
            "insert into word values (?, 1) on conflict(term) do update set n = n + 1",
            [(term,) for term in sorted(_words(row["text"]))],
        )
    db.execute("update unread set lines = lines + ?", (unread,))
    if fresh:
        db.execute("update ordered set at = ?, session = ?, line = ?", _order(fresh[-1]))
    db.execute("update ordered set struck = struck + ?", (passed,))
    db.executemany("insert or replace into source values (?,?,?,?,?)", [(name, *was) for name, was in stood.items()])
    return True


def _said_row(db: sqlite3.Connection, seq: int, row: dict) -> None:
    """One message into the database, under its number in the order, with its full-text row."""
    db.execute(
        "insert into said values (?,?,?,?,?,?,?,?)",
        (
            seq,
            row["uuid"],
            row["id"],
            row["session"],
            row["voice"],
            row.get("at") or "",
            row["text"],
            row.get("model") or "",
        ),
    )
    db.execute("insert into said_fts(rowid, text) values (?,?)", (seq, row["text"]))


def _words(text: str) -> set[str]:
    """The words of a message, as the index counts them for a miss: three letters or more."""
    return set(re.findall(r"[^\W\d_]{3,}", text.lower()))


def _holding(folder: Path):
    """Whether the archive holds a message, by its uuid, as an archive asks it: of the database
    and the lines added to the pages since it was made (see `_since`), where the database stands
    for the pages and passed over no message as struck; otherwise of every page, read whole.
    Gives the question, a second one, whether the archive holds a message of this id of eight
    characters (see `_archive`, which asks it of a message it does not hold), and the database
    they ask, to be closed; or no database."""
    made = within(folder, "store.db")
    if made.exists():
        db = None
        try:
            db = sqlite3.connect(f"{made.resolve().as_uri()}?mode=ro", uri=True)  # read alone: no database is made
            if (
                _trusted(db)
                and _believed_index(db, folder)
                and not db.execute("select struck from ordered").fetchone()[0]
            ):
                found = _since(folder, db)
                if found is not None:
                    added = {row["uuid"] for row in found[0]}
                    named = {row["id"] for row in found[0]}
                    return (
                        (
                            lambda uuid: (
                                uuid in added
                                or db.execute(
                                    "select 1 from said where uuid = ? and voice != 'pasted'", (uuid,)
                                ).fetchone()
                                is not None
                            )
                        ),
                        (
                            lambda said: (
                                said in named
                                or db.execute(
                                    "select 1 from said where id = ? and voice != 'pasted'", (said,)
                                ).fetchone()
                                is not None
                            )
                        ),
                        db,
                    )
                db.close()
                db = None
                _unmade(made)
        except (sqlite3.Error, OSError, ValueError):
            pass
        if db is not None:
            db.close()
    rows = _archived(folder)
    held, named = {row["uuid"] for row in rows}, {row["id"] for row in rows}
    return held.__contains__, named.__contains__, None


def _unmade(made: Path) -> None:
    """Mark the database as of no make, where an archive finds that it no longer stands for the
    archive's pages (a page changed by another way than an archive's append): every read then
    makes the index in memory, and the build after the archive makes it whole, though what the
    archive appends next would leave the page looking as if it had only grown."""
    db = sqlite3.connect(made, timeout=WAIT)
    try:
        db.execute("begin immediate")
        db.execute("pragma user_version = 0")
        db.commit()
    finally:
        db.close()


def _index(folder: Path, db: sqlite3.Connection) -> None:
    """The database, made from the plain files into `db`: a file a build puts in its place, or
    one in memory alone, for a read that finds no index of this make on disk. Beside what is read,
    it keeps a record of how each plain file it was made from stood (`source`) and where the
    newest message stands (`ordered`), so that what an archive adds can be added to it."""
    sources = _sources(folder)  # before anything is read: a file changed after this is changed for the record
    gone = struck(folder)
    pages_were: dict = {}
    said, unread = _kept(folder, pages_were)
    passed = sum(1 for row in said if _is_struck(row, gone))
    once: dict[str, dict] = {}
    for row in said:  # a message an older make kept twice is the first of its rows; the second is passed over
        if not _is_struck(row, gone):
            once.setdefault(row["uuid"], row)
    said = list(once.values())
    said.sort(key=_order)
    newest = _order(said[-1]) if said else (None, None, None)
    said = [voiced for row in said for voiced in _voices(row)]
    # The answered dialogs, each once and none struck, in the order of their times: in a table of their own, so that
    # no reading of the messages meets one. A label may rest on one as on a message.
    found, passed_over = dialogs(folder)
    asked = sorted({row["uuid"]: row for row in reversed(found) if not _is_struck(row, gone)}.values(), key=_order)
    unread += passed_over
    kept = [label for label in labels(folder) if label["id"] not in gone]
    rested = _rested(folder, kept, said + asked, gone)
    parent, state = _stood(
        kept,
        {a for (_, a), (whole, _) in rested.items() if whole is not None},
        {pair for pair, on in rested.items() if on[0] is None},
    )
    by = models(folder)
    db.executescript(f"""
        pragma journal_mode = off; pragma secure_delete = on; pragma user_version = {MADE};
        create table said(seq integer primary key, uuid text unique, id text, session text, voice text, at text,
                          text text, model text);
        create index said_id on said(id);
        create virtual table said_fts using fts5(text, tokenize='{TOKENS}');
        create table asked(n integer primary key, uuid text unique, id text, session text, at text, text text);
        create index asked_id on asked(id);
        create virtual table asked_fts using fts5(text, tokenize='{TOKENS}');
        create table label(n integer primary key, id text unique, kind text, whose text, text text, page text,
                           parent text, home text, state text, model text);
        create virtual table label_fts using fts5(text, tokenize='{TOKENS}');
        create table anchor(label text, said text, uuid text, gone integer);
        create index anchor_said on anchor(said);
        create index anchor_uuid on anchor(uuid);
        create index anchor_label on anchor(label);
        create table beneath(stack text, line text, digest text);
        create index beneath_stack on beneath(stack);
        create table word(term text primary key, n integer);
        create table asked_word(term text primary key, n integer);
        create table unread(lines integer);
        create table source(name text primary key, size integer, changed integer, lines integer, tail text);
        create table ordered(at text, session text, line integer, struck integer);
    """)
    db.execute("insert into unread values (?)", (unread,))  # lines of the archive that are no message
    db.execute("insert into ordered values (?,?,?,?)", (*newest, passed))
    db.executemany(
        "insert into source values (?,?,?,?,?)",
        [(name, *was) for name, was in pages_were.items()]
        + [(name, size, changed, None, None) for name, (size, changed) in sources.items()],
    )
    words: dict[str, int] = {}
    asked_words: dict[str, int] = {}
    for seq, row in enumerate(said, 1):
        _said_row(db, seq, row)
        for term in _words(row["text"]):
            words[term] = words.get(term, 0) + 1
    for n, row in enumerate(asked, 1):
        db.execute(
            "insert into asked values (?,?,?,?,?,?)",
            (n, row["uuid"], row["id"], row["session"], row.get("at") or "", row["text"]),
        )
        db.execute("insert into asked_fts(rowid, text) values (?,?)", (n, row["text"]))
        for term in _words(row["text"]):
            asked_words[term] = asked_words.get(term, 0) + 1
    for n, label in enumerate(kept, 1):
        db.execute(
            "insert into label values (?,?,?,?,?,?,?,?,?,?)",
            (
                n,
                label["id"],
                label["kind"],
                label["whose"],
                label["text"],
                label["page"],
                parent.get(label["id"]),
                folder.name,
                state[label["id"]],
                by.get((label["id"], digest(label["text"])), ""),
            ),
        )
        db.execute("insert into label_fts(rowid, text) values (?,?)", (n, label["text"]))
        db.executemany(
            "insert into anchor values (?,?,?,?)", [(label["id"], a, *rested[label["id"], a]) for a in label["anchors"]]
        )
        db.executemany("insert into beneath values (?,?,?)", [(label["id"], key, was) for key, was in label["beneath"]])
    db.executemany("insert into word values (?,?)", sorted(words.items()))  # every word that is there, for a miss
    # The words of the answered dialogs are counted apart from those of the messages: a search that asks for one
    # voice finds no answered dialog, and its miss is to name no word that only an answered dialog holds.
    db.executemany("insert into asked_word values (?,?)", sorted(asked_words.items()))
    db.commit()


# What is said where this computer's sqlite3 has no FTS5, the full-text search the index is made
# with: the index cannot be made, and the archive in said/, written before any index, is kept all
# the same.
NO_SEARCH = (
    "This computer's python3 has no full-text search (FTS5) in its sqlite3, so the store cannot be "
    "searched; what is said is still kept in plain files."
)


def unsearchable(err: BaseException) -> bool:
    """Whether an error is SQLite's for a missing FTS5 ("no such module: fts5")."""
    return isinstance(err, sqlite3.OperationalError) and "fts5" in str(err).lower()


def searchable() -> bool:
    """Whether this computer's sqlite3 can make the index's full-text tables: one is made in
    memory, and nothing is written. Any other failure is not taken for a missing FTS5."""
    db = sqlite3.connect(":memory:")
    try:
        db.execute("create virtual table probe using fts5(text)")
        return True
    except sqlite3.OperationalError as err:
        return not unsearchable(err)
    finally:
        db.close()


def _open(folder: Path) -> sqlite3.Connection:
    """The database. Where there is none, or another make of the plugin left one (an older one
    has no states in it to read), it is made in memory from the plain files, and nothing is
    written: no read of a home makes a folder or a database. A build makes the one on disk,
    as the hooks, a mark and a strike do. One no build here made is made again on disk, and its
    mark kept, but in a home switched off, where it is made in memory as well. A `store.db` that
    is no database at all (cut short, or written over) is read as none: the index is made in
    memory, and the next build or archive makes the one on disk again."""
    made = within(folder, "store.db")
    within(folder, "store.db-journal")  # where the index keeps a change while it is made
    if made.exists():
        db = sqlite3.connect(made)
        stranger = False
        try:
            if db.execute("pragma user_version").fetchone()[0] == MADE and _trusted(db):
                if _believed_index(db, folder):
                    db.row_factory = sqlite3.Row
                    return db
                stranger = True
        except sqlite3.DatabaseError:  # not a database: made again from the plain files, here in memory
            pass
        db.close()
        # An index no build here made, or an older make's: made again on disk, and read. Not in a home
        # switched off, where a read writes nothing: no index is put in its place and no mark is kept.
        if stranger and active(folder):
            try:
                _built(folder)
            except OSError:  # another act held the home all the while: this read makes it in memory
                pass
            else:
                db = sqlite3.connect(made)
                db.row_factory = sqlite3.Row
                return db
    db = sqlite3.connect(":memory:")
    _index(folder, db)
    db.row_factory = sqlite3.Row
    return db


def _counted(db: sqlite3.Connection, model: str = "") -> dict[str, int]:
    """How many labels are in each state: every state is named, at nought too. The labels of a family of refusals
    are counted in the states they have for `model`, where it is known (see `_as_for`): a label that stands here,
    which the index holds cooled beneath one that stands for another model alone, is counted carried."""
    counted = {
        **dict.fromkeys(STATES, 0),
        **{r[0]: r[1] for r in db.execute("select state, count(*) from label group by state")},
    }
    for here, index, _ in _standing_for(_family_rows(db), model):
        if here is not None and here is not index:
            counted["cooled"], counted["carried"] = counted["cooled"] - 1, counted["carried"] + 1
    return counted


def status(folder: Path, model: str = "") -> dict:
    """What the store holds, in counts, for `status` and the frame's closing line; the states of the labels for
    `model`, where it is known (see `_counted`)."""
    db = _open(folder)
    one = lambda sql: db.execute(sql).fetchone()[0]  # noqa: E731
    held = {
        "his": one("select count(*) from said where voice = 'his'"),
        "session": one("select count(*) from said where voice = 'session'"),
        "pasted": one("select count(*) from said where voice = 'pasted'"),
        "asked": one("select count(*) from asked"),  # the answered dialogs, neither voice's
        "characters": one("select coalesce(sum(length(text)), 0) from said"),
        "from": one("select coalesce(min(substr(at, 1, 10)), '') from said"),
        "to": one("select coalesce(max(substr(at, 1, 10)), '') from said"),
        "labels": one("select count(*) from label"),
        "struck": len(struck(folder)),
        "states": _counted(db, model),
        # how many of each say which model wrote them; of the rest it is not known
        "models": {
            "labels": one("select count(*) from label where model != ''"),
            "session": one("select count(*) from said where voice = 'session' and model != ''"),
        },
        "unread": one("select coalesce(sum(lines), 0) from unread"),
        "flagged": _flagged(folder, db),
    }
    db.close()
    # When the switch was off, and how many lines of that record could not be read: never what was said then.
    kept_off, held["off_unread"] = off.told(folder)
    held["off"], held["off_now"] = len(kept_off), bool(kept_off) and kept_off[-1][1] is None
    held["lost"] = lost(folder)
    held["shelled"] = shelled(folder)
    held["arrived"], held["collided"] = arrived(folder), collided(folder)
    held["signs_arrived"] = signs_arrived(folder)
    return held


# The small files of a home that the plugin reads as lines, beside the archive's pages and the label
# pages: a line of any of them that is no text is passed over where it is read (see record.decoded).
LINED = (
    "struck.txt",
    MODELS,
    MARKERS,
    UNHELD,
    off.UNSAID,
    PLACES,
    FLAGGED,
    "shelled.txt",
    "welcomed.txt",
    UNANSWERED,
    "told.txt",
    "there.txt",
    "calling.txt",
    "labelled.txt",
    "arrived.txt",
    "collided.txt",
    "models-met.txt",
    "models-arrived.txt",
    "mode",
    "carry",
    "switch",
    "copy",
    "project",
)
DAMAGED_TOLD = "damaged-told.txt"  # the files the person's status said hold a line that is no text, and how many


def damaged(folder: Path) -> list[str]:
    """The files of the home that hold a line that is no text, by their names from the home: the
    archive's pages, the label pages, and the small files read as lines (LINED). Each is said once,
    for as many such lines as it holds, as `once` says a line, with DAMAGED_TOLD read once and
    written once however many files are named: the person's `status` asks this."""
    found = []
    for path in said_pages(folder) + count_pages(folder) + pages(folder) + [within(folder, name) for name in LINED]:
        bad = record.undecodable(path)
        if bad:
            name = path.relative_to(folder).as_posix()
            found.append((name, f"{name} {bad}"))
    told = _once_all(folder, DAMAGED_TOLD, [line for _, line in found]) if found else set()
    return [name for name, line in found if line in told]


# A label marked from a shell, not through the door's server, that speaks for the person or about
# the two of them: no hook shows it to the person as it is marked, so its key is kept in a small
# file of the home, and the person's `status` says it the next time.
SHELLED = "shelled.txt"


def shell_marked(folder: Path, key: str) -> None:
    """Keep that the label of this key was marked from a shell: under the home's lock, so that the
    person's `status` letting go of what it said (see `_told`) does not write over it; where the lock
    is not had within WAIT seconds, kept all the same, since a label never said is worse."""
    held = _locked(folder)
    try:
        record.add(
            within(folder, SHELLED),
            key + "\n",
            head="# Labels marked from a shell as the person's or about the two of them, by key: status says them.\n",
        )
    finally:
        if held is not None:
            _unlocked(folder, held)


def shelled(folder: Path) -> list[str]:
    """The keys kept in SHELLED, each once, in its order, of the labels that are still there."""
    try:
        lines = record.lines_in(within(folder, SHELLED))
    except OSError:
        return []
    there = {label["id"] for label in labels(folder)}
    return [key for key in dict.fromkeys(line.strip() for line in lines) if KEY.fullmatch(key) and key in there]


def once(folder: Path, name: str, line: str) -> bool:
    """Whether this line is to be said now: it is not yet in the home's small file `name`, and is
    written there. Where that file cannot be written, nothing is said: said at every call, a
    sentence meant once would be worse than none."""
    return line in _once_all(folder, name, [line])


def _once_all(folder: Path, name: str, lines: list[str]) -> set[str]:
    """Of these lines, those to be said now (see `once`): the file is read once for them all, and
    those not yet in it are written there in one append. Where it cannot be read or written, none."""
    path = within(folder, name)
    try:
        there = set(record.lines_in(path))
    except FileNotFoundError:
        there = set()
    except OSError:
        return set()
    new = [line for line in dict.fromkeys(lines) if line not in there]
    if not new:
        return set()
    try:
        record.add(path, "".join(line + "\n" for line in new))
    except OSError:
        return set()
    return set(new)


# Which labels came into the pages by the door's own mark is kept beside them: LABELLED holds every
# label the home has met, by its key and its sentence's digest, and a build that finds one it has
# not met (a pull, a checkout, a hand) notes it in ARRIVED, for the person's next `status`. The first
# build of a home that has no LABELLED meets every label there is, and notes none; a home that is
# adopted has met none of the labels its pages hold (see `_labels_unmet`).
LABELLED, ARRIVED = "labelled.txt", "arrived.txt"


def _met(folder: Path) -> set[str] | None:
    """The labels the home has met, as LABELLED keeps them; nothing where it keeps none yet."""
    try:
        return {
            line.strip() for line in record.lines_in(within(folder, LABELLED)) if SIGNED_KEY.fullmatch(line.strip())
        }
    except FileNotFoundError:
        return None


SIGNED_KEY = re.compile(r"[RWNXS]\d+@[0-9a-f]{6}")


def _known(folder: Path, entries: list[str]) -> list[str]:
    """Add these labels, each as `key@digest`, to those the home has met; where it has met none
    yet, every label its pages hold now is met first. Gives those that were new to it."""
    met = _met(folder)
    if met is None:
        held = [f"{label['id']}@{digest(label['text'])}" for label in labels(folder)]
        record.add(
            within(folder, LABELLED),
            "".join(each + "\n" for each in dict.fromkeys(held)),
            head="# The labels this home has met, by key and digest: a build notes any other in arrived.txt.\n",
        )
        met = set(held)
    new = [each for each in dict.fromkeys(entries) if each not in met]
    if new:
        record.add(within(folder, LABELLED), "".join(each + "\n" for each in new))
    return new


# As for labels, so for the lines of `models.txt`: SIGNS_MET holds every line the home has met, as
# `key@digest model`, and a build that finds one it has not met (a pull, a checkout, a hand) notes it
# in SIGNS_ARRIVED, for the person's next `status`. The line is followed all the same, as an arrived
# label is carried. The first build of a home that has no SIGNS_MET meets every line there is; a home
# that is adopted has met none of them (see `_signs_unmet`).
SIGNS_MET, SIGNS_ARRIVED = "models-met.txt", "models-arrived.txt"


def _model_lines(folder: Path) -> list[str]:
    """The lines of `models.txt` that sign a label, as `key@digest model`."""
    try:
        lines = record.lines_in(within(folder, MODELS))
    except OSError:
        return []
    found = (SIGNED.match(line.split("#")[0].strip()) for line in lines)
    return [f"{m.group(1)}@{m.group(2)} {m.group(3)}" for m in found if m]


def _signs_met(folder: Path) -> set[str] | None:
    try:
        return {line.strip() for line in record.lines_in(within(folder, SIGNS_MET)) if not line.startswith("#")}
    except FileNotFoundError:
        return None


def _signs_known(folder: Path, entries: list[str]) -> list[str]:
    """Add these lines to those the home has met; where it has met none yet, every line `models.txt`
    holds now is met first. Gives those that were new to it."""
    met = _signs_met(folder)
    if met is None:
        held = _model_lines(folder)
        record.add(
            within(folder, SIGNS_MET),
            "".join(each + "\n" for each in dict.fromkeys(held)),
            head="# The lines of models.txt this home has met: a build notes any other in models-arrived.txt.\n",
        )
        met = set(held)
    new = [each for each in dict.fromkeys(entries) if each not in met]
    if new:
        record.add(within(folder, SIGNS_MET), "".join(each + "\n" for each in new))
    return new


def _signs_unmet(folder: Path) -> bool:
    """As a home is adopted: where it holds `models.txt`, it has met none of its lines, whatever a
    SIGNS_MET that came with it says, so that the next build notes every one in SIGNS_ARRIVED for the
    person's `status`, as any line that came by no signing through the door. SIGNS_MET is written
    whole, beside itself, with its header alone. Gives whether it was."""
    if not within(folder, MODELS).exists():
        return False
    fresh = within(folder, SIGNS_MET + ".new")
    fresh.write_text(
        "# The lines of models.txt this home has met: a build notes any other in models-arrived.txt.\n",
        encoding="utf-8",
    )
    os.replace(fresh, within(folder, SIGNS_MET))
    return True


def _labels_unmet(folder: Path) -> bool:
    """As a home is adopted: where its pages hold a label, or it came with LABELLED, it has met none
    of them, whatever that LABELLED says, so that each is noted in ARRIVED for the person's `status`,
    as any label that came by no mark through the door. LABELLED is written whole, beside itself,
    with its header alone. Gives whether it was."""
    if not (labels(folder) or within(folder, LABELLED).exists()):
        return False
    fresh = within(folder, LABELLED + ".new")
    fresh.write_text(
        "# The labels this home has met, by key and digest: a build notes any other in arrived.txt.\n",
        encoding="utf-8",
    )
    os.replace(fresh, within(folder, LABELLED))
    return True


def signs_arrived(folder: Path) -> list[str]:
    """The lines noted in SIGNS_ARRIVED that `models.txt` still holds, each once, in its order."""
    try:
        lines = record.lines_in(within(folder, SIGNS_ARRIVED))
    except OSError:
        return []
    there = set(_model_lines(folder))
    return list(dict.fromkeys(line.strip() for line in lines if line.strip() in there))


def signs_arrived_told(folder: Path, told: list[str]) -> None:
    """The person was told these lines of `models.txt` that arrived: see `_told`."""
    _told(folder, SIGNS_ARRIVED, told, signs_arrived)


def _noticed(folder: Path) -> None:
    """At a build: the labels of the pages the home has not met, which came by no mark through the
    door, noted in ARRIVED, by key and digest, and met from now on. A struck key is not noted. And so
    the lines of `models.txt` the home has not met, in SIGNS_ARRIVED. What the home has met is what
    the receipts kept outside every project know (see RECEIPTS); LABELLED and SIGNS_MET are written as
    before, and are no proof alone. A home with no receipts yet has them made first from those two
    files, silently (see `_seeded`)."""
    met = _receipts(folder)
    if met is None:  # a home believed before its receipts were kept outside, or never built yet
        met = _seeded(folder)
        _receipted(folder, seed=met)
    count = len(_strike_lines(folder))
    if count and not _strike_count(folder):
        _receipted(folder, strikes=count)
    strikes_kept(folder)
    signs = _model_lines(folder)
    _signs_known(folder, signs)
    gone = struck(folder)
    entries = [f"{label['id']}@{digest(label['text'])}" for label in labels(folder) if label["id"] not in gone]
    _known(folder, entries)
    came_signs = [each for each in dict.fromkeys(signs) if each not in met["signs"]]
    came = [each for each in dict.fromkeys(entries) if each not in met["labels"]]
    if came_signs:
        record.add(within(folder, SIGNS_ARRIVED), "".join(each + "\n" for each in came_signs))
    if came:
        record.add(within(folder, ARRIVED), "".join(each + "\n" for each in came))
    if came or came_signs:  # noted once: met from now on
        _receipted(folder, came, came_signs)


# What the door wrote is believed only from outside every project: which labels this home has met
# (marked through the door, or noted as arrived) and which lines of `models.txt` (signed through the
# door or by `layer`, or noted as arrived) are kept in a file beside the person's record (see
# `switched`), as the index's mark is (see MINTED): a line an act, {"home": ..., "labels": [...],
# "signs": [...]}, each `key@digest` and `key@digest model` as LABELLED and SIGNS_MET hold them. The
# two files inside the home are still written as they were, and a pull into a home that lies in a
# repository can bring a line of either together with the label or the line it names: so they are no
# proof alone, and anything these receipts do not know is noted as arrived. Switching on a home not
# believed yet takes away any line for it; adopting one keeps one line with nothing in it, so that it
# has met nothing. A home believed before receipts were kept here has them made once from LABELLED
# and SIGNS_MET (see `_seeded`).
RECEIPTS = "receipts"


def _receipts_path() -> Path:
    return switched().with_name(switched().name + "." + RECEIPTS)


def _receipt_lines() -> list[dict]:
    """The lines of RECEIPTS that are receipts, in its order: a line that is no object, or names no
    home, is passed over, and so is an entry that is no text. A file that is not there, or cannot be
    read, raises OSError."""
    found = []
    for line in record.lines_in(_receipts_path()):
        try:
            given = json.loads(line)
        except ValueError:
            continue
        if isinstance(given, dict) and isinstance(given.get("home"), str):
            found.append(
                {
                    "home": given["home"],
                    **({"struck": given["struck"]} if type(given.get("struck")) is int else {}),
                    **{
                        name: [each for each in given.get(name) or [] if isinstance(each, str)]
                        if isinstance(given.get(name), list)
                        else []
                        for name in ("labels", "signs")
                    },
                }
            )
    return found


def _of_home(lines: list[dict], folder: Path) -> list[dict]:
    """The receipts of this home: named as the person's record names it, or by another spelling of
    the same folder, each spelling asked about once."""
    home, same = spelled(folder), {}
    for given in lines:
        if given["home"] not in same:
            same[given["home"]] = given["home"] == home or record._same(Path(given["home"]), folder)
    return [given for given in lines if same[given["home"]]]


def _strike_count(folder: Path) -> int:
    """The most strike lines this home has accounted for outside the project."""
    try:
        return max((line.get("struck", 0) for line in _of_home(_receipt_lines(), folder)), default=0)
    except OSError:
        return 0


def fewer_strikes(folder: Path) -> bool:
    return len(_strike_lines(folder)) < _strike_count(folder)


# The person's record also keeps each home's strike history (see crossing/history.py): a line for a
# home each time its strikes change, in a file beside the record, `switched.history`. A copy of a home
# made before a strike can be told by it from a later one, wherever the home has moved since. Another
# program reads and writes the same file under the same lock, so nothing here appends to it.
HISTORY = "history"
RECORD_HELD = "the record is held by another program"
RECORD_UNREAD = "the record cannot be read"
RECORD_UNWRITTEN = "the record cannot be written"
KEY_UNREAD = "this home's key cannot be read"
UNSPELLED = "this home's folder has a name that is no text"

# The homes whose history could not be brought up to date, logged once a process: how many strikes
# it lacks, why, and the file the reason is about.
_strikes_behind: dict[str, tuple[int, str, str]] = {}


def _history_path() -> Path:
    return switched().with_name(switched().name + "." + HISTORY)


def strikes_kept(folder: Path, first: bool = False) -> tuple[int, str, str]:
    """Bring the person's strike history up to date with this home: where it holds no line for the
    home as it stands, one is written. The caller holds the home's lock, so that no strike is read
    half written; the record's is taken here, after it. Gives how many of the home's strikes the
    history lacks, why, and the file the reason is about: none and nothing where it is up to date.

    A home with no strike is given no line, and no key is made for it. One that came with a key
    and no strike is given its line at the `first` moment this computer takes it as its own, so
    that a home put back from a copy is known from then. A history that is no history whole is left as it is
    (history.Unread). The token in struck.txt is what strikes: a line that cannot be written takes
    nothing back, and the next act that holds the home writes it. Nothing is kept where the system
    has no file locks of its own, as on Windows: no other program reads the file there."""
    if fcntl is None:
        return 0, "", ""
    tokens = _strike_lines(folder)
    if not tokens and not (first and folder.joinpath(*record.KEY).is_file()):
        return 0, "", ""
    home = spelled(folder)
    out = _strikes_tried(folder, home, tokens)
    if out[1]:
        if home not in _strikes_behind:
            record.log(f"a home's strike history could not be kept beside the person's record: {out[1]}")
        _strikes_behind[home] = out
    else:
        _strikes_behind.pop(home, None)
    return out


def _strikes_tried(folder: Path, home: str, tokens: list[str]) -> tuple[int, str, str]:
    """`strikes_kept`, for a home that is to have a line."""
    try:
        home.encode("utf-8")
    except UnicodeEncodeError:  # before any key is made: such a home gets no line
        return len(tokens), UNSPELLED, ""
    try:
        key = record.runs_key(folder)
    except Linked:  # said/ is a link: nothing is read through it
        key = None
    if key is None:
        return len(tokens), KEY_UNREAD, str(folder.joinpath(*record.KEY))
    now, made, path = history.line(home, key, tokens), history.steps(key, tokens), _history_path()
    lacking = len(tokens)
    try:
        lines = history.read(path)  # with no lock: a file renamed into place is always whole
        if now in lines:
            return 0, "", ""
        lacking = history.missing(lines, now, made)
        with _recording():
            history.add(path, now)  # read again under the lock: another program may have written meanwhile
    except history.Unread:
        return lacking, RECORD_UNREAD, str(path)
    except OSError as err:
        if err.errno is None:  # the lock was not had (see `_recording`)
            return lacking, RECORD_HELD, ""
        return lacking, f"{RECORD_UNWRITTEN}, {os.strerror(err.errno).lower()}", str(path)
    return 0, "", ""


def strikes_behind(folder: Path) -> tuple[int, str, str]:
    """For the person's `status`: the history brought up to date where the home's lock can be had,
    and what `strikes_kept` then gives; where it cannot, what the last act that held it found."""
    held = _locked(folder)
    if held is None:
        return _strikes_behind.get(spelled(folder), (0, "", ""))
    try:
        return strikes_kept(folder)
    finally:
        _unlocked(folder, held)


def _receipts(folder: Path) -> dict[str, set[str]] | None:
    """The labels and the lines of `models.txt` the receipts know this home has met; nothing where
    they hold no line for it. Where the file is there and cannot be read, the home has met nothing:
    every label and line is noted as arrived."""
    try:
        mine = _of_home(_receipt_lines(), folder)
    except FileNotFoundError:
        return None
    except OSError:
        return {"labels": set(), "signs": set()}
    if not mine:
        return None
    return {name: {each for given in mine for each in given[name]} for name in ("labels", "signs")}


def _seeded(folder: Path) -> dict[str, set[str]]:
    """What a home that has no receipts yet has met, from its own files, as a build read them before
    receipts were kept outside: the labels LABELLED holds, or, where there is none, every label its
    pages hold; and the lines SIGNS_MET holds, or, where there is none, every line of `models.txt`."""
    met, signs = _met(folder), _signs_met(folder)
    return {
        "labels": met if met is not None else {f"{label['id']}@{digest(label['text'])}" for label in labels(folder)},
        "signs": signs if signs is not None else set(_model_lines(folder)),
    }


_receipts_unkept: set[str] = set()  # the homes whose receipts could not be kept, logged once a process


def _receipted(
    folder: Path, labels: list[str] = (), signs: list[str] = (), seed: dict | None = None, strikes: int = 0
) -> None:
    """Keep in RECEIPTS that this home has met these labels and these lines of `models.txt`: one
    line, appended under the record's lock (see `_recording`, taken after the home's). Where the file
    holds no line for the home yet, a line of what it met before (`seed`, else `_seeded`) comes
    first. Where it cannot be written, the error log says so once a process, and what was not kept is
    noted as arrived by a later build."""
    home = spelled(folder)
    try:
        with _recording():
            try:
                lines = _receipt_lines()
            except FileNotFoundError:
                lines = []
            out = [] if _of_home(lines, folder) else [seed if seed is not None else _seeded(folder)]
            if labels or signs or strikes:
                out.append({"labels": list(labels), "signs": list(signs), **({"struck": strikes} if strikes else {})})
            if out:
                record.add(
                    _receipts_path(),
                    "".join(
                        json.dumps(  # its keys in the order a rewrite gives them (see _receipt_lines)
                            {
                                "home": home,
                                **({"struck": given["struck"]} if "struck" in given else {}),
                                "labels": sorted(given["labels"]),
                                "signs": sorted(given["signs"]),
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                        for given in out
                    ),
                )
        _receipts_unkept.discard(home)
    except OSError as err:
        if home not in _receipts_unkept:
            record.log(f"what the door wrote into a home could not be kept beside the person's record: {err}")
        _receipts_unkept.add(home)


def _receipts_begun(folder: Path, met_none: bool) -> None:
    """As a home not believed yet is switched on: any line RECEIPTS holds for it goes, so that what it
    met is made from its own files at its first build; and, where it is adopted (`met_none`), one line
    with nothing in it is kept, so that it has met nothing. The file is written whole beside itself and
    put in its place, under the record's lock; the receipts of other homes stay as they are, to the byte."""
    try:
        with _recording():
            try:
                lines = _receipt_lines()
            except FileNotFoundError:
                lines = []
            mine = _of_home(lines, folder)
            if not mine and not met_none:
                return
            kept = [given for given in lines if all(given is not each for each in mine)]
            kept += [{"home": spelled(folder), "labels": [], "signs": []}] if met_none else []
            fresh = _receipts_path().with_name(_receipts_path().name + ".new")
            fresh.write_text("".join(json.dumps(given, ensure_ascii=False) + "\n" for given in kept), encoding="utf-8")
            os.replace(fresh, _receipts_path())
    except OSError as err:
        record.log(f"what the door wrote into a home could not be kept beside the person's record: {err}")


def arrived(folder: Path) -> list[str]:
    """The keys of the labels noted in ARRIVED that the pages still hold as they were noted, each
    once, in its order."""
    try:
        lines = record.lines_in(within(folder, ARRIVED))
    except OSError:
        return []
    there = {f"{label['id']}@{digest(label['text'])}" for label in labels(folder)}
    return list(dict.fromkeys(line.strip().split("@")[0] for line in lines if line.strip() in there))


def _told(folder: Path, name: str, told: list[str], still: Callable[[Path], list[str]], key=lambda line: line) -> None:
    """The person's `status` said `told`, read from the small file `name`: what was said goes from
    it, and so does a line no reading would say again (`still`, the file's own reader, read anew);
    a line noted since that `status` read the file stays, for the next. Its writers hold the home's
    lock as they note a line (an archive, a build, a mark), and so does this, from its read of the
    file to its place: the file is written whole beside itself and put there, or goes where nothing
    is left but its heading. Where the lock is not had within WAIT seconds, nothing goes, and the
    next `status` says it again."""
    held = _locked(folder)
    if held is None:
        return
    try:
        path = within(folder, name)
        try:
            text = _text(path)
        except FileNotFoundError:
            return
        left = set(still(folder)) - set(told)
        kept = [line for line in lines_of(text) if key(line.strip()) in left]
        if kept:
            heading = [line for line in lines_of(text)[:1] if line.startswith("#")]
            _replaced(folder, path, "".join(line + "\n" for line in heading + kept))
        else:
            path.unlink(missing_ok=True)
    finally:
        _unlocked(folder, held)


def arrived_told(folder: Path, told: list[str]) -> None:
    """The person was told these labels that arrived, by key: see `_told`."""
    _told(folder, ARRIVED, told, arrived, key=lambda line: line.split("@")[0])


def collided_told(folder: Path, told: list[str]) -> None:
    """The person was told these ids two messages share: see `_told`."""
    _told(folder, COLLIDED, told, collided)


def shelled_told(folder: Path, told: list[str]) -> None:
    """The person was told these labels marked from a shell, by key: see `_told`."""
    _told(folder, SHELLED, told, shelled)


def _flagged(folder: Path, db: sqlite3.Connection) -> list[str]:
    """The ids noted as looking like they hold a key or a password whose message, or answered dialog, the
    store still holds: one struck is gone from the store, and is not said again."""
    return [
        said
        for said in flagged(folder)
        if db.execute(
            "select 1 from said where id = ? union all select 1 from asked where id = ?", (said, said)
        ).fetchone()
    ]


def not_by(folder: Path, model: str) -> list[str]:
    """The keys of the labels that a model other than this one wrote, in the pages' order. A label
    whose model is not known is not among them: it may have been this one's."""
    db = _open(folder)
    keys = [r[0] for r in db.execute("select id from label where model != '' and model != ? order by n", (model,))]
    db.close()
    return keys


def _resting(db: sqlite3.Connection, wholes: list[str]) -> dict[str, list[str]]:
    """The labels that rest on each of these messages, by their whole ids: an anchor rests on the one message the
    build found it rests on (see `_rested`), so that one an id two messages share names rests on that one alone, or on
    neither where the record cannot tell. They are given in the order of writing, as each label's number holds it."""
    found: dict[str, list[str]] = {}
    for whole in wholes:
        found[whole] = [
            r[0]
            for r in db.execute(
                "select a.label from anchor a join label l on l.id = a.label where a.uuid = ? order by l.n", (whole,)
            )
        ]
    return found


def _anchors(db: sqlite3.Connection, label: str) -> list[str]:
    return [r[0] for r in db.execute("select said from anchor where label = ?", (label,))]


def _shown(db: sqlite3.Connection, anchors, cache: dict) -> dict[str, str]:
    """How a label's brackets give an anchor whose id another message holds too, by the anchor as its row writes it:
    with the name of the one it rests on, `a1b2c3d4 (a1b2c3d4-1)`; or, where the record cannot tell which it is, with
    each one's name, `a1b2c3d4 (a1b2c3d4-0 or a1b2c3d4-1)`, and `one struck` for a message struck since that may be
    it. An anchor that only one message holds, or none, is given as it is written, and is not here."""
    found: dict[str, str] = {}
    for said, whole, gone in anchors:
        key = (said, whole, gone)
        if key in cache:
            found[said] = cache[key]
            continue
        if whole:
            shown = name(db, whole, cache.setdefault("names", {}))
            found.update({said: shown if said.startswith("=") else f"{said} ({shown})"} if shown != said else {})
        elif whole is not None:
            pasted = "+" in said
            wholes = [
                r[0]
                for r in db.execute(
                    f"select uuid from said where id = ? and voice {'=' if pasted else '!='} 'pasted' order by uuid",
                    (said,),
                )
            ]
            names = [name(db, uuid, cache.setdefault("names", {})) for uuid in wholes] + (
                ["one struck"] if gone else []
            )
            found[said] = f"{said} ({', '.join(names[:-1])} or {names[-1]})" if len(names) > 1 else said
        if said in found:
            cache[key] = found[said]
    return found


def _show(db: sqlite3.Connection, label: dict) -> None:
    """Give a label how its brackets show an anchor another message's id holds too (`shown`, see `_shown`), where it
    has one such anchor: a label with none is as it was."""
    shown = _shown(db, db.execute("select said, uuid, gone from anchor where label = ?", (label["id"],)), {})
    if shown:
        label["shown"] = shown


def _beneath(db: sqlite3.Connection, label: str) -> list[str]:
    """The keys of the lines a stack's row names, in the row's order; none for a plain label."""
    return [r[0] for r in db.execute("select line from beneath where stack = ? order by rowid", (label,))]


# --- find -----------------------------------------------------------------------------------------


def _terms(words: str) -> list[tuple[str, str]]:
    """What was looked for, piece by piece: how the index is to be asked for it, and the run
    of letters itself. A phrase stands in quotes; a `*` after a word's beginning takes every
    word that begins so."""
    found = []
    for phrase, word in TERM.findall(words):
        letters = " ".join(re.findall(r"\w+", phrase or word))
        if letters:  # a pair of quotes may hold no word at all
            found.append((f'"{letters}"' + ("*" if word.endswith("*") else ""), letters.lower()))
    return found


def _part(text: str, runs: list[str]) -> str:
    """The stretch of a text around the first of these runs of letters, with the run in brackets (see `_parted`)."""
    return _parted(text, runs)["part"]


def _parted(text: str, runs: list[str], uncut: bool = False) -> dict:
    """The stretch of a text around the first of these runs of letters, with the run in brackets and "…" where it is
    cut (`part`), and whether it is the whole text, as the cut says it (`whole`). With `uncut`, the whole text with
    that run in brackets: an answered dialog is never shown in part."""
    low = text.lower()
    at, run = min((low.find(run), run) for run in runs if run in low)
    if uncut:
        return {"part": text[:at] + "[" + text[at : at + len(run)] + "]" + text[at + len(run) :], "whole": True}
    start, end = max(0, at - 70), at + len(run)
    after = end + 110 < len(text)  # cut after the run
    part = ("… " if start else "") + text[start:at] + "[" + text[at:end] + "]" + text[end : end + 110]
    return {"part": part + (" …" if after else ""), "whole": not start and not after}


def find(folder: Path, words: str, voice: str | None = None, limit: int = 8, around: int = 0) -> dict:
    """Messages and labels that hold these words: all of them, or failing that any of them. Each message is
    given by a stretch of it around the words, and whether that stretch is the whole message (`whole`).

    Each is looked for on its own: where labels hold every word, a message that holds only
    some of them is still shown.

    A word is found by its stem, and also as a plain run of letters wherever it stands, so
    that the door never finds less than a search of the files would: a word inside a longer
    one is no word to an index."""
    db = _open(folder)
    voice = kept_as(voice) if voice else None  # the person's in either spelling, as the index keeps it
    out = {"asked": words, "all_words": True, "labels_all": True, "labels": [], "said": [], "nearest": []}
    terms = _terms(words)
    if not terms:
        db.close()
        return out
    runs = [run for _, run in terms]

    def held(every: bool, table: str, by_index: str, by_letters: str, more: tuple = ()) -> list[dict]:
        rows = [
            dict(r) for r in db.execute(by_index, ((" " if every else " OR ").join(q for q, _ in terms), *more, limit))
        ]
        one = "id" if table == "label" else "uuid"  # a message is one by its whole id: twins share the eight of theirs
        have = {r[one] for r in rows}
        letters = (" and " if every else " or ").join("instr(lower(text), ?)" for _ in runs)
        for r in db.execute(by_letters.format(letters), (*runs, *more, limit)):
            if r[one] not in have and len(rows) < limit:
                rows.append(
                    {
                        **{k: r[k] for k in r.keys() if k != "text"},
                        **({"text": r["text"]} if table == "label" else _parted(r["text"], runs, table == "asked")),
                    }
                )
        return rows

    newest = db.execute("select id from label where kind = 'next' order by n desc limit 1").fetchone()
    out["newest"] = newest[0] if newest else ""

    def labelled(every: bool) -> list[dict]:
        query = (" " if every else " OR ").join(q for q, _ in terms)
        letters = (" and " if every else " or ").join("instr(lower(text), ?)" for _ in runs)
        out["older"] = db.execute(
            "select count(*) from label where kind = 'next' and id != ? and "
            f"(n in (select rowid from label_fts where label_fts match ?) or ({letters}))",
            (out["newest"], query, *runs),
        ).fetchone()[0]
        return held(
            every,
            "label",
            "select l.id, l.kind, l.whose, l.text, l.model from label_fts f join label l on l.n = f.rowid "
            "where label_fts match ? and (kind != 'next' or id = ?) order by bm25(label_fts) limit ?",
            "select id, kind, whose, text, model from label where ({}) and (kind != 'next' or id = ?) "
            "order by n desc limit ?",
            (out["newest"],),
        )

    def said(every: bool) -> list[dict]:
        only = " and s.voice = ?" if voice else ""
        # The index's stretch is cut where it puts "…" in; the same stretch with nothing put there in its place is
        # another text exactly where it was cut, whatever marks the message holds of its own (`whole`).
        return held(
            every,
            "said",
            "select s.id, s.uuid, s.voice, s.at, s.model, snippet(said_fts, 0, '[', ']', ' … ', 28) as part, "
            "snippet(said_fts, 0, '[', ']', ' … ', 28) = snippet(said_fts, 0, '[', ']', '', 28) as whole "
            "from said_fts f "
            "join said s on s.seq = f.rowid where said_fts match ?" + only + " order by bm25(said_fts) limit ?",
            "select s.id, s.uuid, s.voice, s.at, s.model, s.text from said s where ({})"
            + only
            + " order by s.seq desc limit ?",
            (voice,) if voice else (),
        )

    def dialogs_found() -> list[dict]:
        """The answered dialogs that hold every word, each under the voice ASKED. One that holds only some of the
        words is not shown, and none is where a voice is asked for: an answered dialog is neither voice's.

        Each is given whole, with the words found in brackets, and never as a stretch of it: a question shown
        without its answer, or an answer without its end, could be taken for the whole. One the answer has no room
        for is named by its id, as every hit that does not fit is."""
        return held(
            True,
            "asked",
            f"select d.id, d.uuid, '{ASKED}' as voice, d.at, '' as model, highlight(asked_fts, 0, '[', ']') as part, "
            "1 as whole "
            "from asked_fts f join asked d on d.n = f.rowid where asked_fts match ? order by bm25(asked_fts) limit ?",
            f"select d.id, d.uuid, '{ASKED}' as voice, d.at, '' as model, d.text from asked d where ({{}}) "
            "order by d.n desc limit ?",
        )

    out["labels"] = labelled(True)
    if not (out["labels"] or out["older"]):
        out["labels"], out["labels_all"] = labelled(False), False
    out["said"] = said(True)
    out["dialogs"] = [] if voice else dialogs_found()
    if not out["said"]:
        out["said"] = said(False)
        # Nothing to qualify where no message was found and a label or an answered dialog holds every word.
        every = (bool(out["labels"] or out["older"]) and out["labels_all"]) or bool(out["dialogs"])
        out["all_words"] = not out["said"] and every
    if not (out["labels"] or out["older"] or out["said"] or out["dialogs"]):
        # A miss names the nearest words that are there, so the next reach is not a guess.
        # The words that are there, listed once; and the nearest to a few of the words asked alone, so
        # that a long miss costs no more than a short one.
        known = dict(db.execute("select term, n from word").fetchall())
        # Where a voice is asked for, no answered dialog could have been found: its words are none of those that
        # are there for this search, and the miss is what it was before answered dialogs were kept.
        for term, n in [] if voice else db.execute("select term, n from asked_word").fetchall():
            known[term] = known.get(term, 0) + n
        listed = list(known)
        tried = list(dict.fromkeys(runs))[:TRIED]
        near = [w for run in tried for w in difflib.get_close_matches(run, listed, n=3, cutoff=0.7)]
        out["nearest"] = [(w, known[w]) for w in dict.fromkeys(near)][:5]
    for label in out["labels"]:
        label["anchors"], label["beneath"] = _anchors(db, label["id"]), _beneath(db, label["id"])
        _show(db, label)
    resting = _resting(db, [r["uuid"] for r in out["said"]])
    for row in out["said"]:
        row["labels"], row["name"] = resting[row["uuid"]], name(db, row["uuid"])
        if around > 0:
            seq = db.execute("select seq from said where uuid = ?", (row["uuid"],)).fetchone()[0]
            row["around"] = _around(db, seq, min(5, around))
        row["whole"] = bool(row["whole"])  # whether the stretch shown is the whole message, as its cut says it
    resting = _resting(db, [r["uuid"] for r in out["dialogs"]])
    for row in out["dialogs"]:
        row["labels"], row["name"], row["whole"] = resting[row["uuid"]], name(db, row["uuid"]), bool(row["whole"])
    db.close()
    return out


def thread(folder: Path, said_id: str, around: int = 2) -> dict:
    """A message in its place: what stood before and after it, and the labels that rest on any of them,
    each message with the name it is printed by (`name`, see `name`). An id that names several messages
    is no one place: each is given by its name (`twins`), and either is threaded by its own (see
    `_named_row`). It reaches AROUND messages to either side at most, however many are asked for.

    An answered dialog is threaded by its id as a message is, and given whole in its place among its session's
    messages (see `_beside`), under the voice ASKED: it is no message, and has no number among them."""
    around = max(0, min(around, AROUND))
    db = _open(folder)
    twins, centre = _named_row(db, said_id)
    if twins:
        db.close()
        return {"asked": said_id, "found": False, "said": [], "labels": [], "twins": twins}
    if centre is None:
        db.close()
        return {"asked": said_id, "found": False, "said": [], "labels": []}
    rows = _beside(db, centre, around) if centre["voice"] == ASKED else _around(db, centre["seq"], around)
    resting = _resting(db, [r["uuid"] for r in rows])
    held = _thread_labels(db, resting)
    for row in rows:
        row["labels"] = resting[row["uuid"]]
    numbered = [row["seq"] for row in rows if row["seq"] is not None]  # an answered dialog has no number
    gaps = _gaps(folder, db, numbered[0], numbered[-1]) if numbered else []
    db.close()
    return {"asked": said_id, "found": True, "said": rows, "labels": held, "gaps": gaps}


def _beside(db, centre, around: int) -> list[dict]:
    """An answered dialog in its place: the messages of its session said before and after it, by their times, each
    as a thread gives a neighbour, and the dialog among them, whole. It is never cut, however long it is: a frame
    that has no room for one names it and says that `thread` gives it whole, and an answer cut short could leave
    out the word that turns it around. One that bears no time has no place among them, and is given alone."""
    last, rows = 0, []
    if centre["at"] and around:
        last = db.execute(
            "select coalesce(max(seq), 0) from said where session = ? and at != '' and at <= ?",
            (centre["session"], centre["at"]),
        ).fetchone()[0]
        rows = [
            dict(r)
            for r in db.execute(
                "select seq, id, uuid, voice, at, text, model from said where session = ? and seq between ? and ? "
                "order by seq",
                (centre["session"], last - around + 1, last + around),
            )
        ]
    for row in rows:
        row["name"], row["is_asked"] = name(db, row["uuid"]), False
        if len(row["text"]) > NEAR:
            row["text"] = row["text"][:NEAR].rstrip() + " […]"
    own = {**dict(centre), "name": name(db, centre["uuid"]), "is_asked": True}  # its words as they are kept, whole
    before = [row for row in rows if row["seq"] <= last]
    return [*before, own, *rows[len(before) :]]


def _around(db, seq: int, around: int) -> list[dict]:
    rows = [
        dict(r)
        for r in db.execute(
            "select seq, id, uuid, voice, at, text, model from said where seq between ? and ? order by seq",
            (seq - around, seq + around),
        )
    ]
    for row in rows:
        row["name"] = name(db, row["uuid"])
        row["is_asked"] = row["seq"] == seq
        most = WHOLE if row["is_asked"] else NEAR
        if len(row["text"]) > most:
            row["text"] = row["text"][:most].rstrip() + " […]"
    return rows


def _thread_labels(db, resting: dict) -> list[dict]:
    keys = sorted({k for ks in resting.values() for k in ks})
    held = (
        [
            dict(r)
            for r in db.execute(
                f"select id, kind, whose, text, model from label where id in ({','.join('?' * len(keys))}) order by n",
                keys,
            )
        ]
        if keys
        else []
    )
    for label in held:
        label["beneath"] = _beneath(db, label["id"])
    return held


def name(db: sqlite3.Connection, whole: str, names: dict | None = None) -> str:
    """The name a message is printed by, from its whole id: its first eight characters, where no other message of the
    home begins with them; else the shortest beginning of its whole id that no other message's whole id begins with,
    never fewer than eight characters; and its whole id where even that begins another's, since a whole id always names
    its own message (see `_named_row`). A text pasted into a message is named by the message's name and its number
    (`<name>+<n>`). The messages it is told from are those of the index, found on the index of whole ids."""
    base = whole.partition("+")[0]
    if names is None:
        names = {}
    if base not in names:
        names.update(_beginning(db, base[:8], base))
    return _named(names, whole)


def _beginning(db: sqlite3.Connection, begun: str, whole: str | None = None) -> dict[str, str]:
    """The name of every message whose whole id begins with these eight characters (see `name`), and of `whole`
    among them, by their whole ids, made in one pass: of whole ids in their order, the longest beginning one shares
    with any other is the one it shares with the one right before it or the one right after it."""
    held = {
        r[0]
        for r in db.execute(
            "select uuid from said where uuid >= ? and uuid < ? and voice != 'pasted'", (begun, begun + BEYOND)
        )
    } | {r[0] for r in db.execute("select uuid from asked where uuid >= ? and uuid < ?", (begun, begun + BEYOND))}
    ordered = sorted(held | ({whole} if whole is not None else set()))
    shared = [len(os.path.commonprefix([one, other])) for one, other in zip(ordered, ordered[1:])]
    found = {}
    for at, each in enumerate(ordered):
        longest = max(shared[at - 1] if at else 0, shared[at] if at < len(shared) else 0)
        found[each] = each if longest >= len(each) else each[: max(8, longest + 1)]
    return found


def _named(names: dict[str, str], whole: str) -> str:
    """The name of a message, or of a text pasted into one (`<name>+<n>`), by the names of its beginning (see
    `_beginning`)."""
    base, plus, number = whole.partition("+")
    return names[base] + plus + number


def _all_named(db: sqlite3.Connection, wholes: list[str]) -> list[str]:
    """The names of these messages, each held, or of texts pasted into them (see `name`), in their order: those of
    each beginning of eight characters made in one pass, however many messages it holds."""
    names: dict[str, str] = {}
    for begun in sorted({each.partition("+")[0][:8] for each in wholes}):
        names.update(_beginning(db, begun))
    return [_named(names, each) for each in wholes]


# Past every character a whole id holds: a beginning of whole ids is searched for on their index, from the beginning
# itself up to it.
BEYOND = "\U0010ffff"
# A message as `thread` and `tied` read the one an id names.
NAMED = "select seq, uuid, id, session, voice, at, text, model from said"
# An answered dialog as they read one: it has no number among the messages, and its voice is ASKED.
DIALOG = f"select null as seq, uuid, id, session, '{ASKED}' as voice, at, text, '' as model from asked"


def _begun(db: sqlite3.Connection, begun: str) -> list[sqlite3.Row]:
    """The messages a beginning of a whole id names, in the order of their whole ids: the one whose whole id it is,
    where there is one; else every one whose whole id begins with it, where it holds eight characters at the least.
    An answered dialog is named in the same way and among them, so that an id a message and a dialog share names
    neither alone."""
    exact = db.execute(f"{NAMED} where uuid = ? and voice != 'pasted'", (begun,)).fetchone()
    exact = exact if exact is not None else db.execute(f"{DIALOG} where uuid = ?", (begun,)).fetchone()
    if exact is not None:
        return [exact]
    if len(begun) < 8:
        return []
    found = db.execute(
        f"{NAMED} where uuid >= ? and uuid < ? and voice != 'pasted' order by uuid", (begun, begun + BEYOND)
    ).fetchall()
    found += db.execute(f"{DIALOG} where uuid >= ? and uuid < ? order by uuid", (begun, begun + BEYOND)).fetchall()
    return sorted(found, key=lambda each: each["uuid"])


def _named_row(db: sqlite3.Connection, said_id: str) -> tuple[list[str], sqlite3.Row | None]:
    """The message an id names, as `thread` and `tied` take it: the one whose whole id it is, else the one whose
    whole id begins with it, eight characters of it at the least, as its name does (see `name`); or a text pasted into
    such a message, by its message's id and its number (`<id>+<n>`). An id that names several is no one message: each
    is given by its name, in the order of their whole ids, and no message; it is never answered with the first. Fewer
    than eight characters that are no whole id name none, and nor does an id that is empty or blank once cleaned (see
    `clean`): it is the beginning of every whole id. An id's own characters are taken as themselves, never as a
    pattern: `%` and `_` stand for no character. It is a search on the index of whole ids, never a scan."""
    if not clean(said_id).strip():
        return [], None
    base, plus, number = said_id.partition("+")
    if plus and not (number.isascii() and number.isdigit()):
        return [], None  # a pasted text is numbered, and its number is digits alone
    found = _begun(db, base)
    if plus:  # the text of that number pasted into each message the beginning names
        found = [
            paste
            for each in found
            for paste in db.execute(f"{NAMED} where uuid = ? and voice = 'pasted'", (f"{each['uuid']}+{number}",))
        ]
    if len(found) > 1:  # each by its name, all of one beginning, named in one pass
        return _all_named(db, [each["uuid"] for each in found]), None
    return [], found[0] if found else None


def tied(folder: Path, said_id: str, voice: str) -> dict:
    """The pair a message stands in that this voice's turn heads (`voice`: HIS or OWN), with the other voice's next
    turn in the same session after it, in answer. A turn is every message one voice said in a row in one session,
    until the other voice spoke; a text the person pasted is the person's message's it came in, and breaks no turn.
    Named by a message of that voice's (or a text pasted into one), it is the pair the message's turn heads; named by
    one of the other voice's, it is the pair the message's turn answers, headed by the turn right before it. So an id
    and a voice give one pair at most, and every id of a pair's head or of its answer gives that same pair with that
    voice. A message whose turn opens its session and is the other voice's answers no turn: there is no such pair
    (`paired` false), and nothing more is given of it than the id named (`named`) and the voice asked (`voice`).

    Given where there is a pair (`paired` true): which voice heads it (`voice`), the head's messages (`head`) and the
    answer's (`answer`, empty where the other voice said nothing after it in that session), each in the order said,
    its text whole (the door cuts it for showing), `is_asked` on the one named, the keys of the labels resting on it
    (`labels`), and the texts the person pasted into it, by id and length in characters alone, in the order pasted
    (`pastes`; `is_asked` on one named by its id), never a word of them, each with the keys of the labels resting on
    it, in the order of writing (`labels`); each message and each paste with the name it is printed by (`name`, see
    `name`); the id named (`named`); the first message of the turn before the head in that session, which begins the
    pair before this one (`before`), and the first of the answer, which begins the pair after it (`after`), each by its
    name, nothing where there is none, and each headed by the other voice's turn; the keys of the
    labels resting on any message of the pair, in the order of writing (`labels`), and of those among them that are
    lines left at the door, of the kind `next` by the label's own row in the index, in the same order (`left`); of the
    labels resting on any text pasted into the pair, those that are lines left at the door, in the same order
    (`pasted_left`); and the spans when the switch was off from the head's first message to the end of the pair, as
    `thread` gives them (`gaps`, see `_gaps`).

    A pasted text is no message of the pair: the labels resting on it are given with it and in `pasted_left` alone,
    and are among `labels` and `left` only where they rest on a message of the pair too.

    The id is taken as `thread` takes it (see `_named_row`): an id that names several messages gives each by its
    name (`twins`), and one that names no message is not found. The pair is read off what the index
    holds, so what it keeps out is kept out here as there, and no other rule is added."""
    db = _open(folder)
    try:
        twins, centre = _named_row(db, said_id)
        if twins:
            return {"asked": said_id, "found": False, "twins": twins}
        if centre is None:
            return {"asked": said_id, "found": False}
        if centre["voice"] == ASKED:  # no message of either voice, so it stands in no turn: said so, by its name
            return {"asked": said_id, "found": False, "dialog": name(db, centre["uuid"])}
        session = centre["session"]
        turns: list[list[tuple[int, str]]] = []  # the session's turns, each its messages by number and whole id
        voices: list[str] = []
        for seq, uid, whose in db.execute(
            "select seq, uuid, voice from said where session = ? and voice != ? order by seq", (session, PASTED)
        ):
            if not voices or voices[-1] != whose:
                turns.append([])
                voices.append(whose)
            turns[-1].append((seq, uid))
        # The turn the named message stands in: a pasted text's is that of the message it came in, said just before.
        at = max(n for n, turn in enumerate(turns) if turn[0][0] <= centre["seq"])
        at = at if voices[at] == voice else at - 1  # the turn that heads the pair: its own, or the one it answers
        if at < 0:  # the other voice's turn opens the session, and answers none of this voice's
            return {"asked": said_id, "found": True, "paired": False, "named": name(db, centre["uuid"]), "voice": voice}
        answer = turns[at + 1] if at + 1 < len(turns) else []
        beyond = turns[at + 2][0][0] if at + 2 < len(turns) else None  # where the pair after the answer begins
        rows: list[dict] = []
        wholes: list[str] = []  # the whole ids of the texts pasted into the pair, in the order pasted
        last = centre["seq"]
        for found in db.execute(
            "select seq, id, uuid, voice, at, text, model from said where session = ? and seq >= ? "
            "and (? is null or seq < ?) order by seq",
            (session, turns[at][0][0], beyond, beyond),
        ):
            row, last = dict(found), found["seq"]
            row["name"] = name(db, row["uuid"])
            if row["voice"] == PASTED:  # beside the message it was pasted into, by its id and length alone
                wholes.append(row["uuid"])
                rows[-1]["pastes"].append(
                    {
                        "id": row["id"],
                        "name": row["name"],
                        "length": len(row["text"]),
                        "is_asked": row["seq"] == centre["seq"],
                    }
                )
                continue
            row["is_asked"], row["pastes"] = row["seq"] == centre["seq"], []
            rows.append(row)
        pastes = [paste for row in rows for paste in row["pastes"]]
        resting = _resting(db, [row["uuid"] for row in rows] + wholes)
        for row in rows:
            row["labels"] = resting[row["uuid"]]
        keys = sorted({key for each in resting.values() for key in each})
        held = [
            (r[0], r[1])
            for r in db.execute(
                f"select id, kind from label where id in ({','.join('?' * len(keys))}) order by n", keys
            )
        ]
        for paste, whole in zip(pastes, wholes):  # apart from the labels on the pair's own messages, in writing's order
            paste["labels"] = [key for key, _ in held if key in resting[whole]]
        own = {key for row in rows for key in row["labels"]}
        pasted = {key for paste in pastes for key in paste["labels"]}
        return {
            "asked": said_id,
            "found": True,
            "paired": True,
            "named": name(db, centre["uuid"]),
            "voice": voices[at],
            "head": rows[: len(turns[at])],
            "answer": rows[len(turns[at]) :],
            "before": name(db, turns[at - 1][0][1]) if at else None,
            "after": name(db, answer[0][1]) if answer else None,
            "labels": [key for key, _ in held if key in own],
            "left": [key for key, kind in held if kind == "next" and key in own],
            "pasted_left": [key for key, kind in held if kind == "next" and key in pasted],
            "gaps": _gaps(folder, db, turns[at][0][0], last),
        }
    finally:
        db.close()


def _gaps(folder: Path, db: sqlite3.Connection, first: int, last: int) -> list[dict]:
    """The spans when the switch was off that stand among the messages from `first` to `last`, or
    right before or after them, each with the message it stands before (`before`, nothing after
    the newest): what was said then is not kept, and the place says only that something may
    have been. The messages are in the order of their times, and a span is put by its beginning."""
    found = []
    events = [(off.said_at(span[0]), dict(zip(("off", "on"), off.shown(span)))) for span in off.told(folder)[0]]
    events += [(at, {"kind": kind, "count": n}) for kind, n, at in _counts(folder) if at != "-"]
    for at, event in sorted(events, key=lambda pair: pair[0]):
        after = db.execute("select min(seq) from said where at > ?", (at,)).fetchone()[0]
        place = after if after is not None else db.execute("select coalesce(max(seq), 0) + 1 from said").fetchone()[0]
        if first <= place <= last + 1:
            found.append({"before": after, **event})
    return found


# --- the room -------------------------------------------------------------------------------------


def marked_at(folder: Path, key: str):
    """The recorded moment itself, before the end-of-second allowance for twins."""
    end = _marked_at(folder).get(key)
    return end - datetime.timedelta(seconds=1) if end else None


def left_by(db: sqlite3.Connection, session: str) -> set[str]:
    """The keys of the lines left at the door that rest on a message of one session's: its own, as far as the record
    can tell. A line rests on the message its anchor's row names, which a build writes there where one message
    holds the anchor's id, or where the record tells which of two it was marked on (see `_rested`). An id the
    record cannot tell apart names no message of any session's, and a line that rests on other sessions' messages
    alone is none of this one's."""
    return {
        row[0]
        for row in db.execute(
            "select a.label from anchor a join label l on l.id = a.label join said s on s.uuid = a.uuid "
            "where l.kind = 'next' and s.session = ?",
            (session,),
        )
    }


def nameable_message(folder: Path, db, row) -> bool:
    """An unshared id that may be offered without being asked for."""
    return (
        row["id"] not in set(flagged(folder)) | outlived(folder)
        and not secret(row["text"])
        and db.execute("select count(*) from said where id = ?", (row["id"],)).fetchone()[0] == 1
    )


def asked_last(folder: Path, db, session: str) -> sqlite3.Row | None:
    """The latest answered dialog of one session, where it may be offered without being asked for; else None. It is
    the newest the index holds of that session, by the order of their times. One that looks like it holds a key or a
    password, by its words or by the note of its id, is not offered, and nor is one whose id of eight characters a
    message or another answered dialog shares. No earlier one stands in for it: given as the latest, an earlier
    answer could be one the later took back.

    How long ago it was answered is not asked: the newest stays the latest at every cut of its session, however
    many lines were left at the door since, until that session answers a newer one or the person strikes it. So one
    answered long ago keeps crossing, as history and under its id, and `thread` shows when it was answered."""
    row = db.execute("select uuid, id, at, text from asked where session = ? order by n desc limit 1", (session,))
    row = row.fetchone()
    if row is None or row["id"] in set(flagged(folder)) | outlived(folder) or secret(row["text"]):
        return None
    shared = db.execute(
        "select (select count(*) from asked where id = ?) + (select count(*) from said where id = ?)",
        (row["id"], row["id"]),
    ).fetchone()[0]
    return row if shared == 1 else None


def ends(folder: Path, db, first: int, last: int) -> str:
    rows = db.execute("select id, text, uuid from said where seq in (?, ?) order by seq", (first, last)).fetchall()
    if not all(nameable_message(folder, db, row) for row in rows):
        return ""
    return ", " + " to ".join(f"`{clean(name(db, row['uuid']))}`" for row in rows)  # one message is named once


def said_after(folder: Path, db, left, by_count: bool = False) -> str:
    if left is None:
        return ""
    first = last = None
    count = 0
    for seq, stamp in db.execute("select seq, at from said where voice != 'pasted'"):
        at = off.moment(stamp)
        if at is not None and at > left:
            item = (at, seq)
            first = min(first, item) if first else item
            last = max(last, item) if last else item
            count += 1
    if not count:
        return ""
    span = "" if by_count else ends(folder, db, first[1], last[1])
    return f"Said after this line: {record.many(count, 'message')}{span}."


def said_in(db, session: str) -> list:
    """One session's own messages of either voice, the oldest first, as the index orders them. A paste is a row
    of its own, and none of them."""
    return db.execute(
        "select seq, uuid, id, voice, at, text from said where session = ? and voice != 'pasted' order by seq",
        (session,),
    ).fetchall()


def later(rows: list, left) -> list:
    """Those of `rows` said after a moment, each by the time its row bears. A row that bears none is none of them,
    and where the moment is not known, as of a line no mark through the door recorded, none is."""
    if left is None:
        return []
    return [row for row in rows if (at := off.moment(row["at"])) is not None and at > left]


def said_of(folder: Path, db, rows: list, opening: str, by_count: bool = False) -> str:
    """One sentence of how many messages `rows` are, after `opening`, with their two ends by id where both may be
    named (see `ends`), or, with `by_count`, how many alone. Nothing where there is none."""
    if not rows:
        return ""
    span = "" if by_count else ends(folder, db, rows[0]["seq"], rows[-1]["seq"])
    return f"{opening}: {record.many(len(rows), 'message')}{span}."


def unanswered(folder: Path, db, session: str) -> str:
    """The last message before this session began, only if its turn is still unanswered."""
    row = db.execute(
        "select uuid, id, text, voice, session from said where voice != 'pasted' and "
        "not (voice = ? and text in (?, ?)) and "
        "seq < coalesce((select min(seq) from said where session = ?), (select max(seq)+1 from said)) "
        "order by seq desc limit 1",
        (HIS, *transcript.INTERRUPTIONS, session),
    ).fetchone()
    if not row or not theirs(row["voice"]) or not nameable_message(folder, db, row):
        return ""
    last = db.execute(
        "select uuid from said where session = ? and voice != 'pasted' "
        "and not (voice = ? and text in (?, ?)) order by seq desc limit 1",
        (row["session"], HIS, *transcript.INTERRUPTIONS),
    ).fetchone()
    if last[0] != row["uuid"] or not record.nameable(row["uuid"]) or _resting(db, [row["uuid"]])[row["uuid"]]:
        return ""
    try:
        told = record.lines_in(within(folder, UNANSWERED))
    except FileNotFoundError:
        told = []
    except OSError:
        return ""
    return "" if row["uuid"] in told else record.ident(row["uuid"])


def unanswered_note(shown: str) -> str:
    return f"Said by the person and not answered: `{shown}`."


def look(folder: Path, newest: int = 8, model: str = "", session: str = "") -> dict:
    """The store in outline, with no word needed: its days, its kinds of label, the newest
    labels about the work, and the line left at the door.

    The standing lines about the person are given by id and number alone. An outline nobody
    asked a question of does not recite what was told in confidence. A stack over standing
    lines is as quiet as they are: how many stand beneath how many stacks is said, and what
    is misaligned or unresolved is named by its key. Of the work, the newest are those that
    are not cooled: a stack stands there for its lines. What the session declined is counted by
    its families, those that stand apart from those that are silenced, for `model` where it is known
    (see `_refusals`)."""
    db = _open(folder)
    one = lambda sql: db.execute(sql).fetchone()[0]  # noqa: E731
    out = {
        "days": [
            dict(r)
            for r in db.execute(
                "select min(case when voice != 'pasted' then seq end) as first, "
                "max(case when voice != 'pasted' then seq end) as last, substr(at, 1, 10) as day, "
                "sum(voice = 'his') as his, sum(voice = 'session') as session, "
                "sum(voice = 'pasted') as pasted from said group by day order by day"
            )
        ],
        "standing": [r[0] for r in db.execute("select id from label where kind = 'relation' order by n")],
        "work": [r[0] for r in db.execute("select id from label where kind = 'work' order by n")],
        "refusals": _refusals(db, model),
        "labels": one("select count(*) from label"),  # every label, the lines left at the door too, as `status` counts
        "newest": [
            dict(r)
            for r in db.execute(
                "select id, whose, text, state, parent, model from label where kind = 'work' and state != 'cooled' "
                "order by n desc limit ?",
                (newest,),
            )
        ],
        "left": None,
        "struck": len(struck(folder)),
        "states": _counted(db, model),
        "stacks": {
            "lines": one("select count(*) from label where kind = 'relation' and state = 'cooled'"),
            "stacks": one("select count(distinct parent) from label where kind = 'relation' and state = 'cooled'"),
        },
        "misaligned": [r[0] for r in db.execute("select id from label where state = 'misaligned' order by n")],
        "unresolved": [r[0] for r in db.execute("select id from label where state = 'unresolved' order by n")],
        "last": db.execute("select coalesce(max(at), '') from said").fetchone()[0],  # how far the archive is kept
        # when the switch was off, by the day each span began: a line in the days' place, and nothing of what was said
        "off": [
            {"day": off.said_at(span[0])[:10], "off": shown[0], "on": shown[1]}
            for span in off.told(folder)[0]
            for shown in [off.shown(span)]
        ],
        "flagged": _flagged(folder, db),  # for the person's own look alone: the door's server is not told it
        "lost": lost(folder),  # the record of when Crossings was off cannot be told: nothing is archived
    }
    passed: dict[tuple, int] = {}
    for kind, n, at in _counts(folder):
        key = (at[:10] if at != "-" else "", kind)
        passed[key] = passed.get(key, 0) + n
    out["passed"] = passed
    uuid = unanswered(folder, db, session)
    out["unanswered"] = name(db, uuid) if uuid else ""
    for day in out["days"]:
        day["ends"] = ends(folder, db, day.pop("first"), day.pop("last"))
    left = db.execute("select id, text from label where kind = 'next' order by n desc limit 1").fetchone()
    if left is not None:
        # and the work labels marked after it, in the order they were written (the index's `n`): a line
        # older than the work it speaks of is seen as one
        since = db.execute(
            "select id from label where kind = 'work' and n > (select n from label where id = ?) order by n",
            (left["id"],),
        ).fetchall()
        out["left"] = {**dict(left), "anchors": _anchors(db, left["id"]), "since": [r[0] for r in since]}
        out["after"] = said_after(folder, db, marked_at(folder, left["id"]))
        _show(db, out["left"])
    for label in out["newest"]:
        label["anchors"], label["beneath"] = _anchors(db, label["id"]), _beneath(db, label["id"])
        _show(db, label)
    db.close()
    return out


def _refusals(db: sqlite3.Connection, model: str = "") -> dict[str, list[str]]:
    """The families of refusals by the label that stands in each for `model` (see `_standing_for`): those that stand (a
    refusal or a judgment of it), and those that are silenced (a silencing), each in the order of writing. Where a
    family stands here and is at rest for another model alone, or the other way about, it is named apart as well: by
    the key that stands here among those at rest for another model alone (`rest`), and by the key that stands for
    another model among those that stand for it alone (`stand`), each only where there is one. A family that is
    another model's alone is neither standing nor silenced here: it is named by the key that stands in it for that
    model, among those that stand for it alone where that is a refusal (`stand`), and among those at rest for it
    alone where that is a silencing (`away`)."""
    found = sorted(_standing_for(_family_rows(db), model), key=lambda each: (each[0] or each[1])["n"])
    out = {
        name: [here["id"] for here, _, _ in found if here is not None and here["kind"] == kind]
        for name, kind in (("standing", "refused"), ("silenced", "silenced"))
    }
    rest, stand, away = [], [], []
    for here, index, _ in found:
        mine = here["kind"] if here is not None else None  # None: the family is another model's alone
        if (mine, index["kind"]) == ("refused", "silenced"):
            rest.append(here["id"])
        elif index["kind"] == "refused" and mine in ("silenced", None):
            stand.append(index["id"])
        elif (mine, index["kind"]) == (None, "silenced"):
            away.append(index["id"])
    return {**out, **{name: keys for name, keys in (("rest", rest), ("stand", stand), ("away", away)) if keys}}


def _family_rows(db: sqlite3.Connection) -> list[dict]:
    """The labels of the kinds of a refusal's run as the index holds them, in the order of writing, each with the keys
    of the lines its row names."""
    asked = "select n, id, kind, whose, state, model from label where kind in (?, ?) order by n"
    rows = [dict(r) for r in db.execute(asked, FAMILY)]
    for row in rows:
        row["beneath"] = _beneath(db, row["id"])
    return rows


def _standing_for(rows: list[dict], model: str) -> list[tuple[dict | None, dict, list[dict]]]:
    """Of each family of refusals among these labels, as the index holds them in the order of writing, each with the
    keys of the lines its row names: the label that stands in it for `model`, the newest sound one (carried or
    cooled) that is of no other model's layer (see `foreign`), as a frame for that model takes it; the one the index
    carries, the newest sound one of all; and the sound ones of no other model's layer. Where no model is known, the
    one the index carries stands here too. Where every sound one is of another model's layer, none stands here
    (None): the family is another model's alone, and a frame for this model carries nothing of it. A family with no
    sound label is not among them."""
    by_key = {row["id"]: row for row in rows}
    found = []
    for members in _members(families(rows)).values():
        sound = [by_key[key] for key in members if by_key[key]["state"] in ("carried", "cooled")]
        if sound:
            here = [row for row in sound if not foreign(row, model)]
            found.append((here[-1] if here else None, sound[-1], here))
    return found


def _as_for(rows: list[dict], model: str) -> None:
    """Give the labels of each family of refusals among these (the index's rows, the newest first) the states they
    have for `model` where its family stands otherwise than the index holds it (see `_standing_for`): the label that
    stands here carried, and the other sound ones of no other model's layer cooled beneath it; those of another
    model's layer as the index holds them. Where the family stands here and is at rest for another model alone, or
    the other way about, the label that stands here names the one that stands for that model (`elsewhere`). Where
    the family is another model's alone, every label of it is as the index holds it, and the one that stands for that
    model says so (`alone`)."""
    for here, index, counted in _standing_for(rows[::-1], model):
        if here is None:
            index["alone"] = True
            continue
        if here is index:
            continue
        here.update(state="carried", parent=None, elsewhere=index["id"] if here["kind"] != index["kind"] else "")
        for row in counted:
            if row is not here:
                row.update(state="cooled", parent=here["id"])


def refusals(folder: Path, model: str = "") -> dict[str, list[str]]:
    """What `status` says of the refusals, as `look` gives them, for `model`: see `_refusals`."""
    db = _open(folder)
    try:
        return _refusals(db, model)
    finally:
        db.close()


def listed(
    folder: Path, kind: str | None = None, day: str | None = None, ids: tuple = (), limit: int = 40, model: str = ""
) -> dict:
    """The labels themselves, in request order by id, newest first by kind or day.

    A label's day is the day of the newest message it rests on; a stack's is also the day of
    its own page, so that a stack that rests on labels alone is found by a day. With no kind named, the
    standing lines about the person are counted and not shown: they are listed when asked
    for by their kind or by id.

    Each label comes with its state, the stack it stands beneath (`parent`), the keys of
    the lines its own row names (`beneath`) and the model that wrote it, or nothing (`model`).
    A stack named by id is given with every line beneath it, right under it and one `depth`
    further in; a line named beside its stack is given once, there. A refusal named by id is
    given with its family (see `families`). By kind or by day each label is a row of its own; the
    kind refused holds the silencings of refusals too. The labels of a family of refusals are given
    with the states they have for `model`, where it is known (see `_as_for`)."""
    db = _open(folder)
    rows = [
        dict(r)
        for r in db.execute(
            "select l.id, l.kind, l.whose, l.text, l.state, l.parent, l.model, l.page, "
            "(select max(substr(s.at, 1, 10)) from anchor a "
            "join said s on s.uuid = a.uuid where a.label = l.id) as day from label l order by l.n desc"
        )
    ]
    # Read each table once, and name a shared anchor just once across all the labels on it.
    anchors: dict[str, list] = {}
    beneath: dict[str, list] = {}
    for key, said, whole, gone in db.execute("select label, said, uuid, gone from anchor order by rowid"):
        anchors.setdefault(key, []).append((said, whole, gone))
    for key, line in db.execute("select stack, line from beneath order by rowid"):
        beneath.setdefault(key, []).append(line)
    cache: dict = {}
    for row in rows:
        held = anchors.get(row["id"], [])
        row["anchors"] = [a for a, _, _ in held]
        row["beneath"] = beneath.get(row["id"], [])
        shown = _shown(db, held, cache)
        if shown:
            row["shown"] = shown
    db.close()
    _as_for(rows, model)
    wanted = dict.fromkeys(i.upper() for i in ids)
    if wanted:
        by_key = {r["id"]: r for r in rows}

        def under(stack: dict, depth: int) -> list[dict]:
            found = []
            for key in stack["beneath"]:
                line = by_key.get(key)
                if line is not None and line["parent"] == stack["id"]:  # gone, or beneath another, is not given here
                    found += [{**line, "depth": depth}] + under(line, depth + 1)
            return found

        # A refusal named by its key, or a silencing, is given with its family, once: the first refusal, then each
        # judgment and silencing of it in the order of writing, one `depth` further in, each with its kind (`run`).
        first = families(rows[::-1])
        family = _members(first)
        beneath = {r["id"]: under(r, 1) for r in rows if r["id"] in wanted and r["id"] not in first}
        below = {line["id"] for lines in beneath.values() for line in lines}
        groups = {key: [{**by_key[key], "depth": 0}, *lines] for key, lines in beneath.items() if key not in below}
        for root in {first[key] for key in wanted if key in first}:
            groups[root] = [{**by_key[k], "depth": int(k != root), "run": True} for k in family[root]]
        # A stack or a family stands where its first requested member stood.
        group_of = {row["id"]: key for key, group in groups.items() for row in group}
        asked: dict[str, list[str]] = {}
        for key in wanted:
            asked.setdefault(group_of.get(key, key), []).append(clean(key))
        named = [(keys, groups.get(key, [])) for key, keys in asked.items()]
        return {
            "groups": named,
            "labels": [line for _, group in named for line in group],
            "quiet": [],
            "more": 0,
            "missing": [clean(key) for key in wanted if key not in by_key],
        }
    else:
        shown = [
            r
            for r in rows
            if (r["kind"] in (FAMILY if kind == "refused" else (kind,)) if kind else r["kind"] != "relation")
            and (not day or r["day"] == day or (r["beneath"] and r["page"] == f"{day}.md"))
        ]
        quiet = [] if kind else [r["id"] for r in rows if r["kind"] == "relation"][::-1]
    return {
        "labels": shown[:limit],
        "more": max(0, len(shown) - limit),
        "quiet": quiet,
        "missing": [],
    }


# --- writing ---------------------------------------------------------------------------------------


def settled(kind: str, whose: str) -> str:
    """Whose a label of this kind is written as: a refusal (a first one or a judgment of it) is by its nature the
    session's own (OWN), whatever is given; a label of any other kind, a silencing too, is as given, the person's side
    in the word a home keeps for it (see `kept_as`)."""
    return OWN if kind == "refused" else kept_as(whose)


def mark(
    folder: Path,
    kind: str,
    whose: str,
    text: str,
    anchors: list[str],
    day: str | None = None,
    model: str = "",
    facing: str = "",
    persons: bool = True,
) -> dict:
    """Write a label with its anchors into the day's plain page. A label whose anchor the archive
    does not hold is refused: a label that rests on nothing is not to be believed.

    An anchor may be another label's key. The label is then a stack, and those labels the lines
    beneath it: they stay in their pages, whole, and the stack is carried in their place. A
    stack holds lines of its own kind, each beneath one stack alone, and stacks go two deep and
    no deeper; a line left at the door is neither a stack nor beneath one. Each is refused in
    a sentence, and nothing is written.

    A refusal (kind `refused`) rests on the message that asked. One that also names an earlier
    refusal's key is a judgment of it: its row names the first refusal of that one's family,
    whichever of the family was named, and none of the rules of a stack is asked of it; one
    that names refusals of two families is refused. A silencing (kind `silenced`) is a member of
    the family it names in the same way, and names exactly one; where it is the newest sound
    member, the family is silenced and crosses no more. A judgment or a silencing that names no
    message is refused: each rests on the message where its reason was said. A refusal is
    written as the session's, whatever `whose` is given (see `settled`); a silencing keeps it.

    A line beneath a misaligned stack is free to be stacked again. Such a stack no longer
    stands for its lines and is to be written again: the stack marked over any of them takes
    its place, and the old one is struck in the same act, as `strike` would strike it.
    `replaced` names it. Lines of it that the new stack did not take are carried again. That is
    all a mark ever strikes: a stack, never a message. Where the mark is not the person's own
    (`persons` false: a session's, through the door's server or a shell), a misaligned stack
    whose `whose` is the person's (see `theirs`) is not taken over, and the mark is refused.

    `model` is the model that wrote the label, where whoever marks it knows (see `spoke`): it is
    kept beside the pages, in `models.txt`, and the row itself is written as it always was.

    An id of eight characters that two messages share is refused as an anchor, in a sentence that
    names both messages as thread does: a label resting on it could rest on either.

    `facing` is the model that marks now, where that is known. A stack is then scoped to its own
    layer: it is refused where any line it would stand over, at any depth, or a misaligned stack
    it would take the place of, is of another model's layer (see `foreign`). The person's lines,
    its own and those of no known model it may stand over. Where `facing` is not known, nothing
    of this is asked."""
    text = plain(text)
    whose = settled(kind, whose)
    # A character that is no text (a lone surrogate, as a shell's bytes or a call's escapes can give one)
    # cannot be written into a page: refused before anything is written, as every refusal is. A model's
    # name of that kind is no name, and the label is kept as one whose model is not known.
    if not _is_text(text) or not all(_is_text(a) for a in anchors):
        return {"written": False, "why": UNTEXT}
    model = model if _is_text(model) else ""
    given = list(dict.fromkeys(a.strip().strip("`") for a in anchors if a.strip()))
    lines = list(dict.fromkeys(a.upper() for a in given if KEY.fullmatch(a.upper())))
    anchors = [a for a in given if not KEY.fullmatch(a.upper())]
    if not text or not given:
        return {"written": False, "why": "a label needs a sentence and at least one anchor"}
    if len(text) > LONGEST:
        return {
            "written": False,
            "why": f"a label is a sentence or two, and this one is longer than {LONGEST:,} characters",
        }
    day = record.ident(day or datetime.date.today().isoformat())  # the page's name
    letter = LETTER.get(kind, "W")
    if not folder.is_dir():  # a home not made yet holds nothing to rest on: refused as it stands, and none is made
        return {"written": False, "why": _unmarked(folder, letter, lines, anchors, facing, persons)[0]}
    # Decided with the lock held, from the index opened under it: two marks at once over one line
    # would otherwise both find it beneath no stack, and both stand over it.
    held = _locked(folder)  # one mark, strike, archive or layering at a time: two marks at once take two keys
    if held is None:
        return {"written": False, "why": BUSY.format("marked")}
    try:
        # A mark over other labels decides from their states whether a stack is to be struck, and a strike
        # stays: an index that no longer stands for the pages (a row written by hand since it was made) is
        # made whole first, so that it decides from what the pages hold.
        if lines and not _stands(folder):
            _built(folder)
        why, beneath = _unmarked(folder, letter, lines, anchors, facing, persons)
        if why:
            return {"written": False, "why": why}
        # the lines as the row names them: those asked for, or, for a refusal judged again, its first refusal
        return _marked(folder, letter, whose, text, list(beneath), anchors, beneath, day, model)
    finally:
        _unlocked(folder, held)


def _unmarked(
    folder: Path, letter: str, lines: list[str], anchors: list[str], facing: str, persons: bool
) -> tuple[str, dict]:
    """Why `mark` refuses, or nothing; and each label named as a line beneath, as the store holds
    it, or, for a refusal judged again, the first refusal of its family. The caller holds the
    home's lock, where there is a home."""
    db = _open(folder)
    missing, shared, resolved = [], {}, []
    for anchor in anchors:
        twins, row = _named_row(db, anchor)
        if twins:
            shared[anchor] = twins
        elif row is None:
            missing.append(anchor)
        else:
            # Pin a longer beginning to the whole message, even if a third twin arrives.
            ordinary = anchor == row["id"] and re.fullmatch(r"[0-9a-f]{8}(?:\+\d+)?", anchor)
            resolved.append(anchor if ordinary else "=" + row["uuid"])
    anchors[:] = dict.fromkeys(resolved)
    beneath = {
        key: db.execute(
            "select l.kind, l.text, l.parent, "
            "(select p.state from label p where p.id = l.parent) as above, "
            "(select p.whose from label p where p.id = l.parent) as owner "
            "from label l where l.id = ?",
            (key,),
        ).fetchone()
        for key in lines
    }
    deep = [
        key
        for key in lines
        if db.execute("select 1 from beneath b join beneath c on c.stack = b.line where b.stack = ?", (key,)).fetchone()
    ]
    # A refusal judged again: each refusal named, by the first refusal of its family (see `families`). The judgment
    # rests on that first one, so that a family never gets deeper; it stands over nothing and takes no place, so
    # no rule of a stack's (its depth, its layer, whose it is) is asked of it.
    refused = letter in ("X", "S")  # a refusal or a silencing: a member of a refusal's family
    first = (
        families(
            [
                {"id": r[0], "kind": r[1], "beneath": _beneath(db, r[0])}
                for r in db.execute("select id, kind from label where kind in ('refused', 'silenced') order by n")
            ]
        )
        if refused
        else {}
    )
    # A first refusal no longer there is named as its family's rows name it, by the mark they give its sentence.
    judged = {
        first[key]: {
            "kind": "refused",
            "was": next(
                (digest(r[0]) for r in db.execute("select text from label where id = ?", (first[key],))),
                None,
            )
            or db.execute("select digest from beneath where line = ? limit 1", (first[key],)).fetchone()[0],
            "parent": None,
        }
        for key in lines
        if key in first
    }

    # Whose layer each line it would stand over is in, and each stack above them: by the parents a
    # build made, so that what is read is what the frame and the lists read.
    def layer(key: str) -> dict:
        found = db.execute("select whose, model from label where id = ?", (key,)).fetchone()
        return {"id": key, "whose": found["whose"], "model": found["model"], "beneath": _beneath(db, key)}

    over: list[dict] = []
    todo = [key for key in lines if beneath[key] is not None] if facing and not refused else []
    while todo:  # the lines, and every line beneath them: stacks go two deep, and a line stands beneath one
        over.append(layer(todo.pop(0)))
        todo += [r[0] for r in db.execute("select id from label where parent = ? order by n", (over[-1]["id"],))]
    above = [
        layer(key)
        for key in dict.fromkeys(
            beneath[k]["parent"] for k in lines if facing and not refused and beneath[k] and beneath[k]["parent"]
        )
    ]
    db.close()
    if missing:
        return "no such message in the archive: " + ", ".join(missing), beneath
    if shared:
        a, whole = next(iter(shared.items()))
        named_ = [f"`{each}`" for each in whole]
        return (
            f"{'two' if len(whole) == 2 else len(whole)} messages share the id `{a}`; "
            f"rest the label on one of them, {', '.join(named_[:-1])} or {named_[-1]}"
        ), beneath
    # Every move on a refusal rests on a message: where the reason for it was said.
    if refused and lines and not anchors:
        move = "A judgment" if letter == "X" else "A silencing"
        return f"{move} of a refusal rests on the message where its reason was said: name that message too.", beneath
    why = _unstackable(KINDS[letter], beneath, deep, first) or _scoped(over, above, facing)
    if refused:
        return why, judged
    owned = (  # the misaligned stacks of the person's it would take the place of
        []
        if persons
        else list(
            dict.fromkeys(
                line["parent"]
                for line in beneath.values()
                if line is not None and line["parent"] and theirs(line["owner"])
            )
        )
    )
    return why or (
        f"{owned[0]} is a stack of the person's, and only the person writes it again" if owned else ""
    ), beneath


UNTEXT = "a label's sentence and its anchors are to be text, and this holds a character that is none"
LONGEST = 4000  # characters of a label's sentence, at most: a frame has room for the line left at the door
# characters of a label's sentence shown to the person under the turn (crossing/hook.py), and the point from which the
# door's answer says so (crossing/door.py)
SHOWN = 160
BUSY = "another act was writing this home, so nothing was {}: try again in a moment"


def _marked(
    folder: Path,
    letter: str,
    whose: str,
    text: str,
    lines: list[str],
    anchors: list[str],
    beneath: dict,
    day: str,
    model: str,
) -> dict:
    """`mark`, from the choice of its key on, with the home's lock held. The key is the next of its
    letter after every key the pages hold, and every key struck: a row written by hand since the
    index was made has its key already, and a struck key is never given again."""
    taken = [int(label["id"][1:]) for label in labels(folder) if label["id"][0] == letter]
    taken += [int(k[1:]) for k in struck(folder) if re.fullmatch(letter + r"\d+", k)]
    key = f"{letter}{max(taken, default=0) + 1}"
    page = within(folder, "labels", f"{day}.md")
    before = _sources(folder)  # how the plain files a build reads stood before this mark: see `_label_added`
    page.parent.mkdir(parents=True, exist_ok=True)
    if not page.exists():
        page.write_text(
            f"# Labels marked on {day}\n\nEach row is a sentence or two about a stretch of the record and "
            "the ids it rests on: messages, or other labels, each with a mark of its sentence as it stood. "
            "Strike any row; the store follows at its next build.\n\n"
            "| # | Label | Whose | Anchors |\n| --- | --- | --- | --- |\n",
            encoding="utf-8",
        )
    cell = []
    for line in lines:
        was = beneath[line]["was"] if letter in "XS" else digest(beneath[line]["text"])
        cell.append(f"`{line}@{was}`" if was else f"`{line}`")
    cell += [f"`{a}`" for a in anchors]
    record.add(
        page, f"| {key} | {text} | {whose} | {', '.join(cell)} |\n"
    )  # a last row with no line feed is ended first
    if model:
        _signed(folder, key, text, model)
    _known(folder, [f"{key}@{digest(text)}"])  # marked through the door: no build takes it for one that arrived
    _receipted(folder, labels=[f"{key}@{digest(text)}"])  # and so kept outside every project, where a pull cannot
    # The new row is written first: were the act cut short here, both stacks would stand in the
    # pages and nothing would be lost. Only a misaligned stack gets this far (see _unstackable).
    replaced = list(dict.fromkeys(beneath[line]["parent"] for line in lines if beneath[line]["parent"]))
    for old in replaced:
        _struck_out(folder, old, f"written again as {key}")
    if replaced or not _label_added(folder, before, key):
        build(folder)
    return {
        "written": True,
        "id": key,
        "page": str(page),
        "anchors": [a.removeprefix("=") for a in anchors],
        "beneath": lines,
        "replaced": replaced,
        "model": model,
    }


def _unstackable(kind: str, beneath: dict, deep: list[str], first: dict | None = None) -> str:
    """The sentence that refuses a stack, or none: `beneath` is each label named as a line, by
    its key, as the store holds it (nothing where it holds none) with the state of the stack
    above it (`above`), and `deep` those of them that stand over stacks already.

    A line beneath a misaligned stack is not refused: the new stack takes that stack's place.
    A stack that is unresolved has lost a message and none of its lines, so it is still the
    stack above them.

    A refusal that names refusals judges them again, and a silencing puts them to rest; neither is
    a stack: each is refused only where it names a label of another kind, refusals of two
    families (`first`, see `families`) or a key of no refusal's family, and a silencing also where
    it names no refusal."""
    gone = [key for key, line in beneath.items() if line is None]
    if gone:
        return "no such label: " + ", ".join(gone)
    if beneath and kind == "next":
        return "a line left at the door rests on messages alone, never on labels"
    if kind == "silenced" and not beneath:
        return "a silencing rests on the key of the refusal it puts to rest: name that key too"
    run = kind in FAMILY
    other = [key for key, line in beneath.items() if line["kind"] not in (FAMILY if run else (kind,))]
    if other and run:
        move = "a refusal" if kind == "refused" else "a silencing"
        return f"{move} rests on messages and on refusals alone, and this names a label of another kind: " + ", ".join(
            other
        )
    if other:
        return "a stack holds labels of its own kind alone, and of another kind here: " + ", ".join(other)
    if run:
        named = list(dict.fromkeys(first[key] for key in beneath))
        if len(named) > 1:
            puts = "a judgment judges one alone" if kind == "refused" else "a silencing puts one alone to rest"
            return f"{named[0]} and {named[1]} are two refusals, and {puts}"
        stray = [key for key in named if key[:1] != "X"]  # a family is a refusal's: one of no refusal names none
        return f"{stray[0]} is of no refusal, so nothing rests on it as on one" if stray else ""
    for key, line in beneath.items():
        if line["parent"] and line["above"] != "misaligned":
            return f"{key} already stands beneath {line['parent']}, and a line stands beneath one stack alone"
        if line["parent"] in beneath:
            return (
                f"{line['parent']} is misaligned and this stack would take its place, "
                "so it cannot also stand beneath it"
            )
    if deep:
        return f"{deep[0]} already stands over stacks, and stacking goes no deeper than that"
    return ""


def _scoped(over: list[dict], above: list[dict], facing: str) -> str:
    """The sentence that refuses a stack for the layer it would reach into, or none: `over` is
    every line it would stand over, at any depth, and `above` each misaligned stack it would take
    the place of. Reframing is a model's own to do: it stands over the person's lines, its own and
    those of no known model, and writes again only a stack of its own."""
    for line in over:
        if foreign(line, facing):
            return (
                f"{line['id']} was written by another model, {line['model']}, and a stack stands over the person's "
                "lines, its own model's and those of no known model alone"
            )
    for stack in above:
        if foreign(stack, facing):
            return (
                f"{stack['id']} is a stack of another model's, {stack['model']}, "
                "and is written again by that model alone"
            )
    return ""


def stamp(at) -> str:
    return at.strftime(" at %Y-%m-%d %H:%M UTC") if at else ""


def pull_time() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def reached(folder: Path, verb: str, ids: list[str]) -> str:
    """One plain line for a pull through the door: when, by which verb, which ids. Nothing of
    what was said is in it. It is what cooling will need: what keeps being pulled stays near."""
    folder.mkdir(parents=True, exist_ok=True)
    now = pull_time()
    record.add(within(folder, "reached.jsonl"), json.dumps({"at": now, "verb": verb, "ids": ids}) + "\n")
    return stamp(off.moment(now))


def strike(folder: Path, token: str, why: str = "") -> dict:
    """Remove a message, a label or a whole session (`session:<id>`) for good: from the archive,
    from its label page, from the hand-over's words, from the log of what was pulled, from the
    notes of what looked like a key, and from the database; a whole
    session also from the small files that name sessions (welcomed, told, there) and from the
    markers of its transcripts. What
    names it stays in struck.txt so that a transcript which still holds the message cannot bring it
    back: a label's key or a session as it was given, and a message by its whole id, as
    `<whole id>  # of <what was given>`, so that a later message whose first eight characters are the
    same is kept; a whole session's strike also keeps there the whole id of every message it took, so
    that a transcript of any other name that repeats them (a fork, a resume) brings none of them back.
    A line of eight characters an earlier make wrote keeps hiding every message that begins so.
    An id that is no name (record.ident) is refused, and nothing is written. An id of eight
    characters that two messages share strikes neither: the answer names both whole ids, and
    either is struck by its own. What the other of two such messages has, its flag and the pulls
    that name it, stays. One strike at a time is made in a home, under the archive's lock (see
    `_locked`); one that cannot have it within WAIT seconds strikes nothing, and says so.

    What a strike cannot reach: the harness's own transcript, an earlier second copy or a backup,
    and the history of a repository that holds the home (see REACH)."""
    token = token.strip().strip("`")
    if not token:
        return {"struck": False, "why": "nothing named"}
    if not folder.is_dir():  # a home not made yet holds nothing to strike, and is not made by striking
        return {"struck": False, "why": "nothing is kept there yet"}
    if re.fullmatch(r"[0-9a-f]{8}\+\d+", token):
        if not matches(folder, token[:8]):
            return {
                "struck": False,
                "matched": False,
                "why": f"nothing in this home is named {token}, so nothing was struck",
            }
        return {"struck": False, "why": f"a pasted text is struck with the message it came in: strike {token[:8]}"}
    record.ident(token[len("session:") :] if token.lower().startswith("session:") else token)  # one line of struck.txt
    token = kept_form(token)
    if not matches(folder, token):
        return {
            "struck": False,
            "matched": False,
            "why": f"nothing in this home is named {token}, so nothing was struck",
        }
    gone = struck(folder)
    message = not token.startswith("session:") and not KEY.fullmatch(token)
    held_now = _archived(folder) + dialogs(folder)[0]  # an answered dialog is struck by its id as a message is
    named = {row["uuid"] for row in held_now if message and not _is_struck(row, gone)}
    twins = (
        [token]
        if token in named  # a whole id names its own message, also where it begins another's
        else sorted(whole for whole in named if whole[:8] == token)
        if len(token) == 8
        else []
    )
    if len(twins) > 1:
        named_ = ", ".join(twins[:-1]) + " and " + twins[-1]
        return {
            "struck": False,
            "twins": twins,
            "why": f"{token} names {'two' if len(twins) == 2 else len(twins)} messages, "
            f"{named_}, so nothing was struck: strike the one you mean by its whole id",
        }
    held = _locked(folder)
    if held is None:
        return {"struck": False, "why": BUSY.format("struck")}
    try:
        db = _open(folder)  # what each label rested on before the strike: see `_resting_on`
        try:
            rested = {(r[0], r[1]): r[2] for r in db.execute("select label, said, uuid from anchor")}
        finally:
            db.close()
        # A message is noted by its whole id, so that a later one that shares its eight characters is kept.
        out = _struck_out(folder, twins[0], why, typed=token) if twins else _struck_out(folder, token, why)
        build(folder)
        # the build has brought the strike history up to date, or found why not; asked here where it made none
        behind = _strikes_behind.get(spelled(folder)) or strikes_kept(folder)
    finally:
        _unlocked(folder, held)
    taken, wholes = out.pop("ids"), set(out.pop("wholes"))
    resting = [
        label["id"] for label in labels(folder) if _resting_on(label, rested, taken, wholes)
    ]  # left as they are, and named
    return {"struck": True, "token": token, **out, "resting": resting, **({"behind": behind} if behind[0] else {})}


def _resting_on(label: dict, rested: dict, taken: set[str], wholes: set[str]) -> bool:
    """Whether a label rests on a message a strike took, by what the index found each of its anchors to rest on before
    the strike (`rested`): on one of the whole ids taken (`wholes`), or on none of two that share an id of eight
    characters taken (`taken`), one of which may be it. An anchor the index did not hold (a row written by hand since
    it was made) is taken by its eight characters alone."""
    for anchor in label["anchors"]:
        eight = anchor.split("+")[0]
        if (label["id"], anchor) not in rested:
            if eight in taken:
                return True
        else:
            on = rested[label["id"], anchor]
            if (on is not None and on.split("+")[0] in wholes) or (on == "" and eight in taken):
                return True
    return False


def kept_form(token: str) -> str:
    """A token to strike, in the form the home keeps what it names: a session by the first eight
    characters of its id, as the archive names it (the full id the harness gives is cut to
    them), and a label's key in capitals."""
    token = token.strip().strip("`")
    if token.lower().startswith("session:"):
        return "session:" + token[len("session:") :].strip()[:8]
    return token.upper() if KEY.fullmatch(token.upper()) else token


def matches(folder: Path, token: str) -> bool:
    """Whether anything the home keeps is named by this token: a message of the archive or an
    answered dialog (by its id or its whole id), a session of it, or a label; or, for a session, a
    line of the small files that name sessions, a marker of its transcripts, or any hand-over words
    page, which may give a message of that session the archive does not hold yet (see `_cleared`)."""
    gone = {token}
    if any(_is_struck(row, gone) for row in _archived(folder) + dialogs(folder)[0]):
        return True
    if any(label["id"] == token for label in labels(folder)):
        return True
    if not token.startswith("session:"):
        return False
    if any(within(folder).glob("*.words.md")):
        return True
    session = token[len("session:") :]
    if within(folder, "said", f"{record.ident(session)}.counts").is_file():
        return True
    for name in BY_SESSION + (MARKERS,):
        try:
            lines = lines_of(within(folder, name).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        test = _marker_of if name == MARKERS else _of_session
        if any(test(line, session) for line in lines):
            return True
    return False


REACH = (
    "A strike cannot reach the harness's own transcript, an earlier second copy or a backup, or the history of a "
    "repository that holds this home."
)
# The small files of a home that name a session at the head of a line, by its id.
BY_SESSION = ("welcomed.txt", "told.txt", "there.txt")
# A line of a hand-over's words page that gives a message (see crossing/handover.py), and the one
# that names what a transcript did not hold.
WORDS = re.compile(r"^- `([0-9a-f]{8})`, the (?:person|session): ")
MISSING = "Named by a label and not in this transcript: "


def worded(folder: Path, ids: set[str]) -> dict[str, str]:
    """For each of these ids of eight characters, the line a words page gives for it, made from
    what the home's own archive holds under it and from nothing else: its voice, and its words on
    one line, a paste left as the note of its size, cut to a words page's own bound
    (handover.MOST). An id the archive does not hold gives nothing, nor does one two messages
    share, one struck, or one the home keeps out (see `kept_out_ids`). The plain pages alone are
    read: nothing is written, and no index is made."""
    gone, out = struck(folder), kept_out_ids(folder)
    held: dict[str, dict[str, dict]] = {}
    try:
        rows = _archived(folder)
    except OSError:  # an archive that cannot be read holds nothing to give
        return {}
    for row in rows:
        if row["id"] in ids and row["id"] not in out and not _is_struck(row, gone):
            held.setdefault(row["id"], {})[row["uuid"]] = row
    found = {}
    for name, by_uuid in held.items():
        if len(by_uuid) != 1:
            continue  # an id two messages share is no one message: neither is given
        row = _voices(next(iter(by_uuid.values())))[0]
        text = one_line(row["text"])
        if len(text) > SAID_MOST:
            text = text[:SAID_MOST].rstrip() + " […]"
        found[name] = f"- `{name}`, {'the person' if theirs(row['voice']) else 'the session'}: {text}"
    return found


def _rewritten(folder: Path, name: str, gone) -> bool:
    """A small plain file of the home with the lines `gone` names taken out, written whole beside
    itself and put in its place; nothing where it is not there. Gives whether a line went."""
    path = within(folder, name)
    if not path.is_file():
        return False
    lines = record.ended(path.read_text(encoding="utf-8", errors="surrogateescape"))
    kept = [line for line in lines if not gone(line)]
    if len(kept) == len(lines):
        return False
    fresh = within(folder, name + ".new")
    fresh.write_text("".join(kept), encoding="utf-8", errors="surrogateescape")
    os.replace(fresh, path)
    return True


def _of_session(line: str, session: str) -> bool:
    """Whether a line of welcomed, told or there names this session first: by its id, or by the
    archive's name for it, the id's first eight characters."""
    head = (line.split() or [""])[0]
    return head == session or head[:8] == session


def _marker_of(line: str, session: str) -> bool:
    """Whether a line of markers.jsonl is the marker of a transcript of this session, as the archive
    names a session by its transcript."""
    try:
        mark = json.loads(line)
    except ValueError:
        return False
    return (
        isinstance(mark, dict)
        and isinstance(mark.get("path"), str)
        and Path(mark["path"].split("#")[0]).stem[:8] == session
    )


def _unworded(folder: Path, ids: set[str]) -> tuple[list[str], list[str]]:
    """Take these messages out of every hand-over words page of the home (`*.words.md`): the
    pages mended line by line, and those that could not be and went whole.

    A page as crossing/handover.py writes it gives each message on a line of its own, and after
    them, at most, the line that names what was missing. A page with any other line after its
    first message (a message whose words ran over more than one line, or a page edited by hand)
    cannot be mended line by line, nor can one that still names a struck id once mended: that
    page goes whole, as the next hand-over makes it again from the record."""
    mended, dropped = [], []
    for page in sorted(within(folder).glob("*.words.md")):
        page = within(folder, page.name)
        lines = lines_of(page.read_text(encoding="utf-8", errors="surrogateescape"))
        if not any(each in line for line in lines for each in ids):
            continue
        first = next((n for n, line in enumerate(lines) if WORDS.match(line)), len(lines))
        sound = all(WORDS.match(line) or not line.strip() or line.startswith(MISSING) for line in lines[first:])
        out = []
        for line in lines:
            found = WORDS.match(line)
            if found and found.group(1) in ids:
                continue
            if line.startswith(MISSING):
                left = [each for each in re.findall(r"`([^`]+)`", line) if each not in ids]
                line = MISSING + ", ".join(f"`{each}`" for each in left) + "." if left else ""
            out.append(line)
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).rstrip("\n") + "\n"
        if sound and not any(each in text for each in ids):
            _replaced(folder, page, text)
            mended.append(page.name)
        else:
            page.unlink()
            dropped.append(page.name)
    return mended, dropped


def _struck_out(folder: Path, token: str, why: str = "", typed: str = "") -> dict:
    """Note a token among the struck and take what it names out of every plain file, a message or an
    answered dialog alike: how many lines left the archive, the files of answered dialogs and the
    label pages (`removed`), and the hand-over words pages mended
    (`mended`) and gone whole (`dropped`), or, for a whole session, every one of them gone whole
    (`cleared`); with the ids of eight characters of the messages it took (`ids`) and their whole
    ids (`wholes`). The database is not built here: whoever strikes builds it once, when the plain
    files stand as they are to stand. A message's whole id is noted with what was given for it
    (`typed`) after it: `<whole id>  # of <what was given>`.

    What another message still holds stays: a note that a message looks like it holds a key, by
    an id of eight characters, goes only where no message of the person's still held under it
    looks so; and a pull's id goes where it names a message struck and none still held.

    A line of the archive that is no message is left as it is, as a build passes over it: a
    strike that stopped there would have noted the token and left the words in the archive. A
    line that holds a byte that is no text is read for what it names all the same, and taken out
    where it is struck; one that is kept is written back as it was. Every file this rewrites is
    written whole beside itself and then put in its place (see `_replaced`): the caller holds the
    home's lock."""
    said_why = (f"  # of {typed}" + (f": {why}" if why else "")) if typed else (f"  # {why}" if why else "")
    previous = max(_strike_count(folder), len(_strike_lines(folder)))
    record.add(within(folder, "struck.txt"), token + said_why + "\n")
    gone, removed, ids, wholes = struck(folder), 0, {token, typed} - {""}, []
    eights: set[str] = set()  # the ids of eight characters of the messages taken
    left: list[dict] = []  # the messages the archive still holds

    asked_left: list[dict] = []  # the answered dialogs the home still holds

    def message(line: str, known) -> dict | None:
        """The message on this line of the archive, or the answered dialog on this line of a file of them (`known`:
        which of the two a line is read as); nothing for a line that is none."""
        try:
            row = json.loads(line)
        except ValueError:
            return None
        return row if known(row) else None

    for page, known, still in [(page, _said, left) for page in said_pages(folder)] + [
        (page, _asked, asked_left) for page in asked_pages(folder)
    ]:
        lines = lines_of(_text(page))
        rows = [message(line, known) for line in lines]
        taken = [row if row is not None and _is_struck(row, gone) else None for row in rows]
        still += [row for row, was in zip(rows, taken) if row is not None and was is None]
        if any(taken):
            removed += sum(1 for was in taken if was)
            eights |= {was["id"] for was in taken if was}
            wholes += [was["uuid"] for was in taken if was]
            _replaced(folder, page, "".join(line + "\n" for line, was in zip(lines, taken) if not was))
    held = {row["uuid"] for row in left + asked_left}

    def begins(begun: str, among) -> bool:
        return any(whole == begun or (len(begun) >= 8 and whole.startswith(begun)) for whole in among)

    def pulled_of(each: str) -> bool:
        """Whether a pull's id names what was struck: what was given, or a beginning of a message's whole id taken,
        eight characters at the least, that no message still held begins with."""
        begun = each.split("+")[0]
        return begun in ids or (begins(begun, wholes) and not begins(begun, held))

    counted = previous + 1
    if token.startswith("session:") and wholes:  # by each whole id: a transcript of another name brings none back
        messages = [uuid for uuid in dict.fromkeys(wholes) if record.nameable(uuid)]
        record.add(within(folder, "struck.txt"), "".join(f"{uuid}  # of {token}\n" for uuid in messages))
        counted += len(messages)
    _receipted(folder, strikes=counted)
    for page in pages(folder):
        lines = record.ended(_text(page))
        kept = [line for line in lines if not ((m := ROW.match(line.rstrip("\n"))) and m.group(1) in gone)]
        if len(kept) != len(lines):
            removed += len(lines) - len(kept)
            _replaced(folder, page, "".join(kept))
    signs = within(folder, MODELS)
    if signs.exists():  # a struck label's model goes with it, and is not counted as a line of its own
        lines = record.ended(_text(signs))
        kept = [line for line in lines if not ((m := SIGNED.match(line.split("#")[0].strip())) and m.group(1) in gone)]
        if len(kept) != len(lines):
            _replaced(folder, signs, "".join(kept))
    log = within(folder, "reached.jsonl")
    if log.exists():  # what was pulled is a record too: a struck id leaves it
        kept = []
        for line in lines_of(_text(log)):
            pull = _pull(line) if _whole(line) else None
            if pull is None:  # a line that is no pull is left as it is, unless it names what was struck
                kept += [line + "\n"] if line.strip() and not any(i in line for i in ids | eights | set(wholes)) else []
                continue
            pull = {**pull, "ids": [i for i in pull["ids"] if not pulled_of(i)]}
            kept += [json.dumps(pull) + "\n"] if pull["ids"] else []
        _replaced(folder, log, "".join(kept))
    # The ids of the messages struck, as a page of words or a note names them: eight characters.
    said = {each for each in eights if re.fullmatch(r"[0-9a-f]{8}", each)}
    keyed = {row["id"] for row in left if theirs(row["voice"]) and secret(row["text"])}  # still noted, of another
    keyed |= {row["id"] for row in asked_left if secret(exchanged(row))}
    _rewritten(folder, FLAGGED, lambda line: line.strip() in said and line.strip() not in keyed)
    exact = set(wholes) | ({token} if not token.startswith("session:") else set())
    _rewritten(folder, UNHELD, lambda line: line.strip() in exact)
    _rewritten(folder, UNANSWERED, lambda line: line.strip() in exact)
    if token.startswith("session:"):  # a whole session: the lines that name it, and how far its transcripts were read
        session = token[len("session:") :]
        within(folder, "said", f"{record.ident(session)}.counts").unlink(missing_ok=True)
        for name in BY_SESSION:
            _rewritten(folder, name, lambda line: _of_session(line, session))
        _rewritten(folder, MARKERS, lambda line: _marker_of(line, session))
    cleared = _cleared(folder) if token.startswith("session:") else []
    mended, dropped = _unworded(folder, said) if said and not cleared else ([], [])
    return {
        "removed": removed,
        "mended": mended,
        "dropped": dropped,
        "cleared": cleared,
        "ids": said,
        "wholes": list(dict.fromkeys(wholes)),
    }


def _cleared(folder: Path) -> list[str]:
    """Every hand-over words page of the home (`*.words.md`), taken away whole, for a session's
    strike: a page may give a message of that session the archive does not hold yet, which no id
    struck names. The next hand-over makes the page again from the record. Gives their names."""
    gone = []
    for page in sorted(within(folder).glob("*.words.md")):
        within(folder, page.name).unlink()
        gone.append(page.name)
    return gone


def _pull(line: str) -> dict | None:
    """A line of the log of what was pulled, where it is one: an object whose ids are strings."""
    try:
        pull = json.loads(line)
    except ValueError:
        return None
    ok = isinstance(pull, dict) and isinstance(pull.get("ids"), list) and all(isinstance(i, str) for i in pull["ids"])
    return pull if ok else None
