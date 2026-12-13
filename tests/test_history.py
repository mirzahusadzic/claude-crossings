"""A home's strike history, kept beside the person's record of switches: the identifier and the digest
the shared examples give, the line each act leaves, what is done with a file that is no history, and
what the person is told while a home is ahead of it. Every home, key and record here is made up.

Run with pytest, or without it:  python3 tests/test_history.py [a part of a test's name ...]
"""

from __future__ import annotations

import contextlib
import fcntl
import io
import json
import stat
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_count import set_to  # noqa: E402
from test_store import A, B, at_terminal, home, sweep  # noqa: E402  (and its data folder: no test reaches the real record)

from crossing import door, history, store  # noqa: E402

SHARED = json.loads((ROOT / "tests" / "strike-history-v1" / "vectors.json").read_text(encoding="utf-8"))
KEY = bytes.fromhex(SHARED["key_hex"])


def test_shared_examples_give_the_identifier_and_each_history(tmp_path):
    """The examples both hosts hold: the tokens the reader of struck.txt finds in each file, and the
    identifier and the last step this module makes of them."""
    assert len(SHARED["cases"]) == 22
    assert history.identifier(KEY) == SHARED["home_id"]
    for n, case in enumerate(SHARED["cases"]):
        folder = tmp_path / str(n)
        folder.mkdir()
        if case["struck_txt_hex"] is not None:
            (folder / "struck.txt").write_bytes(bytes.fromhex(case["struck_txt_hex"]))
        tokens = store._strike_lines(folder)
        assert tokens == case["tokens"], case["case"]
        made = history.line("/a/home", KEY, tokens)
        assert made == {
            "home": "/a/home",
            "home_id": SHARED["home_id"],
            "strike_count": case["count"],
            "strike_digest": case["history"],
        }, case["case"]
        assert len(history.steps(KEY, tokens)) == case["count"] + 1


def test_shared_examples_tell_an_order_and_a_repeat_apart():
    """Two homes with the same tokens in another order, or one token more, have other histories; and a
    history's beginning is the same whatever follows."""
    one, other = history.steps(KEY, ["a", "b"]), history.steps(KEY, ["b", "a"])
    assert one[0] == other[0] and one[1:] != other[1:] and one[2] != other[2]
    assert history.steps(KEY, ["a", "a"])[:2] == history.steps(KEY, ["a"])
    assert history.identifier(b"\x01" * 32) != history.identifier(KEY)


@contextlib.contextmanager
def a_record(folder: Path):
    """A person's record of switches of this test's own, with its history beside it; and a short
    wait for a lock, so that a held one is given up soon."""
    folder.mkdir(parents=True, exist_ok=True)
    was = store.WAIT
    store.WAIT = 0.1
    store._strikes_behind.clear()
    try:
        with set_to(CROSSING_SWITCHED=str(folder / "switched")):
            yield folder / "switched.history"
    finally:
        store.WAIT = was
        store._strikes_behind.clear()


def as_it_stands(crossings: Path) -> dict:
    """The line a home should have, made here from its own key and its own list of strikes."""
    key = bytes.fromhex((crossings / "said" / "runs.key").read_text(encoding="ascii").strip())
    return history.line(store.spelled(crossings), key, store._strike_lines(crossings))


def lines_of(path: Path) -> list[dict]:
    return [json.loads(each) for each in path.read_text(encoding="utf-8").splitlines() if each.strip()]


