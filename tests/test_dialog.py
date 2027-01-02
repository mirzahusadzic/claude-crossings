"""An answered dialog: the question a session put to the person in the harness's question dialog, kept with the
answer the person gave it (seen by reading: the answer is a tool's result, which is nobody's words, so a decision
taken in a dialog had no id and no label could rest on it). It is the one part of tool traffic that is kept: the
question's own words and each answer picked or typed, under one id, apart from either voice. The options that
were not picked, a dialog that was dismissed, every other tool's call and result, and an approval given in another
plugin's picker stay out. Made-up sessions and made-up questions, in a temporary home. No model, no network.

Run with pytest, or without it:  python3 tests/test_dialog.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_edges import through  # noqa: E402
from test_store import ROWS, A, B, D, E, home, row, sweep  # noqa: E402  (and its data folder: no test reaches the real home)

from crossing import frame, off, second, store, transcript  # noqa: E402

K, L, M, N = "12121212", "34343434", "56565656", "78787878"  # a call, its result, and a second pair
HULL = "Which colour should the hull be painted?"
MAST = "When is the mast to be oiled?"
ASK = "toolu_ask_0001"
WHOLE = "-0000-4000-8000-000000000000"  # how a made-up row's whole id ends
APPROVAL = (
    "The made-up picker plugin sent a message:\nI approved the plan: 2 tasks.\nI said yes to:\n"
    "  1a  Should the hull be painted grey?\n\n"
    "This is how Claude Code surfaces a prompt a plugin submits between turns; the person did not type it."
)


def asks(
    uid: str, minute: int, questions: dict, tool: str = transcript.DIALOG, call: str = ASK, text: str = ""
) -> dict:
    """A row of the session's that calls a tool with these questions, each with its options, as the dialog is
    called: the options carry a description and a preview, which no reading may keep."""
    listed = [
        {
            "question": question,
            "header": "Boat",
            "options": [
                {"label": each, "description": f"About {each}.", "preview": f"<b>{each}</b>"} for each in options
            ],
            "multiSelect": False,
        }
        for question, options in questions.items()
    ]
    said = [{"type": "text", "text": text}] if text else []
    return row(
        "assistant",
        uid,
        minute,
        [*said, {"type": "tool_use", "id": call, "name": tool, "input": {"questions": listed}}],
    )


def answers(uid: str, minute: int, given: dict, call: str = ASK, **more) -> dict:
    """The row that holds a dialog's result: the answers by question, and whatever else the harness writes there."""
    made = row("user", uid, minute, [{"type": "tool_result", "tool_use_id": call, "content": "The user has answered."}])
    made["toolUseResult"] = {"questions": [{"question": each} for each in given], "answers": given, **more}
    return made


def read(rows: list[dict]) -> list[dict]:
    """Every answered dialog these rows hold, read in their order as an archive reads a transcript."""
    calls: dict = {}
    found = []
    for each in rows:
        calls.update(transcript.asking(each))
        held = transcript.answered(each, calls)
        found += [held] if held else []
    return found


def test_several_questions_are_kept_each_with_its_answer():
    rows = [
        asks(K, 10, {HULL: ["Grey", "White"], MAST: ["In March", "In May"]}),
        answers(L, 11, {MAST: "In March", HULL: "Grey"}),
    ]
    assert read(rows) == [
        {"asked": [{"question": HULL, "answer": "Grey"}, {"question": MAST, "answer": "In March"}]}
    ]  # in the order the call asked them, whatever order the result holds them in


def test_several_picks_are_kept_as_the_harness_gave_them():
    rows = [asks(K, 10, {HULL: ["Grey", "White", "Green"]}), answers(L, 11, {HULL: "Grey, White"})]
    assert read(rows) == [{"asked": [{"question": HULL, "answer": "Grey, White"}]}]


def test_a_typed_answer_is_kept():
    typed = "Neither. Leave the hull bare this year."
    rows = [asks(K, 10, {HULL: ["Grey", "White"]}), answers(L, 11, {HULL: typed})]
    assert read(rows) == [{"asked": [{"question": HULL, "answer": typed}]}]
    instead = [asks(K, 10, {HULL: ["Grey", "White"]}), answers(L, 11, {}, response="  Ask me again after the survey. ")]
    assert read(instead) == [{"asked": [{"question": HULL}], "response": "Ask me again after the survey."}]
    both = [
        asks(K, 10, {HULL: ["Grey"], MAST: ["In March"]}),
        answers(L, 11, {HULL: "Grey"}, response="The mast can wait."),
    ]
    assert read(both) == [
        {"asked": [{"question": HULL, "answer": "Grey"}, {"question": MAST}], "response": "The mast can wait."}
    ]


