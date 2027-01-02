"""The latest answered dialog in a cut's frame (seen by reading: a decision the person took in a question dialog
crossed only as the session retold it, since the answer was a tool's result and was not kept). A cut's frame for a
named session gives the latest answered dialog of that session, as history, whichever was first, it or the line at
the door: among the latest messages after the line, in the order said, or in a part of its own where it is older
than the line. Question and answer cross whole or are named by id and length, and never cut. Made-up sessions and
made-up questions, in a temporary home. No model, no network.

Run with pytest, or without it:  python3 tests/test_dialog_frame.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_dialog import HULL, MAST, K, L, M, N, answers, asks  # noqa: E402
from test_latest import AFTER, CORRECTION, DAY, HELD, LATEST, NO_LINE, F, G, H, his, home_of, leave, own, person  # noqa: E402
from test_latest import session as sessions  # noqa: E402
from test_own_line import FIRST, OTHER, P, Q  # noqa: E402
from test_store import A, D, sweep  # noqa: E402  (and its data folder: no test reaches the real home)

from crossing import frame, store  # noqa: E402

WITH = " The latest of each voice and the latest answered dialog, as history:"
BEFORE = "Answered in a dialog before this line, as history:"
SINCE = "Answered in a dialog after this line, as history:"
OF_IT = "The latest answered dialog of the session that was cut, as history:"
GREY = f"Asked: {HULL} Answered: Grey"
MAY = f"Asked: {MAST} Answered: In May"


def asked(uid: str, words: str) -> str:
    return f"> `{uid}`, an answered dialog: {words}"


def hull(minute: int, answer: str = "Grey", call: str = K, result: str = L) -> list[dict]:
    """The session asks of the hull's colour in a dialog, saying nothing, and is answered a minute later."""
    return [asks(call, minute, {HULL: ["Grey", "White"]}), answers(result, minute + 1, {HULL: answer})]


def mast(minute: int) -> list[dict]:
    ask = asks(M, minute, {MAST: ["In March", "In May"]}, call="toolu_ask_0002")
    return [ask, answers(N, minute + 1, {MAST: "In May"}, call="toolu_ask_0002")]


def test_an_answered_dialog_said_after_the_line_stands_in_its_order_among_the_latest_messages(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), *hull(21), own(G, 23, HELD)])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    given = f"{person(F, CORRECTION)}\n{asked(L, GREY)}\n{sessions(G, HELD)}\n"
    assert f"{AFTER}2 messages, `{F}` to `{G}`.{WITH}\n{given}" in made, made  # counted as no message
    least = frame.compose(crossings, frame.LEAST, session=FIRST)  # made by count: named where its words are longer
    named = asked(L, f"{len(GREY)} characters, which `thread` gives whole.")
    assert f"{AFTER}2 messages.{WITH}\n{person(F, CORRECTION)}\n{named}\n{sessions(G, HELD)}\n" in least, least
    assert len(least) <= frame.LEAST
    first = home_of(tmp_path / "first", first=[*hull(15), his(F, 20, CORRECTION), own(G, 23, HELD)])
    leave(first, "Prepare a build.", D, 10)
    assert f".{WITH}\n{asked(L, GREY)}\n{person(F, CORRECTION)}\n{sessions(G, HELD)}\n" in frame.compose(
        first, session=FIRST
    )
    last = home_of(tmp_path / "last", first=[his(F, 20, CORRECTION), own(G, 23, HELD), *hull(30)])
    leave(last, "Prepare a build.", D, 10)
    assert f".{WITH}\n{person(F, CORRECTION)}\n{sessions(G, HELD)}\n{asked(L, GREY)}\n" in frame.compose(
        last, session=FIRST
    )


def test_the_latest_answered_dialog_crosses_though_the_line_at_the_door_was_left_after_it(tmp_path):
    """The answer is a decision, and a line left after it may not have taken it up: it crosses at every cut of its
    session, under words that say it is older than the line, until a newer one is answered."""
    crossings = home_of(tmp_path, first=[*hull(6), his(F, 20, CORRECTION)])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}1 message, `{F}`.{LATEST}\n{person(F, CORRECTION)}\n\n{BEFORE}\n{asked(L, GREY)}\n\n" in made, made
    leave(crossings, "The build is held.", F, 30)  # a second cut, with a newer line and no new answer
    again = frame.compose(crossings, session=FIRST)
    assert "- N2 (session): The build is held." in again and "Said after" not in again
    assert f"\n\n{BEFORE}\n{asked(L, GREY)}\n\n" in again and again.count(GREY) == 1  # carried still, and once


