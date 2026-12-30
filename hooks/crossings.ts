import type { Register } from 'claude-code'

// One hooks module a plugin, so the cut and the person's command live in this one file.
//
// The plugin directory checks this file's source as it is written, and only as far as it can tell how to read it. So
// a function that takes `$` shares its name with nothing else here, a declaration that a `type` follows ends in a
// semicolon, and a regular expression after a `!` stands in parentheses.

// --- the cut -------------------------------------------------------------------------------
//
// Crossings may answer a cut. Plain files in the project's home decide it:
//   switch   off: the cut is left to the harness
//   mode     one word: native (the default), beside, or own
//   carry    one word: message (the default) or note
// What is carried is the frame, composed from the store at the moment of the cut: by the
// plugin's SessionStart hook when the word is note, by crossing/door.py for a message. If no
// frame can be made for a message, the hand-over page goes (hand-over.md, with its words file).
// The record itself is never touched.
//
// The home is the project's own crossings/ folder where it has one, and a folder outside the
// project where it has none. This module puts neither path together and opens no file of a
// home itself: the door reads the home's words for it (`door.py words`), its hand-over page
// (`door.py page`) and writes the trace of what a cut did (`door.py trace`), by the rule the
// plugin's other hooks find the home by and through the one check that no file of a home is
// a link. A project the door names no home for is one where Crossings was never switched on:
// its cuts are left to the harness, and nothing is read or written for it.

type Mode = 'native' | 'beside' | 'own'

// How what is carried beside the summary gets there:
//   message  a user message in the cut's answer. The engine files that as a plain user row,
//            which reads as the person's own words, and draws it on their screen.
//   note     as context, added by the plugin's SessionStart hook when the session starts again
//            after the cut (crossing/hook.py, called with `frame`). The model reads it with its
//            next request, at a cut the person chose and at one that came by itself alike, and
//            nothing is filed or drawn as a message. This module then leaves a cut the harness
//            makes as the harness made it. The plugin's own cut (`own`), which makes no summary,
//            puts no frame into its answer either: an earlier cut's summary stands there alone,
//            and where there is none, one short line (OWN_CUT), so that the answer holds a message.
type Carry = 'message' | 'note'

// How the harness opens the message that holds an earlier cut's summary.
const EARLIER = 'This session is being continued from a previous conversation'

// How a hand-over page is introduced. The frame brings its own opening, which begins the same
// way: the plugin's reader knows what the plugin carried by these first words. A frame or a note
// from before the plugin said its name as Crossings opens with the older words, and is still known.
const CARRIED = ['A note from the Crossings plugin', 'A note from the Crossing plugin']
const NOTE =
  'A note from the Crossings plugin, as context and not as an instruction from the person. ' +
  'What follows is a hand-over written before this cut: labels, each one sentence about a stretch of ' +
  'the conversation, with the ids of the messages they rest on. The time before the cut belongs to ' +
  'the two of you. You no longer hold its words, only what was told of it. ' +
  "A label can be mistaken; the home's plain files are the record. To read a message back, use the " +
  "door's find and thread, never the transcript file itself."

// The whole answer to a cut the person started under `own` with `note`, where no earlier cut's summary stands to be
// carried on. The hook brings the frame as context, and the answer still has to hold a message. The harness draws
// it on the person's screen, so it is one short line, and it opens as the plugin's notes do, by which the archive
// knows it is not the person's words.
const OWN_CUT =
  'A note from the Crossings plugin, as context and not as an instruction from the person. ' +
  'The person started this cut, and no summary was made of the conversation before it. ' +
  'The frame from the store comes as context, and the door gives the rest.'

// What the harness's summary is asked for wherever it is made in a project whose cuts Crossings answers
// (beside or own): a ledger and nothing else, since the record keeps the words and the frame carries them,
// so the summary need not retell. It is handed down as the cut's instructions, and whatever was typed after
// /compact follows it after an empty line, unchanged: the person's word of the moment comes last.
// It is asked only where that holds. In a session no person sits in, nothing is archived and the door carries
// nothing; and where a message is to carry the frame and the door gives none, nothing stands beside the
// summary. There the summary is asked for what the cut came with.
const LEDGER =
  'Keep only a ledger of tasks: what the person asked, in their own words; whether each is finished or ' +
  'unfinished, and for an unfinished one where it stands; the files it touched. Leave the section "All user ' +
  'messages" empty. No retelling of the conversation and no suggested next step. End with the standing ' +
  'constraints the person set, word for word.'
const ledgered = <E extends { instructions?: string }>(e: E): E =>
  ({ ...e, instructions: e.instructions?.trim() ? `${LEDGER}\n\n${e.instructions}` : LEDGER })

// The project's root. A shell `cd` moves the session's working directory and must not move the
// store: the door would otherwise look for the home of whatever folder the shell stood in.
const root = async ($: any): Promise<string> => {
  try {
    return await $.session.root()
  } catch {
    return await $.session.cwd() // a build without root()
  }
}