def test_struck_message_leaves_the_homes_line_in_the_history(tmp_path):
    """A strike makes the home's key where there was none and adds one line: the home as the record
    spells it, its identifier, and the count and the digest of its strikes. The next strike adds the next."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        assert not kept.exists() and not (crossings / "said" / "runs.key").exists()  # nothing struck: no line, no key
        out = store.strike(crossings, A)
        assert out["struck"] and "behind" not in out
        first = as_it_stands(crossings)
        assert first["strike_count"] == 1 and first["home"] == store.spelled(crossings)
        assert lines_of(kept) == [first]
        assert list(first) == list(history.KEYS)  # in the one order both programs write
        assert kept.read_bytes().endswith(b"}\n") and stat.S_IMODE(kept.stat().st_mode) == 0o600
        assert store.strike(crossings, B)["struck"]
        second = as_it_stands(crossings)
        assert second["strike_count"] == 2 and second["home_id"] == first["home_id"]
        assert lines_of(kept) == [first, second]
        assert sorted(each.name for each in kept.parent.iterdir() if each.name.startswith(".")) == []


def test_struck_twice_in_two_homes_keeps_each_homes_lines(tmp_path):
    """Two homes have two identifiers, and a line of one is no line of the other."""
    with a_record(tmp_path / "own") as kept:
        one, _ = home(tmp_path / "one")
        other, _ = home(tmp_path / "other")
        (other / "said" / "runs.key").write_text(
            "6b" * 32 + "\n", encoding="ascii"
        )  # the tests' homes share one made-up key
        assert store.strike(one, A)["struck"] and store.strike(other, A)["struck"]
        found = lines_of(kept)
        assert found == [as_it_stands(one), as_it_stands(other)]
        assert found[0]["home_id"] != found[1]["home_id"] and found[0]["strike_digest"] != found[1]["strike_digest"]


def test_built_home_gets_the_line_its_history_lacks(tmp_path):
    """A strike the history never met (written by an older make, or pulled in) is caught up at a
    build; a build of a home that is up to date writes nothing; one of a home with no strike makes no key."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        store.build(crossings)
        assert not kept.exists() and not (crossings / "said" / "runs.key").exists()
        (crossings / "struck.txt").write_text("session:zzzzzzzz  # by hand\n", encoding="utf-8")
        store.build(crossings)
        assert lines_of(kept) == [as_it_stands(crossings)] and as_it_stands(crossings)["strike_count"] == 1
        before = (kept.read_bytes(), kept.stat().st_ino)
        store.build(crossings)
        assert (kept.read_bytes(), kept.stat().st_ino) == before  # not written a second time
        kept.unlink()  # the record lost its history: the next build makes the line again
        store.build(crossings)
        assert lines_of(kept) == [as_it_stands(crossings)]