def test_a_response_typed_in_place_of_an_answer_is_kept_with_the_questions_it_was_typed_to(tmp_path):
    """Guard: a response typed with no option picked was kept alone, and the question it answered was lost, in the
    home and in a cut's frame. Every question the dialog asked now stands with it, each with no answer of its own
    where it got none, and the response stands after them as typed to the dialog as a whole: it is given to no one
    question, and no option that was not picked is kept beside any."""
    later = "Ask me again after the survey."
    call = asks(K, 10, {HULL: ["Grey", "White"], MAST: ["In March", "In May"]})
    assert read([call, answers(L, 11, {}, response=later)]) == [
        {"asked": [{"question": HULL}, {"question": MAST}], "response": later}
    ]
    one = read([call, answers(L, 11, {MAST: "In May"}, response=later, annotations={HULL: {"notes": "Not yet."}})])
    assert one == [{"asked": [{"question": HULL}, {"question": MAST, "answer": "In May"}], "response": later}]
    assert read([call, answers(L, 11, {MAST: "In May"})]) == [{"asked": [{"question": MAST, "answer": "In May"}]}]
    assert read([call, answers(L, 11, {}, response="   ")]) == []  # a blank response is none
    assert read([call, answers(L, 11, {}, response=7)]) == []  # nor is one that is no text
    crossings, _ = home(tmp_path, rows=[*ROWS, call, answers(L, 11, {MAST: "In May"}, response=later)])
    words = (
        f"Asked, with no answer of its own: {HULL}\nAsked: {MAST}\nAnswered: In May\n"
        f"Typed in place of an answer, to the dialog as a whole: {later}"
    )
    assert asked_file(crossings)[0]["asked"] == [{"question": HULL}, {"question": MAST, "answer": "In May"}]
    assert store.exchanged(asked_file(crossings)[0]) == words
    shown = door(crossings, "thread", L, "--around", "0")
    assert "    > " + words.replace("\n", "\n    > ") in shown, shown
    made = frame.compose(crossings, session="session-")  # in the fold too: the question crosses with the response
    assert f"> `{L}`, an answered dialog: " + words.replace("\n", " ") in made, made
    kept = (crossings / "said" / "session-.asked").read_text(encoding="utf-8")
    for left in ("White", "Grey", "In March", "About"):  # no option that was not picked, and nothing shown beside one
        assert left not in kept and left not in shown, left


def test_a_note_typed_beside_an_answer_is_kept_with_it():
    noted = {
        HULL: {"notes": " Two coats. ", "preview": "<b>Grey</b>"},
        MAST: {"notes": "   "},
        "Another": {"notes": "x"},
    }
    rows = [
        asks(K, 10, {HULL: ["Grey", "White"], MAST: ["In March", "In May"]}),
        answers(L, 11, {HULL: "Grey", MAST: "In May"}, annotations=noted),
    ]
    assert read(rows) == [
        {"asked": [{"question": HULL, "answer": "Grey", "note": "Two coats."}, {"question": MAST, "answer": "In May"}]}
    ]
    for odd in ("no object", {HULL: "no object"}, {HULL: {"notes": 7}}):  # a note of no known shape is no note
        rows[1] = answers(L, 11, {HULL: "Grey", MAST: "In May"}, annotations=odd)
        assert read(rows) == [{"asked": [{"question": HULL, "answer": "Grey"}, {"question": MAST, "answer": "In May"}]}]


def test_the_options_that_were_not_picked_are_not_read():
    rows = [asks(K, 10, {HULL: ["Grey", "White", "Green"]}), answers(L, 11, {HULL: "Grey"})]
    kept = repr(read(rows))
    assert "Grey" in kept
    for left in ("White", "Green", "About", "<b>", "Boat", "multiSelect"):
        assert left not in kept, left


def test_a_dismissed_dialog_is_not_kept():
    dismissed = row("user", L, 11, [{"type": "tool_result", "tool_use_id": ASK, "is_error": True, "content": "No."}])
    dismissed["toolUseResult"] = "User rejected tool use"
    assert read([asks(K, 10, {HULL: ["Grey", "White"]}), dismissed]) == []
    refused = answers(L, 11, {HULL: "Grey"})  # a result the harness marks as an error answers no call
    refused["message"]["content"][0]["is_error"] = True
    assert read([asks(K, 10, {HULL: ["Grey", "White"]}), refused]) == []
    assert transcript.unpaired(refused, {ASK: [HULL]})


def test_a_dialog_left_unanswered_or_resolved_while_the_person_was_away_is_not_kept():
    call = asks(K, 10, {HULL: ["Grey", "White"], MAST: ["In March", "In May"]})
    assert read([call, answers(L, 11, {})]) == []  # nothing picked, nothing typed
    assert read([call, answers(L, 11, {HULL: "  ", MAST: 7})]) == []  # an answer that is no text is none
    assert read([call, answers(L, 11, {}, followUp=True)]) == []  # another round was asked for, and nothing answered
    assert read([call, answers(L, 11, {HULL: "Grey"}, followUp=True)]) == [
        {"asked": [{"question": HULL, "answer": "Grey"}]}
    ]
    away = answers(L, 11, {HULL: "Grey"}, afkTimeoutMs=60000)
    assert read([call, away]) == []  # no person answered it
    assert not transcript.unpaired(away, transcript.asking(call))  # its call is known: nothing is read again for it


def test_a_call_with_no_result_is_not_kept():
    call = asks(K, 10, {HULL: ["Grey", "White"]})
    assert transcript.asking(call) == {ASK: [HULL]}
    assert read([call]) == []
    assert read([call, row("user", L, 11, "Grey, I think.")]) == []  # typed at the prompt: a message, and no dialog


def test_a_result_that_fits_no_call_is_not_kept():
    call = asks(K, 10, {HULL: ["Grey", "White"]})
    stray = answers(L, 11, {HULL: "Grey"}, call="toolu_ask_0009")  # it answers a call these rows do not hold
    assert read([call, stray]) == [] and transcript.unpaired(stray, transcript.asking(call))
    other = answers(L, 11, {MAST: "In March"})  # the call's id, and a question that call did not ask
    assert read([call, other]) == [] and not transcript.unpaired(other, transcript.asking(call))
    mixed = answers(L, 11, {MAST: "In March", HULL: "White"})
    assert read([call, mixed]) == [{"asked": [{"question": HULL, "answer": "White"}]}]
    unnamed = answers(L, 11, {HULL: "Grey"})
    unnamed["message"]["content"][0]["tool_use_id"] = [ASK]  # an id that is no text names no call
    assert read([call, unnamed]) == []
    assert read([answers(L, 9, {HULL: "Grey"}), call]) == []  # a result before its call answers nothing


