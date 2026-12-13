"""The handles a session reaches for: whose words a paste is, a forgiving find, the room, a line
left at the door, and what was pulled. No model, no network.

Run with pytest, or without it:  python3 tests/test_handles.py
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_edges import set_to  # noqa: E402
from test_serve import said as served  # noqa: E402
from test_store import ROWS, A, B, D, E, at_terminal, home, row, sweep  # noqa: E402  (and its data folder: no test reaches the real home)

from crossing import count, door, frame, hook, store, transcript  # noqa: E402

PASTED = "Estimate for the hull: two coats of grey.\n\n| a | table |\n\nReady by the end of March."
WITH_PASTE = f'Here is what the yard sent back.\n\n<pasted_content id="3d0c">\n{PASTED}\n</pasted_content id="3d0c">'
ONLY_PASTE = f'<pasted_content id="77aa">{PASTED}</pasted_content id="77aa">'
DAY = "2026-11-12"  # the day of the made-up labels a pinned frame is made of


def through(*argv: str) -> tuple[int, str]:
    """The door, in this process."""
    out = io.StringIO()
    with at_terminal(), contextlib.redirect_stdout(out):  # the person's own shell
        code = door.main(list(argv))
    return code, out.getvalue()


# --- whose words a paste is ------------------------------------------------------------------


def test_what_the_person_pasted_is_not_what_the_person_said(tmp_path):
    """A paste under a line of the person's own is someone else's words that the person handed
    over. Held as the person's, all of it would be counted and quoted as theirs."""
    typed, pastes = transcript.unpasted(WITH_PASTE)
    assert typed.split() == "Here is what the yard sent back. [pasted: 84 characters]".split() and pastes == [PASTED]
    assert transcript.person(row("user", "11111111", 10, WITH_PASTE)) == ["Here is what the yard sent back."]
    assert transcript.person(row("user", "22222222", 11, ONLY_PASTE)) == []  # nothing of his to count
    assert transcript.person(row("user", "22222222", 11, ONLY_PASTE), whole=True) == [ONLY_PASTE]  # and still kept
    assert (
        transcript.person(row("user", "33333333", 12, "<system-reminder>not his</system-reminder>"), whole=True) == []
    )

    rows = ROWS + [row("user", "11111111", 10, WITH_PASTE), row("user", "22222222", 11, ONLY_PASTE)]
    crossings, path = home(tmp_path, rows)
    held = store.status(crossings)
    assert (held["his"], held["session"], held["pasted"]) == (4, 2, 2)
    kept = (crossings / "said" / "session-.jsonl").read_text(encoding="utf-8")
    assert "Estimate for the hull" in kept  # the archive keeps the message as it was sent

    out = store.thread(crossings, "11111111", 1)
    said = {s["id"]: s for s in out["said"]}
    assert said["11111111"]["voice"] == "his"
    assert said["11111111"]["text"] == "Here is what the yard sent back.\n\n[pasted: 84 characters]"
    assert said["11111111+1"]["voice"] == "pasted" and said["11111111+1"]["text"] == PASTED
    found = store.find(crossings, "estimate coats")
    assert {s["voice"] for s in found["said"]} == {"pasted"} and store.find(crossings, "estimate", voice="his")[
        "said"
    ] == []
    shown = through("thread", "11111111+1", "--around", "0", "--cwd", str(crossings.parent))[1]
    assert "`11111111+1` pasted by the person" in shown and "the one you named" in shown
    assert "2 pasted texts, kept apart" in through("status", "--cwd", str(crossings.parent))[1]

    # What the person's voice is counted as, at a cut, is the typed words alone.
    c = count.count(path, "A summary that holds: Here is what the yard sent back.")
    assert c["person"]["chars"] == sum(len(t) for r in rows for t in transcript.person(r))
    assert "Estimate for the hull" not in frame.compose(crossings)

    assert store.strike(crossings, "11111111+1") == {
        "struck": False,
        "why": "a pasted text is struck with the message it came in: strike 11111111",
    }
    assert store.strike(crossings, "11111111")["struck"] is True
    assert (
        "Estimate for the hull: two coats"
        not in (crossings / "said" / "session-.jsonl").read_text(encoding="utf-8").split("22222222")[0]
    )
    assert store.status(crossings)["pasted"] == 1


# --- a forgiving grip -------------------------------------------------------------------------


def said_ids(crossings: Path, words: str, **more) -> list[str]:
    return [s["id"] for s in store.find(crossings, words, **more)["said"]]


def test_the_labels_resting_on_a_message_are_named_in_the_order_they_were_written(tmp_path):
    """Guard: `thread` and `find` named the labels resting on a message in the order of their keys as text, so that
    W10 to W13 stood before W2: "(labels: W1, W10, W11, W12, W13, W2, W3, …)". They are named in the order they were
    written, as a pair and the labels themselves always named them."""
    crossings, _ = home(tmp_path)
    for n in range(2, 14):
        assert store.mark(crossings, "work", "session", f"Work {n} on the hull.", [D], day="2026-11-11")["written"]
    written = f"(labels: {', '.join(f'W{n}' for n in range(1, 14))})"
    cwd = ("--cwd", str(crossings.parent))
    named = [line for line in through("thread", D, *cwd)[1].splitlines() if "the one you named" in line]
    assert len(named) == 1 and written in named[0], named
    found = [line for line in through("find", "spring", *cwd)[1].splitlines() if f"`{D}`" in line]
    assert len(found) == 1 and written in found[0], found


