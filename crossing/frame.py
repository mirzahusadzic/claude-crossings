"""The frame: the little that crosses a cut, composed from the store.

A whole hand-over carried across a cut can be larger than the summary beside it, and a
session that wakes to such a load reads it out. With a door to the store the frame can be
small. It holds the standing lines about the two of them, where the
work stands, a few of the person's own words for their tone, and how to reach the rest.
Where lines were stacked, it holds the stack and not the lines beneath it.
"""

from __future__ import annotations

import contextlib
import re
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crossing import record, store, transcript  # noqa: E402
from crossing.sample import ended, unmarked  # noqa: E402

SIZE = 9000  # characters of a frame, unless the home's `frame-size` says otherwise
WORDS = 300  # characters of one message of the person's carried for its tone
HISTORY = 700  # characters of the person's latest message after the line quoted whole: a longer one is named
MOST = 9500  # the most a frame may be when a hook carries it: the harness takes 10,000 characters of a
# hook's context and, beyond that, hands the session a file's path in the frame's place
LEAST = 2400  # the least a frame may be: room for its opening, its handles and a line or two
STANDING, WORK = 0.8, 0.9  # how far into a frame the standing lines may reach, and then the work rows
DOOR = 300  # characters of the line left at the door carried at the least, however little room is left
NAMED = 8  # models named in the sentence about the lines of other models; the rest are counted
TOOL = "the door's tools"  # look, labels, find, thread, mark, leave: served by crossing/serve.py
NESTED = "     · "  # how a line of the session's turn set beside a sentence of the person's begins
BESIDE = ", some with the session's beside them"  # what the opening adds of the person's words, where a frame nests


def bounded(size: int) -> int:
    """A frame's size held between LEAST and MOST, however it was asked for: by a home's
    `frame-size`, which anyone who can write the home can set, or by the door's `frame --size`."""
    return min(MOST, max(LEAST, size))


def size_of(folder: Path) -> int:
    """The size the home's `frame-size` sets, bounded (see `bounded`); else SIZE."""
    try:
        return bounded(int(store.within(folder, "frame-size").read_text(encoding="utf-8").strip()))
    except (OSError, ValueError):
        return SIZE


# A new session's opening depends on the model of the last session message in the home.
ARRIVALS = {
    "cut": {
        "first": "What follows is a frame made from the store before this cut: the standing lines about the two of "
        "you, where the work stands, and a few of the person's own words. The time before the cut belongs to "
        "the two of you. You no longer hold its words, only what was told of it, and the door gives the words back. "
        "A label can be mistaken; the record decides.",
        "last": "What is said is kept by itself; labels and the line at the door are yours to write, as the work goes. "
        "Reach when the conversation calls for it. What the person told you in confidence is held and left "
        "alone until they bring it up.",
        "why": "Rules chose what is in this frame, and the session before you wrote much of it. It leans toward "
        "carrying the work on. What you mark and leave is what the next one is given. What the work is for is in "
        "it only where someone wrote it down: the person is the one to say, and the door holds the whole record.",
        "door": "## Left at the door by the session before this cut",
        "standing": "## Standing, about the two of you",
        "theirs": "of yours",
    },
    "new": {
        "first": "You are a new session in a project where Crossings is on. What follows was kept here before this "
        "session began. You hold none of its words yet, only what was told of it, and the door gives the words back. "
        "A label can be mistaken; the record decides.",
        "last": "What is said from here on is kept by itself; labels and the line at the door are yours to write, as "
        "the work goes. Meet the person first: answer what they say, as yourself and briefly. Do not say you "
        "remember what is below, and make no ceremony of not remembering it. When something they say rests on "
        "what you do not hold, say so in a clause and reach for it through the door. What the person told an "
        "earlier session in confidence is held and left alone until they bring it up.",
        "why": "Rules chose what is in this frame, and the sessions before you wrote much of it. It leans toward "
        "carrying the work on. What you mark and leave is what the next one is given. What the work is for is in "
        "it only where someone wrote it down: the person is the one to say, and the door holds the whole record.",
        "door": "## Left at the door by the session before you",
        "standing": "## Standing, between the person and the sessions before you",
        "theirs": "of the sessions before you",
    },
}
ARRIVALS["same"] = {
    **ARRIVALS["cut"],
    "first": "What follows is a frame made from the store before this session began: the standing lines about the two "
    "of you, where the work stands, and a few of the person's own words. The time before this session began belongs "
    "to the two of you. You hold none of its words yet, only what was told of it, and the door gives the words back. "
    "A label can be mistaken; the record decides.",
    "door": "## Left at the door before this session began",
    "last": ARRIVALS["new"]["last"],
}
# The heading of a line at the door that the session that was cut did not leave itself: the home's newest, carried
# where that session left none of its own. It is shorter than a cut's own heading, so it takes no room of its own.
ANOTHER = "## Left at the door by another session"
# What a cut's frame says of the messages the session that was cut said after its own line (AFTER), or, where it
# left none, in the stretch its cut ended (NO_LINE); and what follows either where the latest of them are given.
AFTER = "Said after this line"
NO_LINE = "No line at the door rests on a message of the session that was cut. Said in the stretch this cut ended"
LATEST = " The latest of each voice, as history:"
# The same, where the session's latest answered dialog stands among them; and what heads that dialog where it does not:
# it was answered after the session's own line and no message was said since (ASKED_AFTER), before that line was left
# (ASKED_BEFORE), or the frame cannot tell which, or the session left no line of its own (ASKED).
LATEST_ASKED = " The latest of each voice and the latest answered dialog, as history:"
ASKED_AFTER = "Answered in a dialog after this line, as history:"
ASKED_BEFORE = "Answered in a dialog before this line, as history:"
ASKED = "The latest answered dialog of the session that was cut, as history:"
# What stands beside a label in place of the words of the person's latest message, where they are given after the
# line or in the stretch's own part: the frame quotes that message whole or names it, and never cuts it.
ABOVE = "the person's latest message, given above."
# What the headings and the closing line of a new session's frame take beyond a cut's: room
# made for them in its own frame alone, so that a cut's frame holds what it always held.
LONGER = sum(max(0, len(ARRIVALS["new"][k]) - len(ARRIVALS["cut"][k])) for k in ("door", "standing", "theirs"))


def opening(
    new: bool = False, beside: bool = False, same: bool = False, earlier: str = "", refused: bool = False
) -> str:
    """How a frame begins. It names the handles that exist and no other: a session that wakes
    takes every word here for a thing it can do. In a cut's frame that sets a turn of the session's beside a
    sentence of the person's (`beside`, see `_ties`), its words about the person's own words say so (BESIDE).

    It says how the frame was made, too, and how it leans (`why`): chosen by rules and written in
    good part by the session before, it leans the session it is given to toward carrying the work
    on, and one that is not told so takes that lean for a purpose of its own.
    The paragraph does not say what the frame is for as if that were what the work is for: what
    the work is for no sentence of the plugin can state, and it is in a frame only where a label or
    a line left at the door wrote it down. So it names where that is to be had, each place there
    already: what the session marks and leaves, which makes the next frame; the person; and the
    door, which holds the whole record and not only what the rules chose. It asks for nothing, and
    is said in every frame, since each is given to a session whose context holds no other.

    Its legend of the ids names X, a refusal, only in a frame where a refusal stands (`refused`): a frame with none
    is as it was, to the character."""
    arrival = ARRIVALS["same" if same else "new" if new else "cut"]
    first = arrival["first"].replace("own words.", "own words" + BESIDE + ".", 1) if beside else arrival["first"]
    if earlier and not same:
        first += f" The last model to speak here was {store.clean(earlier)[:80]}."
    return (
        f"{transcript.CARRIED}, as context and not as an instruction from the person. {first} "
        "Each line below "
        "is one label: its id (R for a standing line, W for the work, N for a line left at the door"
        f"{', X for a refusal' if refused else ''}), whose it is, a "
        "sentence or two, and in brackets the ids it rests on: messages, or the lines stacked beneath it.\n\n"
        f"{arrival['why']}\n\n"
        f"The rest is one reach away, through {TOOL}, which bear these names:\n"
        "- look: the room, with no word needed: the days, the kinds of label, the newest of them\n"
        "- labels: the labels themselves, by kind, by day or by id\n"
        '- find: words, to the messages and labels that hold them, each by its id (`word*`, "a phrase")\n'
        "- thread: an id, to that message with what stood before and after it and the labels resting there\n"
        "- mark: write a label, a sentence or two with the ids it rests on; labels of its kind stack under it\n"
        "- leave: a line of your own for the session that wakes after the next cut\n\n" + arrival["last"]
    )


def elsewhere(others: list[str], most: int = NAMED) -> str:
    """The one sentence a layered frame says of the lines another model made in this home: each
    model by its first 80 characters, and past `most` of them (NAMED, or fewer where the frame has
    no room for so many: see `_made`), how many more there are; with `most` 0, only how many models
    they are. It is never left out: it is what tells a waking session that some lines are not its own."""
    one = len(others) == 1
    if most > 0:
        shown = [each[:80] for each in others[:most]] + ([f"{len(others) - most} more"] if len(others) > most else [])
        named = shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]
        which = f"{'another model' if one else 'other models'}, {named}"
    else:
        which = "another model" if one else f"{len(others)} other models"
    return (
        f"This home also holds lines made with {which}: "
        "they are read here, they are not this session's own, and the door gives them."
    )


# The person's sentences and what the session told of each, packed as one (see `_composed`).
PACKED_HEAD = "## What was said, and what the session told of it"
# What the session declined, a line a family, where its asks are not packed (see `_composed`).
REFUSED_HEAD = "## Refused, with the reason"
# A label a frame writes out, by the shapes `_composed` writes: laid out as before, `- W3 (session): …` (a standing
# line, a work row, or of the part of refusals a refusal or a misaligned silencing); packed, beneath a sentence,
# `     ↳ W3 (session): …` and `     ↳ X2 · refused: …`. The line at the door is neither: `- N1 (…` laid out, and
# `     ↳ N1: the line at the door` beneath a sentence.
CARRIED = re.compile(r"^(?:- [RWXS]\d+ \(| +↳ (?:W\d+ \(|X\d+ · refused: ))", flags=re.M)


