"""What a cut's frame says of the messages said after the line at the door (seen by reading: they crossed as a count
and two ids, counted over every session of the home from the newest line, whoever left it). A cut's frame for a
named session counts its own messages after its own line, and gives the latest of each voice in the order said:
the person's whole or named with its length, the session's up to 300 characters. Where the session left no line
of its own, they are of the stretch its cut ended, in a part of their own. A message a label rests on is left to
that label; the person's only where the frame quotes it whole there, and else it is given as any other, with
words that point to it beside the label. Made-up sessions and made-up messages, in a temporary home. No model, no
network.

Run with pytest, or without it:  python3 tests/test_latest.py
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

from test_own_line import FIRST, OTHER, P, Q  # noqa: E402
from test_sample_join import SCHEMA, standing_in  # noqa: E402
from test_store import ROWS, A, B, D, home, row, sweep  # noqa: E402  (and its data folder: no test reaches the real home)

from crossing import frame, sample, store  # noqa: E402

DAY = "2026-11-12"
F, G, H, J = "33333333", "44444444", "55555555", "66666666"  # the first session's later messages
CORRECTION = "Correction. Hold the build."
HELD = "Held. Nothing was built."
AFTER = "Said after this line: "
NO_LINE = "No line at the door rests on a message of the session that was cut. Said in the stretch this cut ended: "
LATEST = " The latest of each voice, as history:"
BY_ID = "`thread` gives it in its place."
MAST = [row("user", P, 25, "The mast is to be oiled."), row("assistant", Q, 26, [{"type": "text", "text": "Oiled."}])]


def his(uid: str, minute: int, text: str) -> dict:
    return row("user", uid, minute, text)


def own(uid: str, minute: int, text: str) -> dict:
    return row("assistant", uid, minute, [{"type": "text", "text": text}])


def home_of(folder: Path, first: list = (), other: list = ()) -> Path:
    """A home the first session writes to, with these rows after the store's own; and, with `other`, another
    session's rows beside them."""
    crossings, path = home(folder, rows=[*ROWS, *first])
    if other:
        beside = path.with_name(f"{OTHER}0002.jsonl")
        beside.write_text("".join(json.dumps(each) + "\n" for each in other), encoding="utf-8")
        store.archive(beside, crossings)
        store.build(crossings)
    return crossings


def leave(crossings: Path, sentence: str, anchor: str, minute: int | None = None) -> None:
    """A line left at the door, and, with `minute`, the moment a mark through the door would have recorded for it."""
    key = store.mark(crossings, "next", "session", sentence, [anchor], day=DAY)["id"]
    if minute is not None:
        with (crossings / "reached.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps({"at": f"2026-11-11T09:{minute:02d}:00Z", "verb": "mark", "ids": [key]}) + "\n")


def person(uid: str, words: str) -> str:
    return f"> `{uid}`, the person: {words}"


def session(uid: str, words: str) -> str:
    return f"> `{uid}`, the session: {words}"


def test_a_correction_after_its_own_line_crosses_though_another_session_left_a_newer_line(tmp_path):
    """Guard: the first session left a line and its person corrected it; another session spoke and left a newer
    line; the first woke from its cut with the other's line, and the correction was no longer said after it."""
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION)], other=MAST)
    leave(crossings, "Prepare a build.", D, 10)
    leave(crossings, "The mast is next.", P, 30)
    for size in (None, frame.LEAST):
        made = frame.compose(crossings, size, session=FIRST)
        assert "- N1 (session): Prepare a build." in made and "The mast is next." not in made, size
        assert f"{AFTER}1 message, `{F}`.{LATEST}\n{person(F, CORRECTION)}\n" in made, size
        assert len(made) <= frame.bounded(size or frame.SIZE), size
    theirs = frame.compose(crossings, session=OTHER)
    assert "The mast is next." in theirs and "Said after" not in theirs and CORRECTION not in theirs