def test_built_home_that_moved_keeps_its_identifier(tmp_path):
    """A home that lies elsewhere now is the same home: a line with its new folder and its old identifier."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        assert store.strike(crossings, A)["struck"]
        was = as_it_stands(crossings)
        moved = crossings.parent.with_name("elsewhere")
        crossings.parent.rename(moved)
        store.consent(moved)
        store.build(moved / "crossings")
        now = as_it_stands(moved / "crossings")
        assert lines_of(kept) == [was, now]
        assert now["home"] != was["home"] and {k: now[k] for k in history.KEYS[1:]} == {
            k: was[k] for k in history.KEYS[1:]
        }


def test_adopted_home_has_its_line_from_its_first_moment(tmp_path):
    """A home this computer has no record of is known to the history as it is adopted: with the
    strikes it came with, and where it came with a key and no strike, with none. One with neither
    is only switched on: nothing is added to it, and it has no line yet."""
    with a_record(tmp_path / "theirs"):
        crossings, _ = home(tmp_path)
        assert store.strike(crossings, A)["struck"]
        bare, _ = home(tmp_path / "bare")
        keyed, _ = home(tmp_path / "keyed")
        (keyed / "said" / "runs.key").write_text("6b" * 32 + "\n", encoding="ascii")  # as a copy put back has one
    with a_record(tmp_path / "own") as kept:  # another computer's record: it knows none of the homes
        assert store.switch(crossings.parent, "on") == "unclaimed" and not kept.exists()
        assert store.switch(crossings.parent, "adopt") in ("on", "again", "restored")
        assert lines_of(kept) == [as_it_stands(crossings)] and lines_of(kept)[0]["strike_count"] == 1
        assert store.switch(bare.parent, "adopt") in ("on", "again", "restored")
        assert len(lines_of(kept)) == 1 and not (bare / "said" / "runs.key").exists()
        assert store.switch(keyed.parent, "adopt") in ("on", "again", "restored")
        assert lines_of(kept)[1] == as_it_stands(keyed) and lines_of(kept)[1]["strike_count"] == 0
        assert lines_of(kept)[1]["strike_digest"] == history.steps(bytes.fromhex("6b" * 32), [])[0].hex()


LINE = {"home": "/another/home", "home_id": "1" * 64, "strike_count": 3, "strike_digest": "2" * 64}
WHOLE = json.dumps(LINE) + "\n"
# what is there and is no history: each is left as it is, to the byte
DAMAGED = {
    "a torn last line": WHOLE + WHOLE[:40],
    "a key the line should not have": json.dumps({**LINE, "created_at": "2026-01-01T00:00:00Z"}) + "\n",
    "a key too few": json.dumps({k: v for k, v in LINE.items() if k != "home"}) + "\n",
    "a key named twice": WHOLE[:-2] + ', "strike_count": 3}\n',
    "a digest that is no hex": json.dumps({**LINE, "strike_digest": "z" * 64}) + "\n",
    "a digest in capitals": json.dumps({**LINE, "strike_digest": "A" * 64}) + "\n",
    "an identifier too short": json.dumps({**LINE, "home_id": "1" * 63}) + "\n",
    "a count below nothing": json.dumps({**LINE, "strike_count": -1}) + "\n",
    "a count that is no whole number": WHOLE.replace('"strike_count": 3', '"strike_count": 3.0'),
    "a count that is a yes": WHOLE.replace('"strike_count": 3', '"strike_count": true'),
    "a count no program can hold": json.dumps({**LINE, "strike_count": 2**63}) + "\n",
    "a home that is no whole path": json.dumps({**LINE, "home": "another/home"}) + "\n",
    "a line that is a list": WHOLE + "[]\n",
    "a line that is no JSON": WHOLE + "struck\n",
}


def test_unread_history_is_left_as_it_is(tmp_path):
    """A file that is there and is no strike history, whole, is never written over: the strike is made,
    the file keeps its bytes, and the answer says which file cannot be read."""
    cases = {name: text.encode("utf-8") for name, text in DAMAGED.items()}
    cases["a byte that is no text"] = WHOLE.encode("utf-8") + b"\xff\n"
    for n, (name, data) in enumerate(cases.items()):
        with a_record(tmp_path / f"own-{n}") as kept:
            crossings, _ = home(tmp_path / str(n))
            kept.write_bytes(data)
            out = store.strike(crossings, A)
            assert out["struck"], name
            assert kept.read_bytes() == data, name
            assert out["behind"] == (1, store.RECORD_UNREAD, str(kept)), name
            assert store.strike(crossings, B)["behind"][0] == 2, name


def test_unread_is_not_said_of_a_history_another_program_wrote(tmp_path):
    """What the other program may leave is read: a line of another home, the same line twice, an empty
    line, a last line with no line feed. The home's line is added after them, and each stays."""
    for n, data in enumerate((WHOLE, WHOLE + WHOLE, WHOLE + "\n  \n", WHOLE[:-1], "")):
        with a_record(tmp_path / f"own-{n}") as kept:
            crossings, _ = home(tmp_path / str(n))
            kept.write_text(data, encoding="utf-8")
            assert "behind" not in store.strike(crossings, A)
            assert lines_of(kept) == [LINE] * data.count("{") + [as_it_stands(crossings)]