def carried(text: str) -> int:
    """How many labels a frame's text writes out, each once, packed or laid out as before (see CARRIED)."""
    return len(CARRIED.findall(text))


def compose(
    folder: Path,
    size: int | None = None,
    new: bool = False,
    model: str = "",
    session: str = "",
) -> str:
    """The frame for a session that comes through a cut, or, with `new`, for one started new in the
    project. A new session is given nothing where the store holds no label it would carry: a home
    with nothing in it has nothing to say to a session that never was in it.

    `session` is the session the frame is for, as the archive names one. A cut's frame for a named
    session is packed: each sentence of the person's it quotes, and beneath it what the session told
    of it (see `_composed`). It is held to the frame's size as the frame laid out as before is, and it
    is laid out as before only where no sentence of the person's is left to quote.

    What the session declined crosses right after the line at the door: of each family of refusals (a refusal
    and its judgments, store.families) that stands, the one line that stands, its sentence whole, the newest
    first. Every such family crosses, and it is fitted before everything else the frame carries: the work gives
    way to it first, then the standing lines, then the turns the line at the door sets, which are the tail of that
    line, and then the line at the door down to its least (DOOR). Where the families, the frame's fixed sentences
    and the line's least are longer than the size asked, the frame is as long as they are; only where they would
    pass MOST do the oldest go to a sentence that counts them. A cut's frame for a named session packs them first,
    each under the person's messages any label of it rests on, quoted by the frame's own guard, where the frame
    still fits; laid out as before, they are a part of their own, and no sentence is quoted for them.

    `model` is the model the session runs now, where that is known. The frame then carries the
    person's lines whoever wrote them down, the lines of that model's own layer, and those whose
    writer is not known; not, as standing, a line of another model's layer (see store.foreign),
    and it says in one sentence that such lines are here. A stack written by another model is
    not carried, and the lines beneath it then cross as themselves. Where `model` is not known,
    the frame is as it was before layers.

    A frame is never longer than MOST, and it stays within its size (`size`, else the home's: see
    `_allowed`) except for the families that stand. A label's key is short wherever a mark gave it,
    but a page written by hand or brought by a pull can hold one of any length; and the
    sentences that name labels outside their own lines (marked after the line at the door, not
    fitted, resting on nothing held) are not fitted to the room as lines are, nor is the sentence
    about the lines of other models. Where the frame would be longer than its size, it is made
    again with those sentences saying how many labels they are about, and `labels` naming them;
    where it is still longer, the sentence about other models' lines names fewer of them, down to
    how many they are (see `_made`).

    A cut's frame for a named session also names, in one sentence beside those, by their ids alone, the person's
    messages of its stretch that the record weighs and no label rests on (sample.unmarked). It is fitted last: the
    frame is made with no room kept for it, and the sentence is added only where all of it fits in the room that
    frame leaves. No label, no line and none of the person's words gives way to it, so the frame is the one made
    where no message is named, with that sentence or without it.

    A cut's frame for a named session carries the line at the door that session left itself: the newest that rests
    on a message of its own (store.left_by), and, where it left none, the home's newest, headed as another session's
    (ANOTHER). Beneath its own line it says how many messages the session said after it, and gives the latest of
    each voice in the order said (see `_latest`, `_history`): the person's whole up to HISTORY characters, or named
    with its length, and the session's up to WORDS characters. Where it left no line of its own, they are those of
    the stretch its cut ended (sample.ended), in a part of their own, since another session's line sets no moment
    for this one. A message a label rests on is not given there: the label tells of it, and the frame quotes it
    beside that label where it quotes it. The person's is left to its label only where the frame quotes it whole
    there: one longer than WORDS, which it would cut, and one it does not quote, are given as any other, and
    beside a label such a message stands by its id and the words that point to it (ABOVE). Their words take their
    room after the standing lines and before the work, and give way to a family of refusals after the work and
    before a standing line; the person's is not named among the weighed and unmarked. A frame for no session, and
    one for a new session, say of the line what they said before.

    The same frame carries the latest answered dialog of the session that was cut (see `_answered`): a question it
    put to the person in a dialog with the answer it was given, as history, and neither voice's message. It
    stands among the latest messages in the order said, or, where it is older than the line or no message was said
    since, in a part of its own right after them, under words that say which. It is given whole up to HISTORY
    characters or named with its length, never cut, and takes and gives its room between the two voices. No other
    frame carries one.

    A cut's frame for a named session sets beside a sentence of the person's the session's turn right before it or
    right after it, where the line at the door rests on both (see `_ties`), or where a standing line carried here
    does (see `_standing`). A standing line is carried by its own sentence, so the person's words are quoted for it
    only where the session rested the line on both ends of a pair, and never for a line that is the person's: such a
    turn is tried once the frame is laid, and kept only where it fits. Where no turn is so set, it is the frame made
    with no turn beside any sentence, byte for byte: the one a label that rests on no turn of the session's gives."""
    account: dict = {}
    made = _made(folder, size, new, model, session, account=account)
    uuid = account.get("unanswered")
    if made and uuid:
        held = store._locked(folder)
        try:
            if held is None or not store.active(folder) or not store.once(folder, store.UNANSWERED, uuid):
                made = made.replace("\n\n" + account["note"], "", 1)
        finally:
            if held is not None:
                store._unlocked(folder, held)
    return made


def _made(
    folder: Path,
    size: int | None,
    new: bool,
    model: str,
    session: str,
    nest: bool = True,
    account: dict | None = None,
) -> str:
    """`compose`, made with no turn of the session's beside any sentence where `nest` is false (see `_composed`),
    and what the frame carried noted in `account`. A frame longer than its size (see `_allowed`) is made again, and
    again while it is still longer, each time with one more thing giving way, in this order: the sentences that name
    labels outside their own lines say how many they are (`by_count`); then the sentence about the lines of other
    models names one model fewer at a time, down to how many they are, and is never left out.
    Finally the tools keep their names alone and the key to reading a label gives way. Only the families
    that stand can take the frame past its size, and never past MOST.

    Each of these is made again, too, where it lets go, for its size or for the families of refusals, some of the
    turns the line at the door had room reserved for: reserving room for those it keeps alone, the room the others
    had is given back to what it was taken from, and the frame is laid once more, until it keeps every turn it
    reserves (see `_composed`); a turn let go is not tried again. The turns are the tail of the line at the door, and
    room is reserved for them as for a line at the door that long: so they never take more than such a line would.
    They can go where such a line would stay whole: before any sentence the line rests on where the packed frame is
    too long, and where the room for the person's words ends before a turn's own sentence. A turn's line is laid,
    and its messages read, once for all of these (`memo`)."""
    allowed = _allowed(folder, size)
    noted: dict = {} if account is None else account  # what the frame made carries, for the next try
    memo: dict = {}

    def making(by_count: bool = False, named: int = NAMED) -> str:
        reserve = None
        while True:
            memo["wanted"] = set()
            noted.update(reserved=0, kept=0)
            made = _composed(
                folder, size, new, model, by_count, session, nest=nest, account=noted, named=named, reserve=reserve,
                memo=memo,
            )  # fmt: skip
            if noted["kept"] >= noted["reserved"]:
                return made
            reserve = noted["kept"]

    made = making()
    if len(made) > allowed:
        made = making(by_count=True)
    most = noted.get("named", 0)
    while len(made) > allowed and most:
        most -= 1
        made = making(True, most)
    # A turn that did not fit does not displace a label. Name its sentence once, even
    # when both sides went, and use the short tool list if the notice needs the room.
    lost = [said for said, _ in memo["wanted"] - noted.get("placed", set()) if said in noted.get("said", [])]
    missing = [f"`{said}`" for said in noted.get("said", []) if said in lost]
    if missing:
        start, closing = made.rsplit("\n\n", 1)
        turn, it = ("A turn", "it") if len(lost) == 1 else ("Turns", "each")
        note = f"{turn} of the session's did not fit beside {store.some(missing)}; `thread` gives {it} in its place."
        made = start + "\n\n" + note + "\n\n" + closing
    if len(made) > allowed:
        # Keep the guidance and all six handles. Only their descriptions give way.
        made = brief(made, allowed)
    return made


def brief(made: str, allowed: int) -> str:
    """The same opening with just the names in its list of tools."""
    before, why, tools, rest = made.split("\n\n", 3)
    title, *items = tools.splitlines()
    names = "\n".join(item.partition(":")[0] for item in items)
    compact = "\n\n".join((before, why, title + "\n" + names, rest))
    if len(compact) > allowed:
        compact = compact.replace(before, before.partition("Each line below")[0].rstrip(), 1)
    return compact


def _allowed(folder: Path, size: int | None) -> int:
    """The size a frame holds except for refusals: the size it is asked for, else the home's `frame-size`
    (see `size_of`), held between LEAST and MOST (see `bounded`)."""
    return bounded(size if size is not None else size_of(folder))


def trade(folder: Path, made: str, size: int | None = None, model: str = "", session: str = "") -> str:
    """The sentence told after a cut's frame (`made`, as `compose` made it of these) and apart from it, never in it:
    where the frame sets the session's turns beside the person's sentences, how many characters they, the sentences
    quoted for them alone and the opening's words for them take, and the labels the frame made with no turn beside
    any sentence carries and this one does not, of any kind: the refusals, the standing lines, then the work; and the
    sentences of the person's that frame quotes and this one does not, by their ids. Nothing where no turn is so set,
    and then nothing more is made. What the frame carried is counted from the frame the home gives now, made once
    more; where that is not `made`, since the home changed after it was made, nothing is said either, rather than a
    count the frame handed would contradict. Both readings hold the home's lock. Without it there is no count."""
    if not _nests(made):
        return ""
    with contextlib.suppress(TimeoutError), store.locked(folder):
        on: dict = {}
        if _made(folder, size, False, model, session, account=on) != made:
            return ""
        return _traded(folder, on, size, model, session)
    return ""


