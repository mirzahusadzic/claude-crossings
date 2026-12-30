"""The plugin's own cut, where the home's word for carrying is note. Under `own` that word was not read: the frame
went into the answer of a cut the person started as a message, which the harness drew on their screen, and a session
started new was given none. Now the hook brings the frame as context under `own` as it does under `beside`, after a
cut and to a new session. Every home is made in a temporary folder, from a made-up transcript. No model, no network.

Run with pytest, or without it:  python3 tests/test_own.py
"""

from __future__ import annotations

import inspect
import json
import sys
import tempfile
from pathlib import Path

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


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            with tempfile.TemporaryDirectory(prefix="crossing-test-") as folder:
                test(Path(folder)) if inspect.signature(test).parameters else test()
            print("ok", name)
