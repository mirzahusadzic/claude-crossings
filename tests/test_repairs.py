"""Regression cases for the door, the archive and the frame."""

from __future__ import annotations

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


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
            try:
                test(folder)
            finally:
                sweep(folder)
            print("ok", name)