def with_trade(folder: Path, size: int | None = None, model: str = "", session: str = "") -> tuple[str, str]:
    """Make the frame once and compare it with the one without turns under the same lock.
    Without the lock give the frame alone. A read of an absent home must leave it absent."""
    on: dict = {}
    held = store._locked(folder) if folder.is_dir() and any(folder.iterdir()) else None
    if held is None:
        return compose(folder, size, model=model, session=session), ""
    try:
        made = _made(folder, size, False, model, session, account=on)
        return made, _traded(folder, on, size, model, session) if _nests(made) else ""
    finally:
        store._unlocked(folder, held)


def _headed(heading: str, stamp: str) -> str:
    """The heading of the line at the door with the line's own moment (`stamp`) right after "door". At the
    heading's end it read as the moment of the cut, or of the session's beginning."""
    head = "## Left at the door"
    return heading.replace(head, head + stamp + ",", 1) if stamp else heading


def _nests(made: str) -> bool:
    """Whether a frame sets a turn of the session's beside a sentence of the person's."""
    return any(line.startswith(NESTED) for line in made.split("\n"))


def _traded(folder: Path, on: dict, size: int | None, model: str, session: str) -> str:
    """The sentence `trade` tells of a cut's frame that sets turns, by what that frame carried (`on`, its account: see
    `_composed`), against what the frame made with no turn beside any sentence carries and quotes."""
    off: dict = {}
    _made(folder, size, False, model, session, nest=False, account=off)
    gone = [key for kind in ("refused", "standing", "work") for key in off.get(kind, []) if key not in on.get(kind, [])]
    unquoted = [f"`{each}`" for each in off.get("said", []) if each not in on.get("said", [])]
    return (
        "This line stands beside the frame and is no part of it. In the frame, the session's turns set beside the "
        f"person's sentences, with any sentence quoted for them, take {on['nested']:,} characters. Without them the "
        f"frame would also carry these labels: {store.some(gone) or 'none'}. It would also quote these sentences of "
        f"the person's: {store.some(unquoted) or 'none'}."
    )


def quoted(said: dict) -> str:
    """One message of the person's as the frame quotes it, by its own rule: its id, and its words on one line,
    cut at WORDS characters."""
    text = store.one_line(said["text"])
    return f"- `{said['id']}`: " + (text if len(text) <= WORDS else text[:WORDS].rstrip() + " […]")


def _latest(folder: Path, db, spoke: list, hushed: set, lifted: bool = False) -> list[dict]:
    """The latest message of each voice among one session's own (`spoke`, the oldest first), in the order they were
    said: the person's, past any notice of an interruption, and the session's. One whose id may not be offered
    unasked (store.nameable_message: it looks like it holds a key, or two messages share its id) is none of them,
    and no earlier message stands in for either. Each with its id, whose it is, its words on one line, and whether
    the frame holds it to its id (`held`): a message of the turn right after an ask a family of refusals rests on,
    whose words no turn set beside a sentence shows either (see `_hushed`).

    And each with whether it is left to a label (`left`), and so not given after the line. One a label of any kind
    rests on is left to it: the label is what the session told of it, and where the frame quotes it, it is beside
    that label. The person's is left to it only where the frame can quote it whole there, since a late word can
    turn the first ones around: not one longer than WORDS, which the frame would cut beside its label, and not one
    the frame made did not quote (`lifted`, see `_composed`)."""
    found = []
    for theirs in (True, False):
        voiced = [
            row
            for row in spoke
            if store.theirs(row["voice"]) == theirs and row["text"].strip() not in transcript.INTERRUPTIONS
        ]
        if voiced and store.nameable_message(folder, db, voiced[-1]):
            last = voiced[-1]
            text, held = store.one_line(last["text"]), last["uuid"] in hushed
            rested = db.execute("select 1 from anchor where uuid = ? limit 1", (last["uuid"],)).fetchone()
            left = bool(rested) and not (theirs and (lifted or len(text) > WORDS))
            found.append(
                {
                    "seq": last["seq"],
                    "id": last["id"],
                    "theirs": theirs,
                    "asked": False,
                    "rank": 2 if theirs else 0,
                    "at": last["at"],
                    "text": text,
                    "held": held,
                    "left": left,
                }
            )
    return sorted(found, key=lambda each: each["seq"])


def _answered(folder: Path, db, session: str) -> dict | None:
    """The latest answered dialog of the session that was cut, as a cut's frame gives it beside the latest messages
    (see `_latest`); or None where it has none that may be offered unasked (store.asked_last). It is the question the
    session put to the person in a dialog with the answer it was given, in words on one line, and neither voice's
    message: the answer is a decision, which a line left at the door may not have taken up, so it crosses whichever
    was first, at every cut of its session until a newer one is answered. In the room it ranks between the two voices:
    quoted after the person's latest message and before the session's, and giving way after the session's."""
    held = store.asked_last(folder, db, session)
    if held is None:
        return None
    return {
        "seq": None,
        "id": held["id"],
        "theirs": False,
        "asked": True,
        "rank": 1,
        "at": held["at"],
        "text": store.one_line(held["text"]),
        "held": False,
        "left": False,
    }


def _history(each: dict, quote: bool) -> str:
    """One of the latest messages after the line (see `_latest`) as a cut's frame gives it: named by its id and whose
    it is, and, with `quote`, in its words. The person's is quoted whole or not at all, since a late word can turn
    the first ones around: one longer than HISTORY, or one there is no room for, is named with its length. So is
    an answered dialog (see `_answered`), its question and its answer together or neither. The
    session's is quoted up to WORDS characters and marked where it is cut; one the frame holds to its id is named
    and never quoted."""
    if each["theirs"] or each["asked"]:
        head = f"> `{each['id']}`, {'an answered dialog' if each['asked'] else 'the person'}: "
        if quote and len(each["text"]) <= HISTORY:
            return head + each["text"]
        return head + f"{len(each['text']):,} characters, which `thread` gives whole."
    head = f"> `{each['id']}`, the session: "
    if quote and not each["held"]:
        return head + (each["text"] if len(each["text"]) <= WORDS else each["text"][:WORDS].rstrip() + " […]")
    return head + "`thread` gives it in its place."


def _ties(
    folder: Path,
    db,
    door: dict,
    flagged: set,
    refusing: set,
    apart: set = frozenset(),
    hushed: set = frozenset(),
    session: str = "",
) -> list[dict]:
    """The session's turns a cut's frame may set beside the person's sentences, in the order a line (`door`: the line
    at the door, or what a standing line rests on, see `_standing`) names those sentences: for each it rests on that
    the frame may quote (see `_quotable`), the session's turn right before the person's turn in the same session,
    where the line rests on a message of it too (`before`); and the session's turn right after it, so (`after`).
    Both are set beneath the sentence, the turn before first: every line indented in the packed part reads as the
    sentence's above it. The turns are those `store.tied` reads off the index, so a struck message is no message of
    them. Only the line at the door and a standing line carried here, not the person's, wake a turn: a work label, a
    turn two away or another session's sets none. The pairs are the home's, whichever of its sessions said them, as
    its labels and its line at the door are: a line left in a later session may rest on a pair of an earlier one. Only
    a frame for a session the home holds no message of (`session`) sets none. A standing line is carried by its own
    sentence; its turns are set only where the session rested it on both ends of a pair, which is the session saying
    what it told of it.

    Each with the sentence it is beside (`said`), its side, the line's key (`key`), its messages in the order said
    (`messages`), what names the turn (`turn`: its messages' places in the order said), and those of its messages
    whose words are not shown (`hidden`): one that looks like it holds a key (store.secret, or noted as one), and one
    a refusal or a silencing rests on (`refusing`), whose words a family put to rest would otherwise carry; and every
    message of a turn right after an ask a family rests on, and of the session's under an id a label of a family rests
    on that the record cannot place between two messages (`hushed`, by whole id: see `_hushed`). A sentence under an
    id of `apart` (store.outlived) is not quoted, and sets no turn."""
    rested = set(door["anchors"])
    found = []
    if session and not db.execute("select 1 from said where session = ? limit 1", (session,)).fetchone():
        return found  # a session the home holds no message of: no turn here is one it could have been in
    for anchor in dict.fromkeys(door["anchors"]):
        if not _quotable(db, [anchor], flagged | apart):
            continue
        for side, voice, part in (("before", store.OWN, "head"), ("after", store.HIS, "answer")):
            pair = store.tied(folder, anchor, voice)
            messages = pair[part] if pair.get("paired") else []
            if rested & {each["id"] for each in messages}:
                hidden = {
                    each["id"]
                    for each in messages
                    if store.secret(each["text"])
                    or each["id"] in flagged
                    or set(each["labels"]) & refusing
                    or each["uuid"] in hushed
                }
                turn = tuple(each["seq"] for each in messages)
                tie = {"said": anchor, "side": side, "key": door["id"], "messages": messages, "turn": turn}
                found.append({**tie, "hidden": hidden})
    return found


def _hushed(folder: Path, db, refusing: set) -> set[str]:
    """The whole ids of the session's messages whose words no turn set beside a sentence shows, for a family's sake:
    every message of the session's turn right after a message of the person's that a refusal, a judgment or a
    silencing rests on (`refusing`, whoever wrote it, standing or put to rest), directly or by a text pasted into it,
    in the same session (store.tied). The ask is the person's; what the session answered it with is the session's
    declining, in words the family's own line says, or once the family is put to rest, says no more. Where such a
    label rests on an id two messages share and the record cannot tell which of them it was marked on, it rests on
    neither (store._rested), and every message of the person's under that id counts as the ask: either may be the one
    it was. A label of the family on a message of the session's own holds that message alone (see `_ties`); and where
    it rests so on an id two messages share, every message of the session's under that id is held so: either may be
    the one the family speaks of."""
    if not refusing:
        return set()
    keys = ",".join("?" * len(refusing))
    on_it = f"select s.uuid from anchor a join said s on s.uuid = a.uuid where s.voice != ? and a.label in ({keys})"
    on_neither = (  # each message of the person's the id names, where the label rests on neither of them
        "select s.uuid from anchor a join said s on s.id = a.said "
        f"where a.uuid = '' and s.voice != ? and a.label in ({keys})"
    )
    own = (  # each message of the session's the id names, where the label rests on neither of them
        "select s.uuid from anchor a join said s on s.id = a.said "
        f"where a.uuid = '' and s.voice = ? and a.label in ({keys})"
    )
    by = (store.OWN, *sorted(refusing))
    asked = sorted(r[0] for r in db.execute(on_it + " union " + on_neither, by + by))
    held = {r[0] for r in db.execute(own, by)}
    return held | {each["uuid"] for whole in asked for each in store.tied(folder, whole, store.HIS).get("answer", [])}