def test_the_count_and_the_ends_are_of_the_session_that_was_cut_and_both_voices_come_in_the_order_said(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), own(G, 21, HELD)], other=MAST)
    leave(crossings, "Prepare a build.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}2 messages, `{F}` to `{G}`.{LATEST}\n{person(F, CORRECTION)}\n{session(G, HELD)}\n" in made
    for other in (frame.compose(crossings), frame.compose(crossings, new=True)):  # as before: every session's
        assert f"{AFTER}4 messages, `{F}` to `{Q}`.\n" in other and "as history" not in other and "> `" not in other


def test_the_sessions_word_comes_first_where_it_was_said_first(tmp_path):
    crossings = home_of(tmp_path, first=[own(G, 20, HELD), his(F, 21, CORRECTION)])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}2 messages, `{G}` to `{F}`.{LATEST}\n{session(G, HELD)}\n{person(F, CORRECTION)}\n" in made


def test_the_persons_latest_is_given_whole_or_named_with_its_length_and_never_cut(tmp_path):
    """A late word can turn the first ones around: a message whose correction comes at its end crosses whole up to
    700 characters, and a longer one is named, with its length, for `thread` to give."""
    long = ("Paint the hull grey as we said in spring. " * 15).strip() + " No: paint it white."  # 649 characters
    longer = ("Paint the hull grey as we said in spring. " * 17).strip() + " No: paint it white."  # 733 characters
    assert len(long) == 649 and len(longer) == 733
    crossings = home_of(tmp_path, first=[his(F, 20, long)])
    leave(crossings, "Prepare a build.", D, 10)
    assert person(F, long) + "\n" in frame.compose(crossings, session=FIRST)
    tight = frame.compose(crossings, frame.LEAST, session=FIRST)  # no room for its words: named, and not cut
    assert person(F, "649 characters, which `thread` gives whole.") in tight and "Paint the hull" not in tight
    assert len(tight) <= frame.LEAST
    crossings = home_of(tmp_path / "longer", first=[his(F, 20, longer)])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    assert person(F, "733 characters, which `thread` gives whole.") in made and "Paint the hull" not in made


def test_the_sessions_latest_is_quoted_up_to_300_characters_and_marked_where_it_is_cut(tmp_path):
    long = ("The keel is checked plank by plank before the paint. " * 8).strip()
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), own(G, 21, long)])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    assert session(G, long[:300].rstrip() + " […]") + "\n" in made and long[:310] not in made


def test_two_cuts_in_a_row_give_the_latest_of_each_and_a_correction_at_the_end_of_a_long_message(tmp_path):
    """The line is left once and the session is cut twice: each cut's frame gives what was the latest then."""
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), own(G, 21, HELD)])
    leave(crossings, "Prepare a build.", D, 10)
    first = frame.compose(crossings, session=FIRST)
    assert person(F, CORRECTION) in first and session(G, HELD) in first
    long = ("Build it for the two harbours we named. " * 12).strip() + " No: for the north one alone."
    path = tmp_path / "session-0001.jsonl"
    path.write_text(path.read_text(encoding="utf-8") + json.dumps(his(H, 40, long)) + "\n", encoding="utf-8")
    store.archive(path, crossings)
    store.build(crossings)
    second = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}3 messages, `{F}` to `{H}`.{LATEST}\n{session(G, HELD)}\n{person(H, long)}\n" in second
    assert CORRECTION not in second  # no longer the latest of the person's


def test_a_session_that_left_no_line_is_given_its_latest_of_the_stretch_its_cut_ended(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), own(G, 21, HELD)], other=MAST)
    given = f"{LATEST}\n{person(F, CORRECTION)}\n{session(G, HELD)}"
    told = f"{NO_LINE}6 messages, `{A}` to `{G}`.{given}"
    made = frame.compose(crossings, session=FIRST)  # no line in the home at all
    assert "## Left at the door" not in made and "\n\n" + told + "\n\n" in made
    leave(crossings, "The mast is next.", P, 30)  # another session's line: it sets no moment for this one
    made = frame.compose(crossings, session=FIRST)
    assert "- N1 (session): The mast is next. [" + P + "]\n\n" + told + "\n\n" in made
    # a cut of its own on record: the stretch begins after the newest message that cut names
    side = {"person": {"pointers": [{"id": A}]}, "session": {"pointers": [{"id": B}]}}
    (crossings / f"{FIRST}-cut-1.json").write_text(json.dumps(side), encoding="utf-8")
    made = frame.compose(crossings, session=FIRST)
    assert f"{NO_LINE}4 messages, `{D}` to `{G}`.{given}\n" in made
    # and where the cut it begins after names nothing the index holds, the start is not known: nothing is said
    side["person"]["pointers"], side["session"]["pointers"] = [{"id": "77777777"}], []
    (crossings / f"{FIRST}-cut-1.json").write_text(json.dumps(side), encoding="utf-8")
    made = frame.compose(crossings, session=FIRST)
    assert "No line at the door rests" not in made and "as history" not in made


