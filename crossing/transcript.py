"""Read a Claude Code session transcript: who said what, and where the cuts are.

Every counting rule about what a row is lives in this file. Where a row is not what
these rules know, it is skipped, never guessed at. Nothing here keeps or prints text
on its own account; callers decide what leaves.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

# Text the harness puts into a user row that the person did not type.
# How this plugin opens the hand-over it carries across a cut (hooks/crossings.ts). The engine
# files that as a plain user row with no mark on it, so it is known here by its opening. A note
# carried before the plugin said its name as Crossings opens with the older words, and transcripts
# that hold one are read as they always were.
CARRIED = "A note from the Crossings plugin"
CARRIED_BEFORE = "A note from the Crossing plugin"
HARNESS_OPENINGS = ("[SYSTEM NOTIFICATION", "Another Claude session", "Caveat:", CARRIED, CARRIED_BEFORE)
# A block the harness puts into the person's turn: `<name ...>...</name>`, its name of lower-case letters,
# digits and hyphens, and one of the names the harness is known to write (HARNESS_NAMES). A text of the
# turn made of such blocks alone, and white space, is the harness's (see `harness`); any other is the
# person's words, a block of any other name among them (`<div>`, `<mytag>`), which a person types too.
OPENED = re.compile(r"<([a-z0-9-]+)(?:\s[^<>]*)?>")
HARNESS_NAMES = frozenset(
    {
        "system-reminder",
        "command-name",
        "command-message",
        "command-args",
        "command-contents",
        "local-command-stdout",
        "local-command-stderr",
        "local-command-caveat",
        "bash-input",
        "bash-stdout",
        "bash-stderr",
        "user-prompt-submit-hook",
        "user-memory-input",
        "task-notification",
        "teammate-message",
        "persisted-output",
        "new-diagnostics",
    }
)
# How the harness wraps a prompt another plugin submitted between turns, in the person's turn: it opens
# so, and its last paragraph begins with the harness's own sentence. It is no one's words here; knowing
# it rests on the harness's wording.
PLUGIN_SENT = re.compile(r"The [^\n]+? plugin sent a message:")
PLUGIN_SURFACED = "This is how Claude Code surfaces a prompt a plugin submits between turns"
# What the person pasted into a message. The harness wraps it in a pair of tags that carry one id, and a
# paste runs on to the closing tag of its own id: a pasted text that holds the tags itself (a pasted
# session's log, a program's source) is one paste whole. Where no closing tag of its id follows, or the
# opening tag carries none, a paste ends at the first closing tag, as it always did.
PASTE = re.compile(
    r'<pasted_content\s+id="(?P<id>[^"]*)"\s*>(?P<own>.*?)</pasted_content\s+id="(?P=id)"\s*>'
    r'|<pasted_content(?:\s+id="[^"]*")?\s*>(?P<first>.*?)</pasted_content(?:\s+id="[^"]*")?\s*>',
    re.S,
)


def harness(text: str) -> bool:
    """Whether a text of the person's turn is the harness's: one whole block of the form
    `<name ...>...</name>` whose name is one the harness writes (OPENED, HARNESS_NAMES), or several,
    with white space alone around and between them. Each block ends at the first closing of its own
    name. A text of any other shape (`<3`, a tag the person writes about, a sentence after a block, a
    block of a name the harness is not known to write) is the person's."""
    at, blocks = 0, 0
    while True:
        while at < len(text) and text[at].isspace():
            at += 1
        if at == len(text):
            return blocks > 0
        opened = OPENED.match(text, at)
        if opened and opened.group(1) not in HARNESS_NAMES:
            return False
        closing = f"</{opened.group(1)}>" if opened else ""
        end = text.find(closing, opened.end()) if opened else -1
        if end < 0:
            return False
        at, blocks = end + len(closing), blocks + 1


def submitted(text: str) -> bool:
    """Whether a text of the person's turn is a prompt another plugin submitted between turns, as the
    harness wraps one: it opens "The <name> plugin sent a message:" (PLUGIN_SENT), and its last
    paragraph begins with the harness's sentence that says so (PLUGIN_SURFACED). Both are asked."""
    text = text.strip()
    return bool(PLUGIN_SENT.match(text)) and text.rsplit("\n\n", 1)[-1].lstrip().startswith(PLUGIN_SURFACED)


# A surrogate standing alone: half of a character the harness cut in two, written as an escape of its own,
# which the parser takes as it is. It is no text, and no file can be written with it as text: wherever words
# are taken from a row, it is read as the mark for a character that cannot be told.
LONE = re.compile("[\ud800-\udfff]")


