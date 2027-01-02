#!/usr/bin/env python3
"""The door as a server: the same handles over MCP's stdio, for any harness that can be given one.

  python3 -I crossing/serve.py

A session calls the door's handles as tools and never sees a file's path or a shell command:
what was said is to be reached through the door because that is the easiest way, and nothing
here points a hand at the file system. The server answers from the home of the project it was
started for (`CLAUDE_PROJECT_DIR`, else the directory it runs in), or from the folder
`CROSSING_HOME` names, as a harness without projects would set it. Where that project has no
home the person switched on, Crossings was never switched on there: every handle says so in
one sentence and makes nothing, and so does every handle asked of the home on this computer
(`home: ours`): it is offered only to a project where Crossings is switched on and on. Where a
setting of the plugin's names a place inside the project, a handle says that in one sentence
and nothing is followed. Where a file of the home is a link, a handle says that in one
sentence, and nothing is written. Switching Crossings on is the person's to do, and no handle
here does it. A session no person sits in (see record.attended) is answered in one sentence by
every handle, and nothing is read for it.

A server is not told which session is calling, so it never reads a transcript. Keeping the
archive up to date is a hook's work (crossing/hook.py, before each call of these tools); a
harness without hooks has the labels and the lines left at the door, and no archive. Nor is it
told which model calls: the hook before a call of `mark` hands that over in the home, by the
call's digest, and the server takes it (crossing/layer.py). Where none was handed over, the
model is not known, and nothing is layered. So `crossing` gives the frame of the project's
home as the door's `frame` makes it for the session that spoke last there, which in the
ordinary case is the one calling, with that session's model as its hooks and its words tell it.

The protocol is spoken by hand, one JSON object a line. Standard library only. No model is
called.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crossing import door, layer, record, store  # noqa: E402

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")  # the newest first; a client is answered in its own if known
# The lengths what a session is told is held to, in characters. The harness cuts a server's instructions at 4,096
# and tells the model nothing of it, and a long listing crowds a session's context before it has said a word. Each
# is held far below that, so that a sentence added is weighed first: it fits, or another gives way for it. The
# tests hold every one of them (tests/test_serve.py), so a sentence that does not fit fails there and not in a
# session.
INSTRUCTED = 1600  # the instructions, in either form: started by the plugin, or given alone to another harness
LISTED = 5900  # the tools' listing, whole, as the server gives it
DESCRIBED = 260  # one tool's description
DESCRIBED_FOR = 400  # the description of `mark` and of `leave`, which also say what a label is for (store.FOR)
# What a session is told of the door when it starts, with or without a frame. It names the
# handles that exist and no other, and it says what happens by itself and what does not:
# nothing else tells a session that the archive keeps itself and that labels do not.
# What to mark and when to leave a line are said in sentences of their own, a thought each: a decision or a checked
# result as it happens, and a line when the next step changes or the work ends, since a cut can come unannounced.
# "As the work goes" said neither what nor when.
# That a session never saves what is said is no longer said here: "kept by itself" holds it, and the welcome note
# (hook.welcome) still says it in those words, once, to a session that meets Crossings for the first time.
# Who the line is for is no longer said here either: the description of `leave`, below, says it where the line is
# left ("for the session after the next cut"), and the sentence after this one says why it cannot wait.
KEPT = (
    "What is said is kept by itself, up to each call. You write the labels. `mark` decisions and checked results "
    "as they happen. `leave` a line when the next step changes or the work ends. A cut can come unannounced. "
    "Lines can be stacked into fewer: `mark` a label that rests on "
    "them, and the frame then carries the one. Something you declined can be marked too, as a label of the kind "
    "refused that rests on the message that asked for it: the next session is given the request and your reason. "
    "It may judge the refusal again, with another refused label that rests on the refusal's id. Each rests also "
    "on the message where its reason was said. A label of the kind silenced, resting on a refusal's id and on "
    "such a message, puts the refusal to rest: it is carried no more and stays in the record. "
    "The person is shown the beginning of a line you leave, and of a label about the two of you or one that "
    "speaks for them, as you write it. "
)
BARE = (
    "Nothing is archived here by itself: this harness has no hook that feeds the store, so it holds what was "
    "archived elsewhere. `mark` writes a label and `leave` a line for the session that comes next. "
)


def instructions() -> str:
    """The plugin's hooks are what feed the archive. Started by the plugin, the server can say
    so; given alone to another harness, it must not."""
    return (
        "The door to what you and the person said in this project, kept word for word under ids, with the labels "
        "that rest on it. "
        + (KEPT if os.environ.get("CLAUDE_PLUGIN_ROOT") else BARE)
        + "After a cut, reach here for what your context no longer holds: `look` shows the room and needs no word; "
        "`labels`, `find` and `thread` go on from there; `crossing`: the frame the next session would be given if "
        "the cut came now. Reach when the conversation calls for it, never to show "
        # An id names a message to the door's tools. To the person it says nothing: they are told what was said.
        "that something is held. Use message ids only with these tools: to the person, say what was said. "
        "What the person told you in confidence is left alone until they bring it up; "
        "where you cannot tell whether something was said in confidence, treat it as if it was."
    )


HOME = {
    "type": "string",
    "enum": ["here", "ours"],
    "description": "This project's store (default), or the one outside any project.",
}
IDS = {"type": "array", "items": {"type": "string"}}


def tool(name: str, description: str, required: tuple = (), **properties) -> dict:
    return {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": {**properties, "home": HOME}, "required": list(required)},
        # eight small handles, to be in front of a session and not searched for
        "_meta": {"anthropic/alwaysLoad": True},
    }


TOOLS = [
    tool(
        "look",
        "The room, with no word needed: the days, the kinds of label, the newest labels about the work, and "
        "the line left at the door. Start here after a cut.",
    ),
    tool(
        "labels",
        "By kind or day, newest first. By id, whole in the order asked, each stack with all the "
        "lines beneath it. With nothing named, the labels about the work.",
        ids={**IDS, "description": "Label ids to give whole, as R3 or W12."},
        kind={
            "type": "string",
            "enum": ["relation", "work", "next", "refused"],
            "description": "Only that kind: relation (standing, about the two of you), work, next "
            "(lines left at the door), or refused.",
        },
        day={"type": "string", "description": "Only those of one day, as 2026-11-11."},
    ),
    tool(
        "find",
        'Find messages and labels by word, stem, `word*` or "a phrase". A miss names the nearest words.',
        ("words",),
        around={"type": "integer", "description": "Messages each way (default 0, at most 5)."},
        words={"type": "string", "description": "All the words, else any word."},
        voice={
            "type": "string",
            "enum": [store.THEIR, store.OWN],  # the person's side as it is offered; `his` is still taken (see `asked`)
            "description": "Only the person's messages, or only the session's.",
        },
    ),
    tool(
        "thread",
        "A message in its place, by its id: what stood before and after it, and the labels resting there. With a "
        "role, its place is a pair: a turn with the other voice's answer beneath it.",
        ("id",),
        id={"type": "string", "description": "The id of a message, as find gives it."},
        around={
            "type": "integer",
            "description": "How many messages before and after to show (default 2, at most 50).",
        },
        role={
            "type": "string",
            "enum": list(door.ROLES),  # named from the session's side, which calls: me, the session; them, the person
            "description": "`pair:them`: the pair headed by the person's turn; `pair:me`: by the session's. The one "
            "the message heads, or the one it answers.",
        },
    ),
    tool(
        "mark",
        "Write a label: a sentence or two about a stretch of the record, resting on the ids of messages. An id "
        "the archive does not hold is refused. The ids may also be labels of the same kind, which stacks "
        "them beneath this one. " + store.FOR,
        ("sentence", "anchors"),
        sentence={
            "type": "string",
            "description": "The label: short, a sentence or two. A long one may not fit in a frame.",
        },
        anchors={**IDS, "description": "The ids it rests on: messages, or labels."},
        kind={
            "type": "string",
            "enum": ["relation", "work", "refused", "silenced"],
            "description": "relation (the two of you), work (default), refused (rests on what was asked; its sentence "
            "is your reason) or silenced (rests on a refusal that stands no longer; its sentence says why).",
        },
        whose={
            "type": "string",
            "enum": [store.THEIR, store.OWN, "both"],
            "description": "Whose matter it holds: the person's, your own (default) or both.",
        },
    ),
    tool(
        "leave",
        # A line is asked for its evidence too, so that the session after the cut can check what the line says
        # and need not take it on trust. The purpose of the work is still asked for. How long a line is to be, the
        # `sentence` below still says: a few short sentences.
        "Leave a line for the session after the next cut: where things stand, "
        "what is open and what the work is for. Name the evidence. It rests on the ids of messages, among them "
        "the one where the person said what for. Only the newest is carried. " + store.FOR,
        ("sentence", "anchors"),
        sentence={
            "type": "string",
            "description": "The line, in your own words: a few short sentences. A long one takes room from the "
            "standing lines, the work and the person's own words.",
        },
        anchors={**IDS, "description": "The ids of the messages it rests on."},
    ),
    tool("status", "What the store holds, in one line."),
    tool(
        "crossing",
        "The frame the next session would get if the cut came now. Read-only.",
    ),
]
NAMES = [t["name"] for t in TOOLS]


def project() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


def asked(name: str, given: dict) -> list[str] | str:
    """The door's own command line for a call, or the plain sentence that refuses it. A value a session
    gives goes after its option's `=`, or after the `--`: whatever it begins with, it is a value."""
    strings = lambda value: [v for v in value if isinstance(v, str) and v.strip()] if isinstance(value, list) else []  # noqa: E731
    said = given.get("sentence") if isinstance(given.get("sentence"), str) else ""
    if name == "labels":
        argv = ["labels"]
        if given.get("kind") in ("relation", "work", "next", "refused"):
            argv += ["--kind", given["kind"]]
        if isinstance(given.get("day"), str) and given["day"].strip():
            argv += [f"--day={given['day'].strip()}"]
        return argv + ["--", *strings(given.get("ids"))]
    if name == "find":
        if not (isinstance(given.get("words"), str) and given["words"].strip()):
            return "find needs words."
        return (
            ["find"]
            + (["--around", str(max(0, min(5, given["around"])))] if type(given.get("around")) is int else [])
            + (["--voice", given["voice"]] if given.get("voice") in (*store.SIDE, store.OWN) else [])
            + ["--", given["words"]]
        )
    if name == "thread":
        if not (isinstance(given.get("id"), str) and given["id"].strip()):
            return "thread needs an id."
        role = given.get("role")
        if role is not None:  # a pair in place of the messages around, where `around` does nothing
            if door.role_of(role) is None:  # either spelling of a role is taken (door.SPELLED)
                return door.UNROLED  # refused as the door refuses it, before anything is read
            return ["thread", f"--role={door.role_of(role)}", "--touch", "--", given["id"].strip()]
        around = (
            given.get("around")
            if isinstance(given.get("around"), int) and not isinstance(given.get("around"), bool)
            else 2
        )
        return ["thread", "--around", str(max(0, min(around, store.AROUND))), "--touch", "--", given["id"].strip()]
    if name in ("mark", "leave"):
        if not said.strip() or not strings(given.get("anchors")):
            return f"{name} needs a sentence and at least one anchor."
        # A line left at the door is the session's own, whatever else is said of it.
        kind = (
            "next"
            if name == "leave"
            else given["kind"]
            if given.get("kind") in ("relation", "refused", "silenced")
            else "work"
        )
        whose = "session" if name == "leave" or given.get("whose") not in (*store.SIDE, "both") else given["whose"]
        return [
            "mark",
            "--kind",
            kind,
            "--whose",
            whose,
            "--anchors=" + ",".join(strings(given.get("anchors"))),
            "--touch",
            "--",
            said,
        ]
    if name == "crossing":
        return ["frame"]  # the frame for this home, as the door makes it: see `call`
    return [name]  # look, status