def test_a_line_whose_moment_no_mark_recorded_says_nothing_of_what_came_after_it(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION)])
    leave(crossings, "Prepare a build.", D)  # written to its page by hand: the door recorded no moment
    made = frame.compose(crossings, session=FIRST)
    assert "- N1 (session): Prepare a build." in made and "Said after" not in made and "as history" not in made


def test_a_message_that_may_not_be_named_unasked_is_not_given_and_no_earlier_one_stands_in_for_it(tmp_path):
    crossings = home_of(tmp_path, first=[his(H, 19, "Oil the mast."), his(F, 20, CORRECTION), own(G, 21, HELD)])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}3 messages, `{H}` to `{G}`.{LATEST}\n{person(F, CORRECTION)}\n{session(G, HELD)}\n" in made
    (crossings / "flagged.txt").write_text(F + "\n", encoding="utf-8")  # noted as looking like it holds a key
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}3 messages, `{H}` to `{G}`.{LATEST}\n{session(G, HELD)}\n" in made
    assert F not in made and CORRECTION not in made and "Oil the mast." not in made
    (crossings / "flagged.txt").write_text(f"{F}\n{G}\n", encoding="utf-8")
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}3 messages.\n" in made and "as history" not in made and "> `" not in made


def test_the_latest_of_the_persons_is_taken_past_a_notice_of_an_interruption(tmp_path):
    """A home an earlier make archived may hold the harness's notice of an interruption as a message of the
    person's: it is none of their words, and the one before it is their latest."""
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    said = "insert into said (seq, uuid, id, session, voice, at, text, model) values (?, ?, ?, 's1', ?, null, ?, '')"
    rows = [(1, "f-u1", "f", "his", CORRECTION), (2, "g-u2", "g", "session", HELD)]
    db.executemany(said, [*rows, (3, "h-u3", "h", "his", " [Request interrupted by user] ")])
    spoke = store.said_in(db, "s1")
    found = frame._latest(tmp_path, db, spoke, set())
    assert [(each["id"], each["theirs"], each["text"], each["held"], each["left"]) for each in found] == [
        ("f", True, CORRECTION, False, False),
        ("g", False, HELD, False, False),
    ]
    assert [each["held"] for each in frame._latest(tmp_path, db, spoke, {"g-u2"})] == [False, True]
    assert frame._latest(tmp_path, db, [], set()) == []
    db.execute("insert into anchor (label, said) values ('W1', 'g')")  # a label rests on it: left to the label
    assert [(each["id"], each["left"]) for each in frame._latest(tmp_path, db, spoke, set())] == [
        ("f", False),
        ("g", True),
    ]
    db.execute("insert into anchor (label, said) values ('W1', 'f')")  # and the person's, short enough to be quoted
    assert [each["left"] for each in frame._latest(tmp_path, db, spoke, set())] == [True, True]
    # where the frame made did not quote it beside a label, it is left to none; the session's still is
    assert [each["left"] for each in frame._latest(tmp_path, db, spoke, set(), True)] == [False, True]


def test_a_message_the_frame_quotes_whole_beside_its_label_is_given_there_alone(tmp_path):
    """The label is what the session told of it: where the frame quotes the person's message whole beside that
    label, it is given there, once, and not after the line. The session's is left to its label in any case."""
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), own(G, 21, HELD)])
    leave(crossings, "Prepare a build.", D, 10)
    store.mark(crossings, "work", "session", "The build is held.", [F], day=DAY)
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}2 messages, `{F}` to `{G}`.{LATEST}\n{session(G, HELD)}\n" in made and person(F, "") not in made
    assert f"- `{F}`: {CORRECTION}\n     ↳ W2 (session): The build is held. [{F}]" in made
    assert made.count(CORRECTION) == 1 and made.count(HELD) == 1
    store.mark(crossings, "work", "session", "And it was said so.", [G], day=DAY)
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}2 messages, `{F}` to `{G}`.\n" in made and "as history" not in made and "> `" not in made