def test_another_tools_call_asks_nothing():
    other = asks(K, 10, {HULL: ["Grey", "White"]}, tool="mcp__harbour__ask")
    assert transcript.asking(other) == {}
    assert read([other, answers(L, 11, {HULL: "Grey"})]) == []
    said = asks(K, 10, {HULL: ["Grey", "White"]}, text="I will ask you about the hull.")
    assert transcript.asking(said) == {ASK: [HULL]}  # a row that also speaks asks all the same
    assert transcript.session(said) == ["I will ask you about the hull."]  # and its call is none of its words


def test_a_call_of_no_known_shape_asks_nothing():
    for questions in ("no list", [], ["no object"], [{"question": 7}], [{"question": "  "}]):
        call = row(
            "assistant",
            K,
            10,
            [{"type": "tool_use", "id": ASK, "name": transcript.DIALOG, "input": {"questions": questions}}],
        )
        assert transcript.asking(call) == {}, questions
    for block in (
        {"type": "tool_use", "id": ASK, "name": transcript.DIALOG, "input": "no object"},
        {"type": "tool_use", "id": 7, "name": transcript.DIALOG, "input": {"questions": [{"question": HULL}]}},
        {"type": "tool_result", "id": ASK, "name": transcript.DIALOG, "input": {"questions": [{"question": HULL}]}},
    ):
        assert transcript.asking(row("assistant", K, 10, [block])) == {}, block
    twice = row(
        "assistant",
        K,
        10,
        [{"type": "tool_use", "id": ASK, "name": transcript.DIALOG, "input": {"questions": [{"question": HULL}] * 2}}],
    )
    assert transcript.asking(twice) == {ASK: [HULL]}  # one question asked twice is one


def test_a_result_of_no_known_shape_is_no_dialogs():
    call = asks(K, 10, {HULL: ["Grey", "White"]})
    for result in (
        {"stdout": "x"},
        {"answers": {HULL: "Grey"}},
        {"answers": [], "questions": []},
        {"answers": {}, "questions": {}},
    ):
        odd = answers(L, 11, {HULL: "Grey"})
        odd["toolUseResult"] = result
        assert not transcript.answered_like(odd) and read([call, odd]) == [], result
    assistants = answers(L, 11, {HULL: "Grey"})
    assistants["type"] = "assistant"  # a result is on the person's side
    assert not transcript.answered_like(assistants)


def test_a_subagents_rows_ask_and_answer_nothing():
    call, result = asks(K, 10, {HULL: ["Grey", "White"]}), answers(L, 11, {HULL: "Grey"})
    assert read([{**call, "isSidechain": True}, result]) == []  # its call is no call of the session's
    assert read([call, {**result, "isSidechain": True}]) == []
    synthetic = asks(K, 10, {HULL: ["Grey", "White"]})
    synthetic["message"]["model"] = transcript.SYNTHETIC  # the harness wrote it in the session's place
    assert transcript.asking(synthetic) == {}


# --- kept in a home ---------------------------------------------------------------------------------


def door(crossings: Path, *argv: str) -> str:
    """What the door answers the person's shell, without its last line break."""
    return through(argv[0], *argv[1:], "--cwd", str(crossings.parent))[1].rstrip("\n")


def asked_file(crossings: Path, session: str = "session-") -> list[dict]:
    """The answered dialogs a session's file holds, a line each; none where there is no such file."""
    page = crossings / "said" / f"{session}.asked"
    return [json.loads(line) for line in page.read_text(encoding="utf-8").splitlines()] if page.exists() else []


def files_of(crossings: Path) -> str:
    """Every plain file of the home as one text, the index left out: what a search of the files would read."""
    return "\n".join(
        each.read_text(encoding="utf-8", errors="replace")
        for each in sorted(crossings.rglob("*"))
        if each.is_file() and not each.name.startswith("store.db")
    )


def hull(folder: Path, answer: str = "Grey", **more) -> tuple[Path, Path]:
    """A home whose session asked of the hull's colour in a dialog, saying so first, and was answered."""
    call = asks(K, 10, {HULL: ["Grey", "White"]}, text="I will ask you about the hull.")
    return home(folder, rows=[*ROWS, call, answers(L, 11, {HULL: answer}, **more)])


def test_an_answered_dialog_is_kept_under_one_id_in_a_file_of_its_own(tmp_path):
    crossings, path = hull(tmp_path)
    assert asked_file(crossings) == [
        {
            "uuid": L + WHOLE,
            "id": L,
            "session": "session-",
            "at": "2026-11-11T09:11:00.000Z",
            "asked": [{"question": HULL, "answer": "Grey"}],
        }
    ]
    page = (crossings / "said" / "session-.jsonl").read_text(encoding="utf-8")
    assert "I will ask you about the hull." in page and HULL not in page  # the session's words, and no call of its
    assert "White" not in files_of(crossings) and "About Grey" not in files_of(crossings)  # no option not picked
    assert store.archive(path, crossings, whole=True) == 0 and len(asked_file(crossings)) == 1  # never written twice
    held = store.status(crossings)
    assert (held["his"], held["session"], held["asked"]) == (2, 3, 1)  # counted as no message of either voice
    db = store._open(crossings)
    assert [each["id"] for each in store.said_in(db, "session-")] == [A, B, D, E, K]
    assert db.execute("select id, session, at, text from asked").fetchall()[0][:] == (
        L,
        "session-",
        "2026-11-11T09:11:00.000Z",
        f"Asked: {HULL}\nAnswered: Grey",
    )
    db.close()