def handed(name: str, given: dict) -> list[str]:
    """The model behind a call of `mark`, as the hook before the call handed it over in the
    project's home (see crossing/layer.py), for the door to scope the stack to: this server is
    told neither the session nor the model. Nothing where none was handed over."""
    folder = store.kept(project()) if name == "mark" else None
    model = layer.handed(folder, name, given) if folder is not None else ""
    return [f"--model={model}"] if model else []


UNATTENDED = "The door is for sessions a person sits in, and this one is not, so nothing was read."


def call(name: str, given: dict) -> tuple[str, bool]:
    """A handle's answer as text, and whether it is a failure. A refused label is an answer;
    a project where Crossings was never switched on is a failure, said before anything is read,
    and so is the home on this computer asked of from such a project, or from one switched off.

    A session no person sits in is answered in one sentence, and nothing is read: the server
    learns it as the hooks do, from CLAUDE_CODE_ENTRYPOINT in its own environment, which the
    harness hands every server it starts as it hands its hooks (see record.attended)."""
    if not record.attended():
        return UNATTENDED, True
    ours = given.get("home") == "ours"
    stray = record.astray(project())
    if stray:
        return door.strayed(stray), True
    if (store.offered(project()) if ours else store.kept(project())) is None:
        return door.NOT_ON, True
    argv = asked(name, given)
    if isinstance(argv, str):
        return argv, True
    try:
        model = handed(name, given)
        home = store.kept(project()) if name == "look" and not ours else None
        caller = layer.handed(home, name, given) if home and store.active(home) else ""
    except TimeoutError:
        return store.BUSY.format("read"), True
    except record.Linked as err:  # as the door says it: nothing is read or written through a link
        record.refused(err)
        return door.LINKED, False
    split = argv.index("--") if "--" in argv else len(argv)
    argv[split:split] = ["--bare", "--cwd", str(project())] + (["--home", "ours"] if ours else []) + model
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = door.main(argv, served=True, caller=caller)
    # The frame is given as the door makes it, to the last character; every other answer as its words.
    said = out.getvalue() if name == "crossing" else out.getvalue().strip()
    return said or "Nothing came back.", code != 0 and name not in ("mark", "leave")


