"""Everything a session is told, read whole: the page scripts/told.py makes, kept as docs/told.md. Each
sentence a session is told was written and reviewed on its own, and what they do together is seen only
where they are read together. So the kept page is the one the script makes, and no sentence the plugin
hands a session is missing from it: a note of the hooks, a sentence of the frame, what the server says, or
the hooks module's own note. No model, no network.

Run with pytest, or without it:  python3 tests/test_told.py
"""

from __future__ import annotations

import ast
import datetime
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))

import told  # noqa: E402  (and with it the tests' data folder: nothing reaches the real home)
from test_count import set_to  # noqa: E402
from test_store import sweep  # noqa: E402

from crossing import door, frame, serve, store  # noqa: E402

PAGE = told.page()
OPENS = "A note from the Crossings plugin"


def literals(path: Path) -> list[list[str]]:
    """Each string a module writes out, docstrings aside, as its runs of plain text: one run for a plain
    string, and for an f-string the pieces between what it fills in."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    inside = {id(part) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for part in node.values}
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs | inside:
            found.append([node.value])
        elif isinstance(node, ast.JoinedStr):
            found.append([part.value for part in node.values if isinstance(part, ast.Constant)])
    return found


def test_the_kept_page_is_the_one_the_script_makes():
    kept = (ROOT / "docs" / "told.md").read_text(encoding="utf-8")
    assert kept == PAGE, (
        "a sentence a session is told changed: make the page again, python3 scripts/told.py > docs/told.md"
    )


def test_the_page_is_the_same_whatever_plugin_folder_the_environment_names(tmp_path):
    """Guard: a hook of another plugin runs its commands with that plugin's folder in CLAUDE_PLUGIN_ROOT. The
    page then gave the words of a server its plugin started in both places, and those of a server given alone to
    another harness in neither, so this suite failed wherever such a hook ran it."""
    kept = (ROOT / "docs" / "told.md").read_text(encoding="utf-8")
    for named in (None, str(tmp_path)):
        with set_to(CLAUDE_PLUGIN_ROOT=named):
            assert told.page() == kept, named


def test_every_note_the_hooks_give_a_session_is_on_the_page():
    notes = [runs for runs in literals(ROOT / "crossing" / "hook.py") if runs and runs[0].startswith(OPENS)]
    assert len(notes) >= 7  # the welcome, the waking note, off and on again, an arrival, moved on, a folder below
    for runs in notes:
        for run in runs:
            assert run in PAGE, run


def test_every_sentence_of_the_frame_is_on_the_page():
    for arrival in frame.ARRIVALS.values():
        for said in arrival.values():
            assert said in PAGE, said
    for runs in literals(ROOT / "crossing" / "frame.py"):
        for run in runs:
            if len(run.split()) >= 4 and not run.lower().startswith(("select ", "^")):  # not a query or a pattern
                assert run in PAGE, run


def test_everything_the_server_says_is_on_the_page():
    for said in (serve.KEPT, serve.BARE, serve.UNATTENDED):
        assert said.strip() in PAGE, said
    for each in serve.TOOLS:
        assert each["description"] in PAGE
        for given in each["inputSchema"].get("properties", {}).values():
            assert given.get("description", "") in PAGE


def test_what_a_mark_is_answered_and_refused_with_is_on_the_page():
    """Guard: the page held every note, every sentence of the frame and every tool, and of what the door answers
    a mark with only "marked": not the sentence that follows the first label marked past a line at the door,
    which leans a session toward leaving a new line, nor any sentence a mark is refused with. Each is on it now,
    the first as the door says it and the refusals as the store's refusing functions write them."""
    assert (
        f"marked W11 at 2026-11-11 09:10 UTC. {door.OVERTAKEN}" in PAGE
        and "marked W12 at 2026-11-11 09:10 UTC\n" in PAGE
    )  # said once a line, and not again
    assert "not marked: no such message in the archive: ffffffff" in PAGE
    assert "thread of `ffffffff`: no such message in the store." in PAGE and "No such label: W99." in PAGE
    assert store.UNTEXT in PAGE and store.BUSY.format("marked") in PAGE
    tree = ast.parse((ROOT / "crossing" / "store.py").read_text(encoding="utf-8"))
    refusing = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in told.REFUSING]
    assert [node.name for node in refusing] == ["mark", "_unmarked", "_unstackable", "_scoped"]
    pieces = 0
    for node in refusing:  # the test's own walk: every piece of plain text of three words or more, a query aside
        for each in ast.walk(node):
            said = each.value if isinstance(each, ast.Constant) and isinstance(each.value, str) else ""
            if said == ast.get_docstring(node, clean=False) or len(said.split()) < 3:
                continue
            if not said.lower().lstrip().startswith("select "):
                assert said.strip() in PAGE, said
                pieces += 1
    assert pieces >= 14