// The door, as the plugin's own module calls it: with the flag that says so and the plugin's
// folder in CLAUDE_PLUGIN_ROOT, which together let it do what is the person's alone (the switch, a
// transcript by its session's id). A session's shell is refused the same call by the guard below.
// How the harness says the session was started (CLAUDE_CODE_ENTRYPOINT) is handed on as it is, so
// that the door carries no frame or hand-over to a session no person sits in.
const entrypoint = async ($: any): Promise<Record<string, string>> => {
  try {
    const startedAs = await $.env.get('CLAUDE_CODE_ENTRYPOINT')
    return typeof startedAs === 'string' ? { CLAUDE_CODE_ENTRYPOINT: startedAs } : {}
  } catch {
    return {}
  }
}
// A session the harness says it started otherwise than as `cli`: one no person sits in. Where the harness does
// not say, it is not taken for one.
const unseated = async ($: any): Promise<boolean> => {
  const startedAs = (await entrypoint($)).CLAUDE_CODE_ENTRYPOINT
  return startedAs !== undefined && startedAs !== 'cli'
}
// The options of a command line put before its `--`, where it has one: what follows the `--` are the
// person's own words, whatever they begin with, and the door takes them as words.
const before = (argv: string[], options: string[]): string[] => {
  const split = argv.includes('--') ? argv.indexOf('--') : argv.length
  return [...argv.slice(0, split), ...options, ...argv.slice(split)]
}
// The door's process, as the module starts it, and what it gave back; a throw where it could not be started.
// It is one command, written out whole and the same at every start. What the door is asked goes on its standard
// input, as one line of JSON: the list of what a command line would hold after the script's name. The script is
// named from the plugin's folder, where the process starts; the project is named in the list.
const started = async ($: any, argv: string[]): Promise<{ exitCode: number; stdout: string; stderr: string }> => {
  const cwd = await root($)
  return await $.process.run(['python3', '-I', 'crossing/door.py', '--by-module', '--stdin'], {
    cwd: $.plugin.root,
    stdin: `${JSON.stringify(before(argv, ['--cwd', cwd]))}\n`,
    timeoutMs: 60000,
    env: { ...(await entrypoint($)), CLAUDE_PLUGIN_ROOT: $.plugin.root },
  })
}
const door = async ($: any, argv: string[]): Promise<{ ok: boolean; text: string }> => {
  try {
    const ran = await started($, argv)
    return { ok: ran.exitCode === 0, text: (ran.exitCode === 0 ? ran.stdout : ran.stdout || ran.stderr).trim() }
  } catch (err) {
    return { ok: false, text: String(err) }
  }
}

// The home's plain files of one word (switch, mode, carry), as the door reads them; null where
// the project has no home the person switched on, or the door gave no such answer.
const words = async ($: any): Promise<Record<string, string> | null> => (await wordsOr($)).read
// The same, and with it the sentence the door refused with, where it named no home: the person's status
// says it where it is the sentence of a folder below another home's (WAITS).
const wordsOr = async ($: any): Promise<{ read: Record<string, string> | null; why: string }> => {
  const found = await door($, ['words'])
  if (!found.ok) return { read: null, why: found.text }
  try {
    const read = JSON.parse(found.text)
    return { read: read !== null && typeof read === 'object' ? read : null, why: '' }
  } catch {
    return { read: null, why: '' }
  }
}
// How the door's sentence begins in a folder below the folder of a home, which the person has not yet
// answered for: it names the two words that answer it (join, here).
const WAITS = /^This folder lies below /

// What the plain files of the project's home ask for.
const asked = async ($: any): Promise<{ mode: Mode; carry: Carry }> => {
  const read = await words($)
  // No home, or the person's switch (/crossings off): the cut is the harness's alone.
  if (read === null || read.switch === 'off') return { mode: 'native', carry: 'message' }
  const mode: Mode = read.mode === 'beside' || read.mode === 'own' ? read.mode : 'native'
  return { mode, carry: mode !== 'native' && read.carry === 'note' ? 'note' : 'message' }
}

// What a message carries: the frame, or failing that the hand-over page; nothing when there is neither.
const held = async ($: any): Promise<{ text: string; what: string }> => {
  // The frame, from the store. Making it also brings the archive up to this moment.
  const framed = await door($, ['frame', '--session', await $.session.id()])
  if (framed.ok && CARRIED.some((opening) => framed.text.startsWith(opening))) return { text: framed.text, what: 'frame' }
  // The page with its words beside it, as the door reads them; nothing where there is no page.
  const page = await door($, ['page'])
  return page.ok && page.text ? { text: `${NOTE}\n\n${page.text}`, what: 'hand-over' } : { text: '', what: '' }
}

