"""What the person's status says of the labels, and of the lines of models.txt, that came into a home by no mark
and no signing through the door, where they are many. A home that is adopted has met none of them, and a name for
each of a thousand tells the person nothing: up to ten are named each by itself, as before, and more are told by
kind, or by model, in runs of their keys. A status asked short gives each sentence that is said once a line of its
own. Every home is made by hand in a temporary folder, with made-up labels and made-up models. No model, no network.

Run with pytest, or without it:  python3 tests/test_arrived.py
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

from test_checks import ON  # noqa: E402
from test_edges import through  # noqa: E402  (and, through it, test_store's data folder: no test reaches the real home)

from crossing import door, store  # noqa: E402

WHOLE = "-0000-4000-8000-000000000000"  # what follows the first eight characters of a made-up message's id
SUCH = "a standing line about the two of you"
FOR = "speaking for the person"
# Ten labels of four kinds, each with whose it is: four standing lines, four about the work with W4 missing, a line
# left at the door and a refusal. Four of them speak for the person. With the silencing they are eleven.
TEN = [
    ("R1", "his"),
    ("R2", "his"),
    ("R3", "session"),
    ("R4", "both"),
    ("W1", "session"),
    ("W2", "both"),
    ("W3", "session"),
    ("W5", "session"),
    ("N1", "session"),
    ("X1", "session"),
]
ELEVEN = [*TEN, ("S1", "session")]
NAMED = f"R1 ({SUCH}, {FOR}), R2 ({SUCH}, {FOR}), R3 ({SUCH}), R4 ({SUCH}, {FOR}), W1, W2 ({FOR}), W3, W5, N1, X1"  # as before
BY_KIND = (
    "4 standing lines about the two of you (R1 to R4), 4 labels about the work (W1 to W3, W5), "
    "1 line left at the door (N1), 1 refusal (X1), 1 silencing (S1)"
)
# The eleven, as the status tells of them: one sentence, with how many of them speak for the person in its head.
ELEVEN_TOLD = f"11 labels, 4 of them {FOR}, {door.ARRIVED} cross every cut as any other: {BY_KIND}."


def sentence(key: str) -> str:
    return f"A made-up label under {key}."


def shipped(project: Path, rows: list[tuple[str, str]], signs: list[tuple[str, str]] | None = None) -> Path:
    """A home that came with its project, made by hand and not switched on: one message, a page of label rows (each
    a key and whose it is) and, where given, a models.txt with a line for each key and its model."""
    crossings = project / "crossings"
    (crossings / "said").mkdir(parents=True)
    (crossings / "labels").mkdir()
    (project / ".git").mkdir()
    (crossings / "said" / "deadbeef.jsonl").write_text(
        json.dumps({"uuid": f"aaaaaaaa{WHOLE}", "id": "aaaaaaaa", "session": "deadbeef", "voice": "his", "text": "A."})
        + "\n",
        encoding="utf-8",
    )
    refusal = f"`X1@{store.digest(sentence('X1'))}`, "  # a silencing rests on the refusal it puts to rest
    (crossings / "labels" / "2026-11-11.md").write_text(
        "| # | Label | Whose | Anchors |\n| --- | --- | --- | --- |\n"
        + "".join(
            f"| {key} | {sentence(key)} | {whose} | {refusal if key.startswith('S') else ''}`aaaaaaaa` |\n"
            for key, whose in rows
        ),
        encoding="utf-8",
    )
    if signs:
        (crossings / "models.txt").write_text(
            "".join(f"{key}@{store.digest(sentence(key))} {model}\n" for key, model in signs), encoding="utf-8"
        )
    return crossings


def adopted(project: Path) -> str:
    """The home that came with this project, adopted and built as a hook builds it: its folder, as the door takes it."""
    assert through("switch", "adopt", "--cwd", str(project)) == (0, ON)
    assert through("build", "--cwd", str(project))[0] == 0
    return str(project)


def test_ten_labels_that_arrived_are_each_named_as_before_and_eleven_are_told_by_kind(tmp_path):
    """The bound: ten labels an adopted home holds are named one by one, a standing line and one that speaks for the
    person as such, as every status said them. Eleven are told by kind, each kind with its count and the runs of its
    keys, and how many of them speak for the person is said in the head of the same sentence. Either is said once."""
    ten = f"10 labels {door.ARRIVED} cross every cut as any other: {NAMED}."
    for name, rows, said in (("ten", TEN, ten), ("eleven", ELEVEN, ELEVEN_TOLD)):
        shipped(tmp_path / name, rows)
        project = adopted(tmp_path / name)
        told = through("status", "--cwd", project)[1]
        assert said in told, (name, told)
        assert door.ARRIVED not in through("status", "--cwd", project)[1]  # once
        assert through("build", "--cwd", project)[0] == 0
        assert door.ARRIVED not in through("status", "--cwd", project)[1]  # and a build does not note them again


def test_ten_lines_of_models_txt_that_arrived_are_each_named_as_before_and_eleven_are_told_by_model(tmp_path):
    """So for the lines of models.txt: ten are named one by one, each by its label's key and its model. Eleven are
    told by model, in the order each model first comes, as the runs of the keys it signed."""
    one, two = "shipped-made-up-one", "shipped-made-up-two"
    for name, rows, said in (
        ("ten", TEN, ", ".join(f"{key} by {one if n < 6 else two}" for n, (key, _) in enumerate(TEN))),
        ("eleven", ELEVEN, f"R1 to R4, W1 to W2 by {one}; W3, W5, N1, X1, S1 by {two}"),
    ):
        shipped(tmp_path / name, rows, [(key, one if n < 6 else two) for n, (key, _) in enumerate(rows)])
        project = adopted(tmp_path / name)
        told = through("status", "--cwd", project)[1]
        assert f"{len(rows)} lines of models.txt {door.SIGNS_CAME} are followed as any other: {said}." in told, (
            name,
            told,
        )
        assert "models.txt" not in through("status", "--cwd", project)[1]  # once


def test_asked_short_each_sentence_said_once_stands_on_a_line_of_its_own(tmp_path):
    """The command asks the status short, and the page gives each sentence a line of its own: the labels that arrived
    and the lines of models.txt that did are two lines, where they shared one. Each of the two is one sentence, the
    count of the labels that speak for the person within it: no line holds a full stop but at its end. The
    terminal's status stays one paragraph, the one sentence after the other."""
    model = "shipped-made-up-model"
    lines = (
        f"11 lines of models.txt {door.SIGNS_CAME} are followed as any other: "
        f"R1 to R4, W1 to W3, W5, N1, X1, S1 by {model}."
    )
    for name, short in (("short", ["--short"]), ("whole", [])):
        shipped(tmp_path / name, ELEVEN, [(key, model) for key, _ in ELEVEN])
        told = through("status", *short, "--cwd", adopted(tmp_path / name))[1]
        if short:
            assert ELEVEN_TOLD in told.splitlines() and lines in told.splitlines(), told
            once = [line for line in told.splitlines() if door.ARRIVED in line or door.SIGNS_CAME in line]
            assert len(once) == 2 and all(line.count(". ") == 0 and line.endswith(".") for line in once), once
        else:
            assert f" {ELEVEN_TOLD} {lines}" in told and len(told.splitlines()) == 1, told