def test_unread_leftovers_of_another_program_stay(tmp_path):
    """An unfinished file of this program's is taken away as the next line is written; another
    program's is left to it, and neither is read as the history."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        ours, theirs = kept.with_name(".door-1-switched.history"), kept.with_name(".native-1-switched.history")
        ours.write_text("half a li", encoding="utf-8")
        theirs.write_text("half a li", encoding="utf-8")
        assert "behind" not in store.strike(crossings, A)
        assert not ours.exists() and theirs.read_text(encoding="utf-8") == "half a li"
        assert lines_of(kept) == [as_it_stands(crossings)]


def test_strike_stands_while_the_record_is_held(tmp_path):
    """Another program holds the record's lock: the message is struck all the same, no line is
    written, and the answer says why. The next act that holds the home writes it."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        assert store.matches(crossings, A) and store.matches(crossings, B)
        with open(kept.with_name("switched.lock"), "a") as other:
            fcntl.flock(other.fileno(), fcntl.LOCK_EX)
            out = store.strike(crossings, A)
            assert out["struck"] and out["behind"] == (1, store.RECORD_HELD, "")
            assert not store.matches(crossings, A) and not kept.exists()
            assert store.strike(crossings, B)["behind"] == (2, store.RECORD_HELD, "")
        store.build(crossings)  # the lock is free again
        assert lines_of(kept) == [as_it_stands(crossings)] and lines_of(kept)[0]["strike_count"] == 2
        assert store._strikes_behind == {}


def test_strike_stands_where_the_history_cannot_be_written(tmp_path):
    """The file's place is taken by a folder, or the home's key holds no key: the strike is made, and
    the answer names what the reason is about."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        kept.mkdir()
        out = store.strike(crossings, A)
        assert out["struck"] and out["behind"][0] == 1 and out["behind"][2] == str(kept)
        assert out["behind"][1] == "the record cannot be written, is a directory"
        kept.rmdir()
        (crossings / "said" / "runs.key").write_text("no key\n", encoding="ascii")
        out = store.strike(crossings, B)
        assert out["struck"] and out["behind"] == (2, store.KEY_UNREAD, str(crossings / "said" / "runs.key"))
        assert not kept.exists()


def says(crossings: Path, *argv: str) -> str:
    """What the door prints for the person at their own terminal."""
    out = io.StringIO()
    with at_terminal(), contextlib.redirect_stdout(out):
        door.main([*argv, "--cwd", str(crossings.parent)])
    return out.getvalue()


HELD_NOW = (
    " It is not in your record of strikes yet (the record is held by another program), so an older copy could "
    "still bring it back. Crossings writes it the next time it runs here."
)
ONE_BEHIND = (
    "1 strike is not in your record of strikes yet (the record is held by another program), so an older copy of "
    "this home could still bring it back. Crossings writes it the next time it runs here."
)
TWO_BEHIND = (
    "2 strikes are not in your record of strikes yet ({}), so an older copy of this home could still bring them "
    "back. Crossings writes them {}."
)


def test_answer_of_a_strike_says_why_its_line_is_missing(tmp_path):
    """The strike's own answer, a sentence after what it always says: only where the line was not
    written, with the reason, and with no path."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        with open(kept.with_name("switched.lock"), "a") as other:
            fcntl.flock(other.fileno(), fcntl.LOCK_EX)
            said = says(crossings, "strike", A)
        assert said.startswith(f"struck {A}: ") and "it will not come back at a build." + HELD_NOW in said
        kept.write_text("no history\n", encoding="utf-8")
        said = says(crossings, "strike", B)
        assert (
            " It is not in your record of strikes yet (the record cannot be read), so an older copy could still "
            "bring it back. Crossings writes it once that is mended."
        ) in said
        assert str(kept) not in said


def test_answer_of_a_strike_says_nothing_more_where_the_line_is_written(tmp_path):
    with a_record(tmp_path / "own"):
        crossings, _ = home(tmp_path)
        said = says(crossings, "strike", A)
        assert said.startswith(f"struck {A}: ") and "record of strikes" not in said