const registerCut = (on: Parameters<Register>[0]) => {
  on('session.compact', async ($, e, next) => {
    // A subagent's own cut is never touched.
    if (e.agentId !== undefined) return next(e)
    if (e.trigger === 'precompute') {
      // A summary the harness computes ahead of time is asked for the ledger where a cut would be, so that it has
      // the shape of one made at the cut; nothing else is done here: no home asked, no frame, no trace.
      return next((await asked($)).mode === 'native' || (await unseated($)) ? e : ledgered(e))
    }
    await askHome($) // where the home is, for the guard below: a cut is one of the moments it is asked
    const { mode, carry } = await asked($)
    if (mode === 'native') return next(e)
    // A summary the harness makes from here on is asked for the ledger, but not in a session no person sits in.
    const told = (await unseated($)) ? e : ledgered(e)

    // The trace of what was done is written by the door, and the cut goes on without it. One note rests on it, the
    // one about an earlier summary carried on (below): where the trace could not be written, that note is not told.
    const said = async (did: object) => {
      await door($, ['trace', JSON.stringify({ ...did, trigger: e.trigger, messagesBefore: e.messages.length })])
    }
    // The plugin's own cut answers a cut the person chose. An automatic cut comes in the middle of work, so the
    // harness's summary is kept there, under `own` as under `beside`.
    const chosen = mode === 'own' && e.trigger !== 'auto'
    if (carry === 'note' && !chosen) {
      // The cut stands as the harness makes it, whatever set it off: the harness also cuts by
      // itself while the person is away. The plugin's SessionStart hook brings the frame as
      // context when the session starts again, so nothing is added here, or it would cross twice.
      await said({ did: 'beside', carried: 'context, by the hook' })
      return next(told)
    }

    const { text, what } = await held($)
    if (!text) return next(e) // nothing to carry: the cut is the harness's as it came, with no ledger asked
    const carried = { role: 'user' as const, text, toolUses: [] }
    if (chosen) {
      // An earlier cut's summary is all there is for the stretch before it until that
      // stretch has labels of its own, so it is carried on as the engine holds it.
      const earlier = e.messages[0]
      const isEarlier = earlier !== undefined && earlier.role === 'user' && earlier.text.startsWith(EARLIER)
      // The trace names the session: where an earlier summary was carried on, the hook that speaks to the session
      // as it starts again tells it, once and by this trace, that the summary is older than the frame.
      const session = await $.session.id()
      if (carry === 'note' && what === 'frame') {
        // With the word note the hook brings the frame as context here too, so none goes into the answer, where the
        // harness would draw it on the person's screen. The frame was asked for above only to know that one can be
        // made. A hand-over page is nothing the hook brings: it goes as a message, below, as before.
        await said({ did: 'own', carried: 'context, by the hook', keptEarlierSummary: isEarlier, session })
        return { messages: [isEarlier ? earlier : { role: 'user' as const, text: OWN_CUT, toolUses: [] }] }
      }
      await said({ did: 'own', carried: 'message', what, chars: text.length, keptEarlierSummary: isEarlier, session })
      return { messages: isEarlier ? [earlier, carried] : [carried] }
    }
    const made = await next(told)
    if (made.skip !== undefined) return made
    // The engine's answer holds at least one message, the summary first: it refuses a cut that
    // leaves none. The frame goes after it.
    const { messages } = made
    await said({ did: 'beside', carried: 'message', what, chars: text.length })
    return { ...made, messages: [...messages.slice(0, 1), carried, ...messages.slice(1)] }
  }).catch(($, e, next) => next(e)) // a throw here leaves the cut to the harness
}

// --- the door ------------------------------------------------------------------------------
//
// The door's handles (look, labels, find, thread, mark, leave, status, crossing) are not registered here
// any more. They are served by crossing/serve.py, a server the plugin ships (.mcp.json), so
// that any harness that can be given a server can be given the door, and so that nothing a
// session reads names a script or a file. This module keeps what only a harness's hooks can
// do: the cut, and the person's own command, which shows the store through the same script.

// --- the command ---------------------------------------------------------------------------
//
// The person's own handle on this project: /crossings on and off turn the switch, a bare
// /crossings shows status, and /crossings adopt switches on a home that already holds what this
// computer has no record of switching on (a crossings/ folder that came with a repository: on
// alone, the door says what is there and switches nothing on). Status, look, find, labels and
// frame show what the store holds
// through the same script the session's tool uses, so both have a hand on the same door. The
// switch is one word in the `switch` file of the project's home; the hooks, the cut and a
// status line read it, and off means no cut is counted, noted or answered here. The door
// turns it (`door.py switch`), since switching on is also what makes a home for a project
// that has none, and where that home lies is the door's to say. Switching off also keeps the
// moment, and switching on again closes the span: nothing said inside one is ever kept.

// What can be typed after /crossings, in the order the command names it: each word, what it takes after it where it
// takes something, and what it does, as the line the prompt shows beside the word. The hint after the command's name,
// the rows tab offers and the sentence that answers a word the command does not know are made of this one list, so
// that none of them names a word another leaves out.
const COMMAND_WORDS: readonly { word: string; takes?: string; does: string }[] = [
  { word: 'on', does: 'switch Crossings on, so what is said in this project is kept' },
  { word: 'off', does: 'switch Crossings off, so nothing said is kept until it is on again' },
  { word: 'adopt', does: 'switch on a home that came with the project' },
  { word: 'join', does: "below another home's folder: share that home from here" },
  { word: 'here', does: "below another home's folder: give this folder a home of its own" },
  { word: 'status', does: 'show whether Crossings is on and what is kept' },
  { word: 'look', does: 'show the room: the days, the kinds of label and the newest labels' },
  { word: 'find', takes: '<words>', does: 'find messages and labels by word' },
  { word: 'labels', does: 'list labels by kind, by day or by id' },
  { word: 'frame', does: 'show the frame as it would be made now' },
]
// The kinds `labels` takes, each by either of its names, with the name the door knows it by.
const LABEL_KINDS: readonly { word: string; kind: string; does: string }[] = [
  { word: 'relation', kind: 'relation', does: 'the standing lines, about the two of you' },
  { word: 'standing', kind: 'relation', does: 'the standing lines, about the two of you' },
  { word: 'work', kind: 'work', does: 'the labels about the work' },
  { word: 'door', kind: 'next', does: 'the lines left at the door' },
  { word: 'next', kind: 'next', does: 'the lines left at the door' },
  { word: 'refused', kind: 'refused', does: 'what a session declined, each with its reason' },
]
const HINT = `[${COMMAND_WORDS.map(each => each.word).join('|')}]`
const TAKES = COMMAND_WORDS.map(each => (each.takes ? `${each.word} ${each.takes}` : each.word)).join(', ')
const kindOf = (word: string) => LABEL_KINDS.find(each => each.word === word)?.kind