def told(text: str) -> str:
    """A text as words are taken from a row: a surrogate standing alone read as the mark for a character that
    cannot be told (LONE). Two that make one character are one character already, as the parser gives them."""
    return LONE.sub("\ufffd", text)


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", told(text or "")).strip()


def unpasted(text: str) -> tuple[str, list[str]]:
    """A message as the person typed it, and what they pasted into it.

    A paste is someone else's words that the person handed over. In the typed text each one
    leaves a note of its size where it stood."""
    pastes: list[str] = []

    def noted(found: re.Match) -> str:
        pastes.append((found.group("own") if found.group("id") is not None else found.group("first")).strip())
        return f"[pasted: {len(pastes[-1])} characters]"

    return PASTE.sub(noted, text or ""), pastes


def session_id(path: Path) -> str:
    """The session a transcript is of, as the archive names one: the first eight characters of its file's name."""
    return path.stem[:8]


def known(path: Path, beside: Path | None, own: Callable[[], Path]) -> bool:
    """Whether a path a home's marker names is a transcript this harness wrote: a `.jsonl` file in the folder of
    the transcript of the session that starts (`beside`), or in a folder of the account's projects, under the
    person's own folder (`own`, asked only where it is needed). Joined folders can have separate transcript
    directories under the account. Another harness's reader answers with its own folders."""
    parent = path.parent
    projects = parent.parent
    return path.name == path.stem + ".jsonl" and (
        (beside is not None and parent == beside)
        or (
            projects.parts[-2:] == (".claude", "projects")
            and projects == own() / ".claude" / "projects"
            and parent.resolve() == parent
        )
    )


def rows(path: Path) -> Iterator[tuple[int, dict]]:
    with open(path, encoding="utf-8", errors="replace") as handle:
        for number, line in enumerate(handle, 1):
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):  # no row, or one nested past what the parser follows
                continue
            if isinstance(row, dict):
                yield number, row


def appended(path: Path, start: int = 0) -> Iterator[tuple[int, dict | None]]:
    """The complete lines of a transcript from the byte `start` on, each as the byte just after
    it and its row: None for a line that is not a row. A last line with no newline yet is being
    written, and is not given: it is read whole the next time. `rows` reads the same lines from
    the first; this one is for a reader that keeps how far it read (see store.archive)."""
    with open(path, "rb") as handle:
        handle.seek(start)
        at = start
        for line in handle:
            if not line.endswith(b"\n"):
                return
            at += len(line)
            try:
                row = json.loads(line.decode("utf-8", errors="replace"))
            except (ValueError, RecursionError):  # as `rows` passes it over
                row = None
            yield at, row if isinstance(row, dict) else None


def _message(row: dict) -> dict:
    """A row's `message`, where it is an object; else none: a row of a shape these rules do not
    know is passed over, never guessed at, and never an error."""
    found = row.get("message")
    return found if isinstance(found, dict) else {}


def _blocks(row: dict) -> list[dict]:
    """A row's blocks: its content as one text, or the objects of its list. A text block whose text
    is no string is none."""
    content = _message(row).get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, dict) and (b.get("type") != "text" or isinstance(b.get("text"), str))]


_BETWEEN = object()  # where `_flat` puts a space between two values of one list or object


def _flat(value) -> str:
    """A value's strings and other scalars in their order, a space between the values of each list or object:
    what a tool's result is measured by. It is walked by hand rather than by recursion, so that a result nested
    however deep is measured as any other."""
    out: list[str] = []
    todo = [value]
    while todo:
        item = todo.pop()
        if item is _BETWEEN:
            out.append(" ")
        elif isinstance(item, str):
            out.append(item)
        elif isinstance(item, (list, dict)):
            values = list(item.values()) if isinstance(item, dict) else item
            for n, each in enumerate(reversed(values)):  # the first is taken first
                todo += [_BETWEEN, each] if n else [each]
        elif item is not None:
            out.append(str(item))
    return "".join(out)


def ident(row: dict) -> str:
    """The short form of a row's own id. A fork or a resume writes a new file in which a
    message sits on another line and keeps this id, so an anchor names the id."""
    return str(row.get("uuid") or "")[:8]


def sidechain(row: dict) -> bool:
    """Whether the harness marks a row as a subagent's own (`isSidechain`)."""
    return row.get("isSidechain") is True