def test_the_archives_pages_are_the_same_with_an_answered_dialog_beside_them_as_without_one(tmp_path):
    """What a make before the answered dialogs reads of a home: the pages, which an answered dialog adds nothing to,
    and the small files it knew, which hold no word of one."""
    call = asks(K, 10, {HULL: ["Grey", "White"]}, text="I will ask you about the hull.")
    said = row(
        "assistant", K, 10, [{"type": "text", "text": "I will ask you about the hull."}]
    )  # the same, and no call
    with_one, _ = home(tmp_path / "with", rows=[*ROWS, call, answers(L, 11, {HULL: "Grey"})])
    without, _ = home(tmp_path / "without", rows=[*ROWS, said])
    assert asked_file(with_one) and not asked_file(without)
    for page in ("said/session-.jsonl", "hand-over.md"):
        assert (with_one / page).read_bytes() == (without / page).read_bytes(), page
    assert [each.name for each in store.said_pages(with_one)] == ["session-.jsonl"]  # the file beside it is no page
    known = sorted(each.name for each in with_one.iterdir() if each.name not in ("store.db", "said"))
    assert known == sorted(each.name for each in without.iterdir() if each.name not in ("store.db", "said"))
    assert HULL not in "".join(
        each.read_text(encoding="utf-8") for each in with_one.iterdir() if each.is_file() and each.suffix != ".db"
    )


def test_a_dialog_in_words_gives_each_answer_its_note_and_what_was_typed_in_place_of_one():
    held = {
        "asked": [{"question": HULL, "answer": "Grey", "note": "Two coats."}, {"question": MAST, "answer": "In May"}],
        "response": "Ask the yard first.",
    }
    assert store.exchanged(held) == (
        f"Asked: {HULL}\nAnswered: Grey\nNoted beside it: Two coats.\nAsked: {MAST}\nAnswered: In May\n"
        "Typed in place of an answer, to the dialog as a whole: Ask the yard first."
    )
    assert store.exchanged({"asked": [], "response": "Later."}) == (
        "Typed in place of an answer, to the dialog as a whole: Later."
    )


def test_an_answered_dialog_is_given_whole_by_its_id_through_the_door(tmp_path):
    crossings, _ = hull(tmp_path)
    shown = door(crossings, "thread", L)
    assert shown.startswith(f"thread of `{L}`: an answered dialog and 2 messages, in the order they were said\n"), shown
    assert f"`{L}` an answered dialog, 2026-11-11 09:11 UTC, the one you named:" in shown
    assert f"    > Asked: {HULL}\n    > Answered: Grey\n" in shown
    assert shown.index(f"`{K}` the session") < shown.index(f"`{L}` an answered dialog")  # in its place, by its time
    alone = door(crossings, "thread", L, "--around", "0")
    assert alone.startswith(f"thread of `{L}`: an answered dialog, in the order they were said\n") and K not in alone
    assert door(crossings, "thread", L + WHOLE).count("the one you named") == 1  # by its whole id too
    assert HULL not in door(crossings, "thread", K, "--around", "5")  # a message's thread gives no answered dialog
    paired = door(crossings, "thread", L, "--role", "pair:them")
    assert paired == (
        f"thread of `{L}` with the role `pair:them`: `{L}` is an answered dialog, which stands in no turn; "
        f"thread `{L}` gives it."
    )


def test_a_thread_of_an_answered_dialog_gives_its_neighbours_as_a_messages_thread_does(tmp_path):
    """A thread gives what stood before and after the one it is asked of, two to each side unless asked otherwise,
    and that one alone where none is asked for. An answered dialog is threaded the same way."""
    call = asks(K, 10, {HULL: ["Grey", "White"]}, text="I will ask you about the hull.")
    crossings, _ = home(
        tmp_path, rows=[*ROWS, call, answers(L, 11, {HULL: "Grey"}), row("user", N, 12, "And the mast?")]
    )

    def head(uid: str, *more: str) -> str:
        return door(crossings, "thread", uid, *more).splitlines()[0].split(": ", 1)[1]

    assert head(E) == "5 messages, in the order they were said"  # a message: two before it and two after
    assert head(L) == "an answered dialog and 3 messages, in the order they were said"  # two before, and the one after
    assert head(E, "--around", "1") == "3 messages, in the order they were said"
    assert head(L, "--around", "1") == "an answered dialog and 2 messages, in the order they were said"
    assert head(E, "--around", "0") == "1 message, in the order they were said"  # alone, where none is asked for
    assert head(L, "--around", "0") == "an answered dialog, in the order they were said"
    shown = door(crossings, "thread", L, "--around", "1")
    assert [line.split("`")[1] for line in shown.splitlines() if line[:1].isdigit()] == [K, L, N]  # in the order said


def test_a_pair_asked_of_an_answered_dialog_is_answered_in_a_sentence_as_a_turn_with_no_pair_is(tmp_path):
    """Asked with a role, a message that stands in no such pair is answered in one sentence that names the call
    which gives what there is. An answered dialog stands in no turn, and is answered the same way."""
    crossings, _ = hull(tmp_path)
    first = door(crossings, "thread", A, "--role", "pair:me")  # the session's first turn answers none of the person's
    assert "\n" not in first and first.endswith(
        "so there is no such pair; the role `pair:them` gives the pair it heads."
    )
    for role in ("pair:them", "pair:me"):
        asked = door(crossings, "thread", L, "--role", role)
        assert asked == (
            f"thread of `{L}` with the role `{role}`: `{L}` is an answered dialog, which stands in no turn; "
            f"thread `{L}` gives it."
        ), asked


def test_an_answered_dialog_stands_among_its_sessions_messages_by_its_time(tmp_path):
    later = row("user", N, 12, "And the mast?")
    late = answers(M, 13, {HULL: "W" * 7000})
    crossings, _ = home(
        tmp_path,
        rows=[*ROWS, asks(K, 10, {HULL: ["Grey", "White"]}), answers(L, 11, {HULL: "Grey"}), later, late],
    )
    shown = door(crossings, "thread", L, "--around", "1")
    assert (
        shown.index(f"`{E}` the session") < shown.index(f"`{L}` an answered dialog") < shown.index(f"`{N}` the person")
    )
    long = door(crossings, "thread", M, "--around", "1")  # whole, however long: an answer is never cut
    assert len("W" * 7000) > store.WHOLE and "W" * 7000 in long and " […]" not in long
    untimed = answers(M, 13, {HULL: "White"})
    del untimed["timestamp"]
    crossings, _ = home(tmp_path / "untimed", rows=[*ROWS, asks(K, 10, {HULL: ["Grey", "White"]}), untimed])
    alone = door(crossings, "thread", M)  # one that bears no time has no place among the messages
    assert (
        alone.startswith(f"thread of `{M}`: an answered dialog, in the order they were said\n") and "no time" in alone
    )


