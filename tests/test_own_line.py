"""Which line left at the door a cut's frame carries where two sessions write to one home (seen by reading: the
frame took the home's newest line, whoever left it, and headed it as left by the session before this cut). A cut's
frame for a named session carries the newest line that rests on a message of that session; where it left none, the
home's newest, headed as another session's. A frame for no session, and one for a new session, are as they were.
Made-up sessions and made-up messages, in a temporary home. No model, no network.

Run with pytest, or without it:  python3 tests/test_own_line.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_sample_join import SCHEMA  # noqa: E402
from test_store import A, home, row, sweep  # noqa: E402  (and its data folder: no test reaches the real home)

from crossing import frame, store  # noqa: E402

DAY = "2026-11-12"
FIRST, OTHER = "session-", "another-"  # as the archive names a session: the first eight characters of its file
P, Q = "11111111", "22222222"  # the other session's two messages
OWN_HEAD = "## Left at the door by the session before this cut\n"
ANOTHER_HEAD = "## Left at the door by another session\n"
BUILD = "- N1 (session): Prepare a build."
MAST = "The mast is next."


def shared(folder: Path) -> Path:
    """A home two sessions write to: the first with the store's own messages, the other with two of its own after
    them."""
    crossings, path = home(folder)
    rows = [
        row("user", P, 10, "The mast is to be oiled."),
        row("assistant", Q, 11, [{"type": "text", "text": "Oiled it will be."}]),
    ]
    other = path.with_name(f"{OTHER}0002.jsonl")
    other.write_text("".join(json.dumps(each) + "\n" for each in rows), encoding="utf-8")
    store.archive(other, crossings)
    store.build(crossings)
    return crossings


def leave(crossings: Path, sentence: str, anchor: str) -> None:
    store.mark(crossings, "next", "session", sentence, [anchor], day=DAY)


def test_a_cuts_frame_carries_the_line_its_session_left_under_a_newer_one_of_anothers(tmp_path):
    """Guard: the first session left a line, the other left a newer one, and the first woke from its cut with the
    other's line under the heading of its own."""
    crossings = shared(tmp_path)
    leave(crossings, "Prepare a build.", A)
    leave(crossings, MAST, P)
    mine = frame.compose(crossings, session=FIRST)
    assert OWN_HEAD + "\n" + BUILD in mine and MAST not in mine
    theirs = frame.compose(crossings, session=OTHER)
    assert OWN_HEAD + "\n- N2 (session): " + MAST in theirs and "Prepare a build." not in theirs
    for made in (frame.compose(crossings), frame.compose(crossings, new=True)):  # as before: the home's newest
        assert "- N2 (session): " + MAST in made and "Prepare a build." not in made and "another session" not in made


def test_where_its_session_left_none_the_homes_newest_line_crosses_headed_as_another_sessions(tmp_path):
    crossings = shared(tmp_path)
    leave(crossings, MAST, P)
    made = frame.compose(crossings, session=FIRST)
    assert ANOTHER_HEAD + "\n- N1 (session): " + MAST in made and "by the session before this cut" not in made
    (crossings / "reached.jsonl").write_text('{"at":"2026-11-11T09:12:00Z","verb":"mark","ids":["N1"]}\n')
    stamped = "## Left at the door at 2026-11-11 09:12 UTC, by "
    assert stamped + "another session\n" in frame.compose(crossings, session=FIRST)
    assert stamped + "the session before this cut\n" in frame.compose(crossings, session=OTHER)


def test_a_home_with_no_line_at_the_door_gives_a_cuts_frame_none_and_no_heading_for_one(tmp_path):
    crossings = shared(tmp_path)
    made = frame.compose(crossings, session=FIRST)
    assert "## Left at the door" not in made and "another session" not in made


def test_a_line_resting_on_another_sessions_messages_alone_is_not_known_as_its_own(tmp_path):
    """The edge that stays: whose line it is is told by what it rests on, as the record holds nothing else of it.
    A session's newer line that rests on another session's message alone gives way to its older one."""
    crossings = shared(tmp_path)
    leave(crossings, "Prepare a build.", A)
    leave(crossings, "Hold the build.", P)  # left by the first session too, resting on the other's message
    made = frame.compose(crossings, session=FIRST)
    assert OWN_HEAD + "\n" + BUILD in made and "Hold the build." not in made


def test_a_line_is_a_sessions_own_by_the_message_its_anchor_names_and_never_by_an_id_two_share():
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    said = (
        "insert into said (seq, uuid, id, session, voice, at, text, model) values (?, ?, ?, ?, 'his', null, 'tove', '')"
    )
    db.executemany(said, [(1, "one-u1", "one", "s1"), (2, "twin-u2", "twin", "s1"), (3, "twin-u3", "twin", "s2")])
    label = "insert into label (n, id, kind, whose, text, page, parent, home, state, model) "
    for n, (key, kind) in enumerate((("N1", "next"), ("N2", "next"), ("N3", "next"), ("W1", "work")), 1):
        db.execute(label + "values (?, ?, ?, 'session', 'gyre', '', null, '', 'carried', '')", (n, key, kind))
    db.executemany("insert into anchor (label, said) values (?, ?)", [("N1", "one"), ("N2", "twin"), ("W1", "one")])
    db.execute("insert into anchor (label, said, uuid, gone) values ('N3', 'twin', 'twin-u3', 0)")
    assert store.left_by(db, "s1") == {"N1"}  # N2 rests on an id two share, W1 is no line at the door
    assert store.left_by(db, "s2") == {"N3"}  # told apart by the message its row names
    assert store.left_by(db, "s3") == set()


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
            try:
                test(folder) if test.__code__.co_argcount else test()
            finally:  # a test that fails leaves nothing behind either
                sweep(folder)
            print("ok", name)