def is_summary(row: dict) -> bool:
    return bool(row.get("isCompactSummary"))


def is_boundary(row: dict) -> bool:
    return row.get("type") == "system" and row.get("subtype") == "compact_boundary"


INTERRUPTIONS = ("[Request interrupted by user]", "[Request interrupted by user for tool use]")


def interrupted(row: dict) -> bool:
    blocks = _blocks(row)
    return (
        row.get("type") == "user"
        and row.get("toolUseResult") is None
        and len(blocks) == 1
        and blocks[0].get("type") == "text"
        and blocks[0]["text"].strip() in INTERRUPTIONS
    )


def person(row: dict, whole: bool = False) -> list[str]:
    """What the person wrote in this row: typed at the prompt, or sent while a turn ran.

    With `whole`, each text is given as it was sent, pastes included, for an archive; otherwise
    white space is folded and what was pasted is left out, for counting: a paste is not the
    person's words. A row a subagent's conversation holds (`isSidechain`) is no one's here: its
    prompt was written by the session, not the person."""
    if sidechain(row):
        return []
    if row.get("type") == "attachment":
        held = row.get("attachment") if isinstance(row.get("attachment"), dict) else {}
        origin = held.get("origin") if isinstance(held.get("origin"), dict) else {}
        human = origin.get("kind") == "human" or held.get("humanTurn") is True
        prompt = held.get("prompt") if isinstance(held.get("prompt"), str) else ""
        kept = _typed(prompt, whole) if held.get("type") == "queued_command" and human else ""
        return [kept] if kept else []
    # A tool's result, of whatever shape the harness gives it, is no one's words.
    if (
        row.get("type") != "user"
        or row.get("toolUseResult") is not None
        or row.get("isMeta")
        or is_summary(row)
        or interrupted(row)
    ):
        return []
    said = []
    for block in _blocks(row):
        kept = _typed(block.get("text", ""), whole) if block.get("type") == "text" else ""
        said += [kept] if kept else []
    return said


def _typed(sent: str, whole: bool) -> str:
    """One text of the person's turn, typed at the prompt or sent while a turn ran, as `person` gives it; or
    nothing where it is the harness's, or another plugin's. With `whole`, as it was sent, pastes included, and a
    text that is only a paste is still kept; otherwise folded, and what was pasted left out."""
    sent = told(sent)
    typed = norm(PASTE.sub(" ", sent))
    if typed.startswith(HARNESS_OPENINGS) or harness(PASTE.sub(" ", sent)) or submitted(sent):
        return ""
    if whole:
        return sent.strip() if typed or PASTE.search(sent) else ""
    return typed


SYNTHETIC = "<synthetic>"  # the model a row names where the harness wrote it in the session's place


def synthetic(row: dict) -> bool:
    """Whether the harness wrote this row in the session's place (its model is SYNTHETIC), as when it
    says the person is not logged in: nobody's words."""
    return _message(row).get("model") == SYNTHETIC


def passed(row: dict) -> str:
    """Only these harness shapes leave a count. Never take a name or the block's words."""
    if sidechain(row):
        return ""
    if (row.get("type") == "assistant" and synthetic(row)) or interrupted(row):
        return "notice"
    if row.get("type") == "user" and row.get("isMeta") is True and row.get("toolUseResult") is None:
        for block in _blocks(row):
            if block.get("type") == "text" and re.search(r"<cross-session-message(?=[\s>])", block["text"]):
                return "message"
    return ""


def session(row: dict, whole: bool = False) -> list[str]:
    """What the session said to the person in this row (its prose, not its tool calls). A subagent's
    row (`isSidechain`) is said to the session that started it, and not to the person; a row the
    harness wrote in the session's place (`synthetic`) is said by no one."""
    if row.get("type") != "assistant" or sidechain(row) or synthetic(row):
        return []
    texts = [told(b.get("text", "")) for b in _blocks(row) if b.get("type") == "text"]
    return [t.strip() if whole else norm(t) for t in texts if norm(t)]


DIALOG = "AskUserQuestion"  # the harness's question dialog: the one tool whose call and result are read for words