def test_a_home_adopted_with_a_thousand_labels_is_told_of_them_in_two_short_sentences(tmp_path):
    """The fault this file is for: a home adopted with more than a thousand labels, each signed, was told of in a
    name for every label and another for every line. It is told of in two sentences, its counts with their thousands
    apart, and each stretch of keys by its two ends: W500 is missing, and W1001 came with no line of models.txt."""
    model = "shipped-made-up-model"
    rows = [(f"W{n}", "session") for n in range(1, 1002) if n != 500]
    shipped(tmp_path, rows, [(key, model) for key, _ in rows[:-1]])
    told = through("status", "--short", "--cwd", adopted(tmp_path))[1].splitlines()
    assert (
        f"1,000 labels {door.ARRIVED} cross every cut as any other: "
        "1,000 labels about the work (W1 to W499, W501 to W1001)." in told
    ), told
    assert (
        f"999 lines of models.txt {door.SIGNS_CAME} are followed as any other: W1 to W499, W501 to W1000 by {model}."
        in told
    ), told
    assert all(len(line) < 400 for line in told), [len(line) for line in told]


def test_runs_say_a_stretch_of_keys_by_its_ends_a_key_once_and_an_oddly_written_one_as_it_is_written():
    """The kinds in the order they are kept, a kind's numbers in their order, a stretch with none missing by its two
    ends, and a key that comes twice once. A key whose number is written with a nought before it is no part of a
    stretch: it follows those of its kind as it is written, so that it can be asked for by its name."""
    assert (
        door.by_ends(["W3", "N12", "W1", "R5", "W2", "W2", "W9", "W007", "N11"]) == "R5, W1 to W3, W9, W007, N11 to N12"
    )
    assert door.by_ends(["X1"]) == "X1" and door.by_ends([]) == ""


def test_told_by_kind_a_key_is_counted_once_and_a_count_is_written_with_its_thousands_apart():
    assert door.by_kind(["W1", "W2", "R1", "W9", "W2"]) == (
        "1 standing line about the two of you (R1), 3 labels about the work (W1 to W2, W9)"
    )
    assert door.by_kind([f"N{n}" for n in range(1, 1201)]) == "1,200 lines left at the door (N1 to N1200)"


def test_how_many_labels_speak_for_the_person_is_said_only_where_any_does(tmp_path):
    """Eleven labels of the session's own, adopted: no word of speaking for the person, as a nought says nothing.
    With one of the eleven for both, the sentence says in its head that one of them does. A key the pages do not hold
    speaks for no one."""
    rows = [(f"W{n}", "session") for n in range(1, 12)]
    shipped(tmp_path / "none", rows)
    told = through("status", "--cwd", adopted(tmp_path / "none"))[1]
    assert f"11 labels {door.ARRIVED} cross every cut as any other: 11 labels about the work (W1 to W11)." in told, told
    crossings = shipped(tmp_path / "one", [*rows[:-1], ("W11", "both")])
    assert door.spoken(crossings, ["W1", "W11", "W11", "W99"]) == 1
    told = through("status", "--cwd", adopted(tmp_path / "one"))[1]
    assert (
        f"11 labels, 1 of them {FOR}, {door.ARRIVED} cross every cut as any other: "
        "11 labels about the work (W1 to W11)." in told
    ), told


def test_told_by_model_a_model_comes_where_it_first_came_and_a_key_it_signed_twice_is_said_once():
    signed = [("W1", "made-up-one"), ("W2", "made-up-two"), ("W3", "made-up-one"), ("W2", "made-up-two")]
    assert door.by_model(signed) == "W1, W3 by made-up-one; W2 by made-up-two"


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            with tempfile.TemporaryDirectory(prefix="crossing-test-") as folder:
                test(Path(folder)) if inspect.signature(test).parameters else test()
            print("ok", name)