def test_a_long_neighbour_of_an_answered_dialog_is_cut_as_a_threads_neighbour_is(tmp_path):
    crossings, _ = home(
        tmp_path,
        rows=[
            *ROWS,
            row("user", N, 9, "n" * 900),
            asks(K, 10, {HULL: ["Grey", "White"]}),
            answers(L, 11, {HULL: "Grey"}),
        ],
    )
    shown = door(crossings, "thread", L, "--around", "1")
    assert "n" * store.NEAR + " […]" in shown and "n" * (store.NEAR + 1) not in shown


def test_a_search_through_the_door_finds_an_answered_dialog_by_its_words(tmp_path):
    crossings, _ = hull(tmp_path)
    found = door(crossings, "find", "which colour")  # words no message holds
    assert f"\n\nAnswered dialogs:\n- `{L}` an answered dialog, 2026-11-11 09:11 UTC: " in found, found
    assert "[colour]" in found and found.endswith("For any of these in its place: thread <id>.")
    assert "these hold some of them" not in found and "Said:" not in found
    both = door(crossings, "find", "hull grey")  # a message of the person's holds them too
    assert f"- `{D}` the person" in both and f"- `{L}` an answered dialog" in both
    some = door(crossings, "find", "colour mooring hull")  # no message holds them all, and no answered dialog either
    assert "Answered dialogs" not in some and "these hold some of them" in some
    assert "Answered dialogs" not in door(crossings, "find", "colour hull painted spring")  # it holds three of four
    assert "That is a miss, not a no" in door(crossings, "find", "which colour", "--voice", "their")  # neither voice's
    miss = door(crossings, "find", "colur")
    assert "That is a miss, not a no" in miss and "colour (1)" in miss  # its words are among the nearest there
    letters = door(crossings, "find", "olou")  # a run of letters inside a word, as a search of the files finds it
    assert f"- `{L}` an answered dialog" in letters and "[olou]" in letters


def test_a_miss_under_a_voice_filter_names_no_word_of_an_answered_dialog_alone(tmp_path):
    """Guard: the words of answered dialogs were counted with the words of messages, so a search that asked for one
    voice, which finds no answered dialog, named on a miss a word that only an answered dialog holds. Under a voice
    filter a miss is what it was before answered dialogs were kept."""
    crossings, _ = hull(tmp_path)
    near = "Nearest words that are there: "
    assert near + "colour (1)." in door(crossings, "find", "colur")  # no voice asked for: it could be found
    for voice in ("their", "session"):
        missed = door(crossings, "find", "colur", "--voice", voice)
        assert "That is a miss, not a no" in missed and "colour" not in missed, voice
    # a word a message holds too is named under a filter by the messages that hold it, and not by the dialog
    assert near + "hull (3)." in door(crossings, "find", "hulk")
    assert near + "hull (2)." in door(crossings, "find", "hulk", "--voice", "their")
    # and as before answered dialogs, a word only the other voice said is still named
    assert near + "remind (1)." in door(crossings, "find", "remnd", "--voice", "their")
    db = store._open(crossings)
    assert dict(db.execute("select term, n from asked_word"))["colour"] == 1
    assert not db.execute("select 1 from word where term = 'colour'").fetchone()  # counted apart
    db.close()


def test_a_search_gives_an_answered_dialog_whole_and_never_a_stretch_of_it(tmp_path):
    """A message found is shown by a stretch around the words. An answered dialog is not: its question without its
    answer, or its answer without its end, could be taken for the whole."""
    long = "Grey above the waterline. " + "And two coats of it, slowly. " * 60 + "No: white all over, keel too."
    crossings, _ = hull(tmp_path, answer=long)
    for words in ("waterline", "keel", "aterlin"):  # at its head, at its end, and by a run of letters
        found = door(crossings, "find", words)
        assert f"- `{L}` an answered dialog" in found, words
        assert f"Asked: {HULL}" in found.replace("[", "").replace("]", ""), words
        assert "No: white all over, keel too." in found.replace("[", "").replace("]", ""), words
        assert " … " not in found and " …" not in found.split("Answered dialogs")[1], words
        assert found.endswith("For any of these in its place: thread <id>."), words  # no excerpt among them
    far = "Grey. " + "w" * 12500 + " keel"
    crossings, _ = hull(tmp_path / "far", answer=far)
    named = door(crossings, "find", "keel")  # one the answer has no room for is named, and not cut to fit
    assert f"Not given for room: {L}." in named and "wwww" not in named and len(named) <= 12000


def test_an_answered_dialog_that_holds_every_word_is_said_so_where_the_messages_hold_some(tmp_path):
    crossings, _ = hull(tmp_path)
    found = door(crossings, "find", "which colour painted")  # a message holds "paint", and the dialog all three
    assert "these hold some of them" in found and f"- `{D}` the person" in found
    assert f"\n\nAnswered dialogs (holding all of these words):\n- `{L}` an answered dialog" in found, found


def test_a_label_can_rest_on_an_answered_dialog(tmp_path):
    crossings, _ = hull(tmp_path)
    marked = store.mark(crossings, "work", "both", "The hull is to be grey: chosen in a dialog.", [L])
    assert marked["written"], marked
    assert store.status(crossings)["states"]["unresolved"] == 0  # it rests on what the home holds
    shown = door(crossings, "thread", L, "--around", "0")
    assert f"(labels: {marked['id']})" in shown and "Labels resting here:" in shown
    assert f"(labels: {marked['id']})" in door(crossings, "find", "colour hull")
    refused = store.mark(crossings, "work", "both", "It rests on nothing.", ["0f0f0f0f"])
    assert not refused["written"]


