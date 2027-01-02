"""Labels a frame names by key alone (seen by reading: a message that looks like it holds a key was never quoted in
a frame, but a label that rests on it crossed with its sentence, and so did a stack above that label and a line
left at the door; the sentence is written about that message, and may repeat what it holds). A frame, which
nobody asked for, carries no word of such a label: it names it by its key, with the reason. A refusal still
crosses whole, and what a session asks of the door itself still gives every label whole. Made-up sessions and
made-up messages, in a temporary home. No model, no network.

Run with pytest, or without it:  python3 tests/test_flagged_labels.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_edges import set_to  # noqa: E402
from test_latest import AFTER, DAY, HELD, LATEST, F, G, H, his, home_of, leave, own, person  # noqa: E402
from test_latest import session as sessions  # noqa: E402
from test_models import NORTH, SOUTH  # noqa: E402
from test_own_line import FIRST  # noqa: E402
from test_store import A, D, started_by, sweep  # noqa: E402  (and its data folder: no test reaches the real home)

from crossing import frame, serve, store  # noqa: E402

LOGIN = "The yard's portal: password: hunter2hunter2"  # a message the archive notes as looking like it holds a key
ABOUT = "The yard's portal takes hunter2hunter2."  # a label written about it, which repeats what it holds
ONE = "1 label is named by id alone, since it rests on a message that looks like it holds a key or looks so itself"
TWO = (
    "2 labels are named by id alone, since they rest on a message that looks like it holds a key or look so themselves"
)


def yard(folder: Path, *later: dict) -> Path:
    """A home whose person said the yard's login, which the archive noted by its id, and was answered."""
    crossings = home_of(folder, first=[his(F, 20, LOGIN), own(G, 21, HELD), *later])
    assert (crossings / "flagged.txt").read_text(encoding="utf-8").splitlines()[-1] == F
    return crossings


def frames(crossings: Path) -> list[str]:
    """A cut's frame for the session that was cut, a frame for no session, and one for a new session."""
    return [frame.compose(crossings, session=FIRST), frame.compose(crossings), frame.compose(crossings, new=True)]


def test_a_label_that_rests_on_a_message_that_looks_like_a_key_is_named_by_its_key_alone(tmp_path):
    crossings = yard(tmp_path)
    work = store.mark(crossings, "work", "session", ABOUT, [F], day=DAY)["id"]
    for made in frames(crossings):
        assert "hunter2" not in made and ABOUT not in made
        assert f"\n\n{ONE}: {work}; `labels` gives it.\n\n" in made, made
        said = next(part for part in made.split("\n\n") if part.startswith(ONE))
        assert said.count("key") == 1, said  # said of the secret alone: a label is named by its id, as everywhere
        assert len(made) <= frame.SIZE
    standing = store.mark(
        crossings, "relation", "session", "The yard trusts the person with hunter2hunter2.", [F, A], day=DAY
    )
    for made in frames(crossings):
        assert "hunter2" not in made
        assert f"\n\n{TWO}: {work}, {standing['id']}; `labels` gives them.\n\n" in made, made
    counted = frame._composed(crossings, None, False, "", True, session=FIRST)  # made by count: how many, and no key
    assert f"\n\n{TWO}; `labels` gives them.\n\n" in counted and work not in counted.split(TWO)[1].split("\n")[0]


def test_a_frame_of_a_home_with_no_such_label_says_nothing_of_it(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, "Oil the mast."), own(G, 21, HELD)])
    store.mark(crossings, "work", "session", "The mast is to be oiled.", [F], day=DAY)
    for made in frames(crossings):
        assert "named by id alone" not in made and "The mast is to be oiled." in made


def test_a_label_that_rests_on_a_text_pasted_into_such_a_message_is_kept_out_too(tmp_path):
    pasted = LOGIN + ' <pasted_content id="abcd">Two tins of grey.</pasted_content id="abcd">'
    crossings = home_of(tmp_path, first=[his(F, 20, pasted), own(G, 21, HELD)])
    assert F in (crossings / "flagged.txt").read_text(encoding="utf-8")
    key = store.mark(
        crossings, "work", "session", "The yard quoted two tins, login hunter2hunter2.", [f"{F}+1"], day=DAY
    )
    assert key["written"], key
    for made in frames(crossings):
        assert "hunter2" not in made and f"{ONE}: {key['id']}; `labels` gives it." in made


def test_a_label_that_rests_on_such_a_message_and_on_another_stands_beside_no_sentence(tmp_path):
    crossings = yard(tmp_path)
    store.mark(crossings, "work", "session", "The hull and the login hunter2hunter2 go to the yard.", [D, F], day=DAY)
    made = frame.compose(crossings, session=FIRST)
    assert "hunter2" not in made and "go to the yard" not in made
    assert f"- `{D}`: We paint the hull grey in spring" in made  # the other message is quoted for the labels it has
    assert "↳ W2" not in made  # and the label kept out is set beneath no sentence