def test_a_dialog_answered_long_ago_crosses_at_every_cut_of_its_session_until_a_newer_one_is_answered(tmp_path):
    crossings = home_of(
        tmp_path, first=[*hull(6), his(F, 20, CORRECTION), own(G, 21, HELD), his(H, 40, "Oil the mast.")]
    )
    for minute, anchor in ((10, D), (30, F), (50, H)):  # three lines left one after another, and a cut after each
        leave(crossings, f"Left at minute {minute}.", anchor, minute)
        made = frame.compose(crossings, session=FIRST)
        assert f"\n\n{BEFORE}\n{asked(L, GREY)}\n\n" in made and made.count(GREY) == 1, minute
    path = tmp_path / "session-0001.jsonl"
    path.write_text(
        path.read_text(encoding="utf-8") + "".join(json.dumps(each) + "\n" for each in mast(55)), encoding="utf-8"
    )
    store.archive(path, crossings)
    store.build(crossings)
    made = frame.compose(crossings, session=FIRST)
    assert f"\n\n{SINCE}\n{asked(N, MAY)}\n\n" in made and GREY not in made and L not in made


def test_a_newer_answered_dialog_of_the_session_replaces_the_older_one(tmp_path):
    crossings = home_of(tmp_path, first=[*hull(6), his(F, 20, CORRECTION), *mast(21)])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}1 message, `{F}`.{WITH}\n{person(F, CORRECTION)}\n{asked(N, MAY)}\n" in made
    assert L not in made and HULL not in made and BEFORE not in made


def test_an_answered_dialog_after_the_line_with_no_message_since_has_a_part_of_its_own(tmp_path):
    crossings = home_of(tmp_path, first=hull(21))
    leave(crossings, "Prepare a build.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    assert "Said after" not in made and f"\n\n{SINCE}\n{asked(L, GREY)}\n\n" in made, made


def test_where_the_frame_cannot_tell_which_was_first_the_dialog_is_given_without_saying_so(tmp_path):
    crossings = home_of(tmp_path, first=[*hull(6), his(F, 20, CORRECTION)])
    leave(crossings, "Prepare a build.", D)  # written to its page by hand: the door recorded no moment
    made = frame.compose(crossings, session=FIRST)
    assert "Said after" not in made and f"\n\n{OF_IT}\n{asked(L, GREY)}\n\n" in made, made
    untimed = hull(21)
    del untimed[1]["timestamp"]  # an answer whose row bears no time
    crossings = home_of(tmp_path / "untimed", first=[his(F, 20, CORRECTION), *untimed])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    assert f"{AFTER}1 message, `{F}`.{LATEST}\n{person(F, CORRECTION)}\n\n{OF_IT}\n{asked(L, GREY)}\n\n" in made, made


def test_a_session_that_left_no_line_is_given_its_latest_answered_dialog(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), *hull(21), own(G, 23, HELD)])
    given = f"{person(F, CORRECTION)}\n{asked(L, GREY)}\n{sessions(G, HELD)}"
    made = frame.compose(crossings, session=FIRST)  # in the stretch its cut ended: among the latest of it
    assert f"\n\n{NO_LINE}6 messages, `{A}` to `{G}`.{WITH}\n{given}\n\n" in made, made
    # a cut of its own on record, and the person spoke since: the stretch begins after that cut, and after the dialog
    oil = "And oil the mast."
    crossings = home_of(tmp_path / "cut", first=[*hull(6), his(F, 20, CORRECTION), own(G, 23, HELD), his(H, 24, oil)])
    side = {"person": {"pointers": [{"id": F}]}, "session": {"pointers": []}}
    (crossings / f"{FIRST}-cut-1.json").write_text(json.dumps(side), encoding="utf-8")
    made = frame.compose(crossings, session=FIRST)
    given = f"{sessions(G, HELD)}\n{person(H, oil)}"
    assert f"\n\n{NO_LINE}2 messages, `{G}` to `{H}`.{LATEST}\n{given}\n\n{OF_IT}\n{asked(L, GREY)}\n\n" in made, made
    # and where the start of the stretch is not known, nothing is said of it, and the dialog is still given
    side["person"]["pointers"] = [{"id": "77777777"}]
    (crossings / f"{FIRST}-cut-1.json").write_text(json.dumps(side), encoding="utf-8")
    made = frame.compose(crossings, session=FIRST)
    assert "No line at the door rests" not in made and f"\n\n{OF_IT}\n{asked(L, GREY)}\n\n" in made, made