def asking(row: dict) -> dict[str, list[str]]:
    """The question dialogs the session calls in this row: each call by its id, with the questions it asks, in
    their order and as the call words them. A subagent's row calls none here, nor does one the harness wrote in the
    session's place. A call of any other tool is none, and so is one that asks nothing.

    Only the session's own call of that one tool is a question dialog here. A plugin's own picker is no call of it:
    what the person approves there reaches the session as a prompt that plugin submits between turns (`submitted`),
    a text on the person's side that bears no tool's result. `person` leaves such a prompt out and `answered_like`
    does not know it, so an approval given in another plugin's picker is kept neither as a message nor as an
    answered dialog, as before."""
    if row.get("type") != "assistant" or sidechain(row) or synthetic(row):
        return {}
    calls = {}
    for block in _blocks(row):
        asked = block.get("input") if block.get("type") == "tool_use" and block.get("name") == DIALOG else None
        listed = asked.get("questions") if isinstance(asked, dict) else None
        questions = [
            each["question"]
            for each in (listed if isinstance(listed, list) else [])
            if isinstance(each, dict) and isinstance(each.get("question"), str) and each["question"].strip()
        ]
        if questions and isinstance(block.get("id"), str):
            calls[block["id"]] = list(dict.fromkeys(questions))
    return calls


def answered_like(row: dict) -> bool:
    """Whether a row has the shape of a question dialog's result: a tool's result on the person's side that holds
    the questions asked and answers by question. The shape names no tool: `answered` asks which call it answers.
    A dialog the person dismissed has a result of another shape, and a subagent's row is none."""
    result = row.get("toolUseResult")
    return (
        row.get("type") == "user"
        and not sidechain(row)
        and isinstance(result, dict)
        and isinstance(result.get("answers"), dict)
        and isinstance(result.get("questions"), list)
    )


def _called(row: dict, calls: dict[str, list[str]]) -> list[str] | None:
    """The questions of the call among `calls` that this row's result answers, or None where it answers none."""
    for block in _blocks(row):
        called = block.get("tool_use_id") if block.get("type") == "tool_result" and not block.get("is_error") else None
        if isinstance(called, str) and called in calls:
            return calls[called]
    return None


def unpaired(row: dict, calls: dict[str, list[str]]) -> bool:
    """Whether a row has the shape of a dialog's result and answers no call among `calls` (see `asking`): its call
    stands earlier in the transcript than the reading began, or it is no question dialog's result."""
    return answered_like(row) and _called(row, calls) is None


def answering(row: dict, calls: dict[str, list[str]]) -> bool:
    """Whether a row is the result of a question dialog's own call among `calls` (see `asking`), whatever it holds:
    a result of the same shape that answers no such call is another tool's, and none of the dialog's."""
    return answered_like(row) and _called(row, calls) is not None


def answered(row: dict, calls: dict[str, list[str]]) -> dict | None:
    """The answered dialog this row holds, or None. It is the one exception to what a tool's result is: the
    question dialog's, read for the person's own answer, and no other tool's call or result is read for words.

    Given are the questions a call among `calls` asked (see `asking`), in its order and its own words, each with
    the answer the person gave it, picked or typed, as the harness wrote it (several picks are one text), and with
    the note typed beside it where there is one (`asked`); and what the person typed in place of any answer
    (`response`). An answer to a question that call did not ask is not taken. The options that were not picked, and
    what the dialog showed beside them, are not read at all.

    Where a response is typed, every question the call asked stands in `asked`, each that got no answer of its
    own with none: what was typed is read against what was asked, and is given to no one question, since it was
    typed to the dialog as a whole. With no response, a question that got no answer is not given: it is the
    session's call alone, and nothing of the person's.

    None where the row answers no call among them, where a question went unanswered and nothing was typed, and
    where the dialog resolved while the person was away (`afkTimeoutMs`): no person answered it.

    Each shape this takes or passes over is proven on made-up rows alone, a test each in tests/test_dialog.py:
    several questions, several picks, a typed answer, a note beside an answer, what was typed in place of one, a
    dialog dismissed, one left unanswered, one resolved while the person was away, a call with no result, a result
    that fits no call, another tool's result of the same shape, and a subagent's rows. No real transcript is read
    for it."""
    questions = _called(row, calls) if answered_like(row) else None
    if questions is None or row["toolUseResult"].get("afkTimeoutMs") is not None:
        return None
    answers, notes = row["toolUseResult"]["answers"], row["toolUseResult"].get("annotations")
    typed = row["toolUseResult"].get("response")
    response = told(typed).strip() if isinstance(typed, str) else ""
    asked = []
    for question in questions:
        entry = {"question": told(question).strip()}
        answer = answers.get(question)
        if isinstance(answer, str) and answer.strip():
            entry["answer"] = told(answer).strip()
            beside = notes.get(question) if isinstance(notes, dict) else None
            note = beside.get("notes") if isinstance(beside, dict) else None
            if isinstance(note, str) and note.strip():
                entry["note"] = told(note).strip()
        if "answer" in entry or response:  # with no answer of its own, only as what a response was typed to
            asked.append(entry)
    if not (response or asked):
        return None  # nothing picked and nothing typed
    return {"asked": asked, "response": response} if response else {"asked": asked}


