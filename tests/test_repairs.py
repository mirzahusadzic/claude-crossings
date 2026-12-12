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


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
            try:
                test(folder)
            finally:
                sweep(folder)
            print("ok", name)
