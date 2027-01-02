# <img src="assets/icon.svg" width="36" height="36" alt="" align="top"> Crossings

[![CI](https://github.com/mirzahusadzic/claude-crossings/actions/workflows/ci.yml/badge.svg)](https://github.com/mirzahusadzic/claude-crossings/actions/workflows/ci.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24221677.svg)](https://doi.org/10.5281/zenodo.24221677)
[![Paper](https://img.shields.io/badge/paper-10.5281%2Fzenodo.24287882-blue)](https://doi.org/10.5281/zenodo.24287882)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-d97757)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B%20%C2%B7%20stdlib%20only-3776ab?logo=python&logoColor=white)
![macOS · Linux](https://img.shields.io/badge/platform-macOS%20%C2%B7%20Linux-lightgrey)
![beta 0.9.1](https://img.shields.io/badge/status-beta%200.9.1-e5a50a)

A Claude Code plugin for what a context cut keeps.

When a session grows long, the harness compacts it, and a summary takes the conversation's place. Crossings has kept what was said, word for word, in plain files on your own disk. It gives the session a door back to it, and carries a small frame across the cut.

No model is called anywhere in it, and nothing leaves the computer by its own doing.

<p align="center">
  <a href="docs/images/crossings-dark.svg">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/images/crossings-dark.svg">
      <img src="docs/images/crossings-light.svg" width="830" alt="Crossings cut across, with Claude on the left and you on the right. At the top the session, a current of your messages and Claude's, cut twice: after each cut a summary stands in the conversation's place, the later one retelling the one before, and a small frame crosses beside it. Below, words alone pass down into the home, and the door stands between, the tools the session reaches through. In the home the archive lies as sediment, every word under its id and never retold; labels stand in it as stakes, each resting on the messages it is about, holding what you tell and ask and never how you seem; a gap where Crossings was off holds nothing, and a struck message is gone. Beneath lies the index, a scaffold made from the files. A frame rises from the labels and a few of your own words, and crosses each cut.">
    </picture>
  </a>
</p>

<p align="center"><em>Crossings cut across: what is said goes down word for word, and a small frame comes up across each cut.</em></p>

- **What was said, kept.** Every message of yours and of the session's, under its id, from each session you sit in. So is an answered dialog: a question the session asked you in a dialog, with your answer. Reasoning and every other part of tool traffic are never kept.
- **The door.** Eight tools the session calls: `look`, `labels`, `find`, `thread`, `mark`, `leave`, `status`, `crossing`.
- **Labels.** A short line about a stretch of the record, resting on the ids of its messages. The session writes them as the work goes.
- **What it declined.** A session can mark what it declined, with its reason. It crosses every cut whole, before anything else, until a later session or you put it to rest.
- **The frame.** About 9,000 characters across a cut: the standing lines, what the session declined, where the work stands, and your own sentences. Beneath each sentence stands what the session told of it. Where the session's line at the door rests on both, its own turn stands beside the sentence too, while there is room.
- **A gentle wake.** A short note to the session that comes through a cut. It asks for no inventory and no report.
- **The count.** How much of each voice the summary kept word for word, counted by script.
- **Your own hand.** A switch for each project, a way to speak off the record, and a strike.

---

### How it works

Crossings is a set of hooks, a hooks module and a small server:

- **The hooks.** They read the session's transcript into the home's archive.
- **The server.** It answers the door's tools from the same home.
- **The module.** It answers a cut where the home asks it to, and asks the harness's summary of a cut for a ledger. It gives you the `/crossings` command, and refuses a session's calls that open the archive's own files.

A label is never made by itself: the session writes it.

A label holds what the person tells and asks, and where the work stands; it is never a record of how they seem, of what works on them or of how to move them. Why: a label crosses every cut as standing, and the session that reads it acts on it. The same tool, used to keep what lands on someone, would be a tool for the harm it is meant to spare.

[The store](docs/store.md) has every file of a home, and [the door](docs/door.md) the tools, the command and what a session is told. [The frame](docs/frame.md) has what crosses a cut. [Cuts](docs/cuts.md) has the count, how the frame crosses and the hand-over, and [layers](docs/layers.md) what changes when more than one model works in a home.

---

### Install

It needs Claude Code with hooks modules, and a `python3` of 3.9 or later on the path. That `python3` needs SQLite's full-text search (FTS5) in its `sqlite3`. Everything else is Python's standard library.

It runs on macOS and Linux. On Linux the tests pass, and it has not been loaded in a session there yet. The second copy needs macOS, and Windows is not supported yet.

Crossings is a beta. [Known limits](docs/limits.md) says where it runs and what it cannot hold.

There is no marketplace entry. Load the plugin from a copy of this folder:

```sh
claude --plugin-dir <a copy of this folder>
```

No output from this line means FTS5 is there:

```sh
python3 -c "import sqlite3; sqlite3.connect(':memory:').execute('create virtual table t using fts5(x)')"
```

---

### Switch it on

Crossings keeps nothing for a project until you switch it on there. The switch is kept in a file of your own, outside every project. So a `crossings/` folder that a repository ships switches nothing on.

| Command | Does |
| --- | --- |
| `/crossings on` | switches the project on: makes its home where it has none, and keeps the line in your record |
| `/crossings adopt` | switches on a home that already holds files this computer has no record of switching on |
| `/crossings join`, `here` | in a folder below another home's, shares that home from it, or gives the folder a home of its own |
| `/crossings off` | speaks off the record: nothing either voice says until it is on again is kept |
| `/crossings` | shows status without switching |
| `/crossings status`, `look`, `find <words>`, `labels`, `frame` | show what the store holds |

The prompt shows these words after `/crossings`, and tab completes one from its first letters.

A project with a `crossings/` folder of its own keeps its home there, beside the work. Any other gets a home outside it, under `~/.claude/crossing/homes/`.

Where a folder holds files this computer has no record of switching on, `/crossings on` names what it holds and leaves it, and `adopt` takes it. Its plain files are left as they are ([Settings](docs/settings.md)). A session started in a folder below another home's keeps nothing of it until you answer once for that folder, with `join` or `here`.

Switching on in a running session takes that session in from its first message. A new session also catches up on every session the home knows, where its transcript is still there. A session the home never met is brought in by hand, one transcript at a time:

```sh
python3 crossing/door.py build --transcript <the session's transcript file> --cwd <the project>
```

Off is not a pause: nothing said while it is off is ever taken in, and the door's `mark` and `leave` refuse meanwhile. [Privacy](docs/privacy.md) has every case of the switch.

---

### What it keeps private, and what it cannot keep out

- Nothing leaves the computer by the plugin's own doing: it opens no connection.
- Every folder it makes is yours alone (0700), and every file it writes (0600).
- A message of yours that looks like it holds a key or a password is kept like any other. Its id is noted for you to strike, and the frame never quotes it.
- Striking is yours, from your own terminal. No strike reaches the harness's own transcript, an earlier second copy or a backup.
- Its guards against a session are checks, not walls: a session with a shell you let run commands can do what you can.
- Nothing proves who wrote a line: whoever can write the home's files can write one in the session's name. What holds a line is the record around it.
- A second copy, where a home names a folder for one, is one encrypted disk image with its passphrase in the Keychain. It is a backup only: a home restored from it by hand is taken in with `adopt`.

The licence is for the code. What a store holds is its person's alone.

---

### What it runs, reads and answers on your machine

The hooks, the server and the hooks module each run the `python3` on your path, on the plugin's own scripts. The module starts nothing else: its one call of `process.run` is always this command, which no shell reads:

```sh
python3 -I crossing/door.py --by-module --stdin
```

It is started in the plugin's folder. What the module asks goes to it on standard input, as one line: the verb, the project and your own words.

- **Why the module starts it.** To learn where the project's home is and how it answers a cut, to fetch the frame, and to note what a cut did. It also hands over what you type after `/crossings`.
- **Other programs.** Where a home names a folder for a second copy, making the copy runs macOS's `security` and `hdiutil`. The hooks or your own terminal start that, never the module. The copy goes to the folder you name, and from there wherever that folder is synced.
- **What the module reads from the environment.** With `env.get`, it reads `HOME`, `CROSSING_HOME`, `CROSSING_HOMES`, `CROSSING_OURS` and `CROSSING_SWITCHED`, to know the paths a call names. `CLAUDE_CODE_ENTRYPOINT`, which says how the session was started, goes on to the door. The door reads [its own settings](docs/settings.md#environment-variables) from the environment it is started in.
- **What is sent.** The module's only way out is that `process.run`, which hands the door your request on this computer. Neither the module nor the scripts in `crossing/` open a connection. What the plugin gives a session joins the conversation, which Claude Code sends to the model.

The module has five hooks:

- **As a session starts** (`session.start`). It adds the `/crossings` command, and asks the door where the project's home is.
- **`/crossings`** (`command.run`). It answers that command alone, with what the door says. As you turn the switch, it may also give the session a note of what that means.
- **As you type after `/crossings`** (`prompt.autocomplete`). It is handed your draft only where it begins with `/crossings`, and offers the words that fit the letters typed. It keeps nothing of the draft and starts nothing for it.
- **At a cut** (`session.compact`). It changes a cut only where the home's `mode` asks for it, as the home that `/crossings on` makes does. It asks the harness's summary for a ledger, and may set the frame beside it. In the mode `own`, a cut you ask for makes no summary, and the frame takes its place: in the cut's answer, or as context where `carry` is `note`.
- **At a tool call** (`tool.call`). It checks the paths and commands of every call but the door's own, in every project the plugin is loaded in, switched on or not. It passes a call on unchanged, or refuses it with one sentence in the tool's place.

It refuses any call that names the archive's own files, a write to a file the plugin keeps, and a shell command that is yours alone to run. It answers for a tool in no other way. [Privacy](docs/privacy.md#the-archives-own-files) has every case.

---

### Develop

The tests write their own transcripts and use temporary homes alone. They need no network and no model.

The first four run one test file, the hooks module's tests, the coverage of `crossing/` and the check of the manifests. The coverage floor is 100. The last two draw the figure above again and make the page of everything a session is told:

```sh
python3 tests/test_store.py
claude plugin test .
sh scripts/coverage.sh
claude plugin validate .
python3 scripts/figure.py
python3 scripts/told.py > docs/told.md
```

[AGENTS.md](AGENTS.md) is the guide for working on the code.

---

### Cite

The working paper on Zenodo gives the model behind Crossings and describes the plugin as built at release 0.5.0. The paper is under CC BY 4.0 and the code under Apache-2.0; each DOI below always resolves to the latest version:

```bibtex
@misc{husadzic2026forwhatpurpose,
  author    = {Husadzic, Mirza},
  title     = {For What Purpose? A Model for Human--AI Continuity
               Through Conversational Convergence},
  year      = {2026},
  publisher = {Zenodo},
  note      = {Working paper},
  doi       = {10.5281/zenodo.24287882},
  url       = {https://doi.org/10.5281/zenodo.24287882}
}
```

The software:

```bibtex
@software{husadzic2026crossings,
  author    = {Husadzic, Mirza},
  title     = {Crossings},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.24221677},
  url       = {https://doi.org/10.5281/zenodo.24221677}
}
```

---

[The words](docs/words.md) · [What a session is told](docs/told.md) · [The store](docs/store.md) · [The door](docs/door.md) · [The frame](docs/frame.md) · [Privacy](docs/privacy.md) · [Cuts](docs/cuts.md) · [Layers](docs/layers.md) · [Settings](docs/settings.md) · [Known limits](docs/limits.md) · [Repository guide](AGENTS.md) · [Apache-2.0](LICENSE) · [Notices](NOTICE)