def test_a_strike_of_an_answered_dialogs_id_takes_it_out_of_the_homes_files(tmp_path):
    crossings, path = hull(tmp_path)
    label = store.mark(crossings, "work", "both", "The hull is to be grey.", [L])["id"]
    out = store.strike(crossings, L)
    assert out["struck"] and out["removed"] == 1 and out["resting"] == [label], out
    assert asked_file(crossings) == [] and HULL not in files_of(crossings)
    assert L + WHOLE in (crossings / "struck.txt").read_text(encoding="utf-8")  # by its whole id, so it stays out
    assert door(crossings, "thread", L) == f"thread of `{L}`: no such message in the store."
    assert store.archive(path, crossings, whole=True) == 0 and asked_file(crossings) == []  # and never comes back
    assert store.status(crossings)["asked"] == 0
    assert not store.strike(crossings, L)["struck"]  # nothing is named so any more


def test_a_strike_of_a_session_takes_its_answered_dialogs(tmp_path):
    crossings, path = hull(tmp_path, answer="password: hunter2hunter2")
    assert L in (crossings / "flagged.txt").read_text(encoding="utf-8")
    out = store.strike(crossings, "session:session-")
    assert out["struck"] and asked_file(crossings) == []
    assert L + WHOLE in (crossings / "struck.txt").read_text(encoding="utf-8")  # by its whole id, beside the session
    assert "hunter2" not in files_of(crossings)
    assert L not in (crossings / "flagged.txt").read_text(encoding="utf-8")
    again = path.with_name("another-0002.jsonl")  # a resume under another name repeats the rows, and brings none back
    again.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    assert store.archive(again, crossings) == 0 and asked_file(crossings, "another-") == []


def test_a_session_that_holds_an_answered_dialog_alone_is_struck_by_its_name(tmp_path):
    rows = [asks(K, 10, {HULL: ["Grey", "White"]}), answers(L, 11, {HULL: "Grey"})]
    crossings, _ = home(tmp_path, rows=rows)
    held = store.status(crossings)
    assert (held["his"], held["session"], held["asked"]) == (0, 0, 1)
    assert "holds nothing yet" not in door(crossings, "status") and "nothing yet" not in door(
        crossings, "status", "--short"
    )
    assert store.matches(crossings, "session:session-") and store.matches(crossings, L)
    assert store.strike(crossings, "session:session-")["struck"] and asked_file(crossings) == []


def test_an_id_a_message_and_an_answered_dialog_share_names_neither_alone(tmp_path):
    twin = row("user", L, 12, "Grey it is.")
    twin["uuid"] = L + "-1111-4000-8000-000000000000"
    crossings, _ = home(
        tmp_path, rows=[*ROWS, asks(K, 10, {HULL: ["Grey", "White"]}), answers(L, 11, {HULL: "Grey"}), twin]
    )
    shared = door(crossings, "thread", L)
    assert shared.startswith(f"thread of `{L}`: two messages share that id; ask for one of them, "), shared
    assert f"`{L}-0`" in shared and f"`{L}-1`" in shared
    assert "an answered dialog, 2026-11-11 09:11 UTC, the one you named" in door(crossings, "thread", f"{L}-0")
    assert "the person, 2026-11-11 09:12 UTC, the one you named" in door(crossings, "thread", f"{L}-1")
    refused = store.strike(crossings, L)
    assert not refused["struck"] and len(refused["twins"]) == 2, refused
    assert store.strike(crossings, L + WHOLE)["struck"] and asked_file(crossings) == []
    assert [each["id"] for each in store._archived(crossings)].count(L) == 1  # the message of that id is kept


def test_an_answer_given_while_the_switch_was_off_is_never_kept(tmp_path):
    crossings, path = home(tmp_path)
    (crossings / "off.txt").write_text(
        off.HEAD + "2026-11-11T09:10:30.000000+00:00 2026-11-11T09:11:30.000000+00:00\n", encoding="utf-8"
    )
    more = [
        asks(K, 10, {HULL: ["Grey", "White"]}),  # asked on the record,
        answers(L, 11, {HULL: "Grey"}),  # and answered while the switch was off
        asks(M, 11, {MAST: ["In March", "In May"]}, call="toolu_ask_0002"),  # asked while it was off,
        answers(N, 12, {MAST: "In May"}, call="toolu_ask_0002"),  # and answered once it was on again
    ]
    with path.open("a", encoding="utf-8") as handle:
        handle.write("".join(json.dumps(each) + "\n" for each in more))
    assert store.archive(path, crossings) == 0 and asked_file(crossings) == []
    assert {L + WHOLE, M + WHOLE} <= off.unsaid(crossings)  # by id alone
    assert HULL not in files_of(crossings) and MAST not in files_of(crossings)
    assert store.archive(path, crossings, whole=True) == 0 and asked_file(crossings) == []


