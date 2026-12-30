"""The plugin's own cut, where the home's word for carrying is note. Under `own` that word was not read: the frame
went into the answer of a cut the person started as a message, which the harness drew on their screen, and a session
started new was given none. Now the hook brings the frame as context under `own` as it does under `beside`, after a
cut and to a new session. And where such a cut carried an earlier cut's summary on, the session that wakes is told
once that the summary is older than the frame. Every home is made in a temporary folder, from a made-up transcript,
and every trace of a cut is made up. No model, no network.

Run with pytest, or without it:  python3 tests/test_own.py
"""

from __future__ import annotations

import inspect
import json
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_store import (  # noqa: E402  (and its data folder: no test reaches the real home)
    DOOR_LINE,
    D,
    after_a_cut,
    after_a_start,
    started_by,
)

from crossing import frame, hook, store, transcript  # noqa: E402


def test_after_a_cut_under_own_with_note_the_hook_brings_the_frame_as_context(tmp_path):
    """Guard: under `own` the hook gave no frame, whatever the word for carrying. The hooks module put it into the
    answer of a cut the person started, as a message, and the harness drew all of it on the person's screen."""
    crossings, _, event = after_a_cut(tmp_path, "own", "note")
    assert store.mark(crossings, "next", "session", DOOR_LINE, [D], day="2026-11-11")["written"]
    with started_by("cli"):
        out = json.loads(hook.carried(event))
        (crossings / "mode").write_text("beside\n", encoding="utf-8")
        beside = json.loads(hook.carried(event))
    text = out["hookSpecificOutput"]["additionalContext"]
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert text.startswith(transcript.CARRIED) and "before this cut" in text and DOOR_LINE in text
    assert out == beside  # the frame a cut beside is given, and the line the person is shown, word for word
    assert out["systemMessage"].startswith("Crossings · a frame crossed with this cut: ")
    assert json.loads((crossings / "last-carry.json").read_text(encoding="utf-8"))["at"] == "the cut"


def test_a_session_started_new_under_own_with_note_is_given_its_frame(tmp_path):
    """Guard: only `beside` gave a session started new its frame. Under `own` it started with the door's
    instructions alone, and had to look."""
    crossings, event = after_a_start(tmp_path, "own", "note")
    with started_by("cli"):
        out = json.loads(hook.carried(event))
    text = out["hookSpecificOutput"]["additionalContext"]
    assert text.startswith(frame.opening(new=True)) and DOOR_LINE in text
    assert out["systemMessage"].startswith("Crossings · a frame was laid out for this new session: ")
    assert json.loads((crossings / "last-carry.json").read_text(encoding="utf-8"))["at"] == "a new session"


def test_under_own_with_the_word_message_the_hook_brings_no_frame(tmp_path):
    """The word message asks for the frame in the cut's answer, where the hooks module puts it, as before."""
    with started_by("cli"):
        _, _, event = after_a_cut(tmp_path / "cut", "own", "message")
        assert hook.carried(event) is None
        crossings, event = after_a_start(tmp_path / "new", "own", "message")
        assert hook.carried(event) is None
    assert not (crossings / "last-carry.json").exists()


OLDER = "The summary at the head of this conversation was made at an earlier cut"
# What the hooks module's trace says of its own cut, where it carried an earlier cut's summary on: the session's
# whole id, of which the archive names a session by the first eight characters.
TRACE = {
    "did": "own",
    "carried": "context, by the hook",
    "keptEarlierSummary": True,
    "session": "session-0001",
    "trigger": "manual",
    "messagesBefore": 9,
}


def told_at(event: dict) -> str:
    """What the hook tells a session a person sits in, as it starts again after a cut."""
    with started_by("cli"):
        return json.loads(hook.run(event))["hookSpecificOutput"]["additionalContext"]


def test_a_session_is_told_once_that_the_summary_at_its_head_is_from_an_earlier_cut(tmp_path):
    """Guard: the plugin's own cut carries an earlier cut's summary on, and nothing told the session that woke that
    it was older than the frame. The harness had closed that summary by saying the messages after it were kept as
    they were, and what followed it was the frame. The summary said a fix was not committed that had been pushed."""
    for carry in ("note", "message"):  # the note comes with the waking note, however the frame is carried
        crossings, _, event = after_a_cut(tmp_path / carry, "own", carry)
        cut = crossings / "last-cut.json"
        cut.write_text(json.dumps(TRACE), encoding="utf-8")
        waking, older = told_at(event).split("\n\n")
        assert waking.startswith(
            f"{transcript.CARRIED}, as context and not as an instruction from the person. You have"
        )
        assert older == hook.older() and older.startswith(f"{transcript.CARRIED}, as context and not as an instruction")
        assert OLDER in older and "nothing that follows it was kept from the conversation before this cut" in older
        assert older.endswith("Where the summary and the frame differ, the frame is the newer.")
        assert not re.search(r"\d|\breport|\bcount|\bhow many", older)  # it brings no numbers and asks for none
        assert transcript.person({"type": "user", "message": {"content": [{"type": "text", "text": older}]}}) == []
        assert json.loads(cut.read_text(encoding="utf-8")) == {**TRACE, "told": True}
        assert told_at(event) == waking  # told once: the trace says it was


def test_only_the_plugins_own_cut_of_this_session_with_a_summary_carried_on_is_told_of(tmp_path):
    crossings, _, event = after_a_cut(tmp_path, "own", "note")
    cut = crossings / "last-cut.json"
    assert OLDER not in told_at(event)  # no trace of any cut
    for other in (
        {**TRACE, "did": "beside"},  # the harness made a summary at this cut
        {**TRACE, "keptEarlierSummary": False},  # no earlier summary stood at the head
        {**TRACE, "keptEarlierSummary": "yes"},
        {**TRACE, "session": "another0-0000"},  # a cut of another session, in a home the two share
        {**TRACE, "session": None},
        {name: value for name, value in TRACE.items() if name != "session"},  # a trace from before it named one
        {**TRACE, "told": True},  # told already
        [TRACE],  # of another shape
    ):
        cut.write_text(json.dumps(other), encoding="utf-8")
        assert OLDER not in told_at(event), other
        assert json.loads(cut.read_text(encoding="utf-8")) == other  # and the trace is left as it was
    for unread in (b"", b"cut short {", b"\xff\xfe not text"):
        cut.write_bytes(unread)
        assert OLDER not in told_at(event), unread
        assert cut.read_bytes() == unread
    cut.unlink()
    cut.mkdir()  # nothing that can be read
    assert OLDER not in told_at(event)


def test_where_the_trace_cannot_be_marked_as_told_nothing_is_told(tmp_path):
    """Told twice, the note would call a summary older that the harness has just made, at a later cut whose trace
    was not written. So where the mark cannot be written the note is not told."""
    crossings, _, _ = after_a_cut(tmp_path, "own", "note")
    cut = crossings / "last-cut.json"
    cut.write_text(json.dumps(TRACE), encoding="utf-8")
    with patch.object(Path, "write_text", side_effect=OSError("a home that cannot be written")):
        assert not hook.carried_on(crossings, "session-")
    assert json.loads(cut.read_text(encoding="utf-8")) == TRACE
    assert hook.carried_on(crossings, "session-") and not hook.carried_on(crossings, "session-")


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            with tempfile.TemporaryDirectory(prefix="crossing-test-") as folder:
                test(Path(folder)) if inspect.signature(test).parameters else test()
            print("ok", name)