def overlong(started: str = "", alone: str = "") -> list[str]:
    """What of the words a session is told is as long as the length it is held to, or longer, each by its name; none
    where all of it is within. The instructions are measured in both forms, as the server gives them started by the
    plugin (`started`) and given alone to another harness (`alone`); every tool's description by its own limit,
    DESCRIBED_FOR for `mark` and `leave` and DESCRIBED for any other; and the tools' listing whole. It is the one
    place the lengths are checked against the limits named above, and the tests hold it to say nothing."""
    found = [
        name
        for name, text in (("the instructions", started), ("the instructions alone", alone))
        if len(text) >= INSTRUCTED
    ]
    for one in TOOLS:
        limit = DESCRIBED_FOR if one["name"] in ("mark", "leave") else DESCRIBED
        found += [one["name"]] if len(one["description"]) >= limit else []
    return found + (["the listing"] if len(json.dumps(TOOLS)) >= LISTED else [])


def handle(request: dict) -> dict | None:
    identifier, method, params = request.get("id"), request.get("method"), request.get("params")
    params = params if isinstance(params, dict) else {}
    if method == "initialize":
        wanted = params.get("protocolVersion")
        result = {
            "protocolVersion": wanted if wanted in VERSIONS else VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "door", "title": "The Crossings door", "version": "1"},
            "instructions": instructions(),
        }
    elif isinstance(method, str) and method.startswith("notifications/"):
        return None
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call" and params.get("name") in NAMES:
        given = params.get("arguments")
        try:
            text, failed = call(params["name"], given if isinstance(given, dict) else {})
        except (Exception, SystemExit) as err:  # a fault is said to the session; it never ends the server
            text, failed = f"The door could not answer: {type(err).__name__}.", True
        result = {"content": [{"type": "text", "text": text}], "isError": failed}
    elif method == "tools/call":
        return {
            "jsonrpc": "2.0",
            "id": identifier,
            "error": {"code": -32602, "message": f"The door has these handles: {', '.join(NAMES)}."},
        }
    else:
        return {"jsonrpc": "2.0", "id": identifier, "error": {"code": -32601, "message": "Method not found"}}
    return {"jsonrpc": "2.0", "id": identifier, "result": result}


def main() -> int:
    record.private()  # what the door writes is its owner's alone
    for line in sys.stdin:
        try:
            request = json.loads(line)
        except ValueError:
            continue
        answer = handle(request) if isinstance(request, dict) else None
        if answer is not None:
            sys.stdout.write(json.dumps(answer, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