def test_the_doors_answers_the_made_up_store_never_called_for_are_on_the_page():
    """Guard: the page showed the door's answers from one made-up store, so an answer that store never called
    for was not on it: the nearest words after a miss, the server's own refusals, a mark while Crossings is
    off, and the line of a span off the record. Each is on it now, as the door says it."""
    assert "Nearest words that are there: mooring (2)." in PAGE
    assert "find needs words." in PAGE and "thread needs an id." in PAGE
    assert "not marked: Crossings is switched off for this project" in PAGE
    assert (
        "- off the record from 2026-11-11 09:10:00 UTC to 2026-11-11 09:30:00 UTC: nothing said then was kept" in PAGE
    )
    for words in told.SERVER_REFUSES:
        assert told.said_by_server(words) in PAGE, words
    # and the server's own sentences, whole: every one its source writes out that ends as a sentence does
    for runs in literals(ROOT / "crossing" / "serve.py"):
        for run in runs:
            if len(run.split()) >= 3 and run.rstrip().endswith("."):
                assert run.strip() in PAGE, run


def test_the_page_shows_the_other_answers_of_the_door():
    for text in (
        door.LINKED, door.UNNAMED, door.UNBUILT, door.LOST, store.NO_SEARCH,
        door.ASTRAY.format("CROSSING_HOME"), door.RELATIVE.format("CROSSING_HOME"),
        "Method not found", "leave needs a sentence and at least one anchor.",
        "The store holds nothing yet.", "the last still open", "of the archive could not be read",
        "of the record of when Crossings was off could not be read", "on, still off",
        "on, and is still off", "Crossings was off from", "pasted by the person",
        "before the one you named", "after this page", "the one you named among them",
        "Resting on what was pasted into this pair:", "lines left at the door rest",
        "Labels (holding any of these words):", "not recited here", "one of these words.",
        "No label of that kind or day.", "more, older: name a kind or a day.",
        "Not given for room:", "of the standing lines stand", "cooled beneath", "at rest here:",
        "marked W13 at 2026-11-11 09:10 UTC, in place of W4", "Said after this line: 1 message.",
        "The record weighs these, and no label rests on them:",
        "The record weighs this one, and no label rests on it:",
    ):  # fmt: skip
        assert text in PAGE, text


def test_what_the_module_refuses_a_call_with_is_on_the_page():
    """Guard: a session whose call the hooks module refuses is told why in a sentence of the module's own, and
    none of the three was on the page; nor was what `thread` answers for an id two messages share."""
    source = (ROOT / "hooks" / "crossings.ts").read_text(encoding="utf-8")
    refusing = [name for name in re.findall(r"^const ([A-Z_]+) =$", source, flags=re.M) if name != "NOTE"]
    said = {name: told.module_said(name) for name in refusing}
    ends = [name for name, text in said.items() if text.endswith("so this call was not run.")]
    assert sorted(ends) == sorted(told.MODULE_REFUSES)  # every sentence that refuses a call, by how it ends
    for name in ends:
        assert said[name] in PAGE, name
    assert "messages share that id" in PAGE and told.shared() in PAGE


def test_what_the_summary_of_a_cut_is_asked_for_is_on_the_page():
    """Guard: the hooks module hands the harness's summarizer a text of its own as its instructions wherever a cut is
    answered (`LEDGER`), and the page, which holds everything Crossings can tell, did not hold it. It holds it now,
    word for word as hooks/crossings.ts writes it, under a line that says to whom it is told and when, before what a
    session meets after the cut."""
    source = (ROOT / "hooks" / "crossings.ts").read_text(encoding="utf-8")
    assert "const LEDGER =" in source and "instructions: e.instructions?.trim() ? `${LEDGER}\\n\\n" in source
    ledger = told.module_said("LEDGER")
    assert ledger.startswith("Keep only a ledger of tasks: ") and ledger.endswith(", word for word.")
    assert told.fenced(ledger) in PAGE, "the page does not hold what the summary of a cut is asked for"
    section = f"{told.LEDGER_HEAD}\n\n{told.LEDGER_TOLD}\n\n{told.fenced(ledger)}"
    assert section in PAGE and PAGE.index(section) < PAGE.index("## After a cut: the waking note")


def test_the_page_holds_a_frame_that_sets_the_sessions_turns_beside_a_sentence_and_the_sentence_after_it():
    """Guard: where the line at the door rests on both ends of a sentence of the person's, a frame sets the session's
    turns beside it and `crossing` says after it what they take; the page held neither. It holds both now, as
    `crossing` gives them."""
    lines = PAGE.split("\n")
    assert any(line.startswith("     · before it, the session (N1): `") for line in lines)
    assert any(line.startswith("     · after it, the session (N1): `") for line in lines)
    assert "a few of the person's own words, some with the session's beside them." in PAGE
    said = [line for line in lines if line.startswith("This line stands beside the frame and is no part of it. ")]
    ends = "would also carry these labels: none. It would also quote these sentences of the person's: none."
    assert len(said) == 2 and all(each.endswith(ends) for each in said)