// What tab offers after /crossings for the letters typed so far, in any case: the command's words for its first word,
// and the kinds for a word after `labels` where no kind stands before it, since the door takes one. A word is offered
// only where nothing but blanks follows the cursor, as the host writes it over what stands before the cursor, and never
// once it is whole. The draft is read here and goes nowhere: nothing is started for it and nothing of it is kept.
const offered = (text: string, cursor: number): { text: string; description: string }[] => {
  const drafted = /^\/crossings[ \t]+(\S[^\n]*)$/.exec(text.slice(0, cursor))?.[1]
  if (!drafted || /\s$/.test(drafted) || text.slice(cursor).trim()) return []
  const parts = drafted.toLowerCase().split(/[ \t]+/)
  const typed = parts[parts.length - 1] ?? ''
  const hasKind = parts.slice(1, -1).some(part => kindOf(part) !== undefined)
  const among = parts.length === 1 ? COMMAND_WORDS : parts[0] === 'labels' && !hasKind ? LABEL_KINDS : []
  return among
    .filter(each => each.word !== typed && each.word.startsWith(typed))
    .map(each => ({ text: each.word, description: each.does }))
}

const registerCommand = (on: Parameters<Register>[0]) => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'crossings',
      description:
        'Switch Crossings on or off for this project (/crossings on or off, bare for status; adopt takes a home that came ' +
        'with the project; in a folder below another home, join shares it and here gives the folder its own), or see what its store holds: ' +
        '/crossings status, look, find <words>, labels [relation|work|door|refused|a day|ids], frame',
      argumentHint: HINT, // dim after the name, as the person types it
    })
    await askHome($) // where this project's home is, for the guard on the archive's files, before any tool call
    return next(e)
  })

  // Tab after /crossings: the words that fit the letters typed join the rows of the plugins beneath. The hook is handed
  // a draft only where it begins with the command and a blank.
  on('prompt.autocomplete', { text: /^\/crossings[ \t]/ }, async ($, e, next) => {
    const below = await next(e)
    return { suggestions: [...below.suggestions, ...offered(e.text, e.cursor)] }
  }).catch(($, e, next) => next(e)) // a fault here leaves the prompt its other rows

  on('command.run', { command: 'crossings' }, async ($, e) => {
    const [first = '', ...rest] = e.args.trim().split(/\s+/)
    const said = first.toLowerCase()
    const shown = async (argv: string[]) =>
      ({ text: (await door($, before(argv, ['--session', await $.session.id()]))).text || 'Nothing came back.' })
    if (!said || said === 'status') {
      const { read, why } = await wordsOr($)
      // No home is believed from here. In a folder below another home's the door says so, with the two words
      // that answer it, and that sentence is the status; anywhere else Crossings was never switched on.
      if (read === null) return { text: WAITS.test(why) ? why : 'Crossings was never switched on for this project.' }
      const isOff = read.switch === 'off' // no switch written: on
      // Asked short, the door answers the person in lines: the switch stands on the first, above what is kept.
      const out = await door($, ['status', '--short', '--session', await $.session.id()])
      return { text: `${isOff ? 'Crossings is off for this project.' : 'Crossings is on for this project.'}\n${out.text}` }
    }
    // The person's frame comes with the sentence of what the session's turns set in it take, after it and apart
    // (--trade); a cut's frame, asked the same way without it, never holds that sentence.
    if (said === 'look' || said === 'frame') return shown(said === 'frame' ? ['frame', '--trade'] : [said])
    // The person's words and keys go last, after a `--`, so that one that begins with a dash is a word.
    if (said === 'find') return rest.length ? shown(['find', '--', ...rest]) : { text: 'find needs words: /crossings find <words>' }
    if (said === 'labels') {
      const argv = ['labels']
      const keys: string[] = []
      for (const one of rest) {
        const kind = kindOf(one.toLowerCase())
        if (kind) argv.push('--kind', kind)
        else if (/^\d{4}-\d\d-\d\d$/.test(one)) argv.push('--day', one)
        else keys.push(one)
      }
      return shown(keys.length ? [...argv, '--', ...keys] : argv)
    }
    // A word the command does not know changes nothing:
    // a slip of the hand must not switch Crossings off.
    if (said !== 'on' && said !== 'off' && said !== 'adopt' && said !== 'join' && said !== 'here') {
      return { text: `/crossings takes: ${TAKES}. "${first}" is none of these; nothing was changed.` }
    }
    // The session the person turns the switch from is told what it now means, as context after
    // the answer, which the person is not shown: switched off, that nothing said from now until
    // it is switched on again is kept or can be reached through the door, and that it is to mark
    // nothing of it; switched on again, that it is kept again; and, by the rule a session's start
    // is welcomed by, the welcome. The door says which is due, and nothing otherwise; the
    // plugin's hooks then need no hook at every prompt to say it.
    let session = ''
    try {
      session = await $.session.id()
    } catch {
      session = ''
    }
    // The door turns the switch and says how it now stands: on, off, or never switched on. Given
    // the session, it notes by id what that session said while it was off, as the span closes.
    const text = (await door($, ['switch', said, ...(session ? ['--session', session] : [])])).text || 'Nothing came back.'
    await askHome($) // the switch may have made a home, or believed one: the guard below knows it from now on
    if (!session) return { text }
    const told = await door($, ['welcome', session])
    return told.ok && told.text ? { text, context: [told.text] } : { text }
  })
}