def test_a_labelled_message_of_the_persons_that_would_be_cut_crosses_whole_after_the_line(tmp_path):
    """Guard: a work label rested on the person's latest message, 648 characters with the correction at its end,
    and its sentence said nothing of the correction. The frame left the message to that label and quoted it cut at
    300 characters, so the correction did not cross."""
    text = "a" * 620 + " " + CORRECTION
    assert len(text) == 648
    crossings = home_of(tmp_path, first=[his(F, 20, text), own(G, 21, HELD)])
    leave(crossings, "Prepare a build.", D, 10)
    given = f"{AFTER}2 messages, `{F}` to `{G}`.{LATEST}\n{person(F, text)}\n{session(G, HELD)}\n"
    named = person(F, "648 characters, which `thread` gives whole.")
    assert given in frame.compose(crossings, session=FIRST)  # with no label on it: whole
    assert named in frame.compose(crossings, frame.LEAST, session=FIRST)
    store.mark(crossings, "work", "session", "The build is prepared as asked.", [F], day=DAY)
    made = frame.compose(crossings, session=FIRST)
    assert given in made and made.count(text) == 1 and "a" * 9 not in made.replace(text, "")  # whole, once, never cut
    assert f"- `{F}`: {frame.ABOVE}\n     ↳ W2 (session): The build is prepared as asked. [{F}]\n" in made
    tight = frame.compose(crossings, frame.LEAST, session=FIRST)  # no room for its words: named, and not cut
    assert named in tight and "a" * 9 not in tight and len(tight) <= frame.LEAST


def test_a_labelled_message_longer_than_700_characters_is_named_with_its_length_and_not_cut(tmp_path):
    longer = "b" * 705 + " " + CORRECTION
    assert len(longer) == 733
    crossings = home_of(tmp_path, first=[his(F, 20, longer), own(G, 21, HELD)])
    leave(crossings, "Prepare a build.", D, 10)
    store.mark(crossings, "work", "session", "The build is prepared as asked.", [F], day=DAY)
    made = frame.compose(crossings, session=FIRST)
    named = person(F, "733 characters, which `thread` gives whole.")
    assert f"{AFTER}2 messages, `{F}` to `{G}`.{LATEST}\n{named}\n{session(G, HELD)}\n" in made
    assert "b" * 9 not in made and CORRECTION not in made
    assert f"- `{F}`: {frame.ABOVE}\n     ↳ W2 (session): The build is prepared as asked. [{F}]\n" in made


def test_a_labelled_message_the_frame_quotes_nowhere_is_given_after_the_line(tmp_path):
    """Guard: a standing line is carried by its own sentence and no message is quoted for it, so the person's
    latest message, left to that line, was nowhere in the frame. So too where its work label is not carried."""
    given = f"{AFTER}2 messages, `{F}` to `{G}`.{LATEST}\n{person(F, CORRECTION)}\n{session(G, HELD)}\n"
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), own(G, 21, HELD)])
    leave(crossings, "Prepare a build.", D, 10)
    store.mark(crossings, "relation", "session", "He holds a build with one word.", [F], day=DAY)
    made = frame.compose(crossings, session=FIRST)
    assert given in made and made.count(CORRECTION) == 1 and frame.ABOVE not in made
    assert f"- R2 (session): He holds a build with one word. [{F}]" in made
    crossings = home_of(tmp_path / "work", first=[his(F, 20, CORRECTION), own(G, 21, HELD)])
    leave(crossings, "Prepare a build.", D, 10)
    store.mark(crossings, "work", "session", ("The build is prepared as asked. " * 20).strip(), [F], day=DAY)
    for n in range(40):  # newer work, which takes the room its long label would need
        store.mark(crossings, "work", "session", f"Plank {n} of the hull is checked and painted grey.", [D], day=DAY)
    made = frame.compose(crossings, 3600, session=FIRST)
    assert "The build is prepared as asked." not in made and len(made) <= 3600
    assert given in made and made.count(CORRECTION) == 1 and frame.ABOVE not in made