def test_the_page_holds_a_frame_where_a_standing_line_and_a_stack_set_the_sessions_turns():
    """Guard: a standing line carried in the frame, not the person's, that rests on both ends of a sentence of the
    person's sets the session's turn beside it, and a stack does through a line beneath it, keyed by the stack; the
    page held neither. It holds both now, as `crossing` gives them: the sentence the line at the door quotes with the
    standing line's turn added beneath it, the sentence quoted for the stack's turn alone, and the person's own line
    on both ends of a sentence setting nothing."""
    part = PAGE.split("## After a cut, where a standing line rests on both ends of a sentence", 1)[1]
    lines = part.split("````", 2)[1].split("\n")  # the frame and the sentence after it, as fenced on the page
    at = lines.index("- `dddddddd`: We paint the hull grey in spring")
    assert lines[at + 1] == "     · after it, the session (R2): `eeeeeeee` Grey it is. I will remind you in March."
    at = lines.index("- `aaaaaaaa`: My boat is called Tern. Its mooring is number 41, by the café.")
    assert lines[at + 1].startswith("     · after it, the session (R4): `bbbbbbbb` Noted: Tern, at mooring 41.")
    assert not any("(R1" in line or "(R3" in line for line in lines if line.startswith(frame.NESTED))
    assert any(line.startswith("This line stands beside the frame and is no part of it. ") for line in lines)


def test_the_page_shows_a_long_line_and_a_long_label_answered_with_their_lengths():
    """Guard: a line left at the door longer than 900 characters, and a label about the work longer than 240, are
    answered with their lengths after their keys, and the page held neither sentence. It holds both now, in a worked
    example as the server gives it: the line, and then the first label after it, whose length stands before the
    sentence that the line at the door is older."""
    part = PAGE.split("## What `leave` and `mark` answer where a line or a label comes in long\n\n", 1)[1]
    assert part.startswith(
        told.LONG_TOLD
        + "\n\n### `leave`, with a line of 1,079 characters\n\n````text\nmarked N1 at 2026-11-11 09:10 UTC. "
    )
    assert (
        "marked N1 at 2026-11-11 09:10 UTC. This line is 1,079 characters long: it takes room from the standing lines, the work and the "
        "person's own words. A shorter one can be left in its place.\n````" in part
    )
    assert (
        "marked W2 at 2026-11-11 09:10 UTC. This label is 331 characters long: a list shows 240 of one, and a frame may have no room for it. "
        "The line at the door was left before this label: where it no longer holds, a new one can be left.\n````"
        in part
    )
    for run in (*door.LONG_LABEL.split("{}"), *door.LONG_LINE.split("{}")):  # each sentence as the door writes it
        assert run in PAGE, run


def test_the_page_shows_a_standing_line_and_a_label_of_the_persons_answered_from_what_the_person_is_shown():
    """Guard: the person is shown a standing line and a label that speaks for them cut at 160 characters, and the
    session is told so where they are longer, through the server the plugin started; the page held neither sentence.
    It holds both now, in the same worked example: a standing line of 179 characters, and a label of the person's of
    269."""
    part = PAGE.split("## What `leave` and `mark` answer where a line or a label comes in long\n\n", 1)[1]
    assert (
        "\n````text\nmarked R2 at 2026-11-11 09:10 UTC. This label is 179 characters long: the person is shown 160 of one.\n````"
        in part
    )
    assert (
        "\n````text\nmarked W3 at 2026-11-11 09:10 UTC. This label is 269 characters long: the person is shown 160 of one, a list shows 240, and "
        "a frame may have no room for it.\n````" in part
    )
    for run in (*door.LONG_SHOWN.split("{}"), *door.LONG_SHOWN_LISTED.split("{}")):
        assert run in PAGE, run


def test_the_modules_own_note_is_on_the_page():
    note = told.module_note()
    assert note.startswith(OPENS) and "hand-over written before this cut" in note and note in PAGE


def test_what_the_plugins_own_cut_tells_a_session_is_on_the_page():
    """Guard: under `own` with `note` the hooks module answers a cut the person started with one line of its own, and
    the hook tells a session of an earlier summary carried on. Each is a sentence a session is told, and each is on
    the page, the module's line before the waking note and the hook's note after it."""
    line, older = told.module_said("OWN_CUT"), told.hook.older()
    assert line.startswith(OPENS) and "no summary was made" in line and older.startswith(OPENS)
    waking = PAGE.index("## After a cut: the waking note")
    assert PAGE.index(told.fenced(line)) < waking < PAGE.index(told.fenced(older))


def test_the_page_names_no_folder_and_no_day_of_its_making():
    for named in ("/Users/", "/private/", "/var/folders/", "/tmp/", "crossing-data-", "told-"):
        assert named not in PAGE, named
    assert datetime.date.today().isoformat() not in PAGE  # the made-up labels carry a day of their own


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
            try:
                test(folder) if test.__code__.co_argcount else test()
            finally:  # a test that fails leaves nothing behind either
                sweep(folder)
            print("ok", name)