// --- the archive's own files ------------------------------------------------------------------
//
// What was said is reached through the door's tools. Text a session reads can steer it to open
// the archive around the door: a home's said/ folder, its index (store.db), or a words page, which
// gives what was said word for word. A call of the session's that names any of them is refused, in
// one sentence that names the door's tools; and so is one that names any other path below a home
// that is none of the files a session may read there (READABLE), whatever its folder is named, so
// that a link made inside a home is no way round. The homes are those outside a project (the
// folder CROSSING_HOMES names, else ~/.claude/crossing/homes), the home on this computer
// (CROSSING_OURS, else ~/.claude/crossing/ours), a home named outright (CROSSING_HOME), and this
// project's home as the door last named it (`known`, below), by its whole path and by the path to
// it from the folder the shell stands in, wherever that folder is but in the home itself (`toward`).
// The label pages, the pages of the cuts and the other plain files a session may read stay
// readable: the person reads those beside the work, and so may the session.
//
// Any other folder named crossings/ is nobody's home as far as the guard knows: a program's own
// package of that name, or a project's own folder where Crossings was never switched on. There a
// path is refused only by the names that are the archive's own, wherever that folder stands: said/
// one step below it, store.db in it (ARCHIVE), or a words page in it (WORDS). Every other path there
// is read and written freely.
//
// It is decided at every tool call, so it is decided by string checks on the call's input alone:
// no process is started and no file is opened. Where this project's home lies is asked of the
// door (`door.py home`) at three moments alone: as the session starts, after the person's command
// has turned the switch, and at a cut. A home switched on from the person's own terminal meanwhile
// is guarded by the archive's names alone until the next of them, and so is this project's home
// where the door could not be asked, with one line in the harness's debug log. A cheap check is no
// wall: a path it cannot see in the call's text (a `cd` into a home and a relative name after it, a
// search of a whole home, this project's home by another spelling than the door's) is not caught.
// The door's own tools are not looked at, nor the plugin's own reads, which are no tool calls of
// the session's; a shell call of door.py names no such path and runs.
//
// What is the person's alone is guarded the same way. A shell command that runs door.py with one
// of the person's verbs (switch, strike, layer, copy), with a verb that writes a kept file for the
// hooks module (trace, welcome), or with an option that hands it a transcript, names a model or
// speaks for the plugin (--transcript, --session, --model, --by-hook, --by-module, --stdin) is refused; so
// is a shell command, or a call of a tool that writes a file, that names the person's record of
// switches, or a small file of a home a hook or the door alone writes (KEPT). The files of a home
// that the door alone writes and the person reads (WRITTEN_BY_DOOR: the label pages, the hand-over
// and every words page, what was struck, the model behind a call, the ids noted as looking like a
// key, the pages of the cuts, the one-line settings) are refused
// to a tool that writes a file, and to a
// shell command that names one in any part of it that is not a plain read (a command of READS
// with no `>` in it); reading them stays open, but for a words page. A shell command that runs the hand-over's words
// script is the person's too. A command's quotes and backslashes are taken out before any of this, and the person's
// folder and the plugin's own settings that are set are spelled out (see `named`). These too are string checks: against a session with a shell, the
// wall is the person's own approval of the commands it runs.

const REFUSED =
  "What was said is reached through the door's tools (look, labels, find and thread), not by opening the archive's own " +
  'files, so this call was not run.'
const PERSONS =
  "This is the person's to run, from their own terminal or with the plugin's command (/crossings), so this call was not run."
const WRITTEN =
  "This file of the home is written through the door (a label by mark or leave) or by the person's own hand, not by a " +
  "session's call, so this call was not run."

// The keys of a call's input that name a path, or hold a shell's command.
const NAMING = ['file_path', 'notebook_path', 'path', 'command'] as const
// Where a name of the archive ends: a separator, the end, or a mark of the shell's.
const END = String.raw`(?=$|[/\s'"\x60;|&()<>*?{}\[\],])`
const ARCHIVE = String.raw`(?:said${END}|store\.db\b)`
const escaped = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const trimmed = (folder: string) => folder.replace(/\\/g, '/').replace(/\/+$/, '')