def test_find_says_where_it_shows_an_excerpt_that_the_record_holds_the_message_whole(tmp_path):
    """Guard: `find` showed a long message as a stretch around the word, cut where "…" stands, and closed with "For any
    of these in its place: thread <id>.", so that a session told the person the rest "is cut off in the record". Where
    it shows a message in part it closes now with a sentence that says these are excerpts and that `thread` gives the
    message whole; where every match is shown whole, with the line it always had."""
    long = (
        "The old paint comes off the hull, plank by plank, before anything else. " * 6
        + "The keel wants varnish. "
        + ("Then the hull is washed and left to dry for a week, and painted grey after. " * 6)
    )
    crossings, _ = home(tmp_path, rows=[*ROWS, row("user", "f0f0f0f0", 9, long)])
    with set_to(CLAUDE_PROJECT_DIR=str(crossings.parent)):
        cut, whole = served("find", words="varnish")[0], served("find", words="Tern")[0]
    assert "- `f0f0f0f0` the person, 2026-11-11 09:09 UTC: … " in cut and cut.count("…") >= 2, cut
    assert cut.endswith(
        "\n\nThese are excerpts where … stands; the record holds each message whole, and thread <id> gives it whole and "
        "in its place."
    ), cut
    assert "…" not in whole and whole.endswith("\n\nFor any of these in its place: thread <id>."), whole


def test_find_calls_a_stretch_an_excerpt_where_what_it_leaves_out_holds_no_word(tmp_path):
    """Guard: `find` took a stretch for the whole message where it held as many word characters as the message, so a
    long message cut where only marks were left out, a run of them before and after the words, was called whole and
    closed with "For any of these in its place: thread <id>.". The stretch itself says now whether it was cut, and the
    closing line follows it."""
    long = "!" * 200 + " The bilgePump is checked" + "!" * 200
    crossings, _ = home(tmp_path, rows=[*ROWS, row("user", "f1f1f1f1", 9, long)])
    hit = next(s for s in store.find(crossings, "bilge")["said"] if s["id"] == "f1f1f1f1")  # inside a longer word
    assert hit["part"].startswith("… ") and hit["part"].endswith(" …") and hit["whole"] is False, hit
    with set_to(CLAUDE_PROJECT_DIR=str(crossings.parent)):
        cut = served("find", words="bilge")[0]
    assert cut.endswith("\n\n" + door.EXCERPTS), cut


def test_find_calls_a_short_message_with_marks_of_its_own_whole(tmp_path):
    """Pin: a short message that holds marks of its own, "…" among them, is shown whole and closed with the line it
    always had, found by a word inside a longer one and by a word of its own alike."""
    short = "The deckPump … works?! (Yes, twice!!!)"
    crossings, _ = home(tmp_path, rows=[*ROWS, row("user", "f2f2f2f2", 9, short)])
    for words in ("deck", "works"):  # inside a longer word, and a word of the index's own
        hit = next(s for s in store.find(crossings, words)["said"] if s["id"] == "f2f2f2f2")
        assert hit["part"].replace("[", "").replace("]", "") == short and hit["whole"] is True, (words, hit)
        with set_to(CLAUDE_PROJECT_DIR=str(crossings.parent)):
            whole = served("find", words=words)[0]
        assert whole.endswith("\n\nFor any of these in its place: thread <id>."), whole


def test_find_takes_a_stem_a_star_and_a_phrase(tmp_path):
    """A word is found by its stem, a `*` takes every word that begins so, and quotes hold a phrase."""
    crossings, _ = home(tmp_path)
    assert said_ids(crossings, "painted") == [D]  # the message says "paint"
    assert said_ids(crossings, "reminded") == [E]  # the session said "remind"
    assert sorted(said_ids(crossings, "moor*")) == sorted([A, B]) and said_ids(crossings, "moor") == [A, B][
        :0
    ] + said_ids(crossings, "moor")
    assert (
        said_ids(crossings, '"hull grey"') == [D] and said_ids(crossings, '"grey hull"') == []
    )  # a phrase keeps its order
    assert (
        store.find(crossings, '"?!" ""')["said"] == [] and store.find(crossings, '""')["nearest"] == []
    )  # quotes with no word in them
    assert said_ids(crossings, "boat", limit=1) == [A]  # and never more than was asked for


def test_the_door_never_finds_less_than_a_search_of_the_files_would(tmp_path):
    """A word inside a longer one, as in bilgePump, is no word to an index. A plain search of the
    files finds it, so the door must too."""
    import sqlite3

    rows = ROWS + [
        row("user", "55555555", 20, "Reset the bilgePump timer, please."),
        row("assistant", "66666666", 21, "It pumped all night; a pump log helps."),
    ]
    crossings, _ = home(tmp_path, rows)
    texts = dict(sqlite3.connect(crossings / "store.db").execute("select id, text from said"))
    for word in sorted({w for text in texts.values() for w in re.findall(r"[a-z]{3,}", text.lower())}):
        by_search = {i for i, text in texts.items() if word in text.lower()}
        assert by_search <= set(said_ids(crossings, word, limit=1000)), word
    hit = [s for s in store.find(crossings, "pump")["said"] if s["id"] == "55555555"][0]
    assert "bilge[Pump] timer" in hit["part"] and hit["labels"] == []
    inside = store.find(crossings, "pring")  # the end of "spring": in a message and in a label, a word in neither
    assert [s["id"] for s in inside["said"]] == [D] and [label["id"] for label in inside["labels"]] == ["W1"]
    assert inside["labels"][0]["anchors"] == [D, E] and inside["labels"][0]["text"].startswith("The hull")
    assert store.find(crossings, "pring", voice="session")["said"] == []
    long = "word " * 40 + "needle" + " word" * 40
    assert store._part(long, ["needle"]).startswith("… ") and store._part(long, ["needle"]).endswith(" …")


def test_a_miss_names_the_nearest_words_that_are_there(tmp_path):
    crossings, _ = home(tmp_path)
    assert store.find(crossings, "moring")["nearest"] == [("mooring", 2)]
    said = through("find", "moring", "zeppelin", "--cwd", str(crossings.parent))[1]
    assert "That is a miss, not a no" in said and said.rstrip().endswith("Nearest words that are there: mooring (2).")
    assert "Nearest" not in through("find", "zeppelin", "--cwd", str(crossings.parent))[1]