def model(row: dict) -> str:
    """The model a row of the session's own voice names, or nothing. A row of the person's names
    none, and a row the harness wrote in the session's place names `<synthetic>`, which is no model.
    A name is taken only where it passes the check a hook's model passes (layer.named): one with a
    space or a line break in it would be two words, or two lines, of the files that keep it."""
    from crossing.layer import named  # here: layer reads the store, which reads this file

    if row.get("type") != "assistant":
        return ""
    return named(_message(row).get("model"))


def tool_traffic(row: dict) -> tuple[int, int]:
    """Characters of tool calls and of tool results in this row."""
    calls = results = 0
    for block in _blocks(row):
        if block.get("type") == "tool_use":
            calls += len(json.dumps(block.get("input")))
        elif block.get("type") == "tool_result":
            results += len(_flat(block.get("content")))
    return calls, results


@dataclass
class Cut:
    line: int  # the boundary's line, or the last line when it is not written yet
    summary_line: int | None  # the line of the summary that follows it
    summary: str
    meta: dict  # the harness's own figures for the cut, when it gives them


# The harness's figures for a cut that are read, each with the kind of value it must be: a figure of
# any other shape is none, and the cut is still the cut, with no such figure.
FIGURES = {"trigger": (str,), "preTokens": (int, float), "postTokens": (int, float), "durationMs": (int, float)}


def figures(meta) -> dict:
    """Of a boundary's `compactMetadata`, the figures of FIGURES whose value has its kind (a number
    is never a truth value); nothing where it is no object."""
    if not isinstance(meta, dict):
        return {}
    return {name: meta[name] for name, kinds in FIGURES.items() if type(meta.get(name)) in kinds}


def cuts(path: Path) -> list[Cut]:
    found: list[Cut] = []
    for number, row in rows(path):
        if is_boundary(row):
            found.append(Cut(number, None, "", figures(row.get("compactMetadata"))))
        elif is_summary(row) and found and found[-1].summary_line is None:
            found[-1].summary_line = number
            found[-1].summary = norm(" ".join(b.get("text", "") for b in _blocks(row) if b.get("type") == "text"))
    return found


def last_written(path: Path) -> tuple[int, int, Cut]:
    """The last cut the transcript holds: its ordinal in the session, the line its span
    starts after, and the cut."""
    known = cuts(path)
    if not known:
        raise LookupError("the transcript holds no cut")
    start = (known[-2].summary_line or known[-2].line) if len(known) > 1 else 0
    return len(known), start, known[-1]


def _spoken_after(path: Path, line: int) -> bool:
    """Whether a row after this line of the transcript holds words of either voice."""
    return any(number > line and (person(row) or session(row)) for number, row in rows(path))


def locate(path: Path, summary: str | None = None) -> tuple[int, int, Cut]:
    """The cut a hook is being called about: its ordinal, the line its span starts after,
    and the cut.

    The harness calls SessionStart and then PostCompact before it writes the boundary, so at
    both moments the transcript does not hold the cut yet and the span runs to the end of the
    file. When a summary is handed over and the transcript already holds a cut with that
    summary, and nothing of either voice was said after that cut's summary, that cut is the one:
    the hook is being called again about it. A summary is a later cut's where something was said
    since, though it retell the one before word for word: that is the case the retelling line is
    for, and the later cut is a cut of its own, with the next ordinal.
    """
    known = cuts(path)
    wanted = norm(summary or "")
    if wanted:
        for index in range(len(known) - 1, -1, -1):
            if known[index].summary and known[index].summary[:400] == wanted[:400]:
                if _spoken_after(path, known[index].summary_line or known[index].line):
                    break  # said since that cut: this summary is a new cut's
                start = (known[index - 1].summary_line or known[index - 1].line) if index else 0
                return index + 1, start, known[index]
    with open(path, "rb") as handle:  # every line, also one that is not a row
        last = sum(1 for _ in handle)
    start = (known[-1].summary_line or known[-1].line) if known else 0
    return len(known) + 1, start, Cut(last + 1, None, wanted, {})