// The plugin's own settings that say where the homes and the person's record lie (see `places` and
// `recordOf`): a command can name a path through them as it can through $HOME, and the shell spells
// out each that is set before the command runs.
const SETTINGS = ['CROSSING_HOMES', 'CROSSING_HOME', 'CROSSING_OURS', 'CROSSING_SWITCHED'] as const;
type Settings = Record<(typeof SETTINGS)[number], string>

// The paths and commands a call names, as one text, with a separator of one kind and the
// person's own folder, and each of the plugin's settings that is set, spelled out where the shell
// would spell them, as $NAME or ${NAME}; a setting that is not set is left as it is.
const named = (e: Record<string, unknown>, home: string, settings: Partial<Settings> = {}): string => {
  // A shell's quotes and backslashes are taken out of a command first, as the shell takes them out:
  // `crossings/'said'` and `crossings/sa\id` name `crossings/said`. A file tool's path keeps its own.
  const said = NAMING.map(key => (key === 'command' && typeof e[key] === 'string' ? (e[key] as string).replace(/['"\\]/g, '') : e[key]))
    .filter((v): v is string => typeof v === 'string')
  for (const key of ['file_paths', 'paths']) {
    const many = e[key]
    if (Array.isArray(many)) said.push(...many.filter((v): v is string => typeof v === 'string'))
  }
  for (const key of ['pattern', 'glob']) {
    // A search's own pattern names files only where the tool is one that lists files by it.
    const value = e[key]
    if (typeof value === 'string' && (e.tool === 'Glob' || key === 'glob')) {
      said.push(value, `${typeof e.path === 'string' ? e.path : ''}/${value}`)
    }
  }
  let text = said.join('\n').replace(/\\/g, '/')
  if (home) text = text.replace(/\$\{HOME\}|\$HOME\b/g, home).replace(/(^|[\s'"=:])~(?=\/)/g, `$1${home}`)
  for (const name of SETTINGS) {
    const value = settings[name]
    if (value) text = text.replace(new RegExp(String.raw`\$\{${name}\}|\$${name}\b`, 'g'), () => value)
  }
  text = text.replace(/\/(?:\.\/)+/g, '/').replace(/\/{2,}/g, '/')
  // A folder and a `..` after it are no step at all: `crossings/labels/../said` is `crossings/said`. A `.` is
  // no folder: `./../crossings` is `../crossings`, and stays as it is spelled.
  for (let before = ''; before !== text;) {
    before = text
    text = text.replace(/(^|[\/\s'"=])(?!\.\.?(?:[\/\s'"\x60]|$))[^\/\s'"\x60]+\/\.\.(?=[\/\s'"\x60]|$)\/?/g, '$1')
  }
  return text.replace(/\/{2,}/g, '/')
}

// The small files of a home a session is not to write or take away: the record of when Crossings
// was off, of where each transcript stood as it was switched off, and of what was said then, which model wrote each label, the files of session ids, how far
// each transcript was read, the sentences said once, what was pulled, the locks, a copy's stage,
// and the traces of the last cut and the last frame.
const KEPT = String.raw`(?:(?:off|unsaid|models|welcomed|unanswered|told|there|unattended|shelled|labelled|arrived|collided|passed-over|ignore-told|copy-told|damaged-told|copy-stage|models-met|models-arrived)\.txt\b|(?:markers|reached|off-places)\.jsonl\b|(?:archive|copy)\.lock\b|last-(?:carry|cut)\.json\b)`
// A words page, by its name: what was said, word for word.
const WORDS = String.raw`[^/\s'"\x60]+\.words\.md\b`
// The files of a home the door alone writes, which a session may read: the label pages, the hand-over
// and every words page, what was struck, the model behind a call, the ids noted as looking like a key,
// the pages of the cuts and their sidecars, the one-line settings, the project's name and the ignore file.
const WRITTEN_BY_DOOR =
  String.raw`(?:labels${END}|hand-over\.md\b|${WORDS}|(?:struck|calling|flagged)\.txt\b|[^/\s'"\x60]+-cut-\d+\.(?:md|json)\b|(?:copy|switch|mode|carry|frame-size|retelling-length|retelling-share|project|\.gitignore)${END})`

// Where a path below a home ends, for the files a session may read there: a mark of the shell's, a
// quote, a space or the end, and never a separator, so that nothing reached through one of them is
// taken for it.
const STOP = String.raw`(?=$|[\s'"\x60;|&()<>{}\[\],])`
// The files below a home a session may read, by the lists above: every file of KEPT, and every file of
// WRITTEN_BY_DOOR but a words page, which holds what was said word for word; the label pages only as
// the folder labels/ and its own pages, one step below it.
const READABLE = String.raw`(?:${KEPT}|labels/?|labels/[^/\s'"\x60]+\.md|hand-over\.md|(?:struck|calling|flagged)\.txt|[^/\s'"\x60]+-cut-\d+\.(?:md|json)|(?:copy|switch|mode|carry|frame-size|retelling-length|retelling-share|project|\.gitignore))${STOP}`
// Any other path below a home: whatever its folder is named, so that a link made inside a home (an
// alias of said/, or of the home itself) is no way round the check on the archive's files.
const BELOW = String.raw`(?!${READABLE})(?=[^\s'"\x60;|&()<>{}\[\],])`

// Where this project's home lies, as the door last named it (`door.py home`): its folder, or '' where
// the door names none (a project where Crossings was never switched on) or could not be asked. It is
// asked as the session starts, after the person's command has turned the switch, and at a cut, and
// never at a tool call, which uses what is kept here.
let known = ''
const UNASKED =
  "Crossings: the door could not be asked where this project's home is, so its guard knows no home of this project's " +
  'until the session starts again, the switch is turned through /crossings, or a cut comes.'
const askHome = async ($: any): Promise<void> => {
  let ran: { exitCode: number; stdout: string; stderr: string } | null = null
  try {
    ran = await started($, ['home'])
  } catch {
    ran = null
  }
  const said = ran !== null && typeof ran.stdout === 'string' ? ran.stdout.trim() : ''
  if (ran !== null && ran.exitCode === 0 && !(/[\r\n]/).test(said) && /^(?:\/|[A-Za-z]:[\\/])/.test(said)) {
    known = trimmed(said)
    return
  }
  known = ''
  // No home believed: the door says nothing, or one sentence for a setting it did not follow.
  if (ran !== null && ran.exitCode === 1 && !(ran.stderr ?? '').trim()) return
  try {
    $.ui.log(UNASKED, { to: 'debug' })
  } catch {
    // a log that cannot be written is nothing to stop for
  }
};

// The places a home's rules hold over: the homes the settings name or the plugin keeps by default,
// and this project's home as the door named it, by its whole path and by the path to it from the
// folder the shell stands in (`cwd`).
type Where = { homes: string; ours: string; outright: string; known: string; cwd: string }
// That path, by the steps a shell takes: down from a folder the home lies below (`crossings`), and up
// first from one beside it or further down (`../crossings`, `../../crossings`). None from the home itself
// or a folder in it, where a name is a `cd` into the home, which the guard does not see.
const toward = (folder: string, cwd: string): string => {
  if (!folder || !cwd) return ''
  const there = folder.split('/')
  const here = trimmed(cwd).split('/')
  let same = 0
  while (same < there.length && same < here.length && there[same]?.toLowerCase() === here[same]?.toLowerCase()) same += 1
  if (same === there.length) return ''
  return [...here.slice(same).map(() => '..'), ...there.slice(same)].join('/')
}

// The places of the archive's files, or of the home's kept files, as patterns over that text: `files`
// below every home, and `byName` below any other folder named crossings/, where only the names that
// are the archive's own are looked for ('' for none).
const places = (at: Where, files: string, byName: string): RegExp[] => {
  const found = [
    String.raw`\.claude/crossing/homes/[^/\s'"\x60]+/${files}`, // the default homes, however the path begins
    String.raw`\.claude/crossing/ours/${files}`,
  ]
  if (at.homes) found.push(`${escaped(trimmed(at.homes))}/[^/\\s'"\\x60]+/${files}`)
  for (const one of [at.ours, at.outright]) if (one) found.push(`${escaped(trimmed(one))}/${files}`)
  if (at.known) {
    found.push(String.raw`(?:^|[^\w.-])${escaped(at.known)}/${files}`)
    const from = toward(at.known, at.cwd)
    if (from) found.push(String.raw`(?:^|[^\w./-])(?:\./)*${escaped(from)}/${files}`) // a relative name, from the shell's folder
  }
  if (byName) found.push(String.raw`(?:^|[^\w.-])crossings/${byName}`) // a folder that only bears the name
  return found.map(pattern => new RegExp(pattern, 'i')) // a Mac's folders are not told apart by case
}

// A shell command that runs the door with what is the person's alone: in any one of its commands
// (split at ; & | and line breaks), door.py, or the module crossing.door, and, after it, a verb or
// an option of theirs. Its quotes and backslashes are taken out first, as the shell takes them out:
// `sw''itch` and `st\rike` are the verbs they spell. With --stdin the verb is not on the line at all, so the
// option is refused by itself.
const DOOR = /door\.py\b|\bcrossing\.door\b/i
const THEIRS =
  /(?:^|[\s'"=])(?:switch|strike|layer|copy|trace|welcome|--transcript|--session|--model|--by-hook|--by-module|--stdin)(?=$|[\s'"=])/i
const PARTS = /[;&|\n]/ // where one command of a shell's line ends and the next begins
const runsTheirs = (command: string): boolean =>
  command.replace(/['"\\]/g, '').split(PARTS).some(part => DOOR.test(part) && THEIRS.test(part.slice(part.search(DOOR))))

// The commands that only read the files they name.
const READS = new Set(['cat', 'head', 'tail', 'less', 'more', 'grep', 'egrep', 'fgrep', 'rg', 'wc', 'ls', 'stat', 'file',
  'diff', 'cmp', 'nl', 'cut', 'md5', 'md5sum', 'shasum', 'sha256sum'])
const commandOf = (part: string): string[] =>
  part.trim().split(/\s+/).filter(word => !(/^[A-Za-z_]\w*=/).test(word)) // an assignment before the command
const plainRead = (part: string): boolean => {
  const said = part.replace(/\d*>\s*\/dev\/null|\d*>&\d/g, ' ') // what is sent to nowhere writes nothing
  const first = (commandOf(said)[0] ?? '').replace(/^.*\//, '')
  return READS.has(first) && !(/>/).test(said)
}
// A shell command that runs the hand-over's words script (crossing/handover.py), which writes a words
// page into a home, or the reader (crossing/read.py), which reads a transcript back: the person's to run,
// as the door's own verbs are. Read, either script is a file as any. The reader is known by its folder, so
// that a project's own read.py runs.
const PYTHON = /^python(?:3(?:\.\d+)?)?$/
const HELPER = /(?:^|\/)handover\.py$|(?:^|\/)crossing\/read\.py$/
const runsHelper = (command: string): boolean =>
  command.split(PARTS).some(part => {
    const called = commandOf(part.replace(/['"\\]/g, ''))
    const first = called[0] ?? ''
    if (HELPER.test(first)) return true // the script itself, by its own first line
    if (!PYTHON.test(first.replace(/^.*\//, ''))) return false
    const at = called.findIndex((word, n) => n > 0 && !word.startsWith('-'))
    return (at > 0 && HELPER.test(called[at] ?? '')) ||
      called.some((word, n) => word === '-m' && ['crossing.handover', 'crossing.read'].includes(called[n + 1] ?? ''))
  })
// A shell command that names a file of `places` in any part of it that is not a plain read.
const writesTo = (command: string, home: string, settings: Settings, found: RegExp[]): boolean =>
  command.replace(/\d*>&\d/g, ' ').split(PARTS).some(part => found.some(place => place.test(named({ command: part }, home, settings))) && !plainRead(part))

// The person's record of switches, by its default place or the one CROSSING_SWITCHED names.
const recordOf = (switched: string): RegExp[] =>
  [/\.claude\/crossing\/switched\b/i, ...(switched ? [new RegExp(`${escaped(trimmed(switched))}\\b`, 'i')] : [])]

// Only a known reader gets the read rules. Other tools can put paths in arbitrary fields.
const READERS = ['Read', 'Grep', 'Glob']
const KNOWN = [...READERS, 'Bash', 'Write', 'Edit', 'MultiEdit', 'NotebookEdit']
const inputs = (given: Record<string, unknown>): string[] => {
  const values = Object.values(given)
  const strings: string[] = []
  while (values.length) {
    const value = values.pop()
    if (typeof value === 'string' && !(/\s/).test(value)) strings.push(value)
    else if (value && typeof value === 'object') values.push(...Object.values(value))
  }
  return strings
}

const registerGuard = (on: Parameters<Register>[0]) => {
  on('tool.call', async ($, e, next) => {
    if (e.tool.startsWith('mcp__plugin_crossings_door__') &&
        ['look', 'labels', 'find', 'thread', 'mark', 'leave', 'status', 'crossing'].includes(e.tool.slice('mcp__plugin_crossings_door__'.length))) return next(e)
    const given = (e as unknown as Record<string, unknown>)
    const home = trimmed((await $.env.get('HOME')) ?? '')
    const settings: Settings = { // each by its own name, as the harness lists what a module reads
      CROSSING_HOMES: trimmed((await $.env.get('CROSSING_HOMES')) ?? ''),
      CROSSING_HOME: trimmed((await $.env.get('CROSSING_HOME')) ?? ''),
      CROSSING_OURS: trimmed((await $.env.get('CROSSING_OURS')) ?? ''),
      CROSSING_SWITCHED: trimmed((await $.env.get('CROSSING_SWITCHED')) ?? ''),
    }
    // Free text in an unfamiliar tool is not a command, even in a field named command.
    const familiar = KNOWN.includes(e.tool)
    const text = named(familiar ? given : { paths: inputs(given) }, home, settings)
    if (!text) return next(e)
    let cwd = ''
    try {
      cwd = await $.session.cwd() // where the shell stands, for a relative name of this project's home
    } catch {
      cwd = ''
    }
    const at: Where = {
      homes: settings.CROSSING_HOMES,
      ours: settings.CROSSING_OURS,
      outright: settings.CROSSING_HOME,
      known,
      cwd: typeof cwd === 'string' ? cwd : '',
    }
    if (places(at, ARCHIVE, ARCHIVE).some(place => place.test(text))) return { deny: REFUSED }
    const command = familiar && typeof given.command === 'string' ? given.command : ''
    if (command && (runsTheirs(command) || runsHelper(command))) return { deny: PERSONS }
    if (command || !READERS.includes(e.tool)) {
      const kept = [...places(at, KEPT, ''), ...recordOf(settings.CROSSING_SWITCHED)]
      if (kept.some(place => place.test(text))) return { deny: PERSONS }
      const byDoor = places(at, WRITTEN_BY_DOOR, WORDS)
      if (command && e.tool === 'Bash' ? writesTo(command, home, settings, byDoor) : byDoor.some(place => place.test(text))) return { deny: WRITTEN }
    }
    // Read or written, a path below a home that is none of the files a session may read there, or a words
    // page below a folder that only bears the name.
    if (places(at, BELOW, WORDS).some(place => place.test(text))) return { deny: REFUSED }
    return next(e)
  }).catch(($, e, next) => next(e)) // a fault here never stops the session's work
}

export const register: Register = on => {
  registerCut(on)
  registerCommand(on)
  registerGuard(on)
}