def test_where_the_stretch_begins_with_a_message_that_bears_no_time_the_dialog_has_a_part_of_its_own(tmp_path):
    untimed = own(G, 23, HELD)
    del untimed["timestamp"]  # a message with no time stands first in the order, so the stretch has no known start
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), *hull(21), untimed])
    made = frame.compose(crossings, session=FIRST)
    assert f"{LATEST}\n" in made and WITH not in made
    assert f"{person(F, CORRECTION)}\n\n{OF_IT}\n{asked(L, GREY)}\n\n" in made, made


def test_only_a_cuts_frame_for_the_session_that_answered_gives_its_answered_dialog(tmp_path):
    mast_rows = [his(P, 25, "The mast is to be oiled."), own(Q, 26, "Oiled.")]
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), *hull(21)], other=mast_rows)
    leave(crossings, "Prepare a build.", D, 10)
    assert asked(L, GREY) in frame.compose(crossings, session=FIRST)
    for other in (
        frame.compose(crossings),
        frame.compose(crossings, new=True),
        frame.compose(crossings, session=OTHER),
    ):
        assert "answered dialog" not in other and L not in other and HULL not in other


def test_an_answered_dialog_is_given_whole_or_named_by_its_id_and_length_and_never_cut(tmp_path):
    long = ("Grey above the waterline, and white below it. " * 15).strip() + " No: white all over."
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), *hull(21, long)])
    leave(crossings, "Prepare a build.", D, 10)
    words = f"Asked: {HULL} Answered: {long}"
    assert len(words) > frame.HISTORY
    made = frame.compose(crossings, session=FIRST)
    assert asked(L, f"{len(words):,} characters, which `thread` gives whole.") in made
    assert "Grey above the waterline" not in made and "white all over" not in made  # neither its head nor its end
    fits = ("Grey above the waterline, and white below it. " * 13).strip() + " No: white all over."
    crossings = home_of(tmp_path / "fits", first=[his(F, 20, CORRECTION), *hull(21, fits)])
    leave(crossings, "Prepare a build.", D, 10)
    words = f"Asked: {HULL} Answered: {fits}"
    assert len(words) <= frame.HISTORY and asked(L, words) in frame.compose(crossings, session=FIRST)


def test_a_frame_made_again_by_count_names_the_answered_dialog_unless_its_words_are_no_longer(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), *hull(21)])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame._composed(crossings, None, False, "", True, session=FIRST)
    assert asked(L, f"{len(GREY)} characters, which `thread` gives whole.") in made and GREY not in made
    short = [asks(K, 21, {"Grey?": ["Yes", "No"]}), answers(L, 22, {"Grey?": "Yes"})]
    crossings = home_of(tmp_path / "short", first=[his(F, 20, CORRECTION), *short])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame._composed(crossings, None, False, "", True, session=FIRST)  # shorter than what would name it
    assert asked(L, "Asked: Grey? Answered: Yes") in made


def test_an_answered_dialog_that_may_not_be_offered_unasked_is_not_given_and_no_earlier_one_stands_in(tmp_path):
    key = [asks(M, 21, {MAST: ["In March", "In May"]}, call="toolu_ask_0002")]
    key += [answers(N, 22, {MAST: "password: hunter2hunter2"}, call="toolu_ask_0002")]
    crossings = home_of(tmp_path, first=[*hull(6), his(F, 20, CORRECTION), *key])
    leave(crossings, "Prepare a build.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    assert "answered dialog" not in made and "hunter2" not in made and N not in made and L not in made
    assert f"{AFTER}1 message, `{F}`.{LATEST}\n{person(F, CORRECTION)}\n" in made  # the frame as with none
    noted = home_of(tmp_path / "noted", first=[his(F, 20, CORRECTION), *hull(21)])
    leave(noted, "Prepare a build.", D, 10)
    assert asked(L, GREY) in frame.compose(noted, session=FIRST)
    (noted / "flagged.txt").write_text(L + "\n", encoding="utf-8")  # noted as looking like it holds a key
    assert "answered dialog" not in frame.compose(noted, session=FIRST)
    twin = his(L, 30, "Grey it is.")
    twin["uuid"] = L + "-1111-4000-8000-000000000000"  # a message that shares the dialog's id of eight characters
    shared = home_of(tmp_path / "shared", first=[his(F, 20, CORRECTION), *hull(21), twin])
    leave(shared, "Prepare a build.", D, 10)
    assert "answered dialog" not in frame.compose(shared, session=FIRST)


def test_an_answered_dialog_that_was_struck_is_in_no_frame(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), *hull(21)])
    leave(crossings, "Prepare a build.", D, 10)
    assert asked(L, GREY) in frame.compose(crossings, session=FIRST)
    assert store.strike(crossings, L)["struck"]
    made = frame.compose(crossings, session=FIRST)
    assert "answered dialog" not in made and HULL not in made and L not in made