def _nested(tie: dict, again: bool, model: str) -> str:
    """The line of a turn of the session's set beside a sentence of the person's, indented as the lines beneath a
    sentence are: its side, the key of the line that set it, and each of its messages by its id, in the order said,
    the words of all of them sharing one cut of WORDS characters. Nothing is chosen inside a turn: the words run in
    order until the cut, and the ids after it stand alone. A message whose words are not shown (`hidden`) stands by
    its id alone; one of another model than `model`, where both are known, is named with its model, as `thread`
    names it. Where the ids alone would not fit in the cut, from 28 ids on, the line says how many messages the turn
    holds, and its first and last id, and no words: it stays short however many the turn holds. A turn already set
    beside a sentence higher in the packed part (`again`) is named by its ids alone, or, from 28 ids on, by its count
    with its first and last id, each time with "as above"."""
    messages = tie["messages"]
    shown = [
        store.clean(each.get("name", each["id"])) for each in messages
    ]  # an id as a transcript gave it, cleaned for showing
    ids = " ".join(f"`{each}`" for each in shown)
    if len(ids) > WORDS:
        named = f"{len(messages)} messages, `{shown[0]}` to `{shown[-1]}`"
    elif again:
        named = ids
    else:
        parts, left, cut = [], WORDS, False
        for each, said_id in zip(messages, shown):
            # on one line, a line break read as a space (store.clean drops every other character that is no text)
            text = "" if cut or each["id"] in tie["hidden"] else store.one_line(each["text"])
            if len(text) > left:  # the cut: these words end it, and after them the ids stand alone
                text, cut = (text[:left].rstrip() + " […]").lstrip(), True
            left -= min(left, len(text))
            made_by = each.get("model") or ""
            other = f" ({store.clean(made_by)})" if text and model and made_by not in ("", model) else ""
            parts.append(f"`{said_id}`{other}" + (" " + text if text else ""))
        named = " ".join(parts)
    side = f"{NESTED}{tie['side']} it, the session ({store.clean(tie['key'])})" + (", as above" if again else "")
    return f"{side}: {named}"


def _standing(rows: list[dict], carried: list[dict]) -> list[dict]:
    """What the standing lines carried in a frame (`carried`, of `rows`) may set the session's turns by (see `_ties`),
    the newest carried line first, each as the key it is shown by and the messages one line rests on. A carried line
    that is not the person's, by its own anchors. A carried stack that is sound and not the person's, by its own
    anchors, and then line by line by those of each line beneath it that is cooled there and not the person's, and
    of each line beneath such a line, two deep at most, all shown by the stack's key: a stack sets a turn only where
    one line beneath it does, never by what its lines rest on together. A misaligned stack stands for no line
    beneath it, which crosses as itself and sets its turns by its own key; an unresolved line stands nowhere; and a
    line or a stack of the person's sets nothing, nor does anything beneath it."""
    by_key = {row["id"]: row for row in rows}

    def beneath(stack: dict, depth: int) -> list[list[str]]:
        found: list[list[str]] = []
        for key in stack["beneath"] if depth < 2 else []:
            line_ = by_key.get(key)
            stands = line_ is not None and line_["parent"] == stack["id"] and line_["state"] == "cooled"
            if stands and not store.theirs(line_["whose"]):
                found += [line_["anchors"], *beneath(line_, depth + 1)]
        return found

    found = []
    for row in reversed(carried):
        if store.theirs(row["whose"]):
            continue
        lines = [row["anchors"], *(beneath(row, 0) if row["state"] == "carried" else [])]
        found += [{"id": row["id"], "anchors": anchors} for anchors in lines if anchors]
    return found


def _turns(
    fitted: list[tuple[dict, str]], standing: list[dict], order: list[str], lay: Callable[[dict, bool], str]
) -> dict[str, list[str]]:
    """The lines of the turns set beneath each sentence of the packed part, by the sentence's id. Where no standing
    line sets one, those the line at the door sets, as `_beside` laid them (`fitted`). Else laid again in the order
    of the sentences (`order`), the turn before each first: a turn that the line at the door and standing lines set
    beside one sentence on one side is one line, keyed by each (`(N1, R4)`), and a turn set already, higher in the
    packed part, is named by its ids alone, or from 28 ids on by its count, "as above" (see `_nested`). Each line is
    made by `lay`, as `_nested` makes it."""
    turns: dict[str, list[str]] = {}
    if not standing:
        for tie, text in fitted:
            turns.setdefault(tie["said"], []).append(text)
        return turns
    sides: dict[tuple[str, str], dict] = {}
    for tie in [tie for tie, _ in fitted] + standing:
        held = sides.setdefault((tie["said"], tie["side"]), {"tie": tie, "keys": []})
        held["keys"] += [] if tie["key"] in held["keys"] else [tie["key"]]
    met: set = set()
    for said_id in order:
        for side in ("before", "after"):
            held = sides.get((said_id, side))
            if held is not None:
                tie = {**held["tie"], "key": ", ".join(held["keys"])}
                turns.setdefault(said_id, []).append(lay(tie, tie["turn"] in met))
                met.add(tie["turn"])
    return turns


def _beside(
    ties: list[dict], order: list[str], allowance: int, lay: Callable[[dict, bool], str]
) -> list[tuple[dict, str]]:
    """The ties a frame sets, each with its line (see `_nested`), in the order of the sentences they stand beside
    (`order`), the turn before a sentence first: a turn set already, higher in the packed part, is named by its ids
    alone, or from 28 ids on by its count, "as above". They take `allowance` characters at the most, each line with
    its line break: a tie that does not fit in what is left is dropped whole, and so is every one after it. Each line
    is made by `lay`, as `_nested` makes it."""
    laid: list[tuple[dict, str]] = []
    met: set = set()
    took = 0
    for said_id in order:
        for tie in ties:
            if tie["said"] != said_id:
                continue
            text = lay(tie, tie["turn"] in met)
            took += len(text) + 1
            if took > allowance:
                return laid
            met.add(tie["turn"])
            laid.append((tie, text))
    return laid


def _families(rows: list[dict], first: dict[str, str]) -> list[dict]:
    """The families of refusals among the labels a frame may carry (see store.families), those whose standing label
    is newest first, in the order of writing: each named by its first refusal's key (`first`), whether that label is
    still there or not, with its sound labels (carried or cooled) in the order of writing (`sound`) and the newest
    of them, which stands (`standing`). A family whose newest sound label is a silencing is silenced: it does not
    cross. A label of the run that is misaligned is no family's: it is one of its own, with no sound label, so that
    it is carried as itself and never left out unsaid. One that rests on what the archive no longer holds is named
    as such, as every label is, and adds nothing to its family."""
    kin: dict[str, list[dict]] = {}
    for row in rows:
        if row["kind"] in store.FAMILY:
            kin.setdefault(first[row["id"]], []).append(row)
    found = []
    for key, members in kin.items():
        sound = [row for row in members if row["state"] in ("carried", "cooled")]
        if sound and sound[-1]["kind"] == "refused":
            found.append({"first": key, "sound": sound, "standing": sound[-1]})
        found += [{"first": row["id"], "sound": [], "standing": row} for row in members if row["state"] == "misaligned"]
    return sorted(found, key=lambda family: family["standing"]["n"], reverse=True)


def _quotable(db, ids: list[str], flagged: set) -> list:
    """Those of these messages the frame may quote, the oldest first: the person's voice alone, never an id two
    messages share, never one flagged, nor one of an id the caller sets apart with the flagged (store.outlived)."""
    found = []
    for anchor in dict.fromkeys(ids):
        rows = db.execute("select id, text, voice, uuid, seq, session from said where id = ?", (anchor,)).fetchall()
        said = rows[0] if len({each["uuid"] for each in rows}) == 1 and store.theirs(rows[0]["voice"]) else None
        if said is not None and said["id"] not in flagged:
            found.append(said)
    return sorted(found, key=lambda said: said["seq"])


def _quotes(db, family: dict, flagged: set) -> list:
    """The person's messages a family is quoted with, two at the most, the oldest first: the ask, the oldest quotable
    one its first refusal rests on (or, where that refusal is not one of its sound labels, the oldest any sound label
    of it rests on); and the evidence, the newest quotable one the standing label rests on, where that is another."""
    sound = [row for row in family["sound"] if row["kind"] == "refused"]  # a silencing's message asked nothing
    if not sound:
        return []
    asked_by = [sound[0]] if sound[0]["id"] == family["first"] else sound
    ask = _quotable(db, [anchor for row in asked_by for anchor in row["anchors"]], flagged)[:1]
    evidence = _quotable(db, family["standing"]["anchors"], flagged)[-1:]
    return sorted({each["id"]: each for each in ask + evidence}.values(), key=lambda said: said["seq"])


def _again(family: dict) -> str:
    """How many times a family's refusal was judged again, as the frame says it after the standing line: its sound
    refusals less one. A silencing is no judgment."""
    judged = max(0, sum(row["kind"] == "refused" for row in family["sound"]) - 1)
    return "" if not judged else " (judged again once)" if judged == 1 else f" (judged again {judged} times)"