def test_a_frame_is_made_a_second_time_only_where_its_labelled_message_is_quoted_nowhere(tmp_path):
    """The frame is made again for the person's latest message only where the one made left it to a label and did
    not quote it: not where it is quoted whole beside its label, and not where it is too long to be left to one.
    And a frame made so with no turn is still the one made with no turn beside any sentence, byte for byte."""
    composed, makings = frame._composed, []

    def counted(*args, **named):
        makings.append(len(args) > 12)  # made again with the message lifted from its label
        return composed(*args, **named)

    def made_for(name: str, text: str, kind: str) -> tuple[str, int]:
        crossings = home_of(tmp_path / name, first=[his(F, 20, text), own(G, 21, HELD)])
        leave(crossings, "Prepare a build.", D, 10)
        store.mark(crossings, kind, "session", "He holds a build with one word.", [F], day=DAY)
        makings.clear()
        with standing_in(frame, "_composed", counted):
            made = frame.compose(crossings, session=FIRST)
        assert made == frame._composed(crossings, None, False, "", session=FIRST, nest=False), name
        return made, makings.count(True)

    made, again = made_for("standing", CORRECTION, "relation")  # quoted nowhere: made again, once
    assert again == 1 and person(F, CORRECTION) in made
    made, again = made_for("beside", CORRECTION, "work")  # quoted whole beside its label
    assert again == 0 and person(F, "") not in made and f"- `{F}`: {CORRECTION}" in made
    made, again = made_for("long", "a" * 620 + " " + CORRECTION, "work")  # too long to be left to its label
    assert again == 0 and person(F, "a" * 620 + " " + CORRECTION) in made


def test_a_turn_set_beside_a_long_latest_message_stands_under_the_words_that_point_to_it(tmp_path):
    """A standing line of the session's rests on the person's latest message and on the session's answer to it. The
    answer is set beside that sentence, which is given whole after the line and by its id beside the turn."""
    text = "a" * 620 + " " + CORRECTION
    crossings = home_of(tmp_path, first=[his(F, 20, text), own(G, 21, HELD)])
    leave(crossings, "Prepare a build.", D, 10)
    store.mark(crossings, "relation", "session", "He holds a build with one word.", [F, G], day=DAY)
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}2 messages, `{F}` to `{G}`.{LATEST}\n{person(F, text)}\n" in made and made.count(text) == 1
    assert f"- `{F}`: {frame.ABOVE}\n{frame.NESTED}" in made and made.count(HELD) == 1
    assert "a" * 9 not in made.replace(text, "")


def test_a_refusal_resting_on_a_long_latest_message_crosses_whole_and_its_ask_is_not_cut(tmp_path):
    ask = ("Delete the branch and every tag on it, the old ones too. " * 6).strip() + " No: keep the tags."
    declined, reason = "I will not: it holds work not merged.", "The branch is not deleted: it holds work not merged."
    assert frame.WORDS < len(ask) <= frame.HISTORY
    crossings = home_of(tmp_path, first=[his(F, 20, ask), own(G, 21, declined)])
    leave(crossings, "Prepare a build.", D, 10)
    store.mark(crossings, "refused", "session", reason, [F], day=DAY)
    made = frame.compose(crossings, session=FIRST)
    assert f"{LATEST}\n{person(F, ask)}\n{session(G, BY_ID)}\n" in made and declined not in made
    assert f"- `{F}`: {frame.ABOVE}\n     ↳ X1 · refused: {reason}" in made
    assert made.count(ask) == 1 and made.count(ask[:200]) == 1  # whole, once, and no cut of it beside the refusal