def test_a_standing_line_that_only_shares_a_word_is_named_and_not_recited(tmp_path):
    """Where a label holds every word looked for, it is given. Where it merely shares one of them,
    a standing line about the person is named by its id and left alone: a search for something
    else is not to recite what was confided."""
    crossings, _ = home(tmp_path)
    project = str(crossings.parent)
    some = through("find", "Tern zeppelin", "--cwd", project)[1]
    labels_part = some.split("Said:")[0]
    assert (
        "- R1 (relation, theirs): a standing line about the two of you, not recited here; `labels R1` gives it."
        in labels_part
    )
    assert "lies at mooring" not in labels_part
    every = through("find", "Tern lies", "--cwd", project)[1]  # every word asked for is in it
    assert "- R1 (relation, theirs): Their boat is called Tern and lies at mooring 41. [aaaaaaaa, bbbbbbbb]" in every
    work = through("find", "hull zeppelin", "--cwd", project)[1]  # a label about the work is given either way
    assert "- W1 (work, both): The hull is to be painted grey in spring." in work


def test_labels_that_only_share_a_word_are_few_and_short(tmp_path):
    """A few words can find the one message meant and, beside it, many long labels that each
    share one small word. A door that talks too much is one a session stops reaching for."""
    crossings, _ = home(tmp_path)
    (crossings / "labels").mkdir()
    (crossings / "labels" / "2026-11-11.md").write_text(
        "| # | Label | Whose | Anchors |\n| --- | --- | --- | --- |\n"
        + "".join(
            f"| W{n} | The hull was looked at again on day {n}, "
            + "and looked at once more, " * 12
            + f"to no end. | both | `{D}` |\n"
            for n in range(2, 12)
        ),
        encoding="utf-8",
    )
    store.build(crossings)
    project = str(crossings.parent)
    some = through("find", "hull zeppelin", "--cwd", project)[1].split("Said:")[0]
    assert some.count("\n- W") == 3 and " […] [dddddddd]" in some and "5 more labels hold one of these words" in some
    every = through("find", "hull looked", "--cwd", project)[1].split("Said:")[0]
    assert every.count("\n- W") == 8 and "to no end. [dddddddd]" in every  # every word asked for: given whole


def test_find_gives_neighbours_and_stops_before_a_hit_that_does_not_fit(tmp_path):
    crossings, _ = home(tmp_path)
    project = str(crossings.parent)
    with set_to(CLAUDE_PROJECT_DIR=project):
        assert f"`{B}`" not in served("find", words="spring", around=True)[0]
        answer = served("find", words="spring", around=1)[0]
        assert answer.index(f"`{B}`") < answer.index(f"`{D}`") < answer.index(f"`{E}`")
        assert answer == through("find", "spring", "--around", "1", "--cwd", project)[1].strip()
    rows = [row("user", f"{i:08d}", i, "keel " + "x" * 1800) for i in range(20)]
    full, _ = home(tmp_path / "long", rows)
    hits = store.find(full, "keel", around=10)
    answer = door.show_find(hits)
    assert len(answer) <= 12000 and "Not given for room:" in answer
    assert hits["said"][-1]["name"] in answer.split("Not given for room:")[1]
    assert len(hits["said"][-1]["around"]) == 11
    assert " […]" in door.show_find(store.find(full, "keel", limit=1, around=1))
    assert len(door.show_find(store.find(full, "z" * 13000))) <= 12000
    assert len(door.show_find(store.find(full, "keel" + " " * 13000))) <= 12000


def test_key_lists_follow_the_request_past_forty_and_name_what_will_not_fit(tmp_path):
    crossings, _ = home(tmp_path)
    keys = [f"R{i}" for i in range(2, 48)]
    page = crossings / "hand-over.md"
    with page.open("a") as out:
        for key in keys:
            out.write(f"| {key} | A short line. | both | `{A}` |\n")
    store.build(crossings)
    project = str(crossings.parent)
    answer = through("labels", *keys, "--cwd", project)[1]
    assert re.findall(r"^- (R\d+)", answer, re.M) == keys
    assert len(store.listed(crossings, kind="relation")["labels"]) == 40
    page.write_text(page.read_text().replace("A short line.", "x" * 3900))
    store.build(crossings)
    answer = through("labels", *keys[:8], "--cwd", project)[1]
    assert len(answer) <= 24000 and answer.endswith("Not given for room: R8, R9.\n")


def test_find_counts_older_lines_without_spending_the_places_for_labels(tmp_path):
    crossings, _ = home(tmp_path)
    store.mark(crossings, "next", "session", "Varnish the rail.", [A])
    for _ in range(10):
        store.mark(crossings, "next", "session", "Varnish.", [A])
    assert "1 older line at the door holds" in door.show_find(store.find(crossings, "rail"))
    store.mark(crossings, "work", "session", "Varnish the deck.", [A])
    answer = door.show_find(store.find(crossings, "varnish"))
    assert "10 older lines at the door hold these words; the newest is N11." in answer
    assert "- N11 (" in answer and "- N1 (" not in answer and "- W2 (" in answer
    store.mark(crossings, "next", "session", "The deck is dry.", [A])
    answer = door.show_find(store.find(crossings, "arnis"))
    assert "11 older lines" in answer and "the newest is N12." in answer and "- N" not in answer
    assert "11 older lines" in door.show_find(store.find(crossings, "varnish zeppelin"))
    for _ in range(4):
        store.mark(crossings, "work", "session", "Varnish " + "x" * 3900, [D])
    answer = door.show_find(store.find(crossings, "varnish"))
    assert "11 older lines" in answer and "N12" not in answer.split("Not given for room:")[1]


def notices():
    text = '<cross-session-message from="skiff">hidden cargo</cross-session-message>'
    sent = dict(row("user", "11111111", 3, text), isMeta=True)
    alert = row("assistant", "22222222", 6, "hidden cargo")
    alert["message"]["model"] = "<synthetic>"
    return sent, alert