def test_a_refusal_that_rests_on_such_a_message_still_crosses_whole(tmp_path):
    crossings = yard(tmp_path)
    reason = "I will not pass the yard's login on to anyone."
    refused = store.mark(crossings, "refused", "session", reason, [F], day=DAY)["id"]
    for made in frames(crossings):
        assert reason in made and refused in made and "named by id alone" not in made
        assert "hunter2" not in made  # the ask it rests on is never quoted
    keyed = "I will not say it: password: hunter2hunter2."  # nor is a refusal kept out for its own words
    store.mark(crossings, "refused", "session", keyed, [D], day=DAY)
    assert keyed in frame.compose(crossings, session=FIRST)


def test_a_label_whose_own_sentence_looks_like_a_key_is_named_by_its_key_alone(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, "The yard sent the login."), own(G, 21, HELD)])
    assert not (crossings / "flagged.txt").exists()  # no message here looks like it holds one
    key = store.mark(crossings, "work", "session", "The portal's login is password: hunter2hunter2.", [F], day=DAY)[
        "id"
    ]
    fine = store.mark(crossings, "work", "session", "The yard sent its login.", [F], day=DAY)["id"]
    for made in frames(crossings):
        assert "hunter2" not in made and f"{ONE}: {key}; `labels` gives it." in made
        assert "The yard sent its login." in made and fine in made  # another label on that message is carried


def test_a_stack_above_such_a_label_is_kept_out_and_named_the_same_way(tmp_path):
    """A stack's sentence is written over its lines and may repeat one of them: it is withheld where a line beneath
    it is, at either depth. A line beneath it that is sound crosses as itself, since nothing carried stands for it."""
    crossings = yard(tmp_path)
    login = store.mark(crossings, "work", "session", ABOUT, [F], day=DAY)["id"]
    hull = store.mark(crossings, "work", "session", "The hull plan went to the yard.", [D], day=DAY)["id"]
    over = "The yard has the login hunter2hunter2 and the hull plan."
    stack = store.mark(crossings, "work", "session", over, [login, hull], day=DAY)
    assert stack["written"], stack
    three = "3 labels are named by id alone"
    for made in frames(crossings):
        assert "hunter2" not in made and over not in made
        assert f"\n\n{TWO}: {login}, {stack['id']}; `labels` gives them.\n\n" in made, made
        assert "The hull plan went to the yard." in made  # the sound line beneath it, as itself
    mast = store.mark(crossings, "work", "session", "The mast is to be oiled.", [A], day=DAY)["id"]
    top = store.mark(
        crossings, "work", "session", "All of the yard's matters, login too.", [stack["id"], mast], day=DAY
    )
    assert top["written"], top
    for made in frames(crossings):  # two deep: the stack over that stack is withheld as well
        assert "hunter2" not in made and "All of the yard's matters" not in made and over not in made
        assert f"{three}" in made and f": {login}, {stack['id']}, {top['id']}; `labels` gives them." in made, made
        assert "The mast is to be oiled." in made and "The hull plan went to the yard." in made


def test_a_stack_over_another_models_line_is_kept_out_where_that_line_is(tmp_path):
    """Guard: the labels to keep out were found after another model's lines were set apart. A stack of this model's
    that stood over another model's line on a flagged message then lost sight of that line, and crossed whole for
    this model, with whatever its sentence repeated. They are found among every label first. The frame names only
    the keys this model may see, and a sound line beneath such a stack still crosses as itself."""
    value = "hunter2hunter2"  # repeated in the stacks' sentences with no word before it that marks a key
    for deep in (False, True):
        crossings = yard(tmp_path / str(deep))
        login = store.mark(crossings, "work", "session", ABOUT, [F], day=DAY, model=NORTH)["id"]
        hull = store.mark(crossings, "work", "session", "The hull plan went to the yard.", [D], day=DAY, model=SOUTH)[
            "id"
        ]
        over = f"The yard has {value} and the hull plan."
        stack = store.mark(crossings, "work", "session", over, [login, hull], day=DAY, model=SOUTH)
        assert stack["written"], stack
        out = [stack["id"]]
        if deep:  # a stack over that stack, two deep, which repeats the value too
            mast = store.mark(crossings, "work", "session", "The mast is to be oiled.", [A], day=DAY, model=SOUTH)["id"]
            top = store.mark(
                crossings,
                "work",
                "session",
                f"All the yard's matters, {value} too.",
                [stack["id"], mast],
                day=DAY,
                model=SOUTH,
            )
            assert top["written"], top
            out.append(top["id"])
        for made in (frame.compose(crossings, session=FIRST, model=SOUTH), frame.compose(crossings, model=SOUTH)):
            assert value not in made and "The yard has" not in made and "All the yard's matters" not in made, (
                deep,
                made,
            )
            assert "The hull plan went to the yard." in made  # the sound line beneath it, as itself
            assert ("The mast is to be oiled." in made) == deep
            named = ", ".join(out)
            assert f"named by id alone, since {'they rest' if deep else 'it rests'} on a message" in made
            assert f": {named}; `labels` gives {'them' if deep else 'it'}." in made, (
                made
            )  # and no key of the other model's
            assert login not in made.split("named by id alone")[1].split("\n")[0]
        for made in frames(crossings):  # with no model known, every one of them is named
            assert value not in made and f"{login}, {', '.join(out)}; `labels` gives them." in made, made
        north = frame.compose(crossings, session=FIRST, model=NORTH)  # the other model: its own line, withheld
        assert value not in north and f"{ONE}: {login}; `labels` gives it." in north, north