def test_a_labelled_message_that_may_not_be_named_unasked_is_given_nowhere(tmp_path):
    """What rests on a message changes nothing of whether it may be named: one noted as looking like it holds a
    key is not given after the line, long or short. Its label was carried by its own sentence, which may repeat
    what the message holds: it is named by its key alone now (see tests/test_flagged_labels.py)."""
    for at, text in enumerate(("c" * 620 + " " + CORRECTION, CORRECTION)):
        crossings = home_of(tmp_path / str(at), first=[his(F, 20, text), own(G, 21, HELD)])
        leave(crossings, "Prepare a build.", D, 10)
        store.mark(crossings, "work", "session", "The build is prepared as asked.", [F], day=DAY)
        (crossings / "flagged.txt").write_text(F + "\n", encoding="utf-8")
        made = frame.compose(crossings, session=FIRST)
        assert f"{AFTER}2 messages.{LATEST}\n{session(G, HELD)}\n" in made, at
        assert CORRECTION not in made and frame.ABOVE not in made and f"`{F}`" not in made, at
        assert "The build is prepared as asked." not in made, at
        assert "1 label is named by key alone, since it rests on a message that looks like it holds a key" in made, at


def test_a_turn_that_holds_a_message_given_after_the_line_is_not_set_beside_a_sentence_too(tmp_path):
    """A standing line of the session's rests on a sentence and on the first message of the turn after it; the
    turn's second message is the session's latest, and no label rests on it. It is given after the line, once.
    So is the person's sentence: no turn is set beside it, so the frame quotes it beside no label."""
    more = "And the yard is told to wait."
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), own(G, 21, HELD), own(H, 22, more)])
    leave(crossings, "Prepare a build.", D, 10)
    store.mark(crossings, "relation", "session", "He holds a build with one word.", [F, G], day=DAY)
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}3 messages, `{F}` to `{H}`.{LATEST}\n{person(F, CORRECTION)}\n{session(H, more)}\n" in made
    assert made.count(more) == 1 and made.count(CORRECTION) == 1 and HELD not in made and frame.NESTED not in made
    assert "He holds a build with one word." in made  # the standing line crosses by its own sentence


def test_a_turn_the_frame_holds_to_its_id_beside_a_refusal_is_named_and_not_quoted(tmp_path):
    ask, declined = "Delete the branch now.", "I will not: it holds work not merged."
    reason = "The branch is not deleted: it holds work not merged."
    crossings = home_of(tmp_path, first=[his(F, 20, ask), own(G, 21, declined)])
    leave(crossings, "Prepare a build.", D, 10)
    store.mark(crossings, "refused", "session", reason, [F], day=DAY)
    for nest in (True, False):
        made = frame._composed(crossings, None, False, "", session=FIRST, nest=nest)
        assert f"{LATEST}\n{session(G, BY_ID)}\n" in made and declined not in made, nest
        assert f"- `{F}`: {ask}\n     ↳ X1 · refused: {reason}" in made and made.count(ask) == 1, nest
    # and a turn a refusal itself rests on is left to the refusal, as any message a label rests on
    crossings = home_of(tmp_path / "rested", first=[his(F, 20, CORRECTION), own(G, 21, declined)])
    leave(crossings, "Prepare a build.", D, 10)
    store.mark(crossings, "refused", "session", "The branch is not deleted.", [G, D], day=DAY)
    made = frame.compose(crossings, session=FIRST)
    assert f"> `{G}`" not in made and declined not in made and person(F, CORRECTION) in made


def test_the_persons_latest_is_not_named_again_among_the_unmarked(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), his(H, 21, "And oil the mast before it.")])
    leave(crossings, "Prepare a build.", D, 10)
    db = store._open(crossings)
    try:
        weighed = sample.unmarked(crossings, db, FIRST, set())
    finally:
        db.close()
    assert f"`{H}`" in weighed and f"`{F}`" in weighed  # both weigh, and no label rests on either
    made = frame.compose(crossings, session=FIRST)
    said = next(part for part in made.split("\n\n") if part.startswith("The record weighs"))
    assert f"`{F}`" in said and f"`{H}`" not in said and person(H, "And oil the mast before it.") in made