def test_only_the_two_kinds_are_counted_in_place_and_never_quoted(tmp_path):
    from crossing import second

    sent, alert = notices()
    wrong = [
        dict(sent, isSidechain=True),
        dict(sent, message={"content": [{"type": "tool_result", "text": "hidden cargo"}]}),
        dict(sent, message={"content": "<cross-session-messages>"}),
        dict(alert, isSidechain=True),
    ]
    rows = ROWS + wrong + [dict(sent, uuid=f"1111111{i}") for i in range(4)] + [alert]
    folder, path = home(tmp_path, rows)
    file = folder / "said" / "session-.counts"
    kept = file.read_text()
    assert "hidden cargo" not in kept and "skiff" not in kept and "1111111" not in kept
    assert file in store.count_pages(folder) and file in second.plain(folder)
    store.archive(path, folder, whole=True)
    assert file.read_text() == kept
    thread = door.show_thread(store.thread(folder, D))
    count = "4 messages from another session were not kept."
    assert thread.index(f"`{B}`") < thread.index(count) < thread.rindex(f"`{D}`")
    assert "1 notice from the harness was not kept." in thread and "hidden cargo" not in thread
    assert count not in door.show_thread(store.thread(folder, E, 0))
    assert count in door.show_look(store.look(folder))
    with path.open("a") as out:
        out.write(json.dumps(dict(sent, uuid="88888888", timestamp="2026-11-12T00:01:00Z")) + "\n")
    store.archive(path, folder)
    with file.open("ab") as out:
        out.write(b"bad line\n\xff\n")
    look = door.show_look(store.look(folder))
    assert "2026-11-12" in look and "1 message from another session was not kept." in look
    assert store.strike(folder, "session:session-")["struck"] and not file.exists()
    store.archive(path, folder, whole=True)
    assert not file.exists()


def test_runs_of_notices_end_at_a_kept_message_or_a_new_day(tmp_path):
    sent, _ = notices()
    rows = [dict(sent, uuid=f"1111111{i}", timestamp=f"2026-11-11T09:0{i}:00Z") for i in range(1, 4)]
    next_day = dict(sent, uuid="88888888", timestamp="2026-11-12T00:01:00Z")
    folder, _ = home(tmp_path, [*rows[:2], ROWS[1], rows[2], next_day])
    assert store.count_pages(folder)[0].read_text().splitlines() == [
        "message 2 2026-11-11T09:01:00.000Z 2026-11-11T09:02:00.000Z",
        "message 1 2026-11-11T09:03:00.000Z 2026-11-11T09:03:00.000Z",
        "message 1 2026-11-12T00:01:00.000Z 2026-11-12T00:01:00.000Z",
    ]
    assert store.look(folder)["passed"] == {("2026-11-11", "message"): 3, ("2026-11-12", "message"): 1}


def test_notices_while_off_are_skipped_by_place_and_by_moment(tmp_path):
    sent, alert = notices()
    folder, path = home(tmp_path)
    store.switch(folder.parent, "off")
    with path.open("a") as out:
        out.write(json.dumps(sent) + "\n")
    store.switch(folder.parent, "on")
    store.archive(path, folder, whole=True)
    assert not store.count_pages(folder)
    other = tmp_path / "another.jsonl"
    other.write_text(json.dumps(alert) + "\n")
    store.unattended(other, folder)
    store.archive(other, folder)
    assert not store.count_pages(folder)
    fresh, _ = home(tmp_path / "fresh")
    (fresh / "off.txt").write_text("2026-11-11T09:05:00Z 2026-11-11T09:07:00Z\n")
    store.archive(other, fresh)
    assert not store.count_pages(fresh)


def test_counts_with_no_place_and_a_strike_with_no_words(tmp_path):
    sent, _ = notices()
    sent.pop("timestamp")
    sent["message"]["content"] = [{"type": "text", "text": "<cross-session-message>sent</cross-session-message>"}]
    folder, _ = home(tmp_path, [sent, sent])
    page = store.count_pages(folder)[0]
    assert page.read_text() == "message 1 - -\n"
    page.write_text(page.read_text() + "notice 7 nonsense -\n")
    assert "no date: 1 message" in door.show_look(store.look(folder))
    assert store.strike(folder, "session:session-")["struck"]
    page.write_text("message 1 - -\n")
    assert not store.look(folder)["passed"]


def test_the_newest_unanswered_turn_is_given_to_one_new_session(tmp_path):
    folder, _ = home(tmp_path, ROWS[:-2] + [row("user", "12340001", 4, "One more coat?")])
    sentence = "Said by the person and not answered: `12340001`."
    assert sentence in door.show_look(store.look(folder))
    assert sentence not in frame.compose(folder, session="later")
    assert sentence not in frame.compose(folder, new=True, session="session-")
    later = tmp_path / "later.jsonl"
    later.write_text(json.dumps(row("user", "88888888", 6, "The paint is dry.")) + "\n")
    store.archive(later, folder)
    store.build(folder)
    assert sentence in door.show_look(store.look(folder, session="later"))
    hook.handing({"tool_name": "door__look", "tool_input": {}}, folder, later)
    with set_to(CLAUDE_PROJECT_DIR=str(folder.parent)):
        assert sentence in served("look")[0]
    assert sentence in frame.compose(folder, new=True, session="later")
    assert sentence not in door.show_look(store.look(folder, session="later"))
    assert sentence not in frame.compose(folder, new=True, session="later")
    assert store.strike(folder, "12340001")["struck"]
    assert "12340001" not in (folder / "unanswered.txt").read_text()


def test_an_answer_in_the_previous_session_and_a_busy_home_say_nothing(tmp_path):
    folder, _ = home(tmp_path)
    path = tmp_path / "later.jsonl"
    path.write_text(json.dumps(row("user", "88888888", 4, "One more coat?")).replace("09:04:00", "09:04:30") + "\n")
    store.archive(path, folder)
    store.build(folder)
    assert "not answered" not in frame.compose(folder, new=True, session="later")
    folder, _ = home(tmp_path / "busy", ROWS[:-2] + [row("user", "12340001", 4, "One more coat?")])
    locked = store._locked
    try:
        store._locked = lambda folder: None
        assert "not answered" not in frame.compose(folder, new=True, session="later")
    finally:
        store._locked = locked
    store.switch(folder.parent, "off")
    assert "not answered" not in frame.compose(folder, new=True, session="later")