def test_status_says_how_many_strikes_the_history_lacks_and_why(tmp_path):
    """One line of the person's status, while the home is ahead of its history: the count, the reason,
    the file where the reason is about one, and when it will be written. A session is given no path."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        with open(kept.with_name("switched.lock"), "a") as other:
            fcntl.flock(other.fileno(), fcntl.LOCK_EX)
            assert store.strike(crossings, A)["struck"]
            assert " " + ONE_BEHIND in says(crossings, "status")
            assert ONE_BEHIND in says(crossings, "status", "--short").splitlines()  # on a line of its own
            assert store.strike(crossings, B)["struck"]
            assert TWO_BEHIND.format(store.RECORD_HELD, "the next time it runs here") in says(crossings, "status")
        kept.write_text("no history\n", encoding="utf-8")
        assert TWO_BEHIND.format(f"the record cannot be read: {kept}", "once that is mended") in says(
            crossings, "status"
        )
        assert TWO_BEHIND.format("the record cannot be read", "once that is mended") in says(
            crossings, "status", "--bare"
        )
        kept.unlink()
        kept.mkdir()
        assert TWO_BEHIND.format(
            f"the record cannot be written, is a directory: {kept}", "once that is mended"
        ) in says(crossings, "status")


def test_status_says_the_count_the_history_lacks_and_no_more(tmp_path):
    """A history that holds the home's first strike lacks one of its two."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        assert "behind" not in store.strike(crossings, A)
        with open(kept.with_name("switched.lock"), "a") as other:
            fcntl.flock(other.fileno(), fcntl.LOCK_EX)
            assert store.strike(crossings, B)["behind"] == (1, store.RECORD_HELD, "")
            assert ONE_BEHIND in says(crossings, "status")


def test_quiet_status_while_no_strike_is_missing(tmp_path):
    """Nothing of the history is said of a home with no strike, of one whose history is up to date, or
    once a line that was missing is written; and status itself writes a missing line."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        assert "record of strikes" not in says(crossings, "status") and not kept.exists()
        assert "behind" not in store.strike(crossings, A)
        assert "record of strikes" not in says(crossings, "status")
        assert "record of strikes" not in says(crossings, "status", "--short")
        with open(kept.with_name("switched.lock"), "a") as other:
            fcntl.flock(other.fileno(), fcntl.LOCK_EX)
            assert store.strike(crossings, B)["behind"][0] == 1
            assert "record of strikes" in says(crossings, "status")
        assert "record of strikes" not in says(crossings, "status")  # written by this status itself
        assert lines_of(kept)[-1] == as_it_stands(crossings) and lines_of(kept)[-1]["strike_count"] == 2
        assert "record of strikes" not in says(crossings, "status")


def test_quiet_status_of_a_home_switched_off_writes_nothing(tmp_path):
    """A home that is off is only read: its status neither writes the history nor speaks of it."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        (crossings / "struck.txt").write_text("session:zzzzzzzz\n", encoding="utf-8")
        assert store.switch(crossings.parent, "off") == "off"
        assert "record of strikes" not in says(crossings, "status") and not kept.exists()


def test_too_long_a_file_is_no_history(tmp_path):
    """A file past the bound is not read, as the other program does not read it either."""
    kept = tmp_path / "switched.history"
    kept.write_text(WHOLE * 3, encoding="utf-8")
    assert history.read(kept) == [LINE] * 3
    was, history.MOST = history.MOST, len(WHOLE) * 3 - 1
    try:
        try:
            history.read(kept)
        except history.Unread:
            pass
        else:
            raise AssertionError("a file past the bound was read")
    finally:
        history.MOST = was


def test_write_that_fails_leaves_no_file_of_its_own(tmp_path):
    """Where the file cannot be put in place, the error is given on, the unfinished file is taken
    away, and what was there stays."""
    kept = tmp_path / "switched.history"
    kept.write_text(WHOLE, encoding="utf-8")
    real = history.os.replace

    def refused(*paths):
        raise PermissionError(13, "Permission denied")

    history.os.replace = refused
    try:
        try:
            history.add(kept, {**LINE, "strike_count": 4})
        except OSError:
            pass
        else:
            raise AssertionError("the line was said to be added")
    finally:
        history.os.replace = real
    assert [each.name for each in tmp_path.iterdir()] == ["switched.history"] and kept.read_text(
        encoding="utf-8"
    ) == WHOLE