def test_a_frame_made_again_by_count_names_the_latest_and_quotes_only_words_no_longer_than_that(tmp_path):
    asked, done = "Hold the build until the mast is oiled, and tell me first.", "Held, and the branch is as it was."
    crossings = home_of(tmp_path, first=[his(F, 20, asked), own(G, 21, done)])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame._composed(crossings, None, False, "", True, session=FIRST)
    named = person(F, "58 characters, which `thread` gives whole.") + "\n" + session(G, BY_ID)
    assert f"{AFTER}2 messages.{LATEST}\n{named}\n" in made and asked not in made and done not in made
    crossings = home_of(tmp_path / "short", first=[his(F, 20, CORRECTION), own(G, 21, HELD)])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame._composed(crossings, None, False, "", True, session=FIRST)  # shorter than what would name them
    assert f"{AFTER}2 messages.{LATEST}\n{person(F, CORRECTION)}\n{session(G, HELD)}\n" in made


def test_the_latest_words_take_their_room_after_the_standing_lines_and_before_the_work(tmp_path):
    words = ("Hold the build until the mast is oiled and the keel is dry. " * 10).strip()  # 599 characters
    crossings = home_of(tmp_path, first=[his(F, 20, words)])
    leave(crossings, "Prepare a build.", D, 10)
    for n in range(40):
        store.mark(crossings, "work", "session", f"Plank {n} of the hull is checked and painted grey.", [D], day=DAY)
    for n in range(3):
        store.mark(crossings, "relation", "session", f"Standing line {n}: the boat is called Tern.", [A], day=DAY)
    made = frame.compose(crossings, 3600, session=FIRST)
    assert person(F, words) in made and len(made) <= 3600
    assert all(f"Standing line {n}:" in made for n in range(3))  # every standing line stays
    assert "more labels about the work" in made  # and the work gave way for the words


def test_a_refusal_that_needs_the_room_takes_the_words_before_any_standing_line(tmp_path):
    """Every family that stands crosses whole, and what it needs gives way to it: the work first, then the words of
    the latest messages, the session's before the person's, each then named, and only then a standing line."""
    words = ("Hold the build until the mast is oiled and the keel is dry. " * 5).strip()  # 299 characters
    done = ("Held. Nothing was built, and the branch is as it was before. " * 3).strip()
    standing = "The boat is called Tern, a standing line."
    for repeats, persons in ((10, person(F, words)), (14, person(F, "299 characters, which `thread` gives whole."))):
        reason = ("The branch is not deleted while it holds work not merged. " * repeats).strip()
        crossings = home_of(tmp_path / str(repeats), first=[his(F, 20, words), own(G, 21, done)])
        leave(crossings, "Prepare a build.", D, 10)
        store.mark(crossings, "relation", "session", standing, [A], day=DAY)
        assert person(F, words) + "\n" + session(G, done) in frame.compose(crossings, 3600, session=FIRST)
        store.mark(crossings, "refused", "session", reason, [A], day=DAY)
        made = frame.compose(crossings, 3600, session=FIRST)
        assert reason in made and standing in made and len(made) <= 3600, repeats
        assert persons + "\n" + session(G, BY_ID) + "\n" in made and done not in made, repeats
        assert "The hull is to be painted grey" not in made, repeats  # the work gave way first


def test_the_store_reads_one_sessions_messages_and_those_after_a_moment():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    said = "insert into said (seq, uuid, id, session, voice, at, text, model) values (?, ?, ?, ?, ?, ?, 'tove', '')"
    db.executemany(
        said,
        [
            (1, "a-u1", "a", "s1", "his", "2026-11-11T09:01:00Z"),
            (2, "a-u2", "a+1", "s1", "pasted", "2026-11-11T09:01:00Z"),
            (3, "b-u3", "b", "s2", "his", "2026-11-11T09:02:00Z"),
            (4, "c-u4", "c", "s1", "session", None),
            (5, "d-u5", "d", "s1", "his", "2026-11-11T09:05:00Z"),
        ],
    )
    rows = store.said_in(db, "s1")
    assert [each["id"] for each in rows] == ["a", "c", "d"]  # its own, and no paste
    moment = store.off.moment("2026-11-11T09:01:30Z")
    assert [each["id"] for each in store.later(rows, moment)] == ["d"]  # a row that bears no time is none of them
    assert store.later(rows, None) == []
    assert store.said_of(Path("."), db, [], "Said") == ""


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
            try:
                test(folder) if test.__code__.co_argcount else test()
            finally:  # a test that fails leaves nothing behind either
                sweep(folder)
            print("ok", name)