def test_no_unanswered_note_for_an_answer_a_key_or_a_shared_id(tmp_path):
    for i, rows in enumerate(
        (
            ROWS,
            ROWS + [row("user", "88888888", 6, "sk-" + "x" * 50)],
            ROWS + [row("user", D + "-twin", 6, "Another coat?")],
        )
    ):
        folder, _ = home(tmp_path / str(i), rows)
        assert "not answered" not in frame.compose(folder, new=True, session="later")
    folder, _ = home(tmp_path / "refused", ROWS[:-2] + [row("user", "12340001", 4, "One more coat?")])
    (folder / "unanswered.txt").mkdir()
    assert "not answered" not in frame.compose(folder, new=True, session="later")


def test_a_turn_whose_whole_id_cannot_be_kept_is_not_named(tmp_path):
    folder, _ = home(tmp_path, ROWS[:-1])
    page = store.said_pages(folder)[0]
    page.write_text(page.read_text().replace(D + "-0000", D + "/0000"))
    store.build(folder)
    assert "not answered" not in frame.compose(folder, new=True, session="later")
    assert not (folder / "unanswered.txt").exists()


# --- the room -----------------------------------------------------------------------------------


def test_the_room_is_shown_without_a_word_and_keeps_quiet_what_was_confided(tmp_path):
    rows = ROWS + [row("user", "11111111", 10, WITH_PASTE)]
    crossings, _ = home(tmp_path, rows)
    project = str(crossings.parent)
    out = store.look(crossings)
    assert out["days"] == [
        {"day": "2026-11-11", "his": 3, "session": 2, "pasted": 1, "ends": ", `aaaaaaaa` to `11111111`"}
    ]
    assert (out["standing"], out["work"], out["left"], out["struck"]) == (["R1"], ["W1"], None, 0)
    shown = through("look", "--cwd", project)[1]
    assert shown.startswith("The store in outline: 1 day, 5 messages, 2 labels, 0 struck; kept up to 2026-11-11 ")
    assert "- 2026-11-11: 3 of the person's, 2 of the session's, 1 pasted" in shown
    assert "Labels: 1 (R1 to R1) standing, about the two of you; 1 (W1 to W1) about the work." in shown
    assert "- W1 (both): The hull is to be painted grey in spring. [dddddddd, eeeeeeee]" in shown
    assert "Tern" not in shown and "Left at the door" not in shown  # the standing line is named, not recited


def test_the_room_stays_small_however_much_the_store_holds(tmp_path):
    crossings, _ = home(tmp_path)
    (crossings / "labels").mkdir()
    (crossings / "labels" / "2026-11-11.md").write_text(
        "| # | Label | Whose | Anchors |\n| --- | --- | --- | --- |\n"
        + "".join(
            f"| W{n} | The hull was looked at again on day {n}, "
            + "and looked at once more, " * 12
            + f"to no end. | both | `{D}` |\n"
            for n in range(2, 47)
        ),
        encoding="utf-8",
    )
    store.build(crossings)
    project = str(crossings.parent)
    shown = through("look", "--cwd", project)[1]
    assert len(shown) < 3200 and "46 (W1 to W46) about the work" in shown and shown.count("\n- W") == 8
    assert "- W46 (both): The hull was looked at again on day 46," in shown and " […] [dddddddd]" in shown

    listed = through("labels", "--cwd", project)[1]
    assert listed.count("\n- W") + 1 == 40 and "6 more, older: name a kind or a day." in listed
    assert "1 standing line about the two of you (R1 to R1) is not listed here: labels --kind relation." in listed
    assert "Tern" not in listed and " […] [dddddddd]" in listed  # cut short in a list
    one = through("labels", "w46", "R1", "W99", "--cwd", project)[1]  # by id: whole, and of any kind
    assert "to no end. [dddddddd]" in one and "- R1 (theirs, 2026-11-11): Their boat is called Tern" in one
    assert "No such label: W99." in one and "not listed here" not in one
    assert (
        through("labels", "--kind", "relation", "--cwd", project)[1].strip()
        == "- R1 (theirs, 2026-11-11): Their boat is called Tern and lies at mooring 41. [aaaaaaaa, bbbbbbbb]"
    )
    assert through("labels", "--day", "2026-01-01", "--cwd", project)[1].startswith("No label of that kind or day.")
    assert "- W46 (both, 2026-11-11)" in through("labels", "--kind", "work", "--day", "2026-11-11", "--cwd", project)[1]


def test_an_empty_home_is_an_empty_room_and_not_an_error(tmp_path):
    import os

    crossings, _ = home(tmp_path)  # the home on this computer is offered to a project switched on
    os.environ["CROSSING_OURS"] = str(tmp_path / "ours")
    try:
        shown = through("look", "--home", "ours", "--cwd", str(crossings.parent))[1]
        listed = through("labels", "--home", "ours", "--cwd", str(crossings.parent))[1]
    finally:
        del os.environ["CROSSING_OURS"]
    assert not (tmp_path / "ours").exists()  # and looking made nothing
    assert shown.startswith("The store in outline: 0 days, 0 messages, 0 labels, 0 struck.")
    assert "Labels: none standing, about the two of you; none about the work." in shown and "The newest" not in shown
    assert listed.strip() == "No label of that kind or day."


# --- a line left at the door ----------------------------------------------------------------------