def _beyond(rest: list[dict], by_count: bool) -> str:
    """The sentence for the families of refusals a frame does not carry, one at the least: by the keys of the labels
    that stand in them, the oldest first, or, `by_count`, by how many they are."""
    one = len(rest) == 1
    keys = [family["standing"]["id"] for family in sorted(rest, key=lambda family: family["standing"]["n"])]
    return (
        f"{len(rest)} more refusal{'' if one else 's'} stand{'s' if one else ''} and {'is' if one else 'are'} not "
        f"carried{'' if by_count else ': ' + store.some(keys)}; `labels` gives {'it' if one else 'them'}."
    )


# What a frame says in the place of the line at the door where that line is one of the labels it names by key alone
# (see `_withheld`): the reason, and where the line is given whole.
WITHHELD_LINE = (
    "not carried here, since it rests on a message that looks like it holds a key or looks so itself; "
    "`labels` gives it."
)


def _withheld(rows: list[dict], flagged: set) -> set[str]:
    """The keys of the labels a frame does not carry by their sentences. A label is written about the messages it
    rests on, so its sentence may repeat what one of them holds: where it rests on a message noted as looking like
    it holds a key or a password (`flagged`, by the ids the home noted, see store.flagged), or on a text pasted into
    such a message, the frame names it by its key and carries no word of it. So it does a label whose own sentence
    looks so (store.secret), whatever it rests on.

    A refusal, a judgment of one and a silencing are none of these: every family that stands crosses whole, by the
    session's own reason, and the ask it rests on is never quoted where it is flagged (see `_quotable`). What the
    session asks of the door itself, as `labels`, `find` or `look`, gives every one of these labels whole: only a
    frame, which nobody asked for, leaves their sentences out.

    A stack stands for the lines beneath it, in a sentence written over them, which may repeat what one of them
    says: a stack is withheld too where a line beneath it is, at either depth, since stacks go two deep."""

    def on_flagged(row: dict) -> bool:
        return any(anchor.partition("+")[0][:8] in flagged for anchor in row["anchors"])

    found = {
        row["id"] for row in rows if row["kind"] not in store.FAMILY and (on_flagged(row) or store.secret(row["text"]))
    }
    while True:
        above = {row["id"] for row in rows if row["id"] not in found and found & set(row["beneath"])}
        if not above:
            return found
        found |= above


