# Known limits

Where Crossings runs, and what it cannot hold. Crossings is an alpha. A fault is no limit: it is mended before a release, and what a test or a real run can settle is settled before one.

[Privacy](privacy.md) says what the guards check and what they cannot keep out.

---

### Where it runs

Crossings has been tried in few places so far.

- **macOS and Linux only.** Windows is not supported yet.
- **Linux, by its tests.** The tests pass on Linux, and it has not been loaded in a session there yet.
- **The second copy needs macOS.** The encrypted backup of a home uses `hdiutil`, the Keychain and the system's own file locks.
- **Past readings need frame-loop.** They are recalled only where the frame-loop plugin keeps a project's readings, in a run that sets recoil ([The door](door.md#past-readings-of-frame-loops)).
- **Loaded from a folder.** There is no marketplace entry.
- **One harness.** It works through Claude Code's hooks and its hooks module, and has run in no other harness.
- **Few homes so far.** It has been loaded only by its author and by the sessions that built it.

---

### What it cannot hold

Where Crossings asks or checks, and cannot enforce.

- **Checks, not walls.** Its guards against a session decide by string checks. A session with a shell the person lets run commands can do what the person can ([what it cannot keep out](privacy.md#what-it-cannot-keep-out)).
- **Who wrote a label.** Nothing proves that a label is the session's own: whoever can write the home's files can write one in its name.
- **The ledger is a request.** At a cut, the harness's summary is asked for a ledger of the tasks, the files and the standing constraints. The summarizer may not follow it.
- **A session writes the labels.** A label is never made by itself, and a session may decline to mark.
- **Weights set by hand.** Which of the person's sentences a frame carries is decided by weights, chosen by hand from one home's use.