def test_a_line_left_at_the_door_opens_the_frame_and_only_the_newest_is_carried(tmp_path):
    """A session leaves a line for the one that wakes after the next cut, as the work goes, since
    a cut may come unannounced. It rests on what was said, like any label."""
    crossings, _ = home(tmp_path)
    project = str(crossings.parent)
    assert store.mark(crossings, "next", "session", "I was painting the hull; reach for W1 first.", [D])["id"] == "N1"
    assert store.mark(crossings, "next", "session", "The hull is done; the mooring is next.", [A])["id"] == "N2"
    assert store.mark(crossings, "next", "session", "Resting on nothing.", ["0a0a0a0a"])["written"] is False
    text = frame.compose(crossings)
    after_opening = text.split("\n\n## ", 1)[1]
    assert after_opening.startswith(
        "Left at the door by the session before this cut\n\n"
        "- N2 (session): The hull is done; the mooring is next. [aaaaaaaa]\n\n## Standing"
    )
    assert "N1 (" not in text
    assert store.look(crossings)["left"] == {
        "id": "N2",
        "text": "The hull is done; the mooring is next.",
        "anchors": [A],
        "since": [],  # no work label marked after it
    }
    assert (
        "Left at the door:\n- N2 (the session's): The hull is done; the mooring is next. [aaaaaaaa]"
        in through("look", "--cwd", project)[1]
    )
    assert "- N2 (session, 2026-11-11): The hull is done" in through("labels", "--cwd", project)[1]
    assert "- N1 (session, 2026-11-11)" in through("labels", "--kind", "next", "--cwd", project)[1]
    store.strike(crossings, "N2")
    text = frame.compose(crossings)
    assert "- N1 (session): I was painting the hull; reach for W1 first. [dddddddd]" in text and "N2 (" not in text
    assert store.mark(crossings, "next", "session", "Again.", [A])["id"] == "N3"  # a struck key is not used again
    code, said = through(
        "mark", "--kind", "next", "--whose", "session", "--anchors", A, "Left", "from", "a", "shell.", "--cwd", project
    )
    assert code == 0 and "marked N4" in said


def test_a_frame_names_only_handles_that_exist(tmp_path):
    """A session that wakes takes every word of a frame for something it can do. So nothing the
    plugin itself says in a frame or in the waking note uses a word that reads as a handle the
    door does not have."""
    from crossing import hook

    crossings, _ = home(tmp_path)
    store.mark(crossings, "next", "session", "The mooring is next.", [A])
    small = frame.compose(crossings, len(frame.opening()) + 580)  # the labels do not all fit: the lines that say so
    assert "1 more label about the work: `labels` lists it." in small
    waking = hook.waking({"cut": 1})
    for text in (small, frame.compose(crossings), waking):
        assert not re.search(r"\bask(s|ed|ing)?\b", text, re.I)
    from crossing import serve

    named = re.findall(r"^- (\w+): ", frame.opening(), flags=re.M)
    assert named == ["look", "labels", "find", "thread", "mark", "leave"]
    assert set(named) < set(serve.NAMES)  # every handle the frame names is one the door's server offers


def test_the_words_a_frame_quotes_are_those_its_own_work_rows_rest_on(tmp_path):
    """The person's words a frame quotes are the ones its own work rows rest on. Not those under
    a label the frame does not carry, which would bring in what it left out; and not those
    under a standing row, which is held without what was said beneath it being put on show."""
    rows = ROWS + [row("user", "55555555", 20, "The newest thing said about the rigging.")]
    crossings, _ = home(tmp_path, rows)  # R1 rests on A and B, W1 on D and E
    (crossings / "labels").mkdir()
    (crossings / "labels" / "2026-11-11.md").write_text(
        "| # | Label | Whose | Anchors |\n| --- | --- | --- | --- |\n"
        + "".join(
            f"| W{n} | The hull was looked at again on day {n}, "
            + "and looked at once more, " * 10
            + f"to no end. | both | `{E}` |\n"
            for n in range(2, 47)
        )
        + "| W47 | The rigging is the newest work. | his | `55555555` |\n",
        encoding="utf-8",
    )
    store.build(crossings)
    text = frame.compose(crossings)
    quoted = text.split("## The person's own words, as they stand in the record\n\n")[1]
    assert "- `55555555`: The newest thing said about the rigging." in quoted
    assert f"`{A}`" not in quoted  # what the standing row rests on
    assert "- W1 (" not in text and f"`{D}`" not in quoted  # nor what a label the frame does not carry rests on
    assert frame.SIZE - len(text) < 700  # and the room that leaves goes to older work rows


def test_an_id_made_of_digits_alone_is_still_an_id(tmp_path):
    """About one id in forty has no letter in it. Such an id was taken for a line number and
    dropped from a label's anchors, so the label rested on less than it said."""
    from crossing import handover

    rows = ROWS + [row("user", "55555555", 20, "A message whose id has no letter in it.")]
    crossings, _ = home(tmp_path, rows)
    assert store.mark(crossings, "work", "his", "The rigging is next.", ["55555555", D])["written"] is True
    listed = store.listed(crossings, ids=("W2",))["labels"][0]
    assert listed["anchors"] == ["55555555", D]
    assert handover.named(
        "| W2 | The rigging is next. | his | `55555555`, `dddddddd` | and line 1234567 or 123456789"
    ) == ["55555555", D]
    assert store.thread(crossings, "55555555", 0)["labels"][0]["id"] == "W2"