def test_the_line_at_the_door_is_kept_out_and_named_where_it_rests_on_such_a_message(tmp_path):
    crossings = yard(tmp_path, his(H, 40, "And oil the mast."))
    leave(crossings, "Prepare a build.", D, 10)
    leave(crossings, "Send the login hunter2hunter2 to the yard tomorrow.", F, 30)
    made = frame.compose(crossings, session=FIRST)
    assert "hunter2" not in made and "Send the login" not in made
    assert "Prepare a build." not in made  # no older line stands in for it
    out = "- N2 (session): not carried here, since it rests on a message that looks like it holds a key or looks so itself; `labels` gives it."
    assert "## Left at the door at 2026-11-11 09:30 UTC" in made and f"\n\n{out}\n\n" in made, made
    assert f"{AFTER}1 message, `{H}`.{LATEST}\n{person(H, 'And oil the mast.')}\n" in made  # what came after it
    assert "named by id alone" not in made  # it is named in its own place, and in no other sentence
    # The line keeps its key, and so the moment it was left: what was said after it is found by that moment, as
    # after any line (store.marked_at, store.later), though none of the line's own words is carried.
    db = store._open(crossings)
    after = store.later(store.said_in(db, FIRST), store.marked_at(crossings, "N2"))
    db.close()
    assert [each["id"] for each in after] == [H] and store.marked_at(crossings, "N2") is not None
    for other in (frame.compose(crossings), frame.compose(crossings, new=True)):
        assert "hunter2" not in other and out in other
    with set_to(CLAUDE_PROJECT_DIR=str(crossings.parent)), started_by("cli"):
        assert "Send the login hunter2hunter2 to the yard tomorrow." in serve.call("labels", {"ids": ["N2"]})[0]


def test_a_line_at_the_door_whose_own_sentence_looks_like_a_key_is_kept_out_the_same_way(tmp_path):
    crossings = home_of(tmp_path, first=[his(F, 20, "The yard sent the login."), own(G, 21, HELD)])
    leave(crossings, "The portal's login is password: hunter2hunter2.", D, 10)
    made = frame.compose(crossings, session=FIRST)
    assert "hunter2" not in made and "- N1 (session): not carried here, since it rests on a message" in made
    assert f"{AFTER}2 messages, `{F}` to `{G}`.{LATEST}\n" in made and sessions(G, HELD) in made


def test_the_doors_own_lists_still_give_a_label_kept_out_of_a_frame(tmp_path):
    """What a session asks of the door for itself is deliberate: the session wrote the label, and may read it."""
    crossings = yard(tmp_path)
    key = store.mark(crossings, "work", "session", ABOUT, [F], day=DAY)["id"]
    assert ABOUT not in frame.compose(crossings, session=FIRST)
    with set_to(CLAUDE_PROJECT_DIR=str(crossings.parent)), started_by("cli"):
        assert ABOUT in serve.call("labels", {"ids": [key]})[0]
        assert ABOUT in serve.call("labels", {})[0]
        assert ABOUT in serve.call("find", {"words": "portal takes"})[0]
        assert ABOUT in serve.call("look", {})[0]
        assert f"(labels: {key})" in serve.call("thread", {"id": F, "around": 0})[0]


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            folder = Path(tempfile.mkdtemp(prefix="crossing-test-"))
            try:
                test(folder) if test.__code__.co_argcount else test()
            finally:  # a test that fails leaves nothing behind either
                sweep(folder)
            print("ok", name)
