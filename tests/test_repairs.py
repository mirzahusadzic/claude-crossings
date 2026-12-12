"""Regression cases for the door, the archive and the frame."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_edges import through  # noqa: E402
from test_nest import SESSION, framed, nested  # noqa: E402
from test_nest import made as tied_home  # noqa: E402
from test_store import A, B, home, own_folder, row, started_by, sweep  # noqa: E402

from crossing import door, frame, hook, layer, record, serve, store, transcript  # noqa: E402


def test_narrowing_passes_over_a_file_gone_since_it_was_listed(tmp_path):
    folder, _ = home(tmp_path)
    page, gone = folder / "hand-over.md", folder / "store.db.new-journal"
    page.chmod(0o644)
    with patch.object(Path, "rglob", lambda self, pattern: iter([gone, page])):
        narrowed = record.narrow(folder)  # another read was making the index again, and its journal is gone
    assert record.WINDOWS or (narrowed >= 1 and page.stat().st_mode & 0o077 == 0)


def test_quote_breaks(tmp_path):
    text = "Tern.\r\n\nMooring\rhere.\u2028Next."
    folder, _ = home(tmp_path, [row("user", A, 1, text), row("assistant", B, 2, "blue")])
    assert "[Tern]. Mooring here. Next." in door.show_find(store.find(folder, "tern"))
    assert "Tern. Mooring here. Next." in door.show_find(store.find(folder, "blue", around=1))
    assert "Tern. Mooring here. Next." in frame.quoted({"text": text, "id": A})
    assert "Tern. Mooring here. Next." in store.worded(folder, {A})[A]


def test_find_runs(tmp_path):
    hits = {1, 2, 4, 7, 11}
    rows = [row("user", f"{i:08d}", i, ("blue " * i if i in hits else "plain")) for i in range(13)]
    folder, _ = home(tmp_path, rows)
    answer = door.show_find(store.find(folder, "blue", around=1))
    for i in range(13):
        assert answer.count(f"`{i:08d}`") == (i != 9)
        assert (f"- `{i:08d}`" in answer) == (i in hits)
    assert [answer.index(f"`{i:08d}`") for i in range(9)] == sorted(answer.index(f"`{i:08d}`") for i in range(9))


def test_interrupted(tmp_path):
    notice = "[Request interrupted by user]"
    other = "[Request interrupted by user for tool use]"
    rows = [
        row("user", "12340001", 1, "About " + notice),
        row("user", B, 2, notice),
        row("user", A, 3, [{"type": "text", "text": other}]),
    ]
    folder, _ = home(tmp_path, rows)
    assert [r["name"] for r in store.find(folder, "interrupted")["said"]] == ["12340001"]
    assert store.look(folder)["unanswered"].startswith("12340001")
    assert "notice 2 " in next((folder / "said").glob("*.counts")).read_text()
    page = store.said_pages(folder)[0]
    kept = json.loads(page.read_text())
    with page.open("a") as out:
        print(json.dumps(dict(kept, uuid=B + "-old", id=B, text=notice, at=rows[1]["timestamp"])), file=out)
    store.build(folder)
    assert store.look(folder)["unanswered"].startswith("12340001")
    assert notice in page.read_text()


def test_label_answers(tmp_path):
    folder, _ = home(tmp_path, [row("user", "12345678", 1, "Which coat?")])
    assert store.look(folder)["unanswered"]
    assert store.mark(folder, "work", "session", "The last coat.", ["12345678"])["id"]
    assert not store.look(folder)["unanswered"]
    assert "not answered" not in frame.compose(folder, new=True)


def test_mark_named_twins(tmp_path):
    folder, _ = home(tmp_path, [row("user", A + "-0", 1, "first"), row("user", A + "-1", 2, "second")])
    why = store.mark(folder, "work", "both", "Either", [A])["why"]
    assert f"`{A}-0` or `{A}-1`" in why
    assert store.mark(folder, "work", "both", "First", [A + "-0"])["written"]
    assert store.mark(folder, "next", "session", "Second", [A + "-1-000"])["written"]
    store.build(folder)
    for i, key in enumerate(("W2", "N1")):
        name = f"{A}-{i}"
        label = store.listed(folder, ids=(key,))["labels"][0]
        assert label["state"] == "carried" and store.rests(label) == name
        assert key in str(store.thread(folder, name, 0)["labels"])
    assert store.find(folder, "First")["labels"][0]["shown"]
    assert "W2" not in str(store.thread(folder, A + "-1", 0)["labels"])
    store.strike(folder, A + "-0-0000-4000-8000-000000000000")
    assert store.listed(folder, ids=("W2",))["labels"][0]["state"] == "unresolved"


def test_many_exact_anchors_share_the_naming_pass(tmp_path):
    folder, _ = home(tmp_path, [row("user", A + f"-{i}", i, "coat") for i in range(10)])
    for i in range(10):
        assert store.mark(folder, "work", "both", "coat", [A + f"-{i}"])["written"]
    with patch.object(store, "_beginning", wraps=store._beginning) as names:
        assert len(store.listed(folder)["labels"]) == 11
        assert names.call_count == 1


def test_shared_names_made_once(tmp_path):
    folder, _ = home(tmp_path, [row("user", A + "-0", 1, "first"), row("user", A + "-1", 2, "second")])
    page = folder / "hand-over.md"
    page.write_text("".join(f"| W{i} | Work | both | `{A}` |\n" for i in range(1, 51)))
    store.build(folder)
    with patch.object(store, "_beginning", wraps=store._beginning) as names:
        assert len(store.listed(folder, limit=50)["labels"]) == 50
        assert names.call_count == 1


def test_same_call_two_models(tmp_path):
    folder, _ = home(tmp_path)
    given = {"sentence": "A label.", "anchors": [A]}
    before = {"hook_event_name": "PreToolUse", "tool_name": "door__mark", "tool_input": given}
    with started_by("cli"), patch.dict("os.environ", CLAUDE_PROJECT_DIR=str(folder.parent)):
        for session in ("north", "south"):
            layer.arrive(folder, session, "model-" + session)
            assert hook.run({**before, "session_id": session}) is None
            assert given == {"sentence": "A label.", "anchors": [A]}
        # North calls first, but the server sees only the arguments and takes the newest match.
        for key, model in (("W2", "model-south"), ("W3", "model-north")):
            message, failed = serve.call("mark", given)
            assert not failed and message.startswith(f"marked {key} ")
            assert store.listed(folder, ids=(key,))["labels"][0]["model"] == model
        assert (folder / layer.CALLING).read_text() == ""


def test_busy_calling(tmp_path):
    folder, _ = home(tmp_path)
    with patch.object(store, "_locked", return_value=None):
        try:
            layer.hand(folder, "mark", {}, "made-up")
        except OSError:
            assert not (folder / layer.CALLING).exists()
        else:
            raise AssertionError("wrote without the lock")


def test_third_stack(tmp_path):
    folder, _ = home(tmp_path)
    page = folder / "hand-over.md"
    with page.open("a") as out:
        for i in range(2, 5):
            previous = store.labels(folder)[-1]
            print(f"| W{i} | Work {i} | both | `W{i - 1}@{store.digest(previous['text'])}` |", file=out, flush=True)
    assert store.build(folder)["states"]["misaligned"] == 1
    assert store.look(folder)["misaligned"] == ["W4"]


def test_bare_family_key(tmp_path):
    folder, _ = home(tmp_path)
    with (folder / "hand-over.md").open("a") as out:
        print(f"| X1 | Stop | session | `{A}` |", file=out)
        print(f"| X2 | Still stop | session | X1, `{B}` |", file=out)
        print(f"| S1 | Enough | both | `X2`, `{B}` |", file=out)
    store.build(folder)
    assert [r["id"] for r in store.listed(folder, ids=("X2",))["labels"]] == ["X1", "X2", "S1"]
    assert store.listed(folder, ids=("X1",))["labels"][0]["state"] == "cooled"
    assert store.strike(folder, "X1")["struck"]
    assert store.mark(folder, "refused", "session", "Still.", ["S1", A])["written"]
    assert store.families(store.labels(folder))["X3"] == "X1"


def test_small_frame_with_every_notice(tmp_path):
    spoken = row("assistant", B, 2, "A reply.")
    spoken["message"]["model"] = "m" * 100
    folder, _ = home(tmp_path, [row("user", A, 1, "Ask."), spoken, row("user", "12345678", 3, "Again?")])
    store.mark(folder, "next", "session", "next " * 700, [A])
    store.mark(folder, "work", "both", "work " * 400, [A])
    (folder / "frame-size").write_text("2400")
    store.reached(folder, "mark", ["N1", A])
    made = frame.compose(folder, new=True, model="other")
    assert len(made) <= 2400 and "not answered" in made
    assert "Each line below" not in made, len(made)
    reason = "refusal " * 400 + "whole."
    store.mark(folder, "refused", "session", reason, [A])
    made = frame.compose(folder, new=True, model="other")
    assert reason in made and 2400 < len(made) <= frame.MOST


def test_gaps_in_standing(tmp_path):
    folder, _ = home(tmp_path)
    with (folder / "hand-over.md").open("a") as out:
        for i in range(2, 7):
            print(f"| R{i} | {'x' * 8000 if i % 2 == 0 else 'Short'} | session | `{A}` |", file=out)
    store.build(folder)
    made = frame.compose(folder)
    assert "not carried: R2, R4, R6;" in made and "- R3 " in made and "- R5 " in made


def test_busy_frame(tmp_path):
    folder = tied_home(tmp_path)
    path = tmp_path / f"{SESSION}-0001.jsonl"
    expected = framed(folder)
    assert nested(expected) and frame.trade(folder, expected, session=SESSION)
    (folder / "mode").write_text("beside")
    (folder / "carry").write_text("note")
    (folder / layer.CALLING).touch()
    with (
        started_by("cli"),
        patch.dict("os.environ", CLAUDE_PROJECT_DIR=str(folder.parent)),
        patch.object(store, "_locked", return_value=None),
    ):
        assert serve.call("look", {}) == (store.BUSY.format("read"), True)
        assert serve.call("crossing", {}) == (expected, False)
        assert through("frame", "--cwd", str(folder.parent), "--transcript", str(path)) == (0, expected)
        assert frame.trade(folder, expected, session=SESSION) == ""
        with patch.object(store, "archive", return_value=1), patch.object(store, "refresh", side_effect=TimeoutError):
            assert through("frame", "--cwd", str(folder.parent), "--transcript", str(path)) == (0, expected)
        (folder / "store.db").unlink()  # a refresh that needs the lock, too
        event = {"hook_event_name": "SessionStart", "source": "compact", "transcript_path": str(path)}
        assert json.loads(hook.carried(event))["hookSpecificOutput"]["additionalContext"] == expected
        assert not (folder / "store.db").exists()
    assert frame.with_trade(tmp_path / "absent")[1] == "" and not (tmp_path / "absent").exists()


def test_short_strike_record(tmp_path):
    folder, _ = home(tmp_path)
    assert store.strike(folder, "session:session-")["struck"]
    page = folder / "struck.txt"
    before = page.read_text()
    assert len(before.splitlines()) == 5

    def status(*args):
        return through("status", "--cwd", str(folder.parent), *args)[1]

    assert "shorter than it was" not in status()
    page.write_text(before.splitlines()[0] + "\n# no token\n")
    for args in ((), ("--short",), ("--bare",)):
        assert "shorter than it was" in status(*args)
    assert store.strike(folder, "R1")["struck"]
    assert "shorter than it was" in status()
    page.unlink()
    assert "shorter than it was" in status()
    page.write_text(before + "R1\n")
    assert "shorter than it was" not in status()


def test_older_strikes(tmp_path):
    folder, _ = home(tmp_path)
    page = folder / "struck.txt"
    page.write_text("R1\nR1\n")
    store.build(folder)
    page.write_text("R1\n")
    assert store.fewer_strikes(folder)
    with patch.object(store, "_receipt_lines", side_effect=OSError):
        assert not store.fewer_strikes(folder)


def test_hook_keeps_a_trip_out_and_back(tmp_path):
    folder, path = home(tmp_path, [])
    project = folder.parent
    with path.open("a") as out:
        for i, place in enumerate((project, tmp_path, project)):
            print(json.dumps(dict(row("user", f"{i:08d}", i, "paint"), cwd=str(place))), file=out)
    with started_by("cli"):
        hook.run({"hook_event_name": "PreToolUse", "cwd": str(project), "transcript_path": str(path)})
    assert store.status(folder)["his"] == 3


def test_transcript_places(tmp_path):
    folder, _ = home(tmp_path, [])
    project = folder.parent
    (project / "outside").symlink_to(tmp_path)
    path = tmp_path / "second.jsonl"

    def build(first, last):
        rows = [row("user", f"{i:08d}", i, "paint") for i in range(3)]
        rows[1]["cwd"], rows[2]["cwd"] = first, last
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        code, answer = through("build", "--cwd", str(project), "--transcript", str(path))
        assert code == 0, answer
        return answer

    for other in (str(tmp_path), str(project / "outside"), "relative", "/\x00bad"):
        assert "Passed over the transcript" in build(other, str(project))
        assert str(path.resolve()) not in store.markers(folder)
        assert store.status(folder)["his"] == 0
    assert "Newly archived: 3." in build(str(project / "deeper"), str(tmp_path))
    assert not (project / "deeper").exists()
    assert "Passed over" not in build(None, None)


def test_previous_session_tail(tmp_path):
    folder, path = home(tmp_path)

    def start(name):
        hook.run(
            {
                "hook_event_name": "SessionStart",
                "source": "startup",
                "cwd": str(folder.parent),
                "session_id": name,
                "transcript_path": str(tmp_path / (name + ".jsonl")),
            }
        )

    def add(target, uid, where):
        with target.open("a") as out:
            print(json.dumps(dict(row("user", uid, 9, "A last prompt."), cwd=str(where))), file=out)

    add(path, "1f000000", folder.parent)  # the session stands in the project,
    add(path, "20000000", tmp_path)  # then its shell moves, and it is killed
    add(tmp_path / "unknown.jsonl", "20000001", folder.parent)
    with started_by("cli"):
        hook.catch_up(tmp_path / "bad.name.jsonl", folder)
        assert not store.thread(folder, "20000000")["found"]
        start("empty-one")
        assert store.thread(folder, "20000000")["found"]
        assert not store.thread(folder, "20000001")["found"]
        add(tmp_path / "empty-one.jsonl", "20000002", folder.parent)
        start("empty-two")
        assert store.thread(folder, "20000002")["found"]
        start("empty-three")
        start("empty-three")
        assert store.status(folder)["his"] == 5


def test_previous_session_behind_another(tmp_path):
    folder, path = home(tmp_path)
    later = tmp_path / "later-one.jsonl"
    rollout = str(tmp_path / "elsewhere" / "rollout-1.jsonl")

    def add(target, uid):
        with target.open("a") as out:
            print(json.dumps(row("user", uid, 9, "A last prompt.")), file=out)

    with started_by("cli"):
        hook.catch_up(later, folder)
        add(later, "23000001")
        store.archive(later, folder)  # another session of this project is archived after the first
        add(path, "23000002")  # and the first is killed with a prompt no hook read
        hook.catch_up(tmp_path / "later-two.jsonl", folder)
        assert store.thread(folder, "23000002")["found"]
        held = store.markers(folder)
        for name in (rollout, str(tmp_path / "bad.name.jsonl"), str(tmp_path / "notes.txt")):
            held[name] = {"offset": 0, "check": ""}  # another host's, one no id names, one that is no transcript
        store._write_markers(folder, held)
        add(path, "23000003")
        hook.catch_up(tmp_path / "later-three.jsonl", folder)
        assert store.thread(folder, "23000003")["found"]
        assert store.markers(folder)[rollout] == {"offset": 0, "check": ""}
        with patch.object(store, "_archive", wraps=store._archive) as read:
            hook.catch_up(tmp_path / "later-four.jsonl", folder)
            hook.catch_up(tmp_path / "later-four.jsonl", folder)
        assert not read.called  # a transcript as long as its marker says is not opened
        assert list(store.markers(folder))[-1] == str((tmp_path / "later-four.jsonl").resolve())
    link = tmp_path / "link.jsonl"
    link.symlink_to(path)
    assert not store._unread(link, 0) and not store._unread(tmp_path / "gone.jsonl", 0)
    assert store._unread(path, 0) and not store._unread(path, path.stat().st_size)


def test_previous_from_another_project(tmp_path):
    folder, _ = home(tmp_path)
    brought = tmp_path / "brought-1.jsonl"

    def add(uid, text):
        with brought.open("a") as out:
            print(json.dumps({**row("user", uid, 9, text), "cwd": str(tmp_path / "elsewhere")}), file=out)

    add("24000001", "Said in another project.")
    store.archive(brought, folder, taken=True)  # brought in by hand, as a release before this one allowed
    store.refresh(folder)
    add("24000002", "Said there since.")
    with started_by("cli"):
        hook.run(
            {
                "hook_event_name": "SessionStart",
                "source": "startup",
                "cwd": str(folder.parent),
                "session_id": "later-five",
                "transcript_path": str(tmp_path / "later-five.jsonl"),
            }
        )
    store.refresh(folder)
    assert store.thread(folder, "24000001")["found"] and not store.thread(folder, "24000002")["found"]


def test_previous_asks_the_reader(tmp_path):
    projects = tmp_path / ".claude" / "projects"
    (projects / "one").mkdir(parents=True)
    own = tmp_path.resolve
    there = projects.resolve() / "one"
    assert transcript.session_id(there / "abcdef0123.jsonl") == "abcdef01"
    assert transcript.known(there / "abcd0001.jsonl", None, own)  # in a folder of the account's projects
    assert transcript.known(tmp_path / "abcd0001.jsonl", tmp_path, own)  # beside the transcript that starts
    assert not transcript.known(tmp_path / "abcd0001.jsonl", None, own)
    assert not transcript.known(tmp_path / "abcd0001.jsonl", there, own)
    assert not transcript.known(there / "abcd0001.txt", there, own)
    assert not transcript.known(tmp_path / "other" / "projects" / "one" / "abcd0001.jsonl", None, own)


def test_previous_past_one_that_cannot_be_read(tmp_path):
    folder, path = home(tmp_path)
    later = tmp_path / "later-one.jsonl"
    read = store._archive

    def add(target, uid):
        with target.open("a") as out:
            print(json.dumps(row("user", uid, 9, "A last prompt.")), file=out)

    def refusing(previous, *rest):
        if previous.name == path.name:
            raise PermissionError("not to be read")
        return read(previous, *rest)

    with started_by("cli"):
        hook.catch_up(later, folder)
        add(path, "25000001")
        add(later, "25000002")
        with patch.object(store, "_archive", side_effect=refusing):
            hook.catch_up(tmp_path / "later-two.jsonl", folder)
    store.refresh(folder)
    assert not store.thread(folder, "25000001")["found"] and store.thread(folder, "25000002")["found"]
    assert list(store.markers(folder))[-1] == str((tmp_path / "later-two.jsonl").resolve())


def test_previous_in_joined_folder(tmp_path):
    folder, _ = home(tmp_path)
    projects = tmp_path / ".claude" / "projects"
    one = projects / "one" / "abcd0001.jsonl"
    one.parent.mkdir(parents=True)
    other = projects / "other" / "abcd0002.jsonl"
    other.parent.mkdir()
    with started_by("cli"), own_folder(tmp_path.resolve()):
        hook.catch_up(one, folder)
        one.write_text(json.dumps(row("user", "22000001", 8, "A last coat.")) + "\n")
        hook.catch_up(other, folder)
        assert store.thread(folder, "22000001")["found"]
        other.write_text(json.dumps(row("user", "22000002", 9, "Still here.")) + "\n")
        hook.run({"hook_event_name": "SessionStart", "cwd": str(folder.parent), "session_id": "abcd0003"})
        assert store.thread(folder, "22000002")["found"]


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
            try:
                test(folder)
            finally:
                sweep(folder)
            print("ok", name)