def test_the_standing_lines_cross_whole_before_the_work_takes_room(tmp_path):
    """The standing lines are what a session that wakes is most likely to break if it does not
    hold them, and the newest of them are the ones it has never seen cross. While they fit in
    the frame at all they are carried whole, and the work rows take what is left; when they
    no longer fit, the frame says which are missing."""
    crossings, _ = home(tmp_path)
    (crossings / "labels").mkdir()
    rows = "".join(
        f"| R{n} | A standing line, number {n}, said once and meant to be kept for as long as the two of them work. "
        f"| his | `{A}` |\n"
        for n in range(2, 71)
    )
    work = "".join(f"| W{n} | A row about the work, number {n}. | both | `{D}` |\n" for n in range(2, 12))
    (crossings / "labels" / "2026-11-11.md").write_text(
        "| # | Label | Whose | Anchors |\n| --- | --- | --- | --- |\n" + rows + work, encoding="utf-8"
    )
    store.build(crossings)
    text = frame.compose(crossings)
    standing = text.split("## Standing, about the two of you\n\n")[1].split("\n\n")[0]
    carried = standing.count("\n") + 1
    assert "- R1 (theirs)" in standing
    assert "## The work, newest first\n\n- W11 (both)" in text  # and the newest work still crosses
    assert 40 < carried < 70  # far more than half the frame's room, where it stopped before
    assert (
        f"{70 - carried} standing lines did not fit and are not carried: R{carried + 1} to R70; `labels` gives them."
        in text
    )
    few = frame.compose(home(tmp_path / "few")[0])
    assert "did not fit" not in few


def work_in(text: str) -> list[str]:
    """The keys of the work rows a frame laid out as before carries, in its order."""
    head = "## The work, newest first\n\n"
    part = text.split(head)[1].split("\n\n")[0] if head in text else ""
    return re.findall(r"^- (W\d+) \(", part, flags=re.M)


def test_a_long_work_label_that_does_not_fit_is_passed_over_and_the_older_ones_cross(tmp_path):
    """Guard: the frame stopped at the first work label that did not fit, so one of 3,900 characters, the newest,
    kept the six older short ones out of a frame that had room for them (measured: none of the work carried, in a
    frame of 5,339 characters of its 9,000). It is passed over now, and the older ones cross, newest first; the
    sentence of how many more labels the store holds counts the one passed over."""
    crossings, _ = home(tmp_path)
    store.mark(crossings, "next", "session", ("The paint waits for a dry week. " * 95).strip(), [D])
    for n in range(5):
        store.mark(crossings, "work", "session", f"Short work label {n}.", [E])
    store.mark(crossings, "work", "session", ("The keel is checked plank by plank. " * 120)[:3900], [E])  # W7
    text = frame.compose(crossings)
    assert work_in(text) == ["W6", "W5", "W4", "W3", "W2", "W1"]
    assert "1 more label about the work: `labels` lists it." in text and len(text) <= frame.SIZE
    assert "The keel is checked" not in text and "- W7 (" not in text  # passed over whole, not cut to fit


def test_the_work_carried_past_a_long_label_keeps_its_order_and_its_share_of_the_frame(tmp_path):
    """Guard: past a work label that does not fit, the older ones that do are carried in the order of the frame,
    the newest first, and a long one in the middle takes none of their places; they take no more than the room the
    work had before, so the frame stays within its size and stops where the room ends, and those it does not carry
    are counted."""
    crossings, _ = home(tmp_path)
    (crossings / "labels").mkdir()
    door_line = "| N1 | " + ("The paint waits for a dry week. " * 95).strip() + f" | session | `{D}` |\n"
    long = "| W5 | " + ("The keel is checked plank by plank. " * 120)[:3900].strip() + f" | session | `{E}` |\n"
    short = [f"| W{n} | Short work label {n}. | session | `{E}` |\n" for n in (2, 3, 4, 6, 7, 8)]
    (crossings / "labels" / "2026-11-11.md").write_text(
        "| # | Label | Whose | Anchors |\n| --- | --- | --- | --- |\n" + door_line + "".join(short[:3]) + long
        + "".join(short[3:]),
        encoding="utf-8",
    )  # fmt: skip
    store.build(crossings)
    text = frame.compose(crossings)
    assert work_in(text) == ["W8", "W7", "W6", "W4", "W3", "W2", "W1"]  # W5 passed over, the order kept
    assert "1 more label about the work: `labels` lists it." in text and len(text) <= frame.SIZE
    # More short ones than the room holds, after a long one: carried newest first while they fit, and no further.
    many_ = tmp_path / "many"
    crossings, _ = home(many_)
    (crossings / "labels").mkdir()
    rows = [f"| W{n} | A short row about the work, number {n}, said once. | session | `{E}` |\n" for n in range(2, 200)]
    rows.append("| W200 | " + ("The keel is checked plank by plank. " * 120)[:3900].strip() + f" | session | `{E}` |\n")
    (crossings / "labels" / "2026-11-11.md").write_text(
        "| # | Label | Whose | Anchors |\n| --- | --- | --- | --- |\n" + door_line + "".join(rows), encoding="utf-8"
    )
    store.build(crossings)
    text = frame.compose(crossings)
    carried = work_in(text)
    assert 0 < len(carried) < 198 and carried == [f"W{n}" for n in range(199, 199 - len(carried), -1)]
    assert len(text) <= frame.SIZE and f"{200 - len(carried)} more labels about the work: `labels` lists them." in text