def test_nothing_of_a_dialog_is_kept_from_a_session_no_person_sits_in_or_from_a_subagent(tmp_path):
    crossings, path = home(tmp_path)
    rows = [asks(K, 10, {HULL: ["Grey", "White"]}), answers(L, 11, {HULL: "Grey"})]
    sdk = path.with_name("unseated0003.jsonl")
    sdk.write_text("".join(json.dumps(each) + "\n" for each in rows), encoding="utf-8")
    assert store.unattended(sdk, crossings) == 1  # the result's id, and nothing of its words
    assert (crossings / "unattended.txt").read_text(encoding="utf-8").count(L + WHOLE) == 1
    resumed = path.with_name("resumed-0004.jsonl")  # a person's session that repeats those rows under their ids
    resumed.write_text(sdk.read_text(encoding="utf-8"), encoding="utf-8")
    assert store.archive(resumed, crossings) == 0 and asked_file(crossings, "resumed-") == []
    beneath = path.with_name("beneath-0005.jsonl")
    beneath.write_text("".join(json.dumps({**each, "isSidechain": True}) + "\n" for each in rows), encoding="utf-8")
    assert store.archive(beneath, crossings) == 0 and asked_file(crossings, "beneath-") == []
    assert HULL not in files_of(crossings)
    handed = path.with_name("handed--0006.jsonl")  # handed to the door by the person: taken as it is
    handed.write_text(sdk.read_text(encoding="utf-8"), encoding="utf-8")
    assert store.archive(handed, crossings, taken=True) == 1 and len(asked_file(crossings, "handed--")) == 1


SPAN = "2026-11-11T09:10:30.000000+00:00 2026-11-11T09:11:30.000000+00:00\n"  # off from 09:10:30 to 09:11:30


def more(path: Path, *rows: dict) -> None:
    """These rows, added to a transcript as a session goes on."""
    with path.open("a", encoding="utf-8") as handle:
        handle.write("".join(json.dumps(each) + "\n" for each in rows))


def test_another_tools_result_of_the_same_shape_leaves_no_id(tmp_path):
    """Guard: a result of the dialog's shape was noted by its id whatever tool it came from, in a session no person
    sits in and while the switch was off. Only the result of a question dialog's own call is noted."""
    call, result = asks(K, 10, {HULL: ["Grey", "White"]}, tool="mcp__harbour__ask"), answers(L, 11, {HULL: "Grey"})
    crossings, path = home(tmp_path)
    sdk = path.with_name("unseated0003.jsonl")
    more(sdk, call, result)
    assert store.unattended(sdk, crossings) == 0 and not (crossings / "unattended.txt").exists()
    split = path.with_name("unseated0004.jsonl")  # the same, read in two: its call, and later its result
    more(split, call)
    assert store.unattended(split, crossings) == 0
    more(split, result)
    assert store.unattended(split, crossings) == 0 and not (crossings / "unattended.txt").exists()
    (crossings / "off.txt").write_text(off.HEAD + SPAN, encoding="utf-8")
    more(path, call, result)  # its call on the record, its result while the switch was off
    assert store.archive(path, crossings) == 0 and off.unsaid(crossings) == set()
    again, path = home(tmp_path / "split")
    (again / "off.txt").write_text(off.HEAD + SPAN, encoding="utf-8")
    more(path, call)
    assert store.archive(path, again) == 0
    more(path, result)
    assert store.archive(path, again) == 0 and off.unsaid(again) == set() and asked_file(again) == []


def test_an_answer_kept_out_stays_out_through_a_resume_and_a_split_reading(tmp_path):
    """What is truly kept out stays out, however the reading was split and whatever transcript repeats the rows:
    an answer given while the switch was off, the answer to a question asked while it was off, and the result of a
    dialog in a session no person sits in."""
    call, result = asks(K, 10, {HULL: ["Grey", "White"]}), answers(L, 11, {HULL: "Grey"})
    # answered while the switch was off, its call read in an earlier pass than its result
    crossings, path = home(tmp_path / "answered")
    (crossings / "off.txt").write_text(off.HEAD + SPAN, encoding="utf-8")
    more(path, call)
    assert store.archive(path, crossings) == 0
    more(path, result)
    assert store.archive(path, crossings) == 0 and asked_file(crossings) == []
    assert L + WHOLE in off.unsaid(crossings)  # known for an answer once it is read with its call: noted by its id
    resumed = path.with_name("another-0002.jsonl")  # a resume under another name repeats every row
    resumed.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    assert store.archive(resumed, crossings) == 0 and asked_file(crossings, "another-") == []
    assert store.archive(resumed, crossings, whole=True) == 0 and HULL not in files_of(crossings)
    # asked while the switch was off and answered once it was on again, read in two passes
    late_call = asks(M, 11, {MAST: ["In March", "In May"]}, call="toolu_ask_0002")
    late = answers(N, 12, {MAST: "In May"}, call="toolu_ask_0002")
    crossings, path = home(tmp_path / "asked")
    (crossings / "off.txt").write_text(off.HEAD + SPAN, encoding="utf-8")
    more(path, late_call)
    assert store.archive(path, crossings) == 0 and M + WHOLE in off.unsaid(crossings)  # the call, by its id
    more(path, late)
    assert store.archive(path, crossings) == 0 and asked_file(crossings) == []
    resumed = path.with_name("another-0002.jsonl")
    resumed.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    assert store.archive(resumed, crossings) == 0 and asked_file(crossings, "another-") == []
    assert MAST not in files_of(crossings)
    # in a session no person sits in, its call read in an earlier pass than its result
    crossings, path = home(tmp_path / "unseated")
    sdk = path.with_name("unseated0003.jsonl")
    more(sdk, call)
    assert store.unattended(sdk, crossings) == 0  # a call alone is no result, and nothing of it is noted
    more(sdk, result)
    assert store.unattended(sdk, crossings) == 1  # read again with its call: the dialog's own result
    assert (crossings / "unattended.txt").read_text(encoding="utf-8").count(L + WHOLE) == 1
    resumed = path.with_name("resumed-0004.jsonl")  # a person's session that repeats those rows under their ids
    resumed.write_text(sdk.read_text(encoding="utf-8"), encoding="utf-8")
    assert store.archive(resumed, crossings) == 0 and asked_file(crossings, "resumed-") == []
    assert HULL not in files_of(crossings)


def test_an_answered_dialog_that_looks_like_it_holds_a_key_is_noted_by_its_id(tmp_path):
    crossings, _ = hull(tmp_path, answer="Use this. password: hunter2hunter2")
    assert (crossings / "flagged.txt").read_text(encoding="utf-8").splitlines()[-1] == L
    assert store.status(crossings)["flagged"] == [L]