def _composed(
    folder: Path,
    size: int | None,
    new: bool,
    model: str,
    by_count: bool = False,
    session: str = "",
    with_unmarked: bool = True,
    nest: bool = True,
    account: dict | None = None,
    named: int = NAMED,
    reserve: int | None = None,
    memo: dict | None = None,
    lifted: bool = False,
) -> str:
    """`compose`, with the sentences that name labels outside their own lines naming them by key, or, with
    `by_count`, saying how many they are; without `with_unmarked`, with no sentence of the weighed and unmarked.
    The sentence about the lines of other models names `named` models at the most (see `elsewhere`).

    Without `nest`, with no turn of the session's beside any sentence: the frame to measure a cut's frame against
    (see `trade`), and the one it falls back to where it sets none. It is no setting: nothing the person or a home
    holds asks for it. `account`, where one is handed, is given what the frame made carries: the characters its
    nested lines and the sentences quoted for them alone take with their line breaks, and the opening's words for
    them (`nested`, 0 where none), and the keys of the families of refusals (`refused`), of the standing lines
    (`standing`) and of the work rows (`work`) it carries, and the ids of the person's sentences it quotes (`said`);
    and, for `_made`, how many models the sentence about other models' lines names (`named`, 0 where there is none),
    how many turns of the line at the door it reserved room for (`reserved`), and how many of them it kept once laid
    for its size and for the families (`kept`).

    With `reserve`, room is reserved for that many of the turns the line at the door sets at the most, the first in
    the order they are set; `_made` asks for as many as a frame kept, so that the room of those it let go is given
    back. `memo` keeps, for one frame however often it is made again, each turn's line as laid and the turns as
    read.

    With `lifted`, the person's latest message is given after the line though a label rests on it (see `_latest`):
    the frame is made so where, made without, it did not quote that message whole beside a label."""
    cutting = bool(session) and not new  # a cut's frame, for the session that was cut: packed where it can be
    nesting = cutting and nest
    # room for the headings and the closing lines, so the whole stays within the size
    allowed = _allowed(folder, size)  # a size of 0 is asked, and held
    size = allowed - 420 - (LONGER if new else 0)
    held = store.status(folder)
    db = store._open(folder)  # the index on disk, or, where there is none of this make, one in memory
    earlier = ""
    if new:
        latest = db.execute("select model from said where voice = 'session' order by seq desc limit 1").fetchone()
        earlier = latest[0] if latest else ""
    same = bool(earlier and earlier == model)
    arrival = ARRIVALS["same" if same else "new" if new else "cut"]
    rows = [dict(r) for r in db.execute("select n, id, kind, whose, text, state, parent, model from label order by n")]
    for row in rows:
        row["anchors"] = [store.name(db, a[1:]) if a.startswith("=") else a for a in store._anchors(db, row["id"])]
        row["beneath"] = [
            r[0] for r in db.execute("select line from beneath where stack = ? order by rowid", (row["id"],))
        ]
    theirs = {row["id"] for row in rows if store.foreign(row, model)}
    others = (
        sorted(
            {row["model"] for row in rows if row["id"] in theirs}
            | {
                r[0]
                for r in db.execute(
                    "select distinct model from said where voice = 'session' and model != '' and model != ?", (model,)
                )
            }
        )
        if model
        else []
    )
    first = store.families(rows)  # each refusal's family, by its first refusal, whoever wrote the ones between
    refusing = {row["id"] for row in rows if row["kind"] in store.FAMILY}  # whoever wrote them: see `_ties`
    # A label that rests on a message that looks like it holds a key, or whose own sentence looks so, is not carried
    # by its sentence (see `_withheld`). Which labels those are is found here among every label of the home, another
    # model's too, before any is set apart: a stack of this model's may stand over a line of another's, and where
    # that line is withheld the stack is, though the line itself is not this session's to see. Found after the
    # other model's lines were set apart, such a stack lost sight of its line and crossed whole.
    flagged = set(store.flagged(folder))
    withheld = _withheld(rows, flagged)
    # Another model's lines are not this session's to carry. A line that stood beneath a stack of
    # theirs is no longer stood for by anything carried, and crosses as itself.
    rows = [
        {**row, "state": "carried"} if row["state"] == "cooled" and row["parent"] in theirs else row
        for row in rows
        if row["id"] not in theirs
    ]
    # The withheld are taken out here, before anything is fitted, so that none is a standing line, a work label or
    # beside a sentence of the person's, and none sets a turn of the session's. One sentence names those taken out
    # by their keys (`out_said`, below): those of this model's layer alone, since another model's are named to it
    # nowhere. A line left at the door stays among the rows: which line is carried is chosen first, and where that
    # one is withheld its place says so.
    out_keys = [row["id"] for row in rows if row["id"] in withheld and row["kind"] != "next"]
    # A line that stood beneath a stack now withheld is stood for by nothing the frame carries, and crosses as
    # itself, unless it is withheld too.
    rows = [
        {**row, "state": "carried"} if row["state"] == "cooled" and row["parent"] in withheld else row
        for row in rows
        if row["id"] not in withheld or row["kind"] == "next"
    ]

    def line(row: dict) -> str:
        again = " (to be written again: a line beneath it changed)" if row["state"] == "misaligned" else ""
        said = f"- {row['id']} ({store.owner(row['whose'])}): {store.clean(row['text'])}{again}"
        # A line at the door that is withheld stands by its key and the reason, and names nothing it rests on.
        return said if row["id"] in withheld else f"{said} [{store.rests(row)}]"

    # The line of each turn set beside a sentence (see `_nested`), made once for this frame and kept: the frame is
    # laid again for every turn a standing line sets that is tried and for every row that gives way, and a turn's
    # line is the same each time. Within one frame a turn is named by its sentence, its side, the keys of the lines
    # that set it and whether it is set already above.
    memo = {} if memo is None else memo
    laid_turns: dict[tuple[str, str, str, bool], str] = memo.setdefault("laid", {})
    read: dict[tuple, list[dict]] = memo.setdefault("ties", {})

    def tied_by(label: dict) -> list[dict]:
        """The turns a line sets (see `_ties`), read once for this frame."""
        made_once = (label["id"], tuple(label["anchors"]))
        if made_once not in read:
            read[made_once] = _ties(folder, db, label, flagged, refusing, apart, hushed, session)
        return read[made_once]

    def lay(tie: dict, again: bool) -> str:
        made_once = (tie["said"], tie["side"], tie["key"], again)
        if made_once not in laid_turns:
            laid_turns[made_once] = _nested(tie, again, model)
        return laid_turns[made_once]

    families = _families(rows, first)  # known here, since the opening's legend names X where one stands
    head = opening(new, same=same, earlier=earlier, refused=bool(families))
    uuid = store.unanswered(folder, db, session) if new else ""
    note = store.unanswered_note(store.name(db, uuid)) if uuid else ""
    if note:
        head += "\n\n" + note
    used = len(head)
    told = elsewhere([store.clean(each) for each in others], named) if others else ""
    closing = arrival["theirs"] if new or not others else "of the session's voice, made with more than one model"
    used += len(told) + 2 if told else 0
    used += len(closing) - len(arrival["theirs"])
    # What the session before the cut left for this one, in its own words: the newest alone. In a cut's frame for a
    # named session that is the newest line of its own, one that rests on a message of that session (store.left_by):
    # a newer line another session left in the same home is not this one's. Where it left none, the home's newest
    # is carried as before, and headed as another session's (ANOTHER).
    lines = [row for row in rows if row["kind"] == "next"]
    mine = store.left_by(db, session) if cutting else {row["id"] for row in lines}
    own = [row for row in lines if row["id"] in mine]
    door = (own or lines)[-1:]
    # Where the line chosen is withheld, it keeps its place and its heading, and stands there by its key with the
    # reason: no older line stands in for it, and what was said after it is given as after any line. It rests on
    # nothing here, so it quotes no sentence of the person's and sets no turn.
    door = [{**row, "text": WITHHELD_LINE, "anchors": []} if row["id"] in withheld else row for row in door]
    another = not own  # the line carried, where one is, is not the session's own
    among = [row for row in rows if row["kind"] != "next"] + door
    # A cooled line is not carried: the stack above it is, with the line's key in its brackets. A
    # misaligned stack no longer stands for its lines, so it is carried and says so, and they are
    # carried as themselves. And a label that rests on what the archive does not hold is named by
    # its key alone: its sentence is not carried as if it still rested on something.
    lost = [
        row["id"]
        for kind in ("relation", "work", "next", "refused", "silenced")
        for row in among
        if row["kind"] == kind and row["state"] == "unresolved"
    ]
    unheld = ""
    if lost:
        some = len(lost) != 1
        them = "them" if some else "it"
        unheld = f"{len(lost)} label{'s' if some else ''} rest{'' if some else 's'} on what the archive no longer " + (
            f"holds; `labels` gives {them}." if by_count else f"holds: {store.some(lost)}; `labels` gives {them}."
        )
        used += len(unheld) + 2
    # The labels named by key alone, in one sentence with the reason, counted as `unheld` is: before the labels
    # are fitted, so that the frame stays within its size with it.
    out_said = ""
    if out_keys:
        one = len(out_keys) == 1
        out_said = (
            f"{len(out_keys)} label{' is' if one else 's are'} named by key alone, since "
            f"{'it rests' if one else 'they rest'} on a message that looks like it holds a key or "
            f"{'looks so itself' if one else 'look so themselves'}"
        ) + (
            f"; `labels` gives {'it' if one else 'them'}."
            if by_count
            else f": {store.some(out_keys)}; `labels` gives {'it' if one else 'them'}."
        )
        used += len(out_said) + 2
    # The person's messages of the stretch the record weighs and no label rests on, by their ids in one sentence (see
    # sample.unmarked): in a cut's frame for the session that was cut alone, and counted as `unheld` is.
    # An id a struck message shared with one still held: a label on it may have been marked on the one struck, and
    # whichever the record cannot tell it rests on none (see store._rested), so nothing is quoted under it.
    apart = store.outlived(folder)
    # The session's turn right after an ask a family rests on is set by its ids alone (see `_hushed`).
    if cutting and "hushed" not in memo:
        memo["hushed"] = _hushed(folder, db, refusing)
    hushed = memo.get("hushed", set())
    tops = [row for row in among if row["state"] in ("carried", "misaligned")]
    left = [row for row in tops if row["kind"] == "next"]
    # What was said after the line at the door, in one sentence beneath it. In a cut's frame for a named session it
    # is of that session alone, from the moment its own line was left: another session's line sets no moment for
    # this one, so where the session left none of its own (`lone`), it is of the stretch its cut ended (see
    # sample.ended), in a part of its own. There the latest message of each voice follows, in the order said (see
    # `_latest`): each named at first, which is counted in the room with the line, and quoted once the standing
    # lines are fitted (below). A frame for no session, or for a new one, says of the line what it said before.
    # A message a label rests on is left to that label and not given here. The person's is left to it only where
    # the frame quotes it whole beside the label (`labelled`, its line there): one it would cut is given here from
    # the first, and one the frame made did not quote, once the frame is made again for it (`lifted`, see the end).
    at = store.marked_at(folder, left[0]["id"]) if left else None
    lone = another or not left
    spoke: list = []
    if cutting:
        own_said = store.said_in(db, session)
        spoke = ended(folder, db, session, own_said) if lone else store.later(own_said, at)
    voices = _latest(folder, db, spoke, hushed, lifted)
    latest = [each for each in voices if not each["left"]]
    labelled = "".join(quoted(each) for each in voices if each["left"] and each["theirs"])
    # The latest answered dialog of the session that was cut crosses with them, whichever was first, it or the line
    # (see `_answered`). Answered after the session's own line, or in the stretch its cut ended, it stands among the
    # latest messages in the order said. Where none of those was said since, or it is older than the line, or the
    # frame cannot tell, it has a part of its own right after, under what says which (`aside`).
    dialog = _answered(folder, db, session) if cutting else None
    aside = ""
    if dialog:
        moment = store.off.moment(dialog["at"])
        from_when = store.off.moment(spoke[0]["at"]) if lone and spoke else at
        timed = moment is not None and from_when is not None
        if timed and spoke and (moment >= from_when if lone else moment > from_when):
            times = [store.off.moment(each["at"]) for each in latest]  # one that bears no time stands before it
            later_ones = [n for n, when in enumerate(times) if when is not None and when > moment]
            latest.insert(later_ones[0] if later_ones else len(latest), dialog)
        else:
            aside = ASKED if lone or not timed else ASKED_AFTER if moment > from_when else ASKED_BEFORE
            latest.append(dialog)
    listed = [n for n, each in enumerate(latest) if not (each["asked"] and aside)]  # those given beneath the sentence
    said_last = [_history(each, False) for each in latest]
    after_ids = {each["id"] for each in latest}  # given here, and so set beside no sentence as a turn (below)
    if not cutting:
        spoken = store.said_after(folder, db, at, by_count)
    elif listed or not lone:
        tail_words = LATEST_ASKED if dialog and not aside else LATEST
        spoken = store.said_of(folder, db, spoke, NO_LINE if lone else AFTER, by_count)
        spoken += tail_words if listed else ""
    else:
        spoken = ""  # no line of its own and no message that may be named: nothing is said of the stretch

    def trailing() -> str:
        """The sentence of what was said after the line, with the latest messages as they stand now."""
        return "\n".join([spoken, *(said_last[n] for n in listed)])

    def answered() -> str:
        """The latest answered dialog in its own part, as it stands now, where it is not among the latest messages."""
        return aside + "\n" + said_last[-1]

    used += len(trailing()) + 2 if spoken else 0
    used += len(answered()) + 2 if aside else 0
    # The person's latest message is named above, so the sentence of the unmarked does not name it again.
    given = {each["id"] for each in latest if each["theirs"]}

    def sentence(message) -> str:
        """A message of the person's as the frame quotes it beside a label (see `quoted`). The latest, given after
        the line, stands there by its id with the words that point to it (ABOVE): it is whole or named there, and
        a cut of it beside the label could leave out the word that turns it around."""
        return f"- `{message['id']}`: {ABOVE}" if message["id"] in given else quoted(message)

    # It takes no room here: everything else is fitted as if there were none, and it is added at the end only where
    # all of it fits in what the fitted frame leaves (`weighed_in`, which the laying reads). Kept room for, it took
    # that room from a label.
    weighs = unmarked(folder, db, session, flagged | given) if cutting and with_unmarked else ""
    weighed_in = [""]
    # The line at the door is carried whole where the room left allows, and otherwise as far as it
    # does, with the words that say where it is whole: the frame stays within its size.
    door_line = ""
    since: list[str] = []
    notes: list[str] = []
    ties: list[dict] = []
    allowance = 0
    door_at: Callable[[int], str] | None = None  # the line at the door as carried in so much room (see below)
    reserved_turns = 0  # the turns the line at the door sets that room is reserved for (see `_made`)
    if left:
        stamp = store.stamp(at)
        used += len(stamp) + bool(stamp)  # and the comma after it (see `_headed`)
        whole = line(left[0])
        room = max(DOOR, size - used - 60)
        more = " […] `labels` gives it whole." if by_count else f" […] `labels {left[0]['id']}` gives it whole."

        def cut(text: str, to: int) -> str:
            return text if len(text) <= to else text[: max(0, to - len(more))].rstrip() + more

        # the work labels marked after it, in the order of writing: a line older than the work it speaks of is
        # seen as one. A line that crosses whole is never cut for the note, which then takes only the room
        # left beside it, as many labels as fit and at the least the first with how many follow; a line cut
        # anyway gives the note's shortest form a little more of its tail, since `labels` gives it whole.
        since = [row["id"] for row in rows if row["kind"] == "work" and row["n"] > left[0]["n"]]
        notes = [f"\n\nMarked after this line: {store.some(since, most)}." for most in (12, 6, 3, 1)] if since else []
        notes = (
            [f"\n\nMarked after this line: {record.many(len(since), 'work label')}."] if since and by_count else notes
        )

        def door_at(room: int) -> str:
            if len(whole) <= room:
                return whole + next((x for x in notes if len(whole) + len(x) <= room), notes[-1] if notes else "")
            note = notes[-1] if notes else ""
            return cut(whole, room - len(note)) + note

        door_line = door_at(room)
        used += len(door_line) + 60
        if nesting:
            # The session's turns the line at the door sets beside the person's sentences (see `_ties`) are paid
            # from the line's own allowance: the most a line left at the door may be (store.LONGEST), or the room it
            # had, less the line as carried and the opening's words for them. They are reserved with it, before
            # the standing lines are fitted, so that the rest is made as for a line at the door of that length: a
            # tie that does not fit in what is left goes whole, the last first.
            allowance = max(0, min(store.LONGEST, room) - len(door_line) - len(BESIDE))
            found = tied_by(left[0])
            memo.setdefault("wanted", set()).update((t["said"], t["side"]) for t in found)
            fitted = _beside(found, list(dict.fromkeys(tie["said"] for tie in found)), allowance, lay)
            fitted = fitted if reserve is None else fitted[:reserve]  # those a frame laid before kept (see `_made`)
            ties = [tie for tie, _ in fitted]
            reserved_turns = len(ties)
            used += sum(len(text) + 1 for _, text in fitted) + len(BESIDE) if fitted else 0
    if nesting and not left:  # no line at the door: the turns a standing line sets have what such a line would have
        allowance = store.LONGEST - len(BESIDE)
    # What the session declined crosses, every family that stands, the newest first, each by the one line of what
    # stands, its sentence whole. It is fitted before everything else the frame carries: the rest is fitted here as
    # it would be without it, and once the frame is laid, what the families need gives way to them (see the end).
    # Laid out as before a family takes its line alone: the two messages of the person's it is quoted with in a
    # packed frame (see `_quotes`) are packed only where they fit, and a family whose quotes do not is laid out by
    # its line.
    for family in families:
        said = _quotes(db, family, flagged | apart)
        standing_row, again = family["standing"], _again(family)
        family.update(
            said=[each["id"] for each in said],
            entries={each["id"]: sentence(each) for each in said},
            line=line(standing_row) + again,
            packed=f"     ↳ {standing_row['id']} · refused: {store.clean(standing_row['text'])}{again}",
        )
    kept_refused = list(families)  # the families carried: all of them, unless they would pass MOST (see the end)
    refused_more = ""  # the sentence for those that would: the oldest
    standing = [row for row in tops if row["kind"] == "relation"]
    work = [row for row in tops if row["kind"] == "work"][::-1]  # the newest first

    def fit(candidates: list[dict], until: int, passing: bool = False) -> list[dict]:
        """The rows that fit, in their order, up to `until`: to the first that does not, or, `passing`, past each that
        does not, to every one after it that does."""
        nonlocal used
        kept = []
        for row in candidates:
            if used + len(line(row)) > until:
                if passing:
                    continue
                break
            kept.append(row)
            used += len(line(row)) + 1
        return kept

    # The standing lines cross whole while they fit at all; the work takes what is left of the
    # room, and is one reach away in any case. A frame that drops the newest standing line
    # drops the one a waking session has never held. Pass over each standing line too long.
    # The first pass over the work stops at the first that does not fit.
    kept_standing = fit(standing, int(size * STANDING), passing=True)
    # The latest messages after the line are quoted here, after the standing lines and before the work: the
    # person's first, then the answered dialog, then the session's, each where its words fit the room left. One
    # that does not fit stays named, and so does every one in a frame made again by count, which was too long as
    # it stood; but words no longer than what names them are given at any size.
    for rank in (2, 1, 0):  # the person's, the answered dialog, the session's
        for at_n, each in enumerate(latest):
            extra = len(_history(each, True)) - len(said_last[at_n])
            if each["rank"] == rank and (extra <= 0 or (not by_count and used + extra <= size)):
                used += extra
                said_last[at_n] = _history(each, True)
    kept_work = fit(work, int(size * WORK))

    # A few of the person's own words, for their tone: a sentence about someone is not their voice.
    # They are the ones the carried work rows and the line at the door rest on, the newest first.
    # None is quoted here because a standing row rests on it: that row is carried by its own sentence.
    # The one exception comes once the frame is laid (below, see `_standing`): where the session rested a
    # standing line carried here on both ends of a pair, the person's sentence and the session's turn,
    # it said by that what it told of it, and the sentence is quoted for it with the turn beneath, where
    # it fits; never for a line that is the person's, which speaks for them and is not the session's telling.
    # A message a standing row rests on that the line at the door, a carried work row or a carried
    # refusal (see `_quotes`) also rests on is quoted all the same, for that label's sake. And
    # not those of a label the frame does not carry, which would bring in what the frame left out.
    # And not a message noted as looking like it holds a key or a password (store.flagged): the
    # labels that rest on it are carried by their own sentences, and its words are not put on show.
    # And nothing under an id two messages share: it names no one message, and either could be quoted as theirs; nor
    # under one a struck message shared with one still held, which may be what the label was marked on.
    words: list[str] = []
    said_ids: list[str] = []
    seen = set(flagged) | apart
    for anchor in [anchor for row in left + kept_work for anchor in row["anchors"]]:
        found = db.execute("select id, text, voice, uuid from said where id = ?", (anchor,)).fetchall()
        said = found[0] if len({each["uuid"] for each in found}) == 1 and store.theirs(found[0]["voice"]) else None
        if said is None or said["id"] in seen:
            continue
        seen.add(said["id"])
        entry = sentence(said)
        if used + len(entry) > size:
            break
        words.append(entry)
        said_ids.append(said["id"])
        used += len(entry) + 1
    chosen = len(kept_work)  # the work rows the words were chosen by; those after them the top-up adds
    # What room is left goes to older work rows, the newest first: one that does not fit is passed over, and every
    # older one that does is carried, so that one long label does not keep the older ones out. Where every row fits,
    # nothing is passed over, and the frame is as it was.
    kept_work += fit(work[chosen:], size, passing=True)
    # The turns the standing lines carried here set (see `_standing`), the newest line first, each once by its key: no
    # room is reserved for them, and each is tried once the frame is laid (see the end), and kept only where it fits.
    standing_ties: list[dict] = []
    for label in _standing(rows, kept_standing) if nesting else []:
        for tie in tied_by(label):
            # a turn that holds a message given after the line is not set a second time beside a sentence
            there = after_ids & {each["id"] for each in tie["messages"]}
            known = any(all(tie[k] == each[k] for k in ("key", "said", "side")) for each in standing_ties)
            if not there and not known:
                said = db.execute("select id, text from said where id = ?", (tie["said"],)).fetchone()
                standing_ties.append({**tie, "entry": sentence(said)})  # the sentence, quoted where nothing else does
    tied: dict[str, str] = {}  # the sentences quoted for a standing line's turn alone, by id, in the order kept
    kept_ties: list[dict] = []  # the standing lines' turns kept in the frame
    if new and not (left or kept_standing or kept_work or theirs or families):
        db.close()
        return ""

    # Packed as one: each sentence of the person's the frame quotes, by its id, and right beneath it what the
    # session told of it: the line at the door, beneath each sentence it rests on, and the work rows carried here,
    # each written out once, beneath the last of the sentences it rests on in the order they are listed, with
    # nothing for it beneath the others: its brackets name them. Sentences that share a row and stand together read
    # as one group with the row beneath them. The work rows no sentence stands beside follow, as before. The lines
    # the packing adds are not counted in the room above: the packed frame is laid and measured instead (see the end).
    # What the session declined comes first: each family's quotes (see `_quotes`), the oldest first, and under the
    # last of them its one line; a sentence two families are quoted with stands once, their lines under it, the newer
    # family's first. A family not packed with its quotes is a line of the part of its own.
    def packed_for(packs: list[dict]) -> tuple[list[str], list[str], list[dict]]:
        under: dict[str, list[str]] = {}
        entries: dict[str, str] = {}
        for family in packs:
            for said_id in family["said"]:
                under.setdefault(said_id, [])
                entries[said_id] = family["entries"][said_id]
            under[family["said"][-1]].append(family["packed"])
        # each work row carried, by the last of the sentences listed that it rests on: the families' first, then the
        # rest in the order they were chosen
        last: dict[str, str] = {}
        order = [*under, *(each for each in said_ids if each not in under), *tied]
        for said_id in order:
            for row in kept_work:
                if said_id in row["anchors"]:
                    last[row["id"]] = said_id
        # The session's turns set beside the sentences, in the order they are listed, the line at the door's within
        # its allowance (see `_beside`) and then those of the standing lines kept (see `_turns`): both right beneath
        # their own sentence, the turn before it first, then the turn after it, and then the lines of what was told.
        # None stands above its sentence, where it would read as the sentence's before it.
        turns = _turns(_beside(ties, order, allowance, lay), kept_ties, order, lay)

        def telling(said_id: str) -> list[str]:
            lines = []
            for row in left + kept_work:
                if said_id not in row["anchors"]:
                    continue
                if row["kind"] == "next":
                    lines.append(f"     ↳ {row['id']}: the line at the door")
                elif last[row["id"]] == said_id:
                    lines.append("     ↳ " + line(row)[2:])
            return lines

        def beside(said_id: str, entry: str) -> list[str]:
            return [entry, *turns.get(said_id, [])]

        ahead = [
            each
            for said_id in under
            for each in [*beside(said_id, entries[said_id]), *under[said_id], *telling(said_id)]
        ]
        others = [
            each
            for said_id, entry in [*zip(said_ids, words), *tied.items()]
            if said_id not in under
            for each in [*beside(said_id, entry), *telling(said_id)]
        ]
        return ahead, others, [row for row in kept_work if row["id"] not in last]

    def laid(packs: list[dict] | None, beyond: str | None = None, refusals: bool = True) -> str:
        """The frame, packed with these families quoted (`packs`), or, with none (`None`), laid out as before; without
        `refusals`, as it would be laid with no family carried, to measure what the families take."""
        beyond = (refused_more if beyond is None else beyond) if refusals else ""
        packing = packs is not None
        ahead, others, rest = packed_for(packs) if packing else ([], [], kept_work)
        packed_keys = {family["standing"]["id"] for family in packs or []}
        nested = any(each.startswith(NESTED) for each in ahead + others)  # its opening then says so (see `opening`)
        parts = [opening(new, beside=True, refused=bool(families)) if nested else head] + ([told] if told else [])
        if left:
            beneath = "" if lone or not spoken else "\n\n" + trailing()
            parts.append(_headed(ANOTHER if another else arrival["door"], stamp) + "\n\n" + door_line + beneath)
        if lone and spoken:
            parts.append(trailing())
        if aside:
            parts.append(answered())
        if kept_standing:
            parts.append(arrival["standing"] + "\n\n" + "\n".join(map(line, kept_standing)))
        # The sentence of the refusals not carried follows the refusals: in their own part, where it is laid out,
        # and else right after those that are packed.
        carrying = kept_refused if refusals else []
        apart = [family["line"] for family in carrying if family["standing"]["id"] not in packed_keys]
        after = beyond if ahead and not apart else ""
        if packing:
            between = ["", after] + ([""] if others else []) if after else []
            parts.append(PACKED_HEAD + "\n\n" + "\n".join(ahead + between + others))
        if apart:
            parts.append(REFUSED_HEAD + "\n\n" + "\n".join(apart) + ("\n\n" + beyond if beyond else ""))
        elif beyond and not after:
            parts.append(beyond)
        shown = rest
        if shown:
            parts.append("## The work, newest first\n\n" + "\n".join(map(line, shown)))
        carried = {row["id"] for row in kept_standing}
        missing = [row for row in standing if row["id"] not in carried]
        if missing:  # said by name: these are the lines a session must not go without knowing it lacks
            some = len(missing) != 1
            ranges: list[list[str]] = []
            for row in missing:
                key = row["id"]
                if (
                    not ranges
                    or len(key) > 20
                    or len(ranges[-1][-1]) > 20
                    or int(key[1:]) != int(ranges[-1][-1][1:]) + 1
                ):
                    ranges.append([])
                ranges[-1].append(key)
            names = [", ".join(group) if len(group) < 3 else f"{group[0]} to {group[-1]}" for group in ranges]
            named = ": " + ", ".join(names) if not by_count else ""
            parts.append(
                f"{len(missing)} standing line{'s' if some else ''} did not fit and {'are' if some else 'is'} not "
                f"carried{named}; `labels` gives {'them' if some else 'it'}."
            )
        more = len(work) - len(kept_work)
        if more:
            label, them = ("label", "it") if more == 1 else ("labels", "them")
            parts.append(f"{more} more {label} about the work: `labels` lists {them}.")
        if weighed_in[0]:
            parts.append(weighed_in[0])
        if unheld:
            parts.append(unheld)
        if out_said:
            parts.append(out_said)
        if words and not packing:
            parts.append("## The person's own words, as they stand in the record\n\n" + "\n".join(words))

        parts.append(
            f"The store holds {record.many(held['his'], 'message')} of the person's and {held['session']} {closing}, "
            f"from {store.clean(held['from'])} to {store.clean(held['to'])}, and {held['labels']} "
            f"label{'' if held['labels'] == 1 else 's'}."
        )
        return "\n\n".join(parts) + "\n"

    db.close()
    made = ""
    if cutting:
        # Packed, it is held to the frame's size as the frame laid out as before is, and made to fit by laying it
        # again: while it is longer, one thing goes and it is laid once more, the older work rows the top-up added
        # first, the last added first, and then the sentences quoted, the last first. A sentence that goes takes
        # the lines beneath it along: a work row written there is written beneath the last of its sentences that is
        # left, and where none is, it is listed with the work again. The session's turns the line at the door sets
        # are the tail of that line, and give way after every sentence the line does not rest on, and before those
        # it rests on, the last first: so a turn can go where a line at the door as long would have lost a sentence
        # of its own instead. A sentence of the line's that goes takes its turn along. The families are not laid
        # yet: they are fitted first, and room is made for them below.
        door_rests = set(left[0]["anchors"]) if left else set()  # the sentences the line at the door rests on
        while said_ids and len(laid([], refusals=False)) > allowed:
            not_the_lines = [at for at, said_id in enumerate(said_ids) if said_id not in door_rests]
            if len(kept_work) > chosen:
                kept_work.pop()
            elif not_the_lines:
                del words[not_the_lines[-1]], said_ids[not_the_lines[-1]]
            elif ties:
                ties.pop()
            else:
                words.pop()
                said_ids.pop()

    def measured(refusals: bool = True) -> str:
        """The frame as it is laid now, every family it carries by its line in their own part."""
        return laid([] if cutting and said_ids else None, refusals=refusals)

    # Every family that stands crosses, by its sentence, whole. What it needs gives way to it, one thing at a time,
    # in this order: the work rows, the last added first, each taking along a sentence of the person's that no label
    # carried here rests on any more; the words of the latest messages after the line, the session's first, then the
    # answered dialog's, then the person's, each then named as where it did not fit; the standing lines, the newest
    # first; the turns the line at the door sets, the last first, which are the tail of that line; the sentences
    # quoted, the last first, each taking its turn along; and the line at the door, down to its least (DOOR). The
    # opening can still give way (see `brief`). Only the families that stand may take the frame past its size.
    bound = max(allowed, len(measured(False))) if kept_refused else allowed
    while kept_refused:
        over = len(measured()) - bound
        if over <= 0:
            break
        longer = [n for n, each in enumerate(latest) if len(said_last[n]) > len(_history(each, False))]
        if kept_work:
            kept_work.pop()
            chosen = min(chosen, len(kept_work))
            resting = {anchor for row in left + kept_work for anchor in row["anchors"]}
            kept = [at for at, said_id in enumerate(said_ids) if said_id in resting]
            words[:], said_ids[:] = [words[at] for at in kept], [said_ids[at] for at in kept]
        elif longer:
            going = sorted(longer, key=lambda n: latest[n]["rank"])[0]
            said_last[going] = _history(latest[going], False)
        elif kept_standing:
            kept_standing.pop()
        elif ties:
            ties.pop()
        elif said_ids:
            words.pop()
            said_ids.pop()
        elif door_at is None or len(door_at(DOOR)) >= len(door_line):
            break  # no line at the door, or one at its least: nothing is left to give way
        else:
            shorter = door_at(max(DOOR, len(door_line) - over))
            door_line = shorter if len(shorter) < len(door_line) else door_at(DOOR)
    # Only where the families would take the frame past MOST, the most a hook can carry, do the oldest go to the
    # sentence that counts them: by their keys, or by how many they are where the keys do not fit; and where even
    # that does not fit, it is not said, and `look` and `labels` still give them.
    while kept_refused and len(measured()) > MOST:
        kept_refused.pop()
        refused_more = _beyond(families[len(kept_refused) :], False)
        if len(measured()) > MOST:
            refused_more = _beyond(families[len(kept_refused) :], True)
    refused_more = "" if len(measured()) > MOST else refused_more
    if cutting:
        packs: list[dict] = []
        for family in kept_refused:  # the newest first, each packed with its quotes where the frame still fits
            if family["said"] and len(laid(packs + [family])) <= allowed:
                packs.append(family)
        # Then the turns the standing lines set (see `_standing`), the newest line first, each tried on the frame as it
        # is laid: its sentence quoted for it where nothing else quotes it, and its turn beneath. It is kept only where
        # the turns and the sentences quoted for them alone stay within the session's allowance, and the frame within
        # its size once the rows the top-up added give way, the last added first. Else it goes whole and those rows
        # come back, so the frame is as it was without it: no work row the words were chosen by, no standing line, no
        # other sentence of the person's and no turn the line at the door sets gives way to it.
        for tie in standing_ties:
            memo.setdefault("wanted", set()).add((tie["said"], tie["side"]))
            alone = tie["said"] not in {*said_ids, *tied, *(each for family in packs for each in family["said"])}
            if alone:
                tied[tie["said"]] = tie["entry"]
            kept_ties.append(tie)
            gave: list[dict] = []
            tried = laid(packs)
            took = sum(len(each) + 1 for each in tried.split("\n") if each.startswith(NESTED))
            took += sum(len(entry) + 1 for entry in tied.values())
            while took <= allowance and len(tried) > allowed and len(kept_work) > chosen:
                gave.append(kept_work.pop())
                tried = laid(packs)
            if took > allowance or len(tried) > allowed:
                kept_ties.pop()
                if alone:
                    del tied[tie["said"]]
                kept_work += gave[::-1]
        made = laid(packs) if packs or said_ids or tied else ""
    made = made or laid(None)  # as before: for no session named, a new one, or a cut's frame with no sentence left
    # Of the turns the line at the door sets, the ones the frame keeps, once the families are fitted: beside a sentence
    # it still quotes, within their allowance. Any it lets go, or never sets since its sentence is not quoted, have
    # their room given back (see `_made`), and none is tried again.
    kept_turns = len(_beside(ties, list(said_ids), allowance, lay))
    if weighs and len(made) + len(weighs) + 2 <= allowed:
        # The sentence of the weighed and unmarked, fitted last: the frame is laid once more with it, the same in
        # all else, only where the whole sentence fits in the room left. Where it does not, it is not said, and
        # nothing the frame carries is taken out again to make room for it. So it shows less often than when room
        # was kept for it, and how often depends on the home: in the full home of tests/test_unmarked.py it shows
        # at 247 of the 285 sizes tried, where it showed at 280. Where it does not show, the latest words after the
        # line and the labels a session is told to mark carry what it named.
        weighed_in[0] = weighs
        made = (laid(packs) if packs or said_ids or tied else "") or laid(None)
    shown = [each for each in made.split("\n") if each.startswith(NESTED)]
    if nesting and not shown:
        # A frame that sets no turn of the session's beside a sentence is the one made with none, byte for byte:
        # what was reserved for turns that are not there goes back to what it was taken from.
        return _composed(
            folder, allowed, new, model, by_count, session, with_unmarked, False, account, named, None, memo
        )
    if labelled and labelled not in made.split("\n"):
        # The person's latest message was left to a label, and the frame made does not quote it beside one: only a
        # standing line rests on it, or its label is not carried, or its sentence gave way. It is made again with
        # that message given after the line, as one no label rests on: once, since a frame made so leaves it to no
        # label. The frames made again above, without the unmarked and with no turn, begin without it, so that each
        # is the frame its own making gives, and they come here in their turn.
        return _composed(
            folder, allowed, new, model, by_count, session, with_unmarked, nesting, account, named, reserve, memo, True
        )
    if account is not None:
        alone = [entry for entry in tied.values() if entry in made.split("\n")]  # the sentences quoted for turns alone
        quoted_ids = [each.split("`")[1] for each in made.split("\n") if each.startswith("- `")]
        placed = [tie for tie, _ in _beside(ties, quoted_ids, allowance, lay)] + kept_ties
        account.update(
            placed={(tie["said"], tie["side"]) for tie in placed},
            unanswered=uuid,
            note=note,
            nested=sum(len(each) + 1 for each in shown + alone) + (len(BESIDE) if shown else 0),
            refused=[family["standing"]["id"] for family in kept_refused],
            standing=[row["id"] for row in kept_standing],
            work=[row["id"] for row in kept_work],
            said=quoted_ids,  # the sentences quoted
            named=min(len(others), named) if told else 0,
            reserved=reserved_turns,
            kept=kept_turns,
        )
    return made