def test_a_frame_whose_work_labels_all_fit_is_as_it_was_and_standing_lines_pass_a_long_one(tmp_path):
    """Pin: where every work label fits, nothing is passed over, and the frame is the one the frame made before,
    byte for byte (each digest was taken from the code before work labels were passed over): laid out as before at
    two sizes, packed for the session that was cut, and given to a new session; and one where the first pass over
    the work stops at a long label that the room left over then carries. The standing lines pass over a long one."""
    import hashlib

    crossings, _ = home(tmp_path)
    store.mark(crossings, "next", "session", "Find out whether the grey paint has been bought.", [D], day=DAY)
    store.mark(crossings, "relation", "session", "The person plans the boat's work by the seasons.", [D, E], day=DAY)
    for n in range(4):
        store.mark(crossings, "work", "session", f"The hull is looked at, number {n}.", [D if n % 2 else A], day=DAY)
    store.mark(crossings, "refused", "session", "The mast is not stepped before the paint.", [E], day=DAY)
    db = store._open(crossings)
    try:
        session = db.execute("select session from said where session != '' order by seq limit 1").fetchone()[0]
    finally:
        db.close()
    made = {
        "usual": frame.compose(crossings),
        "most": frame.compose(crossings, frame.MOST),
        "packed": frame.compose(crossings, session=session),
        "new": frame.compose(crossings, new=True),
    }
    for name, text in made.items():  # every work label fits in each
        assert sorted(set(re.findall(r"\b(W\d+) \(", text))) == ["W1", "W2", "W3", "W4", "W5"], name
    later = home(tmp_path / "later")[0]  # the first pass stops at a long label, and the room left over carries it
    store.mark(later, "next", "session", ("The paint waits for a dry week. " * 80).strip(), [D], day=DAY)
    store.mark(later, "work", "session", "The mooring is paid.", [A], day=DAY)
    store.mark(later, "work", "session", "The hull is grey.", [D], day=DAY)
    store.mark(later, "work", "session", ("The keel is checked plank by plank. " * 200)[:3400], [E], day=DAY)
    made["stopped"] = frame.compose(later)
    assert work_in(made["stopped"]) == ["W4", "W3", "W2", "W1"]
    digests = {name: hashlib.sha256(text.encode("utf-8")).hexdigest()[:16] for name, text in made.items()}
    assert digests == DIGESTS, digests
    standing = home(tmp_path / "standing")[0]
    (standing / "labels").mkdir()
    lines = [f"| R{n} | A standing line, number {n}. | session | `{A}` |\n" for n in (2, 3)]
    lines.append("| R4 | " + ("A standing line that runs long. " * 200)[:3990].strip() + f" | session | `{A}` |\n")
    lines += [f"| R{n} | A standing line, number {n}. | session | `{A}` |\n" for n in (5, 6)]
    (standing / "labels" / "2026-11-11.md").write_text(
        "| # | Label | Whose | Anchors |\n| --- | --- | --- | --- |\n"
        f"| N1 | {('The paint waits for a dry week. ' * 95).strip()} | session | `{D}` |\n" + "".join(lines),
        encoding="utf-8",
    )
    store.build(standing)
    text = frame.compose(standing)
    assert "1 standing line did not fit and is not carried: R4; `labels` gives it." in text
    assert "- R5 " in text and "- R6 " in text


# The frames of that pin, by the first 16 characters of their digest, as the frame made them before a work label that
# does not fit was passed over. The four that carry a refusal are pinned with ", X for a refusal" in their legend,
# and are as they were without those words.
DIGESTS = {
    "usual": "1e98d5f0eb7a624d",
    "most": "1e98d5f0eb7a624d",
    "packed": "e4a90e3c6caf40aa",
    "new": "5f9ad0d89661cd80",
    "stopped": "1b90e46c2ced5c5b",
}


# --- what was pulled ------------------------------------------------------------------------------


def test_what_is_pulled_through_the_door_is_noted_and_a_strike_takes_it_out(tmp_path):
    from crossing import second

    rows = ROWS + [row("user", "11111111", 10, WITH_PASTE)]
    crossings, _ = home(tmp_path, rows)
    project, log = str(crossings.parent), crossings / "reached.jsonl"
    through("thread", D, "--cwd", project)  # a look from a shell is not a pull
    assert not log.exists()
    through("thread", D, "--touch", "--cwd", project)
    through("thread", "11111111+1", "--touch", "--cwd", project)
    through("thread", "0a0a0a0a", "--touch", "--cwd", project)  # nothing found, nothing noted
    assert through("mark", "--touch", "--whose", "both", "--anchors", f"{D},{E}", "Marked.", "--cwd", project)[0] == 0
    assert through("mark", "--touch", "--anchors", "0a0a0a0a", "Refused.", "--cwd", project)[0] == 1
    pulls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [(p["verb"], p["ids"]) for p in pulls] == [
        ("thread", [D]),
        ("thread", ["11111111+1"]),
        ("mark", ["W2", D, E]),
    ]
    assert all(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", p["at"]) for p in pulls)
    assert "paint" not in log.read_text(encoding="utf-8")  # ids and times, and nothing of what was said
    assert log in second.plain(crossings)  # a home put back from the second copy keeps what was reached for

    store.strike(crossings, D)
    store.strike(crossings, "11111111")  # and its paste goes with it
    left = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [(p["verb"], p["ids"]) for p in left] == [("mark", ["W2", E])]
    store.strike(crossings, "session:session-")  # every message of the session; the label marked there still stands
    assert [json.loads(line)["ids"] for line in log.read_text(encoding="utf-8").splitlines()] == [["W2"]]
    store.strike(crossings, "W2")
    assert log.read_text(encoding="utf-8") == ""


def test_a_frame_says_what_it_is_for_and_where_that_question_can_go(tmp_path):
    """A frame leans the session it is given to toward carrying the work on. It says so, as a lean and not as what
    the frame is for: a frame that named the work going on as its purpose stated the lean as the reason, and what
    the work is for is in a frame only where someone wrote it down. It names where that is to be had, each place
    there already: what the session marks and leaves, which makes the next frame; the person; and the door, which
    holds the whole record. It asks for nothing."""
    crossings, _ = home(tmp_path)
    for new in (False, True):
        why = frame.ARRIVALS["new" if new else "cut"]["why"]
        # a session started new is given no frame at the least size, where its longer opening leaves no label room
        for size in (frame.SIZE, frame.MOST) if new else (frame.LEAST, frame.SIZE, frame.MOST):
            text = frame.compose(crossings, size, new=new)
            assert text.count(why) == 1 and text.index(why) < text.index(frame.TOOL)  # once, in its opening
        assert "What you mark and leave is what the next one is given." in why
        assert "It leans toward carrying the work on." in why and "made so that the work goes on" not in why
        assert "What the work is for is in it only where someone wrote it down" in why
        assert "the person is the one to say" in why and "the door holds the whole record" in why
        assert not re.search(r"\bask(s|ed|ing)?\b", why, re.I)


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
            try:
                test(folder) if test.__code__.co_argcount else test()
            finally:  # a test that fails leaves nothing behind either
                sweep(folder)
            print("ok", name)