def test_a_label_resting_on_an_answered_dialog_quotes_it_nowhere_as_the_persons_words(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, CORRECTION), *hull(21)])
    leave(crossings, "Prepare a build.", D, 10)
    key = store.mark(crossings, "work", "both", "The hull is to be grey, chosen in a dialog.", [L], day=DAY)["id"]
    made = frame.compose(crossings, session=FIRST)
    assert f"- {key} (both): The hull is to be grey, chosen in a dialog. [{L}]" in made
    assert f"- `{L}`: " not in made and made.count(GREY) == 1  # given as history, and set beside no label
    assert asked(L, GREY) in made


def test_a_refusal_that_needs_the_room_takes_the_dialogs_words_after_the_sessions_and_before_the_persons(tmp_path):
    words = ("Hold the build until the mast is oiled and the keel is dry. " * 5).strip()  # 299 characters
    done = ("Held. Nothing was built, and the branch is as it was before. " * 3).strip()
    answer = ("Grey above the waterline and white below it, two coats. " * 4).strip()
    given = f"Asked: {HULL} Answered: {answer}"
    named = f"{len(given)} characters, which `thread` gives whole."
    by_id = "`thread` gives it in its place."
    seen = set()
    for repeats in range(4, 24):
        reason = ("The branch is not deleted while it holds work not merged. " * repeats).strip()
        crossings = home_of(tmp_path / str(repeats), first=[his(F, 20, words), *hull(21, answer), own(G, 23, done)])
        leave(crossings, "Prepare a build.", D, 10)
        whole = f"{person(F, words)}\n{asked(L, given)}\n{sessions(G, done)}\n"
        assert whole in frame.compose(crossings, 3600, session=FIRST), repeats
        store.mark(crossings, "refused", "session", reason, [A], day=DAY)
        made = frame.compose(crossings, 3600, session=FIRST)
        assert reason in made and len(made) <= 3600, repeats
        state = (words in made, given in made, done in made)
        assert state in ((True, True, True), (True, True, False), (True, False, False), (False, False, False)), state
        if state == (True, False, False):  # the dialog's words went after the session's, and it is named
            assert f"{person(F, words)}\n{asked(L, named)}\n{sessions(G, by_id)}\n" in made, repeats
        seen.add(state)
    assert {(True, True, False), (True, False, False), (False, False, False)} <= seen, seen


def test_the_words_of_the_answered_dialog_are_fitted_after_the_persons_and_before_the_sessions(tmp_path):
    """Three texts of one length, so that the room alone decides: the person's is quoted first, then the answered
    dialog, then the session's, and none is quoted while one before it is only named."""
    words = ("Hold the build until the mast is oiled and the keel is dry. " * 5).strip()[:290].strip()
    head = f"Asked: {HULL} Answered: "
    answer = ("Grey above the waterline and white below it, two coats. " * 5).strip()[: len(words) - len(head)].strip()
    given = head + answer
    done = ("Held. Nothing was built, and the branch is as it was before. " * 5).strip()[: len(words)].strip()
    assert len(words) - 2 <= len(given) <= len(words) and len(words) - 2 <= len(done) <= len(words) < frame.WORDS
    crossings = home_of(tmp_path, first=[his(F, 20, words), *hull(21, answer), own(G, 23, done)])
    leave(crossings, "Prepare a build.", D, 10)
    seen = set()
    for size in range(frame.LEAST, 4200, 20):
        made = frame.compose(crossings, size, session=FIRST)
        assert len(made) <= frame.bounded(size), size
        state = (words in made, given in made, done in made)
        assert state in ((False, False, False), (True, False, False), (True, True, False), (True, True, True)), (
            size,
            state,
        )
        seen.add(state)
    assert {(True, False, False), (True, True, False), (True, True, True)} <= seen, seen


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
            try:
                test(folder) if test.__code__.co_argcount else test()
            finally:  # a test that fails leaves nothing behind either
                sweep(folder)
            print("ok", name)