def test_a_result_whose_call_stands_before_where_the_reading_began_is_read_with_it(tmp_path):
    crossings, path = home(tmp_path)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(asks(K, 10, {HULL: ["Grey", "White"]})) + "\n")
    assert store.archive(path, crossings) == 0  # the call alone: nothing is kept of it
    assert asked_file(crossings) == [] and HULL not in files_of(crossings)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(answers(L, 11, {HULL: "Grey"})) + "\n")
    assert store.archive(path, crossings) == 1 and [each["id"] for each in asked_file(crossings)] == [L]
    assert store.refresh(crossings) is False  # an answered dialog is never added to an index: it is made whole
    assert f"- `{L}` an answered dialog" in door(crossings, "find", "colour hull")
    with path.open("a", encoding="utf-8") as handle:  # a result of that shape that answers no call at all
        handle.write(json.dumps(answers(M, 12, {MAST: "In May"}, call="toolu_ask_0009")) + "\n")
    assert store.archive(path, crossings) == 0 and len(asked_file(crossings)) == 1
    assert store.archive(path, crossings) == 0  # and the reading does not begin again for it


def test_a_home_that_holds_an_answered_dialog_still_has_new_messages_added_to_its_index(tmp_path):
    crossings, path = hull(tmp_path)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row("user", N, 12, "And the mast is to be oiled.")) + "\n")
    assert store.archive(path, crossings) == 1
    assert store.refresh(crossings) is True  # added to, and not made again
    assert f"- `{N}` the person" in door(crossings, "find", "mast oiled")
    assert f"- `{L}` an answered dialog" in door(crossings, "find", "colour hull")


def test_another_tools_result_of_the_same_shape_is_not_kept(tmp_path):
    other = asks(K, 10, {HULL: ["Grey", "White"]}, tool="mcp__harbour__ask")
    crossings, path = home(tmp_path, rows=[*ROWS, other, answers(L, 11, {HULL: "Grey"})])
    assert asked_file(crossings) == [] and not (crossings / "said" / "session-.asked").exists()
    kept = files_of(crossings)
    assert HULL not in kept and "file-a" not in kept and "ls -la" not in kept  # no tool's call, and no tool's result
    assert "private reasoning" not in kept
    assert store.status(crossings)["asked"] == 0 and "answered dialog" not in door(crossings, "status")
    assert store.archive(path, crossings, whole=True) == 0


def test_a_pickers_approval_is_not_kept(tmp_path):
    crossings, _ = home(tmp_path, rows=[*ROWS, row("user", K, 10, APPROVAL), row("user", L, 11, "Carry on.")])
    kept = files_of(crossings)
    assert "I approved the plan" not in kept and "Should the hull be painted grey?" not in kept
    assert asked_file(crossings) == [] and [each["id"] for each in store._archived(crossings)] == [A, B, D, E, L]
    assert store.status(crossings)["asked"] == 0


def test_the_status_says_how_many_answered_dialogs_are_kept_where_any_is(tmp_path):
    crossings, _ = hull(tmp_path)
    assert " It holds 1 answered dialog, kept apart from both voices." in door(crossings, "status")
    assert door(crossings, "status", "--short").splitlines()[0].endswith(" 1 answered dialog.")
    none, _ = home(tmp_path / "none")
    assert "answered dialog" not in door(none, "status") and "answered dialog" not in door(none, "status", "--short")


def test_a_second_copy_of_a_home_holds_its_answered_dialogs(tmp_path):
    crossings, _ = hull(tmp_path)
    assert crossings / "said" / "session-.asked" in second.plain(crossings)


def test_a_line_of_the_file_that_is_no_answered_dialog_is_passed_over(tmp_path):
    crossings, _ = hull(tmp_path)
    page = crossings / "said" / "session-.asked"
    good = json.loads(page.read_text(encoding="utf-8"))
    odd = [
        "not json",
        json.dumps(["no object"]),
        json.dumps({**good, "uuid": 7}),
        json.dumps({**good, "id": None}),
        json.dumps({**good, "session": 1}),
        json.dumps({**good, "at": 5}),
        json.dumps({**good, "response": 5}),
        json.dumps({**good, "asked": "no list"}),
        json.dumps({**good, "asked": ["no object"]}),
        json.dumps({**good, "asked": [{"question": 1, "answer": "Grey"}]}),
        json.dumps({**good, "asked": [{"question": HULL, "answer": 1}]}),
        json.dumps({**good, "asked": [{"question": HULL, "answer": "Grey", "note": 1}]}),
        json.dumps({**good, "asked": []}),
        json.dumps({**good, "asked": [], "response": "  "}),
        json.dumps({**good, "asked": [{"question": HULL}]}),  # a question alone: nothing of the person's
        json.dumps({**good, "asked": [{"question": HULL, "answer": ""}], "response": ""}),
    ]
    typed = {**good, "uuid": M + WHOLE, "id": M, "asked": [], "response": "Ask the yard."}
    page.write_text(
        "\n".join([*odd, "", json.dumps(good), json.dumps(good), json.dumps(typed)]) + "\n", encoding="utf-8"
    )
    rows, unread = store.dialogs(crossings)
    assert [each["id"] for each in rows] == [L, L, M] and unread == len(odd)
    held = store.build(crossings)
    assert held["asked"] == 2 and held["unread"] == len(odd)  # one kept twice is the first of its lines
    shown = door(crossings, "thread", M, "--around", "0")
    assert "Typed in place of an answer, to the dialog as a whole: Ask the yard." in shown


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
            try:
                test(folder) if test.__code__.co_argcount else test()
            finally:  # a test that fails leaves nothing behind either
                sweep(folder)
            print("ok", name)
