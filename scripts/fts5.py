"""Whether this Python's sqlite3 has FTS5, the full-text search the index is made with.

    python3 scripts/fts5.py      says nothing where it is there, else one sentence, with exit status 1

A table is made in memory, and nothing is written.
"""

from __future__ import annotations

import sqlite3
import sys


def main() -> int:
    try:
        sqlite3.connect(":memory:").execute("create virtual table t using fts5(x)")
    except sqlite3.Error as err:
        print(f"This Python's sqlite3 could not make a full-text (FTS5) table: {err}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
