"""Regression cases for the door, the archive and the frame."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_store import A, B, home, row, sweep  # noqa: E402

from crossing import door, frame, store  # noqa: E402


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


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
            try:
                test(folder)
            finally:
                sweep(folder)
            print("ok", name)
