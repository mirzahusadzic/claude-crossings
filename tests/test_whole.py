"""What a home's second copy holds: every plain file a home put back from it needs, and none that is made
again or belongs to one computer. Every home here is made up.

Run with pytest, or without it:  python3 tests/test_whole.py [a part of a test's name ...]
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_count import set_to  # noqa: E402
from test_store import at_terminal, home, sweep  # noqa: E402  (and its data folder: no test reaches the real record)

from crossing import second  # noqa: E402

# the six kinds the copy left out before, each by a name a home gives it
ADDED = (
    "said/runs.key",
    "flagged.txt",
    "unattended.txt",
    "unsaid.txt",
    "reached.jsonl",
    "abcdef01-cut-1.md",
    "abcdef01-cut-1.json",
    "abcdef01-cut-12.md",
    "abc-cut-3.json",  # a session whose id is shorter than eight characters
    "a_b-c-cut-2.md",
)
# how the home is set, and the words pages: with them a home put back cuts, carries and quotes as it did
PREFS = ("mode", "carry", "frame-size", "retelling-length", "retelling-share")
WORDS = ("hand-over.words.md", "abcdef01-cut-1.words.md")
# what it took before, and still takes
BEFORE = ("said/session-.jsonl", "hand-over.md", "labels/2026-01-02.md", "struck.txt", "models.txt", "off.txt")
# made again, or one computer's: each stays behind
BEHIND = (
    "store.db",
    "store.db-wal",
    "switch",
    "copy",
    "copy.lock",
    "copy-stage.txt",
    "copy-told.txt",
    "archive.lock",
    "markers.jsonl",
    "off-places.jsonl",
    "unanswered.txt",
    "there.txt",
    "calling.txt",
    "told.txt",
    "welcomed.txt",
    "shelled.txt",
    "labelled.txt",
    "arrived.txt",
    "models-met.txt",
    "models-arrived.txt",
    "collided.txt",
    "passed-over.txt",
    "ignore-told.txt",
    "damaged-told.txt",
    "last-cut.json",
    "last-carry.json",
    ".gitignore",
    "project",
    "abcdef01-cut-0.md",  # no cut has that number
    "abcdef012-cut-1.md",  # nine characters: no page of a cut
    "abcdef01-cut-1.txt",
    "abcdef01-cut-.json",
    "-cut-1.md",
    "said/notes.txt",
    "labels/notes.txt",
)


def a_full_home(tmp_path: Path) -> Path:
    crossings, _ = home(tmp_path)
    for name in ADDED + BEFORE + BEHIND + PREFS + WORDS:
        path = crossings.joinpath(*name.split("/"))
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            path.write_text("made up\n", encoding="utf-8")
    return crossings


def listed(crossings: Path) -> list[str]:
    return [each.relative_to(crossings).as_posix() for each in second.plain(crossings)]


def test_copy_holds_the_six_kinds_it_left_out(tmp_path):
    """The key, the three lists of ids, the log of pulls, and each cut's page and counts are in the
    copy's list, beside what it held before; and each is listed once."""
    found = listed(a_full_home(tmp_path))
    for name in ADDED + BEFORE:
        assert name in found, name
    assert len(found) == len(set(found))


def test_copy_holds_each_of_them_in_the_image_it_makes(tmp_path):
    """The copy itself, made for real where the system can make one: every listed file went into
    the image and read back the same, and the key's text is not in the image's bytes."""
    if shutil.which("hdiutil") is None:
        return
    crossings = a_full_home(tmp_path)
    (crossings / "said" / "runs.key").write_text("5a" * 32 + "\n", encoding="ascii")
    (crossings / "copy").write_text(str(tmp_path / "cloud") + "\n", encoding="utf-8")
    with set_to(CROSSING_COPY_KEY="a passphrase for this test only"), at_terminal():
        out = second.make(crossings, second.destination(crossings), "project")
    assert out["copied"] and out["files"] == len(listed(crossings)) >= len(ADDED + BEFORE), out
    assert b"5a5a5a5a" not in (tmp_path / "cloud" / "project.dmg").read_bytes()
    assert sorted(each.name for each in (tmp_path / "cloud").iterdir()) == ["project.dmg"]


def test_copy_holds_what_is_there_and_no_more(tmp_path):
    """A home that has none of them yet lists none, and a folder that is not there lists nothing."""
    crossings, _ = home(tmp_path)
    assert not any(name in listed(crossings) for name in ADDED)
    assert second.plain(tmp_path / "no-home") == []


def test_copy_leaves_one_computers_files_behind(tmp_path):
    """What is made again or belongs to the computer the home is on is not in the copy's list, and
    nothing is in it that this file does not name."""
    found = listed(a_full_home(tmp_path))
    for name in BEHIND:
        assert name not in found, name
    at_the_top = [name for name in found if "/" not in name]
    assert sorted(at_the_top) == sorted(name for name in ADDED + BEFORE + PREFS + WORDS if "/" not in name)


def test_prefs_of_a_home_go_into_its_copy(tmp_path):
    """How a home cuts, carries and retells is in the copy's list, each file that is there; a home
    that sets none of them lists none."""
    found = listed(a_full_home(tmp_path))
    for name in PREFS:
        assert name in found, name
    plain_home, _ = home(tmp_path / "plain")
    for name in PREFS:
        (plain_home / name).unlink(missing_ok=True)
    assert not any(name in listed(plain_home) for name in PREFS)


def test_prefs_alone_are_nothing_to_copy(tmp_path):
    """A home switched on a moment ago holds its settings and nothing said: there is nothing to copy yet."""
    crossings = tmp_path / "fresh"
    crossings.mkdir()
    for name in PREFS + WORDS:
        (crossings / name).write_text("made up\n", encoding="utf-8")
    assert second.plain(crossings) == []


def test_words_travel_in_the_copy(tmp_path):
    """Each words page of the home is in the copy's list, the hand-over's and one made beside a cut's page."""
    found = listed(a_full_home(tmp_path))
    for name in WORDS:
        assert name in found, name
    assert found.count("hand-over.words.md") == 1


def test_stay_behind_the_switch_the_copys_folder_and_the_projects_path(tmp_path):
    """Whether the home is on, where its copy goes and which project it belongs to are one computer's."""
    found = listed(a_full_home(tmp_path))
    for name in ("switch", "copy", "project", "store.db"):
        assert name not in found, name


def test_told_in_docs_each_kind_the_copy_holds():
    """The privacy page says what a copy holds, kind by kind, and no longer says a home put back lacks them."""
    page = (ROOT / "docs" / "privacy.md").read_text(encoding="utf-8")
    held = page.split("#### What it holds")[1].split("####")[0]
    for name in ("said/runs.key", "flagged.txt", "unattended.txt", "unsaid.txt", "reached.jsonl", "struck.txt"):
        assert f"`{name}`" in held, name
    for name in PREFS:
        assert f"`{name}`" in held, name
    assert "cut" in held and "words pages" in held
    assert "One put back by hand lacks" not in page and "an older second copy" in page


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