def test_bytes_another_program_wrote_stay_as_they_are(tmp_path):
    """A line is added after what the file held, byte for byte: another spelling of the same line,
    its keys in another order, a letter written as an escape, a last line with no line feed."""
    theirs = (
        '{"strike_digest":"'
        + "2" * 64
        + '","strike_count":3,"home_id":"'
        + "1" * 64
        + '","home":"/a/Bra\\u010d"}\r\n'
        + json.dumps({**LINE, "home": "/a/Brač"}, ensure_ascii=False)
    ).encode("utf-8")
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        kept.write_bytes(theirs)
        assert "behind" not in store.strike(crossings, A)
        mine = (json.dumps(as_it_stands(crossings), ensure_ascii=False) + "\n").encode("utf-8")
        assert kept.read_bytes() == theirs + b"\n" + mine
        assert [each["home"] for each in history.read(kept)] == ["/a/Brač", "/a/Brač", store.spelled(crossings)]


def test_no_history_where_the_system_has_no_locks_of_its_own(tmp_path):
    """Where the record's lock is one no other program can share, as on Windows, no history is kept and nothing is said."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        was, store.fcntl = store.fcntl, None
        try:
            (crossings / "struck.txt").write_text("session:zzzzzzzz\n", encoding="utf-8")
            assert store.strikes_kept(crossings) == (0, "", "") and not kept.exists()
        finally:
            store.fcntl = was


def test_home_with_a_name_that_is_no_text_or_a_key_behind_a_link_gets_no_line(tmp_path):
    """A folder whose name cannot be written as text names no line, and a key is never read through a
    link: each is said as the reason, and nothing is written."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        (crossings / "struck.txt").write_text("session:zzzzzzzz\n", encoding="utf-8")
        was, store.spelled = store.spelled, lambda folder: "/a/home\udcff"
        try:
            assert store.strikes_kept(crossings) == (1, store.UNSPELLED, "")
        finally:
            store.spelled = was
        aside = tmp_path / "aside"
        (crossings / "said").rename(aside)
        (crossings / "said").symlink_to(aside)
        assert store.strikes_kept(crossings) == (1, store.KEY_UNREAD, str(crossings / "said" / "runs.key"))
        assert not kept.exists() and not (aside / "runs.key").exists()


def test_line_another_program_wrote_meanwhile_is_not_written_twice(tmp_path):
    """Between the first look and the lock another program wrote this very line: the file is left as it is."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        (crossings / "struck.txt").write_text("session:zzzzzzzz\n", encoding="utf-8")
        (crossings / "said" / "runs.key").write_text("5a" * 32 + "\n", encoding="ascii")
        now = as_it_stands(crossings)
        real, added = history.add, []

        def add(path, line):  # under the lock: the other program's write is there now
            kept.write_text(json.dumps(now) + "\n", encoding="utf-8")
            added.append(real(path, line))
            return added[-1]

        history.add = add
        try:
            assert store.strikes_kept(crossings) == (0, "", "")
        finally:
            history.add = real
        assert added == [False] and kept.read_text(encoding="utf-8") == json.dumps(now) + "\n"


def test_status_of_a_home_held_by_another_act_says_what_was_found_before(tmp_path):
    """Where status cannot have the home's lock it reads no strike half written: it says what the last
    act that held the home found, and nothing where that found nothing."""
    with a_record(tmp_path / "own") as kept:
        crossings, _ = home(tmp_path)
        with open(crossings / "archive.lock", "a") as other:
            fcntl.flock(other.fileno(), fcntl.LOCK_EX)
            assert store.strikes_behind(crossings) == (0, "", "")
            store._strikes_behind[store.spelled(crossings)] = (1, store.RECORD_HELD, "")
            assert store.strikes_behind(crossings) == (1, store.RECORD_HELD, "")
        assert not kept.exists()


if __name__ == "__main__":
    asked = sys.argv[1:]
    tests = {name: test for name, test in sorted(globals().items()) if name.startswith("test_")}
    chosen = {name: test for name, test in tests.items() if not asked or any(part in name for part in asked)}
    if not chosen:
        sys.exit(f"no test is named so: {' '.join(asked)}")
    for name, test in chosen.items():
        folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
        try:
            test(folder) if test.__code__.co_argcount else test()
        finally:  # a test that fails leaves nothing behind either
            sweep(folder)
        print("ok", name)
