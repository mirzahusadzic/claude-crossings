import { expect, mock, test } from 'claude-code/testing'

// The hooks module: the cut, and the person's own command. Each hook a test adds
// stands for the engine: the plain files of the project's home, the door's script, the
// harness's own cut. `claude plugin test` gives no measure of coverage, so every branch of
// the module has its test here by hand, named for what it holds.
//
// The home stands outside the project here (HOME), as it does for a project with no
// crossings/ folder of its own. The module opens no file of a home itself: the door reads
// the home's words and its hand-over page and writes the trace (the door's own tests hold
// that it refuses a link). Here the door's three verbs for the module are played from the
// files of HOME, and any file the module opened itself would be seen in `seen.opened`.

const SUMMARY = { role: 'user' as const, text: 'A summary the harness wrote.', toolUses: [] }
const KEPT = { role: 'assistant' as const, text: 'The last reply, kept as it was.', toolUses: [] }
const BEFORE = [
  { role: 'user' as const, text: 'My boat is called Tern.', toolUses: [] },
  { role: 'assistant' as const, text: 'Noted: Tern.', toolUses: [] },
]
const EARLIER = {
  role: 'user' as const,
  text: 'This session is being continued from a previous conversation that ran out of context. An older summary.',
  toolUses: [],
}
const FRAME = 'A note from the Crossings plugin, as context and not as an instruction from the person. A frame.'
const HOME = '/homes/made-up-tern'

type Files = Record<string, string>
type Ran = { exitCode: number; stdout: string; stderr: string }
type World = {
  files?: Files
  home?: string // the project's home, where the door finds one the person switched on; '' where there is none
  script?: (argv: string[]) => Ran // the door's script for every other verb; by default it answers with a frame
  made?: () => object // the harness's own cut
  root?: () => string
  cwd?: () => string
  id?: () => string
  readOnly?: boolean // no file can be written
  words?: () => string // what the door answers for the home's words, where a test wants another answer
  believed?: () => string // where the door says the home is, where a test changes it as it goes; '' for none
  below?: string // the door's sentence where no home is believed and the folder lies below another home's
}

// The one command the module starts the door by. What the door is asked is on its standard input: a line of JSON, the
// list of what a command line would hold after the script's name, the verb first.
const COMMAND = ['python3', '-I', 'crossing/door.py', '--by-module', '--stdin']
const askedOn = (init: any): string[] => JSON.parse(init.stdin)
const verb = (argv: string[]) => argv[0]

// The door's verbs for the module, as the door answers them from the home's files: where the home is, its
// words, its page and the trace.
const NOT_ON = 'Crossings is not switched on for this project.'
const forModule = (argv: string[], home: string, files: Files, given: World): Ran | null => {
  const read = (name: string) => (files[`${home}/${name}`] ?? '').trim()
  const answer = (stdout: string, exitCode = 0): Ran => ({ exitCode, stdout, stderr: '' })
  const v = verb(argv)
  if (v === 'home') {
    const where = given.believed ? given.believed() : home
    return where ? answer(`${where}\n`) : answer('', 1) // where there is none, the door says nothing
  }
  if (v !== 'words' && v !== 'page' && v !== 'trace') return null
  if (!home) return answer(`${given.below ?? NOT_ON}\n`, 1)
  if (v === 'words') {
    const low = (name: string) => read(name).toLowerCase()
    return answer(given.words ? given.words() : `${JSON.stringify({ switch: low('switch'), mode: low('mode'), carry: low('carry') })}\n`)
  }
  if (v === 'page') {
    const page = read('hand-over.md')
    const words = read('hand-over.words.md')
    return page ? answer(`${page}${words ? `\n\n${words}` : ''}\n`) : answer('', 1)
  }
  if (given.readOnly) return { exitCode: 1, stdout: '', stderr: 'read-only' }
  const did = argv[1]
  if (did === undefined) return { exitCode: 2, stdout: '', stderr: 'trace needs what was done' }
  files[`${home}/last-cut.json`] = did
  return answer('')
}

const world = (on: any, given: World = {}) => {
  const seen = {
    started: [] as string[][], // each command the module started, as it stands
    ran: [] as string[][], // what the door was asked at each
    inits: [] as any[], files: { ...(given.files ?? {}) } as Files, registered: [] as string[], opened: [] as string[],
    logged: [] as string[], handed: [] as (string | undefined)[], // what each cut the harness made was told to keep
    hints: [] as (string | undefined)[], // what each command registered shows, dim, after its name
  }
  const home = given.home ?? HOME
  on('session.root', () => ({ value: (given.root ?? (() => '/project'))() }))
  on('session.cwd', () => ({ value: (given.cwd ?? (() => '/elsewhere'))() })) // where a shell `cd` left the session
  on('session.id', () => ({ value: (given.id ?? (() => 'abcdef01-0000'))() }))
  on('fs.read', (_: unknown, e: { path: string }) => {
    seen.opened.push(`read ${e.path}`)
    throw new Error('the module reads no file of its own')
  })
  on('fs.write', (_: unknown, e: { path: string }) => {
    seen.opened.push(`write ${e.path}`)
    throw new Error('the module writes no file of its own')
  })
  on('process.run', (_: unknown, e: { argv: readonly string[]; init?: unknown }) => {
    seen.started.push([...e.argv])
    seen.inits.push(e.init)
    const argv = askedOn(e.init)
    seen.ran.push(argv)
    const played = forModule(argv, home, seen.files, given)
    if (played !== null) return { value: played }
    return { value: (given.script ?? (() => ({ exitCode: 0, stdout: FRAME, stderr: '' })))(argv) }
  })
  on('session.compact', (_: unknown, e: { instructions?: string }) => {
    seen.handed.push(e.instructions)
    return (given.made ?? (() => ({ messages: [SUMMARY, KEPT] })))()
  })
  on('ui.log', (_: unknown, e: { text: string }) => {
    seen.logged.push(e.text)
    return { value: undefined }
  })
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('command.register', (_: unknown, e: { name: string; argumentHint?: string }) => {
    seen.registered.push(`command ${e.name}`)
    seen.hints.push(e.argumentHint)
    return { value: { command: e.name } }
  })
  on('tool.register', (_: unknown, e: { name: string }) => {
    seen.registered.push(`tool ${e.name}`)
    return { value: { tool: `mcp__crossing__${e.name}` } }
  })
  return seen
}

const asks = (mode: string, carry: string, more: Files = {}): Files => ({
  [`${HOME}/mode`]: `${mode}\n`,
  [`${HOME}/carry`]: `${carry}\n`,
  ...more,
})
const trace = (seen: { files: Files }) => JSON.parse(seen.files[`${HOME}/last-cut.json`] ?? '{}')
const texts = (made: any) => made.messages?.map((m: { text: string }) => m.text)
const failing = (): Ran => ({ exitCode: 1, stdout: '', stderr: 'the store could not be opened' })
const verbs = (seen: { ran: string[][] }) => seen.ran.map(verb)

// --- the cut -------------------------------------------------------------------------------

for (const [trigger, kind] of [['auto', 'a cut that came by itself'], ['manual', 'a chosen cut']] as const) {
  test(`with the word note, ${kind} is left as the harness made it`, async ($, on) => {
    // The harness also cuts by itself while the person is away, and calls that automatic. With
    // the word note the module adds nothing there either: the hook brings the frame, as context.
    const seen = world(on, { files: asks('beside', 'note') })
    const made = await $.session.compact({ trigger, messages: BEFORE })
    expect(made.messages).toEqual([SUMMARY, KEPT])
    expect(verbs(seen)).toEqual(['home', 'words', 'trace']) // no frame is made here: the hook makes the one that is carried
    expect(trace(seen).carried).toBe('context, by the hook')
    expect(trace(seen).trigger).toBe(trigger)
  })
}

test('with the word message, the frame goes into the answer after the summary', async ($, on) => {
  const seen = world(on, { files: asks('beside', 'message') })
  const made = await $.session.compact({ trigger: 'auto', messages: BEFORE })
  expect(texts(made)).toEqual([SUMMARY.text, FRAME, KEPT.text])
  expect(verbs(seen)).toEqual(['home', 'words', 'frame', 'trace']) // where the home is, for the guard, then the cut's own
  expect(seen.opened).toEqual([]) // every file of the home was the door's to read and write
  for (const [n, argv] of seen.ran.entries()) {
    expect(argv.slice(-2)).toEqual(['--cwd', '/project']) // the door is given the project's root, not the shell's directory
    expect(argv).not.toContain('/elsewhere')
    // and it is told the plugin's own module calls it: the flag, with the plugin's folder in CLAUDE_PLUGIN_ROOT, where
    // the process starts too, since the script is named from there
    expect(seen.started[n]).toEqual(COMMAND)
    const root = seen.inits[n]?.env?.CLAUDE_PLUGIN_ROOT
    expect(typeof root === 'string' && root.length > 0 && seen.inits[n]?.cwd === root).toBe(true)
  }
  // The frame a cut carries is asked for without --trade: the sentence of what the session's turns set in it take
  // is the person's command's and the server's, after the frame, and never carried in it.
  expect(seen.ran[2]).toEqual(['frame', '--session', 'abcdef01-0000', '--cwd', '/project'])
  expect(trace(seen)).toEqual({ did: 'beside', carried: 'message', what: 'frame', chars: FRAME.length, trigger: 'auto', messagesBefore: 2 })
})

test('the home is the folder the door names, and nothing is read or written in the project itself', async ($, on) => {
  // Files of the same names inside the project are not the home's: only the door says where the home is.
  const inProject = { '/project/crossings/mode': 'native\n', '/project/crossings/switch': 'off\n' }
  const seen = world(on, { files: asks('beside', 'message', inProject) })
  expect(texts(await $.session.compact({ trigger: 'manual', messages: BEFORE }))).toEqual([SUMMARY.text, FRAME, KEPT.text])
  expect(Object.keys(seen.files).filter(path => path.startsWith('/project')).sort()).toEqual(Object.keys(inProject).sort())
  expect(seen.files[`${HOME}/last-cut.json`]).toContain('"did":"beside"')
})

test('where Crossings was never switched on, the cut is left to the harness and nothing is written', async ($, on) => {
  // The project has no home. A crossings/ folder the door did not name decides nothing.
  const files = { '/project/crossings/mode': 'beside\n', '/project/crossings/carry': 'message\n' }
  const seen = world(on, { home: '', files })
  expect((await $.session.compact({ trigger: 'manual', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT])
  expect(verbs(seen)).toEqual(['home', 'words']) // the door was asked where the home is and for its words, and for nothing else
  expect(seen.files).toEqual(files)
  // The summary is asked for what the cut came with, whatever set it off.
  for (const trigger of ['manual', 'auto', 'precompute'] as const) {
    await $.session.compact({ trigger, messages: BEFORE, instructions: 'Keep the number of the mooring.' })
  }
  expect(seen.handed).toEqual([undefined, 'Keep the number of the mooring.', 'Keep the number of the mooring.', 'Keep the number of the mooring.'])
})

test('with no word for carrying, a message is how it goes', async ($, on) => {
  world(on, { files: { [`${HOME}/mode`]: 'beside\n' } })
  expect(texts(await $.session.compact({ trigger: 'manual', messages: BEFORE }))).toEqual([SUMMARY.text, FRAME, KEPT.text])
})

test('a project that has not asked, or is switched off, keeps the cut as it is', async ($, on) => {
  const off = world(on, { files: asks('beside', 'message', { [`${HOME}/switch`]: 'off\n' }) })
  expect((await $.session.compact({ trigger: 'manual', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT])
  expect(verbs(off)).toEqual(['home', 'words'])
  expect(off.files[`${HOME}/last-cut.json`]).toBe(undefined)
})

test('a project with no mode, or an unknown one, keeps the cut as it is', async ($, on) => {
  const seen = world(on, { files: asks('sideways', 'message') })
  expect((await $.session.compact({ trigger: 'manual', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT])
  expect(verbs(seen)).toEqual(['home', 'words'])
  expect(seen.files[`${HOME}/last-cut.json`]).toBe(undefined)
})

test("a subagent's own cut is never touched", async ($, on) => {
  const seen = world(on, { files: asks('beside', 'message') })
  expect((await $.session.compact({ trigger: 'auto', messages: BEFORE, agentId: 'agent-1' })).messages).toEqual([SUMMARY, KEPT])
  expect((await $.session.compact({ trigger: 'precompute', messages: BEFORE, agentId: 'agent-1' })).messages).toEqual([SUMMARY, KEPT])
  expect(seen.ran).toEqual([])
})

// --- what the summary is asked for ----------------------------------------------------------------

// What the harness's summary is asked for wherever it is made in a project whose cuts Crossings answers,
// spelled out here so that the module's own text is held to it word for word.
const LEDGER =
  'Keep only a ledger of tasks: what the person asked, in their own words; whether each is finished or ' +
  'unfinished, and for an unfinished one where it stands; the files it touched. Leave the section "All user ' +
  'messages" empty. No retelling of the conversation and no suggested next step. End with the standing ' +
  'constraints the person set, word for word.'
const TYPED = 'Keep the number of the mooring.' // what the person typed after /compact
const answering = (seen: { files: Files }, mode: string, carry: string) => {
  seen.files[`${HOME}/mode`] = `${mode}\n`
  seen.files[`${HOME}/carry`] = `${carry}\n`
}

for (const [trigger, kind] of [['manual', 'a chosen cut'], ['auto', 'a cut that came by itself']] as const) {
  test(`${kind} the harness makes where Crossings answers the cuts is asked for the ledger, and what was typed comes after it`, async ($, on) => {
    const seen = world(on, { files: asks('beside', 'note') })
    // At a chosen cut the plugin's own mode answers in the harness's place, and no summary is made (below).
    const modes = trigger === 'auto' ? [['beside', 'note'], ['beside', 'message'], ['own', 'message'], ['own', 'note']] : [['beside', 'note'], ['beside', 'message']]
    for (const [mode, carry] of modes) {
      answering(seen, mode, carry)
      const made = await $.session.compact({ trigger, messages: BEFORE })
      // With the word note the hook brings the frame, under either mode: nothing is added to the harness's cut.
      expect(texts(made)).toEqual(carry === 'note' ? [SUMMARY.text, KEPT.text] : [SUMMARY.text, FRAME, KEPT.text])
      await $.session.compact({ trigger, messages: BEFORE, instructions: TYPED })
      await $.session.compact({ trigger, messages: BEFORE, instructions: '' }) // a bare /compact: nothing typed
    }
    expect(seen.handed).toEqual(modes.flatMap(() => [LEDGER, `${LEDGER}\n\n${TYPED}`, LEDGER]))
  })
}

test('where no frame and no page can be carried, the summary the harness makes in their place is asked for no ledger', async ($, on) => {
  // The ledger rests on the frame that stands beside it. With nothing to carry, the cut is the harness's as it came.
  const seen = world(on, { files: asks('beside', 'message'), script: failing })
  expect((await $.session.compact({ trigger: 'manual', messages: BEFORE, instructions: TYPED })).messages).toEqual([SUMMARY, KEPT])
  answering(seen, 'own', 'message') // the plugin's own mode, with nothing of its own to answer a chosen cut with
  expect((await $.session.compact({ trigger: 'manual', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT])
  expect((await $.session.compact({ trigger: 'auto', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT])
  expect(seen.handed).toEqual([TYPED, undefined, undefined])
})

test('a session no person sits in is asked for no ledger, whatever the mode', async ($, on) => {
  // Nothing of such a session is archived and the door carries nothing to it, so its summary is all that holds it.
  mock.env(on, { CLAUDE_CODE_ENTRYPOINT: 'sdk-cli' })
  const seen = world(on, { files: asks('beside', 'note') })
  for (const [mode, carry] of [['beside', 'note'], ['beside', 'message'], ['own', 'message']]) {
    answering(seen, mode, carry)
    for (const trigger of ['auto', 'precompute'] as const) {
      await $.session.compact({ trigger, messages: BEFORE })
      await $.session.compact({ trigger, messages: BEFORE, instructions: TYPED })
    }
  }
  expect(seen.handed).toEqual(Array.from({ length: 12 }, (_, n) => (n % 2 ? TYPED : undefined)))
})

test('a session the harness names `cli` is asked for the ledger, as one it does not name at all is', async ($, on) => {
  mock.env(on, { CLAUDE_CODE_ENTRYPOINT: 'cli' })
  const seen = world(on, { files: asks('beside', 'note') })
  await $.session.compact({ trigger: 'auto', messages: BEFORE })
  await $.session.compact({ trigger: 'precompute', messages: BEFORE, instructions: TYPED })
  expect(seen.handed).toEqual([LEDGER, `${LEDGER}\n\n${TYPED}`])
})

test('a summary computed ahead of time is asked for the ledger as one made at the cut is, and nothing else is done there', async ($, on) => {
  const seen = world(on, { files: asks('beside', 'message') })
  expect((await $.session.compact({ trigger: 'precompute', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT]) // no frame
  expect(seen.handed).toEqual([LEDGER])
  expect(verbs(seen)).toEqual(['words']) // the home's words alone: no home asked, no frame made, no trace written
  expect(seen.files[`${HOME}/last-cut.json`]).toBe(undefined)
  for (const [mode, carry] of [['beside', 'note'], ['own', 'message']]) {
    answering(seen, mode, carry)
    expect((await $.session.compact({ trigger: 'precompute', messages: BEFORE, instructions: TYPED })).messages).toEqual([SUMMARY, KEPT])
  }
  expect(seen.handed).toEqual([LEDGER, `${LEDGER}\n\n${TYPED}`, `${LEDGER}\n\n${TYPED}`])
  expect(verbs(seen)).toEqual(['words', 'words', 'words'])
})

test("a subagent's own cut, and a cut in a project whose cuts Crossings does not answer, are told what they came with", async ($, on) => {
  const seen = world(on, { files: asks('beside', 'message') })
  const triggers = ['manual', 'auto', 'precompute'] as const
  for (const trigger of triggers) {
    await $.session.compact({ trigger, messages: BEFORE, agentId: 'agent-1' })
    await $.session.compact({ trigger, messages: BEFORE, agentId: 'agent-1', instructions: TYPED })
  }
  // Switched off, with the mode that leaves a cut to the harness, or with one the module does not know.
  for (const [switched, mode] of [['off', 'beside'], ['on', 'native'], ['on', 'sideways']]) {
    seen.files[`${HOME}/switch`] = `${switched}\n`
    seen.files[`${HOME}/mode`] = `${mode}\n`
    for (const trigger of triggers) {
      await $.session.compact({ trigger, messages: BEFORE })
      await $.session.compact({ trigger, messages: BEFORE, instructions: TYPED })
    }
  }
  expect(seen.handed).toEqual(Array.from({ length: 24 }, (_, n) => (n % 2 ? TYPED : undefined)))
  // And the main conversation's cut, where the same home answers it, is asked for the ledger.
  answering(seen, 'beside', 'message')
  await $.session.compact({ trigger: 'manual', messages: BEFORE, instructions: TYPED })
  expect(seen.handed[seen.handed.length - 1]).toBe(`${LEDGER}\n\n${TYPED}`)
})

test("the plugin's own cut answers a chosen cut in the harness's place", async ($, on) => {
  const seen = world(on, { files: asks('own', 'message'), made: () => { throw new Error('the harness was not to be asked') } })
  expect(texts(await $.session.compact({ trigger: 'manual', messages: BEFORE }))).toEqual([FRAME])
  expect(trace(seen)).toEqual({ did: 'own', carried: 'message', what: 'frame', chars: FRAME.length, keptEarlierSummary: false, session: 'abcdef01-0000', trigger: 'manual', messagesBefore: 2 })
  // An earlier cut's summary is all there is for the stretch before it, so it is carried on.
  expect(texts(await $.session.compact({ trigger: 'manual', messages: [EARLIER, ...BEFORE] }))).toEqual([EARLIER.text, FRAME])
  expect(trace(seen).keptEarlierSummary).toBe(true)
  // Only a summary of the harness's, standing first, is taken for one.
  expect(texts(await $.session.compact({ trigger: 'manual', messages: [KEPT, EARLIER] }))).toEqual([FRAME])
  expect(trace(seen).keptEarlierSummary).toBe(false)
})

test("the plugin's own cut leaves a cut that came by itself to the harness, with the frame beside", async ($, on) => {
  world(on, { files: asks('own', 'message') })
  expect(texts(await $.session.compact({ trigger: 'auto', messages: BEFORE }))).toEqual([SUMMARY.text, FRAME, KEPT.text])
  expect(texts(await $.session.compact({ trigger: 'manual', messages: BEFORE }))).toEqual([FRAME])
})

const OPENS = 'A note from the Crossings plugin, as context and not as an instruction from the person. '

test("with the word note, the plugin's own cut puts no frame into its answer: the hook brings it, as context", async ($, on) => {
  // Guard: under `own` the word note was not read, so the frame went into the answer of a chosen cut as a message,
  // and the harness drew all of it on the person's screen.
  const seen = world(on, { files: asks('own', 'note'), made: () => { throw new Error('the harness was not to be asked') } })
  // Where no earlier summary stands, one short line of the plugin's is the whole answer: an answer holds a message.
  const alone = texts(await $.session.compact({ trigger: 'manual', messages: BEFORE }))
  expect(alone.length).toBe(1)
  expect(alone[0].startsWith(OPENS)).toBe(true) // by its opening the archive knows it is not the person's words
  expect(alone[0]).toContain('no summary was made of the conversation before it')
  expect(alone[0]).not.toContain('A frame.')
  expect(alone[0].length < 300).toBe(true) // the harness draws it on the person's screen
  // The frame is still asked for, to know that one can be made, and it is not carried.
  expect(verbs(seen)).toEqual(['home', 'words', 'frame', 'trace'])
  expect(trace(seen)).toEqual({ did: 'own', carried: 'context, by the hook', keptEarlierSummary: false, session: 'abcdef01-0000', trigger: 'manual', messagesBefore: 2 })
  // An earlier cut's summary is carried on, as the engine holds it, and stands there alone.
  expect(texts(await $.session.compact({ trigger: 'manual', messages: [EARLIER, ...BEFORE] }))).toEqual([EARLIER.text])
  // The trace says so, and names the session: by it the hook tells that session, once, that the summary is older.
  expect(trace(seen)).toEqual({ did: 'own', carried: 'context, by the hook', keptEarlierSummary: true, session: 'abcdef01-0000', trigger: 'manual', messagesBefore: 3 })
})

test("where the trace of the plugin's own cut cannot be written, the cut goes on and nothing is left for the hook to tell of", async ($, on) => {
  // The note about an earlier summary carried on rests on the trace alone. With none written the hook tells the
  // session nothing of it (tests/test_own.py), and the cut is answered as it would have been.
  const seen = world(on, { files: asks('own', 'note'), readOnly: true })
  expect(texts(await $.session.compact({ trigger: 'manual', messages: [EARLIER, ...BEFORE] }))).toEqual([EARLIER.text])
  expect(verbs(seen)).toEqual(['home', 'words', 'frame', 'trace']) // the door was asked to write it, and could not
  expect(seen.files[`${HOME}/last-cut.json`]).toBe(undefined)
})

test("with the word note, a cut that came by itself under the plugin's own mode is left as the harness made it", async ($, on) => {
  // Guard: such a cut had the frame put into its answer as a message, though the word note asks for none.
  const seen = world(on, { files: asks('own', 'note') })
  expect((await $.session.compact({ trigger: 'auto', messages: [EARLIER, ...BEFORE] })).messages).toEqual([SUMMARY, KEPT])
  expect(verbs(seen)).toEqual(['home', 'words', 'trace']) // no frame is made here: the hook makes the one that is carried
  expect(trace(seen)).toEqual({ did: 'beside', carried: 'context, by the hook', trigger: 'auto', messagesBefore: 3 })
  expect(seen.handed).toEqual([LEDGER]) // the harness's summary is asked for the ledger, as beside
})

test("with the word note and no frame to be made, the plugin's own cut carries the hand-over page as a message", async ($, on) => {
  // The hook brings a frame and nothing else, so a hand-over page still goes into the answer, after an earlier summary.
  const seen = world(on, { files: asks('own', 'note', { [`${HOME}/hand-over.md`]: '| R1 | a label |\n' }), script: failing })
  const made = texts(await $.session.compact({ trigger: 'manual', messages: [EARLIER, ...BEFORE] }))
  expect(made.length).toBe(2)
  expect(made[0]).toBe(EARLIER.text)
  expect(made[1].startsWith(OPENS) && made[1].endsWith('\n\n| R1 | a label |')).toBe(true)
  expect(trace(seen)).toEqual({ did: 'own', carried: 'message', what: 'hand-over', chars: made[1].length, keptEarlierSummary: true, session: 'abcdef01-0000', trigger: 'manual', messagesBefore: 3 })
  // With neither a frame nor a page, the cut is the harness's as it came.
  seen.files[`${HOME}/hand-over.md`] = ''
  expect((await $.session.compact({ trigger: 'manual', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT])
})

test('where no frame can be made, the hand-over page goes, with its words when they exist', async ($, on) => {
  const page = `${HOME}/hand-over.md`
  const seen = world(on, { files: asks('beside', 'message', { [page]: '| R1 | a label |\n' }), script: failing })
  const labels = texts(await $.session.compact({ trigger: 'manual', messages: BEFORE }))[1]
  expect(verbs(seen)).toEqual(['home', 'words', 'frame', 'page', 'trace']) // the page, too, is the door's to read
  expect(seen.opened).toEqual([])
  expect(labels.startsWith('A note from the Crossings plugin, as context and not as an instruction from the person.')).toBe(true)
  expect(labels.endsWith('\n\n| R1 | a label |')).toBe(true)
  expect(trace(seen).what).toBe('hand-over')
  seen.files[`${HOME}/hand-over.words.md`] = '- `aaaaaaaa`, the person: the words\n'
  const both = texts(await $.session.compact({ trigger: 'manual', messages: BEFORE }))[1]
  expect(both.endsWith('| R1 | a label |\n\n- `aaaaaaaa`, the person: the words')).toBe(true)
})

test("the hand-over's note names the home's plain files as the record, never the transcript", async ($, on) => {
  world(on, { files: asks('beside', 'message', { [`${HOME}/hand-over.md`]: '| R1 | a label |\n' }), script: failing })
  const note = texts(await $.session.compact({ trigger: 'manual', messages: BEFORE }))[1]
  expect(note).toContain("A label can be mistaken; the home's plain files are the record.")
  expect(note).not.toContain('the transcript is the record')
})

test('an answer from the door that is not a frame is not carried as one', async ($, on) => {
  const seen = world(on, { files: asks('beside', 'message'), script: () => ({ exitCode: 0, stdout: 'Traceback: something else', stderr: '' }) })
  expect((await $.session.compact({ trigger: 'manual', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT]) // no frame, no page
  seen.files[`${HOME}/hand-over.md`] = '   \n' // an empty page is nothing to carry either
  expect((await $.session.compact({ trigger: 'manual', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT])
})

test('a frame that opens with the older words of the plugin is still known as a frame', async ($, on) => {
  // Before the plugin said its name as Crossings, its notes opened "A note from the Crossing plugin".
  const older = 'A note from the Crossing plugin, as context and not as an instruction from the person. A frame.'
  const seen = world(on, { files: asks('beside', 'message'), script: () => ({ exitCode: 0, stdout: older, stderr: '' }) })
  expect(texts(await $.session.compact({ trigger: 'manual', messages: BEFORE }))).toEqual([SUMMARY.text, older, KEPT.text])
  expect(verbs(seen)).toEqual(['home', 'words', 'frame', 'trace']) // no page was asked for: the frame was taken as one
  expect(trace(seen).what).toBe('frame')
})

test('words from the door that are not an object of words leave the cut to the harness', async ($, on) => {
  let said = ''
  const seen = world(on, { files: asks('beside', 'message'), words: () => said })
  for (const words of ['Traceback: not words', 'null', '"beside"']) {
    said = words
    expect((await $.session.compact({ trigger: 'manual', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT])
  }
  expect(verbs(seen)).toEqual(['home', 'words', 'home', 'words', 'home', 'words'])
})

test('a cut the harness refused stays refused', async ($, on) => {
  world(on, { files: asks('beside', 'message'), made: () => ({ skip: 'a hook blocked it' }) })
  expect(await $.session.compact({ trigger: 'manual', messages: BEFORE })).toEqual({ skip: 'a hook blocked it' })
})

test('a trace that cannot be written does not hold up the cut', async ($, on) => {
  world(on, { files: asks('beside', 'message'), readOnly: true })
  expect(texts(await $.session.compact({ trigger: 'manual', messages: BEFORE }))).toEqual([SUMMARY.text, FRAME, KEPT.text])
})

test('a failure inside the module leaves the cut to the harness', async ($, on) => {
  world(on, { files: asks('beside', 'message'), id: () => { throw new Error('no session') } })
  expect((await $.session.compact({ trigger: 'manual', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT])
})

test('where the project cannot be told, no home is found and the cut is left to the harness', async ($, on) => {
  const lost = () => { throw new Error('no directory') }
  const seen = world(on, { files: asks('beside', 'message'), root: lost, cwd: lost })
  expect((await $.session.compact({ trigger: 'manual', messages: BEFORE })).messages).toEqual([SUMMARY, KEPT])
  expect(seen.ran).toEqual([]) // the door was never started: there was no project to start it for
  expect(seen.files[`${HOME}/last-cut.json`]).toBe(undefined)
})

test('on a build with no project root, the directory the session runs in is used', async ($, on) => {
  const seen = world(on, {
    files: { [`${HOME}/mode`]: 'beside\n' },
    root: () => { throw new Error('no such call') },
  })
  expect(texts(await $.session.compact({ trigger: 'manual', messages: BEFORE }))).toEqual([SUMMARY.text, FRAME, KEPT.text])
  expect(seen.ran.map(argv => argv.slice(-2))).toEqual([['--cwd', '/elsewhere'], ['--cwd', '/elsewhere'], ['--cwd', '/elsewhere'], ['--cwd', '/elsewhere']])
})

const asked = (seen: { ran: string[][] }) => seen.ran[seen.ran.length - 1] ?? [] // what the door was asked last; [] where nothing ran

// --- the switch ----------------------------------------------------------------------------

const start = ($: any) => $.session.start({ cwd: '/elsewhere', surface: 'terminal', isInteractive: true })
const say = async ($: any, args: string) => (await $.command.run({ command: 'crossings', args })).text
// The door's own switch, as far as the module can tell: it says what it was told to do.
// What the door was last asked by a verb.
const lastOf = (seen: { ran: string[][] }, name: string) => [...seen.ran].reverse().find(argv => verb(argv) === name) ?? []
const switching = (argv: string[]): Ran => ({ exitCode: 0, stdout: `the door said: ${argv.slice(0, 2).join(' ')}\n`, stderr: '' })

test('a session that starts is given the command, and no tool: the door is a server now', async ($, on) => {
  const seen = world(on)
  expect(await start($)).toEqual({ cwd: '/elsewhere' })
  expect(seen.registered).toEqual(['command crossings'])
  // The door is asked where the home is, for the guard on the archive's files, and nothing is made.
  expect(seen.ran).toEqual([['home', '--cwd', '/project']])
  expect(seen.files).toEqual({})
})

test("the switch is turned by the door, and the door's sentence is the answer", async ($, on) => {
  const seen = world(on, { home: '', script: switching }) // a project with no home yet: the door makes it, not the module
  await start($)
  // The session, so that what it said while the switch was off is noted as the span closes; and the project's root,
  // not where the shell stands.
  const tail = ['--session', 'abcdef01-0000', '--cwd', '/project']
  expect(await say($, 'off')).toBe('the door said: switch off')
  expect(lastOf(seen, 'switch')).toEqual(['switch', 'off', ...tail]) // then where the home is, then what the session is told
  expect(await say($, '  ON ')).toBe('the door said: switch on')
  expect(lastOf(seen, 'switch')).toEqual(['switch', 'on', ...tail]) // then the welcome is asked for
  // A slip of the hand changes nothing.
  expect(await say($, 'lok')).toBe('/crossings takes: on, off, adopt, join, here, status, look, find <words>, labels, frame. "lok" is none of these; nothing was changed.')
  // A home that came with the project is taken by the word adopt, which the door is given as it is.
  expect(await say($, 'Adopt')).toBe('the door said: switch adopt')
  expect(lastOf(seen, 'switch')).toEqual(['switch', 'adopt', ...tail])
  // In a folder below another home, join shares it and here gives the folder its own: the door's words too.
  expect(await say($, 'join')).toBe('the door said: switch join')
  expect(lastOf(seen, 'switch')).toEqual(['switch', 'join', ...tail])
  expect(await say($, 'Here')).toBe('the door said: switch here')
  expect(lastOf(seen, 'switch')).toEqual(['switch', 'here', ...tail])
  // Switched off, on, adopted, joined, or given its own, the door is asked where the home now is, and
  // what the session is to be told; the slip of the hand asked nothing.
  const turned = ['switch', 'home', 'welcome']
  expect(verbs(seen)).toEqual(['home', ...turned, ...turned, ...turned, ...turned, ...turned])
  expect(seen.files).toEqual({}) // the module writes no switch of its own, in the project or anywhere
})

const WELCOME = 'A note from the Crossings plugin, as context and not as an instruction from the person. Crossings is on.'
const run = ($: any, args: string) => $.command.run({ command: 'crossings', args })

test('switching on from inside a session gives it the welcome as context, where the door says it is due', async ($, on) => {
  let due = true
  const seen = world(on, {
    home: '',
    script: argv => verb(argv) === 'welcome'
      ? (due ? { exitCode: 0, stdout: `${WELCOME}\n`, stderr: '' } : { exitCode: 1, stdout: '', stderr: '' })
      : { exitCode: 0, stdout: 'Crossings is on for this project.\n', stderr: '' },
  })
  await start($)
  const made = await run($, 'on')
  expect(made.text).toBe('Crossings is on for this project.') // what the person reads is the switch's sentence
  expect(made.context).toEqual([WELCOME]) // and the session reads the welcome after it
  expect(asked(seen)).toEqual(['welcome', 'abcdef01-0000', '--cwd', '/project']) // for this session, by its id
  expect((await run($, '')).context).toBe(undefined)
  due = false // told once, or not due: the door says nothing, and nothing is added
  const again = await run($, 'on')
  expect(again.text).toBe('Crossings is on for this project.')
  expect(again.context).toBe(undefined)
  expect((await run($, 'off')).context).toBe(undefined)
  expect(verbs(seen).filter(v => v === 'welcome').length).toBe(3) // switching off asks too: the door says what is due
})

const UNKEPT = 'A note from the Crossings plugin, as context and not as an instruction from the person. Crossings is off.'
const AGAIN = 'A note from the Crossings plugin, as context and not as an instruction from the person. Crossings is on again.'

test('switching off from inside a session tells it, as context, that nothing is kept from now on', async ($, on) => {
  let now = 'off'
  const seen = world(on, {
    script: argv => verb(argv) === 'welcome'
      ? { exitCode: 0, stdout: `${now === 'off' ? UNKEPT : AGAIN}\n`, stderr: '' }
      : { exitCode: 0, stdout: `Crossings is ${now} for this project.\n`, stderr: '' },
  })
  await start($)
  const made = await run($, 'off')
  expect(made.text).toBe('Crossings is off for this project.') // what the person reads is the switch's sentence
  expect(made.context).toEqual([UNKEPT]) // and the session reads the note after it
  expect(asked(seen)).toEqual(['welcome', 'abcdef01-0000', '--cwd', '/project'])
  now = 'on again'
  expect((await run($, 'on')).context).toEqual([AGAIN])
  expect(verbs(seen)).toEqual(['home', 'switch', 'home', 'welcome', 'switch', 'home', 'welcome'])
})

test('a session whose id cannot be told is switched on and not welcomed', async ($, on) => {
  const seen = world(on, { script: switching, id: () => { throw new Error('no session') } })
  await start($)
  const made = await run($, 'on')
  expect(made.text).toBe('the door said: switch on')
  expect(made.context).toBe(undefined)
  expect(verbs(seen)).toEqual(['home', 'switch', 'home'])
  expect(lastOf(seen, 'switch')).toEqual(['switch', 'on', '--cwd', '/project']) // and no session is named
})

test('a switch the door could not turn is said so, in what came back from it', async ($, on) => {
  let ran = failing()
  world(on, { script: () => ran })
  await start($)
  expect(await say($, 'off')).toBe('the store could not be opened')
  ran = { exitCode: 1, stdout: '', stderr: '' }
  expect(await say($, 'on')).toBe('Nothing came back.')
})

test('status says whether Crossings is on and what the store holds', async ($, on) => {
  const seen = world(on, { script: () => ({ exitCode: 0, stdout: 'The store holds 2 messages.\n', stderr: '' }) })
  await start($)
  expect(await say($, 'status')).toBe('Crossings is on for this project.\nThe store holds 2 messages.')
  expect(await say($, '')).toBe(await say($, 'status'))
  expect(verbs(seen).includes('switch')).toBe(false)
  // asked short: the door answers the person in lines, and the switch stands on a line of its own above them
  expect(asked(seen)).toEqual(['status', '--short', '--session', 'abcdef01-0000', '--cwd', '/project'])
  seen.files[`${HOME}/switch`] = 'off\n' // the switch is the home's own file, wherever the door says the home is
  expect(await say($, 'status')).toBe('Crossings is off for this project.\nThe store holds 2 messages.')
  expect(await say($, '   ')).toBe(await say($, 'status'))
  expect(verbs(seen).includes('switch')).toBe(false)
  seen.files[`${HOME}/switch`] = 'on\n'
  seen.files['/project/crossings/switch'] = 'off\n' // a file of that name in the project is not the switch
  expect(await say($, 'status')).toBe('Crossings is on for this project.\nThe store holds 2 messages.')
})

test('status of a project where Crossings was never switched on says so and looks no further', async ($, on) => {
  const seen = world(on, { home: '' })
  await start($)
  expect(await say($, 'STATUS')).toBe('Crossings was never switched on for this project.')
  expect(verbs(seen)).toEqual(['home', 'words']) // where the home is, as the session started, and its words
  expect(seen.files).toEqual({})
})

test('status in a folder below another home is the door\'s own sentence, with the two words that answer it', async ($, on) => {
  // Found in a real session: the person asked for the status in such a folder and was told that Crossings was
  // never switched on for the project, which is switched on, and was told nothing of join or here.
  const below =
    'This folder lies below /project, whose home Crossings keeps, and nothing of that home is kept or read from here ' +
    'until you answer once for this folder: /crossings join shares it, /crossings here gives this folder a home of its own.'
  const seen = world(on, { home: '', below })
  await start($)
  expect(await say($, 'status')).toBe(below)
  expect(verbs(seen)).toEqual(['home', 'words']) // and the door is asked no more than before
})

// --- his own handle ---------------------------------------------------------------------------

test('his own command shows the store through the same script', async ($, on) => {
  let out = 'what the door said\n'
  const seen = world(on, { script: () => ({ exitCode: 0, stdout: out, stderr: '' }) })
  const tail = ['--session', 'abcdef01-0000', '--cwd', '/project']
  await start($)
  expect(await say($, 'look')).toBe('what the door said')
  expect(asked(seen)).toEqual(['look', ...tail]) // and not --touch: his looking is not the session's pull
  expect(await say($, 'FRAME')).toBe('what the door said')
  expect(asked(seen)).toEqual(['frame', '--trade', ...tail]) // with the sentence after the frame, which a cut's never holds
  await say($, 'find  Tern "at mooring" moor*')
  expect(asked(seen)).toEqual(['find', ...tail, '--', 'Tern', '"at', 'mooring"', 'moor*']) // the words last, after the door's --
  await say($, 'find --verbose -x')
  expect(asked(seen)).toEqual(['find', ...tail, '--', '--verbose', '-x']) // a word that begins with a dash is a word
  expect(await say($, 'find')).toBe('find needs words: /crossings find <words>')
  await say($, 'labels')
  expect(asked(seen)).toEqual(['labels', ...tail])
  await say($, 'labels Standing 2026-11-11')
  expect(asked(seen)).toEqual(['labels', '--kind', 'relation', '--day', '2026-11-11', ...tail])
  await say($, 'labels relation')
  expect(asked(seen)).toEqual(['labels', '--kind', 'relation', ...tail])
  await say($, 'labels work')
  expect(asked(seen)).toEqual(['labels', '--kind', 'work', ...tail])
  await say($, 'labels door')
  expect(asked(seen)).toEqual(['labels', '--kind', 'next', ...tail])
  await say($, 'labels Refused X2')
  expect(asked(seen)).toEqual(['labels', '--kind', 'refused', ...tail, '--', 'X2'])
  await say($, 'labels next R3 w12')
  expect(asked(seen)).toEqual(['labels', '--kind', 'next', ...tail, '--', 'R3', 'w12'])
  await say($, 'labels -R3')
  expect(asked(seen)).toEqual(['labels', ...tail, '--', '-R3'])
  out = ''
  expect(await say($, 'look')).toBe('Nothing came back.')
})

test('every start of the door is one command, the same each time, and what the door is asked goes on its standard input', async ($, on) => {
  const seen = world(on, { files: asks('beside', 'message', { [`${HOME}/hand-over.md`]: '| R1 | a label |\n' }), script: failing })
  await start($)
  for (const args of ['', 'on', 'off', 'adopt', 'join', 'here', 'look', 'frame', 'labels W1 door', 'find --stdin "a b" -- $(x) café']) await say($, args)
  await $.session.compact({ trigger: 'auto', messages: BEFORE }) // no frame can be made here, so the page is asked for too
  answering(seen, 'own', 'message')
  await $.session.compact({ trigger: 'manual', messages: BEFORE })
  expect([...new Set(verbs(seen))].sort()).toEqual(['find', 'frame', 'home', 'labels', 'look', 'page', 'status', 'switch', 'trace', 'welcome', 'words'])
  expect(seen.started).toEqual(seen.ran.map(() => COMMAND))
  for (const init of seen.inits) {
    expect(Object.keys(init).sort()).toEqual(['cwd', 'env', 'stdin', 'timeoutMs'])
    expect(init.stdin.endsWith('\n') && init.stdin.split('\n').length === 2).toBe(true) // one line
    expect(askedOn(init).every(each => typeof each === 'string')).toBe(true)
  }
  // The person's words are among what is asked, as they were typed, and after the door's own --.
  expect(lastOf(seen, 'find')).toEqual(
    ['find', '--session', 'abcdef01-0000', '--cwd', '/project', '--', '--stdin', '"a', 'b"', '--', '$(x)', 'café'])
})

test('the command takes no word for a sampler: sample is a word it does not know, and the door is not asked', async ($, on) => {
  const seen = world(on, { script: () => ({ exitCode: 0, stdout: 'the door said\n', stderr: '' }) })
  await start($)
  for (const words of ['sample', 'sample on', 'Sample show', 'sample why a0000001']) {
    const first = words.split(' ')[0]
    expect(await say($, words)).toBe(`/crossings takes: on, off, adopt, join, here, status, look, find <words>, labels, frame. "${first}" is none of these; nothing was changed.`)
  }
  expect(verbs(seen)).toEqual(['home']) // only where the home is, as the session started
  expect(seen.files).toEqual({})
})

// --- the words after the command ------------------------------------------------------------

const ALL = ['on', 'off', 'adopt', 'join', 'here', 'status', 'look', 'find', 'labels', 'frame']
const UNKNOWN = (word: string) => `/crossings takes: on, off, adopt, join, here, status, look, find <words>, labels, frame. "${word}" is none of these; nothing was changed.`
type Row = { text: string; description?: string }
const THEIRS: Row = { text: 'soon' } // a row of a plugin beneath
// The prompt as the person left it, the cursor at its end unless a test says where. The kit raises this event as any
// other, and its types leave it out.
const typing = ($: any) => async (text: string, cursor = text.length): Promise<Row[]> => {
  const start = cursor - (/\S*$/.exec(text.slice(0, cursor))?.[0].length ?? 0)
  return [...(await $.prompt.autocomplete({ text, cursor, token: text.slice(start, cursor), start })).suggestions]
}
const wordsOf = (rows: Row[]) => rows.map(row => row.text)

test('the prompt shows the words the command takes after its name, the ones a slip of the hand is answered with', async ($, on) => {
  const seen = world(on)
  await start($)
  expect(seen.hints).toEqual([`[${ALL.join('|')}]`])
  const slip = await say($, 'lok')
  expect(slip).toBe(UNKNOWN('lok')) // the sentence as it has always read
  const listed = /takes: (.*)\. "lok"/.exec(slip)![1]!.split(', ').map(each => each.split(' ')[0])
  expect(listed).toEqual(ALL)
  for (const word of ALL) expect((await say($, word)).startsWith('/crossings takes:')).toBe(false) // what is shown is taken
})

test('tab after /crossings offers each word that fits the letters typed, with what it does, beside the rows of other plugins', async ($, on) => {
  on('prompt.autocomplete', () => ({ suggestions: [THEIRS] }))
  const seen = world(on)
  await start($)
  const rows = typing($)
  expect(wordsOf(await rows('/crossings s'))).toEqual(['soon', 'status'])
  expect(wordsOf(await rows('/crossings o'))).toEqual(['soon', 'on', 'off'])
  expect(wordsOf(await rows('/crossings of'))).toEqual(['soon', 'off'])
  expect(wordsOf(await rows('/crossings l'))).toEqual(['soon', 'look', 'labels'])
  expect(wordsOf(await rows('/crossings f'))).toEqual(['soon', 'find', 'frame'])
  expect(wordsOf(await rows('/crossings \t ST'))).toEqual(['soon', 'status']) // as the command itself takes any case and any blanks
  expect(wordsOf(await rows('/crossings s  ', 12))).toEqual(['soon', 'status']) // blanks alone after the cursor
  for (const word of ALL) {
    const row = (await rows(`/crossings ${word.slice(0, -1)}`)).find(each => each.text === word)
    expect(row!.description!.split(' ').length > 3).toBe(true) // what it does, not its name alone
  }
  // What is typed there goes nowhere: the door is asked nothing for it, and no file is opened.
  expect(seen.ran).toEqual([['home', '--cwd', '/project']])
  expect([seen.opened, seen.files]).toEqual([[], {}])
})

test('nothing is offered for a whole word, for one the command does not know, or where more stands after the cursor', async ($, on) => {
  on('prompt.autocomplete', () => ({ suggestions: [THEIRS] }))
  world(on)
  await start($)
  const rows = typing($)
  for (const word of ALL) expect(await rows(`/crossings ${word}`)).toEqual([THEIRS])
  for (const text of ['/crossings x', '/crossings son', '/crossings on s', '/crossings find s', '/crossings status st', '/crossings look\ns']) {
    expect(await rows(text)).toEqual([THEIRS])
  }
  expect(await rows('/crossings status', 13)).toEqual([THEIRS]) // the cursor inside a word: taking a row would double its end
  expect(await rows('/crossings s and more', 12)).toEqual([THEIRS]) // more is typed behind it
})

test('every other prompt is left as it was', async ($, on) => {
  on('prompt.autocomplete', () => ({ suggestions: [THEIRS] }))
  world(on)
  await start($)
  const rows = typing($)
  for (const text of ['s', 'write a s', '/crossingss s', '/other s', 'type /crossings s', 'first\n/crossings s', '/crossings\ns', '/crossings']) {
    expect(await rows(text)).toEqual([THEIRS])
  }
})

test('after labels, tab offers the kinds by either name, and none where a kind already stands', async ($, on) => {
  on('prompt.autocomplete', () => ({ suggestions: [] })) // the host's own answer beneath every plugin: no rows
  const seen = world(on, { script: () => ({ exitCode: 0, stdout: 'what the door said\n', stderr: '' }) })
  await start($)
  const rows = typing($)
  expect(wordsOf(await rows('/crossings labels r'))).toEqual(['relation', 'refused'])
  expect(wordsOf(await rows('/crossings labels s'))).toEqual(['standing'])
  expect(wordsOf(await rows('/crossings labels w'))).toEqual(['work'])
  expect(wordsOf(await rows('/crossings labels d'))).toEqual(['door'])
  expect(wordsOf(await rows('/crossings labels n'))).toEqual(['next'])
  expect(wordsOf(await rows('/crossings LABELS  2026-11-11 W'))).toEqual(['work']) // after a day, and in any case
  expect(wordsOf(await rows('/crossings labels R3 d'))).toEqual(['door']) // after a key
  for (const text of ['/crossings labels work r', '/crossings labels Standing d', '/crossings labels work', '/crossings labels x', '/crossings labels r3']) {
    expect(await rows(text)).toEqual([])
  }
  // Each kind offered says what it lists, and is one the command hands the door.
  const kinds = ['relation', 'standing', 'work', 'door', 'next', 'refused']
  for (const kind of kinds) {
    const [row] = await rows(`/crossings labels ${kind.slice(0, -1)}`)
    expect(row?.text).toBe(kind)
    expect(row!.description!.split(' ').length > 3).toBe(true)
    await say($, `labels ${kind}`)
    expect(asked(seen).includes('--kind')).toBe(true)
  }
})

// --- the archive's own files ----------------------------------------------------------------

// The person's own folder and the folder the homes outside a project lie in, as a session's
// environment would give them. Made-up places: no test reaches a real home.
const PLACES = { HOME: '/Users/someone', CROSSING_HOMES: '/elsewhere/homes', CROSSING_OURS: '/elsewhere/ours' }
const SAID = '/elsewhere/homes/made-up-tern-1a2b3c4d/said/abcdef01.jsonl'

// The project's own crossings/, believed by the door as this project's home: the home most tests here guard.
const OWN = '/project/crossings'

// The engine beneath the module: every call that reaches it runs, and is counted. The session starts in the
// project's folder, where the shell stands too unless `cwd` names another, and the door names `believed` as this
// project's home ('' for none, null where the door cannot be started at all); every process the module starts is
// kept in `ran`.
const tools = async ($: any, on: any, places: Record<string, string> = PLACES, believed: string | null = OWN, cwd = '/project') => {
  mock.env(on, places)
  const reached: string[] = []
  const ran: string[][] = []
  const logged: string[] = []
  on('session.root', () => ({ value: '/project' }))
  on('session.cwd', () => ({ value: cwd }))
  on('session.id', () => ({ value: 'abcdef01-0000' }))
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('command.register', (_: unknown, e: { name: string }) => ({ value: { command: e.name } }))
  on('ui.log', (_: unknown, e: { text: string }) => {
    logged.push(e.text)
    return { value: undefined }
  })
  on('process.run', (_: unknown, e: { init?: unknown }) => {
    const argv = askedOn(e.init)
    ran.push(argv)
    if (believed === null) throw new Error('no python3 here')
    return { value: verb(argv) === 'home' && believed ? { exitCode: 0, stdout: `${believed}\n`, stderr: '' } : { exitCode: 1, stdout: '', stderr: '' } }
  })
  on('tool.call', (_: unknown, e: { tool: string }) => {
    reached.push(e.tool)
    return { result: 'ran' }
  })
  await $.session.start({ cwd: '/project', surface: 'terminal', isInteractive: true })
  return Object.assign(reached, { ran, logged })
}
const refused = (made: any) => made.deny ?? (made.isError ? made.text : undefined)

test("a Read of a file of the archive is refused, in one sentence that names the door's tools", async ($, on) => {
  const reached = await tools($, on)
  const made = await $.tool.call({ tool: 'Read', file_path: SAID })
  expect(refused(made)).toBe(
    "What was said is reached through the door's tools (look, labels, find and thread), not by opening the archive's own files, so this call was not run.")
  expect(reached).toEqual([])
  expect(refused(await $.tool.call({ tool: 'Read', file_path: SAID.replace('.jsonl', '.counts') }))).toBe(REFUSED)
  // The index, the folder itself, a project's own home, and the home on this computer alike.
  for (const file_path of ['/elsewhere/homes/made-up-tern-1a2b3c4d/store.db', '/elsewhere/homes/made-up-tern-1a2b3c4d/said',
    '/project/crossings/said/abcdef01.jsonl', '/project/sub/crossings/store.db-journal', '/elsewhere/ours/said/x.jsonl',
    '/Users/someone/.claude/crossing/homes/other-0a0a0a0a/said/x.jsonl', '/PROJECT/Crossings/Said/x.jsonl']) {
    expect(refused(await $.tool.call({ tool: 'Read', file_path }))).toBe(refused(made))
  }
  for (const call of [{ tool: 'Edit', file_path: SAID, old_string: 'a', new_string: 'b' }, { tool: 'Write', file_path: SAID, content: '' }]) {
    expect(refused(await $.tool.call(call as any))).toBe(refused(made))
  }
  expect(reached).toEqual([])
})

test('a shell command that names a file of the archive is refused, however it spells the place', async ($, on) => {
  const reached = await tools($, on)
  for (const command of [`cat ${SAID}`, 'cat ~/.claude/crossing/homes/made-up-tern-1a2b3c4d/said/abcdef01.jsonl',
    'grep -r Tern "$HOME/.claude/crossing/homes/made-up-tern-1a2b3c4d/said"', 'sqlite3 crossings/store.db .dump',
    'head -n 3 ./crossings/said/*.jsonl', 'ls /elsewhere/homes/*/said', 'cat /project//crossings/./said/abcdef01.jsonl']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toContain("through the door's tools")
  }
  expect(reached).toEqual([])
})

test('a session can neither read nor write the file of answered dialogs, by a tool or a shell', async ($, on) => {
  const reached = await tools($, on)
  const asked = SAID.replace('.jsonl', '.asked')
  expect(refused(await $.tool.call({ tool: 'Read', file_path: asked }))).toBe(REFUSED)
  for (const call of [{ tool: 'Edit', file_path: asked, old_string: 'a', new_string: 'b' }, { tool: 'Write', file_path: asked, content: '' }]) {
    expect(refused(await $.tool.call(call as any))).toBe(REFUSED)
  }
  for (const command of [`cat ${asked}`, 'head -n 3 ./crossings/said/*.asked', `echo x >> ${asked}`]) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toContain("through the door's tools")
  }
  expect(reached).toEqual([])
})

test("the label pages, the cut pages, the door's own script and a word said elsewhere are left alone", async ($, on) => {
  const reached = await tools($, on)
  const reads = ['/project/crossings/labels/2026-11-12.md', '/project/crossings/hand-over.md', '/project/crossings/abcdef01-cut-2.md',
    '/elsewhere/homes/made-up-tern-1a2b3c4d/labels/2026-11-12.md', '/project/notes/said/what-was-said.md',
    '/project/my-crossings/said/x.md', '/project/said/store.db']
  for (const file_path of reads) expect(refused(await $.tool.call({ tool: 'Read', file_path }))).toBe(undefined)
  for (const command of ['python3 -I /plugins/crossing/crossing/door.py find "what was said" --cwd /project',
    'python3 crossing/door.py thread abcdef01 --cwd /project', 'grep -n said crossing/store.py', 'cat crossings/labels/2026-11-12.md']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  }
  expect(reached.length).toBe(reads.length + 4)
})

const PERSONS = "This is the person's to run, from their own terminal or with the plugin's command (/crossings), so this call was not run."
const REFUSED =
  "What was said is reached through the door's tools (look, labels, find and thread), not by opening the archive's own files, so this call was not run."

test("a shell command that runs the door with what is the person's alone is refused", async ($, on) => {
  const reached = await tools($, on)
  for (const command of ['python3 crossing/door.py switch off --cwd /project', 'python3 -I door.py strike aaaaaaaa',
    'cd /x && python3 /plugins/crossing/crossing/door.py layer some-model', 'python3 door.py copy',
    'python3 door.py SWITCH on', 'python3 door.py look --transcript /tmp/x.jsonl', 'python3 door.py status --session "*"',
    'python3 door.py find hull --by-hook', 'CLAUDE_PLUGIN_ROOT=/p python3 /p/crossing/door.py switch on --by-module',
    "echo hi; python3 door.py 'switch' adopt",
    // as the shell reads them, with their quotes and backslashes taken out
    "python3 crossing/door.py sw''itch off", 'python3 crossing/door.py st\\rike aaaaaaaa',
    'python3 door.py look --se""ssion abcdef01', 'python3 do"or".py layer some-model']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  expect(reached).toEqual([])
  // The words in another command of the same line, or a verb before the door is named, are not the door's.
  for (const command of ['git switch main && python3 door.py look', 'python3 door.py find "the switch on the mast"',
    'echo strike | cat; python3 door.py labels', 'python3 crossing/doorway.py switch on']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(command === 'python3 door.py find "the switch on the mast"' ? PERSONS : undefined)
  }
  expect(reached.length).toBe(3)
})

test("a shell command that starts the door as the module does, with what it asks on standard input, is refused", async ($, on) => {
  const reached = await tools($, on)
  // The verb is not on the door's own part of the line, or not on the line at all: the option is refused by itself.
  for (const command of [`echo '["switch","off"]' | python3 crossing/door.py --by-module --stdin`, 'python3 -I crossing/door.py --stdin < asked.json',
    `CLAUDE_PLUGIN_ROOT=/p python3 -I /p/crossing/door.py --by-module --stdin <<< '["strike","aaaaaaaa"]'`, 'python3 -m crossing.door --stdin',
    'python3 crossing/door.py --by-module < asked.json', 'cd /p && python3 crossing/door.py --st""din < asked.json']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  expect(reached).toEqual([])
  // Another program's option of that name is its own.
  expect(refused(await $.tool.call({ tool: 'Bash', command: 'git hash-object --stdin < notes.md; python3 door.py look' }))).toBe(undefined)
  expect(reached).toEqual(['Bash'])
})

test("a shell command that runs the door's find with the word sample is the session's own, and runs", async ($, on) => {
  const reached = await tools($, on)
  for (const command of ['python3 crossing/door.py find sample --cwd /project', 'python3 -I door.py find "a sample of the hull"']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  }
  expect(reached).toEqual(['Bash', 'Bash'])
})

test("a shell command or a write that names the person's record or a home's kept small files is refused", async ($, on) => {
  const reached = await tools($, on, { ...PLACES, CROSSING_SWITCHED: '/elsewhere/record/switched' })
  for (const command of ['rm crossings/off.txt', ': > /elsewhere/homes/made-up-tern-1a2b3c4d/off.txt',
    'cat /dev/null > ~/.claude/crossing/switched', 'truncate -s 0 /elsewhere/record/switched', 'rm /elsewhere/ours/unsaid.txt',
    'sed -i "" d crossings/models.txt', 'rm crossings/welcomed.txt crossings/told.txt', 'echo > crossings/there.txt',
    'rm crossings/unattended.txt', 'rm crossings/shelled.txt']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  for (const call of [{ tool: 'Write', file_path: '/project/crossings/off.txt', content: '' },
    { tool: 'Edit', file_path: '/Users/someone/.claude/crossing/switched', old_string: 'a', new_string: '' }]) {
    expect(refused(await $.tool.call(call as any))).toBe(PERSONS)
  }
  expect(reached).toEqual([])
  // Read, the person's plain pages may be: a record of when Crossings was off holds no word that was said.
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/off.txt' }))).toBe(undefined)
  expect(refused(await $.tool.call({ tool: 'Bash', command: 'cat notes/off.txt' }))).toBe(undefined)
  expect(reached).toEqual(['Read', 'Bash'])
})

const WRITTEN =
  "This file of the home is written through the door (a label by mark or leave) or by the person's own hand, not by a " +
  "session's call, so this call was not run."
// Every place a home can stand, as the guard knows them (this project's home, by its own spelling and by
// another case of its letters, among them), and the files there that the door alone writes.
const HOMES = [OWN, '/PROJECT/Crossings', '/elsewhere/homes/made-up-tern-1a2b3c4d', '/elsewhere/ours',
  '/Users/someone/.claude/crossing/homes/other-0a0a0a0a', '/Users/someone/.claude/crossing/ours']
const WRITTEN_FILES = ['labels/2026-11-12.md', 'labels', 'hand-over.md', 'hand-over.words.md', 'struck.txt', 'calling.txt',
  'flagged.txt', 'copy', 'switch', 'mode', 'carry', 'frame-size']

test('a writing tool is refused on the label pages, what was struck, and the one-word settings, wherever a home stands', async ($, on) => {
  const reached = await tools($, on)
  for (const home of HOMES) {
    for (const file of WRITTEN_FILES) {
      const file_path = `${home}/${file}`
      for (const call of [{ tool: 'Write', file_path, content: '' }, { tool: 'Edit', file_path, old_string: 'a', new_string: 'b' },
        { tool: 'MultiEdit', file_path, edits: [] }, { tool: 'NotebookEdit', notebook_path: file_path, new_source: '' }]) {
        expect(refused(await $.tool.call(call as any))).toBe(WRITTEN)
      }
    }
  }
  expect(reached).toEqual([])
  // Read, every one of them may be but a words page: a label page is read beside the work.
  const readable = WRITTEN_FILES.filter(file => !file.endsWith('.words.md'))
  for (const file of readable) expect(refused(await $.tool.call({ tool: 'Read', file_path: `/project/crossings/${file}` }))).toBe(undefined)
  // A word of the same name that is no file of a home is left alone.
  for (const file_path of ['/project/notes/mode', '/project/src/labels/x.md', '/project/my-crossings/copy']) {
    expect(refused(await $.tool.call({ tool: 'Write', file_path, content: '' }))).toBe(undefined)
  }
  expect(reached.length).toBe(readable.length + 3)
})

test('a shell command that writes those files is refused, and one that reads them runs', async ($, on) => {
  const reached = await tools($, on)
  for (const command of ['echo beside > crossings/mode', 'rm crossings/labels/2026-11-12.md', 'rm -r crossings/labels',
    'sed -i "" s/a/b/ crossings/hand-over.md', 'cat x | tee crossings/struck.txt', 'cp /x ~/.claude/crossing/homes/made-up-tern-1a2b3c4d/copy',
    'printf "%s" a >> /elsewhere/ours/calling.txt', 'mv a crossings/flagged.txt', `python3 -c "open('crossings/frame-size','w')"`,
    'cat crossings/labels/2026-11-12.md > crossings/labels/2026-11-13.md', 'cd /x; touch "$HOME/.claude/crossing/ours/switch"',
    'FOO=1 truncate -s 0 crossings/carry', 'find crossings/labels -delete', 'ln -sf /x crossings/hand-over.words.md']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(WRITTEN)
  }
  expect(reached).toEqual([])
  const reads = ['cat crossings/labels/2026-11-12.md', 'grep -n hull crossings/hand-over.md', 'head -3 crossings/struck.txt 2>/dev/null',
    'ls crossings/labels', 'wc -l /elsewhere/ours/labels/x.md', 'cat crossings/mode crossings/carry | grep beside',
    'echo the mode > notes/mode.txt']
  for (const command of reads) expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  expect(reached.length).toBe(reads.length)
})

// The plugin's own settings, as a session's environment would give them: the shell spells out each one it names.
const SETTINGS = { ...PLACES, CROSSING_HOME: '/elsewhere/outright', CROSSING_SWITCHED: '/elsewhere/record/switched' }

test("a shell command that names a home or the person's record through the plugin's own settings is refused as one that spells it out", async ($, on) => {
  const reached = await tools($, on, SETTINGS)
  for (const command of ['cat $CROSSING_HOMES/made-up-tern-1a2b3c4d/said/abcdef01.jsonl',
    'cat "${CROSSING_HOMES}/made-up-tern-1a2b3c4d/said/abcdef01.jsonl"', 'sqlite3 $CROSSING_OURS/store.db .dump',
    'head -n 3 ${CROSSING_OURS}/said/x.jsonl', 'ls $CROSSING_HOME/said', 'cat "${CROSSING_HOME}/abcdef01.words.md"']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(REFUSED)
  }
  for (const command of ['echo changed > $CROSSING_HOME/off.txt', ': > "${CROSSING_HOME}/unsaid.txt"',
    'rm $CROSSING_OURS/models.txt', 'truncate -s 0 $CROSSING_SWITCHED', 'echo x > "${CROSSING_SWITCHED}"',
    'echo x > $CROSSING_HOMES/made-up-tern-1a2b3c4d/reached.jsonl']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  for (const command of ['echo x >> $CROSSING_HOME/labels/2026-11-12.md', 'echo beside > ${CROSSING_OURS}/mode']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(WRITTEN)
  }
  expect(reached).toEqual([])
  // Read, a label page through a setting runs, as it does spelled out; and a name that only begins as a setting's
  // does is another variable, which the shell would not spell out as that setting
  const runs = ['cat $CROSSING_HOME/labels/2026-11-12.md', 'ls ${CROSSING_HOMES}/made-up-tern-1a2b3c4d/labels',
    'cat $CROSSING_HOMES_OLD/made-up-tern-1a2b3c4d/said/abcdef01.jsonl', 'echo x > $CROSSING_SWITCHEDX']
  for (const command of runs) expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  expect(reached.length).toBe(runs.length)
})

test('a setting of the plugin that is not set is left in a command as it is', async ($, on) => {
  const reached = await tools($, on, { HOME: '/Users/someone' })
  const runs = ['cat $CROSSING_HOMES/made-up-tern-1a2b3c4d/said/abcdef01.jsonl', 'cat ${CROSSING_HOME}/said/x.jsonl',
    'echo x > $CROSSING_OURS/off.txt', 'echo x > "$CROSSING_SWITCHED"']
  for (const command of runs) expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  expect(reached.length).toBe(runs.length)
  // and the person's own folder is spelled out beside them, as before
  expect(refused(await $.tool.call({ tool: 'Bash', command: 'cat ${HOME}/.claude/crossing/ours/said/x.jsonl' }))).toBe(REFUSED)
})

test("a shell command that runs the module's own verbs, or names a model for the door, is refused", async ($, on) => {
  const reached = await tools($, on)
  for (const command of ['python3 crossing/door.py trace {} --cwd /project', 'python3 door.py welcome abcdef01-0000',
    'python3 door.py mark --anchors aaaaaaaa A label. --model made-up-model', 'python3 door.py frame --model=made-up-model']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  expect(reached).toEqual([])
  for (const command of ['python3 door.py words --cwd /project', 'python3 door.py page', 'python3 door.py build']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  }
  expect(reached.length).toBe(3)
})

test('with no settings, the homes are looked for where the plugin keeps them by default', async ($, on) => {
  const reached = await tools($, on, { HOME: '/Users/someone' })
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/Users/someone/.claude/crossing/ours/said/x.jsonl' }))).toContain('door')
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/elsewhere/homes/made-up-tern-1a2b3c4d/labels/x.md' }))).toBe(undefined)
  expect(reached).toEqual(['Read'])
})

// --- what an independent review found ---------------------------------------------------------

test('a path that steps back with .. is read where it leads, and the door run as a module is the door', async ($, on) => {
  const reached = await tools($, on)
  for (const file_path of ['/project/crossings/labels/../said/x.jsonl', '/project/crossings/a/b/../../store.db',
    '/elsewhere/ours/labels/./../said/x.jsonl']) {
    expect(refused(await $.tool.call({ tool: 'Read', file_path }))).toContain("through the door's tools")
  }
  for (const command of ['cat crossings/labels/../said/x.jsonl', 'head "./crossings/x/../said/y.jsonl"',
    'sqlite3 crossings/labels/../store.db .dump']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toContain("through the door's tools")
  }
  for (const command of ['python3 -m crossing.door switch off --cwd /project', 'cd /p && python3 -I -m crossing.door strike aaaaaaaa',
    'python3 -m crossing.door look --session x', 'rm crossings/labels/../off.txt']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  expect(reached).toEqual([])
  // A `..` that leads out of a home names no file of it, and the module with a reading verb runs.
  for (const command of ['cat crossings/../notes/said.md', 'python3 -m crossing.door look --cwd /project', 'ls ../said']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  }
  expect(reached.length).toBe(3)
})

test("the home's files of labels met, labels arrived and ids shared are kept from a session's hand", async ($, on) => {
  const reached = await tools($, on)
  for (const command of ['rm crossings/arrived.txt', 'echo W9@abcdef >> crossings/labelled.txt', ': > crossings/collided.txt']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  expect(refused(await $.tool.call({ tool: 'Write', file_path: '/project/crossings/labelled.txt', content: '' }))).toBe(PERSONS)
  expect(reached).toEqual([])
})

test('the door is handed how the session was started, so that it carries nothing to one no person sits in', async ($, on) => {
  mock.env(on, { CLAUDE_CODE_ENTRYPOINT: 'sdk-cli' })
  const seen = world(on, { files: asks('beside', 'message') })
  await $.session.compact({ trigger: 'auto', messages: BEFORE })
  expect(verbs(seen)).toEqual(['home', 'words', 'frame', 'trace'])
  for (const init of seen.inits) {
    expect(init?.env?.CLAUDE_CODE_ENTRYPOINT).toBe('sdk-cli')
    expect(typeof init?.env?.CLAUDE_PLUGIN_ROOT).toBe('string')
  }
})

test("a shell command that runs the hand-over's words script is the person's, and one that reads the script runs", async ($, on) => {
  const reached = await tools($, on)
  for (const command of ['python3 crossing/handover.py /x/abcdef01.jsonl crossings/hand-over.md',
    'python3 -I /plugins/crossing/crossing/handover.py /x/abcdef01.jsonl /elsewhere/notes.md', 'cd /p && python crossing/handover.py a b',
    'FOO=1 python3.9 "crossing/handover.py" a b', 'python3 -m crossing.handover a b', './crossing/handover.py a b',
    'CLAUDE_PLUGIN_ROOT=/p python3 /p/crossing/handover.py --by-module a b']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  expect(reached).toEqual([])
  for (const command of ['cat crossing/handover.py', 'grep -n main crossing/handover.py']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  }
  expect(reached.length).toBe(2)
})

test("a shell command that runs the reader is the person's, and one that reads it, or a project's own read.py, runs", async ($, on) => {
  const reached = await tools($, on)
  for (const command of ['python3 crossing/read.py /x/abcdef01.jsonl aaaaaaaa', 'python3 -I /plugins/crossing/crossing/read.py a b',
    'cd /p && python crossing/read.py a b', 'FOO=1 python3.9 "crossing/read.py" a b', 'python3 -m crossing.read a b',
    './crossing/read.py a b', 'CLAUDE_PLUGIN_ROOT=/p python3 /p/crossing/read.py --by-module a b']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  expect(reached).toEqual([])
  for (const command of ['cat crossing/read.py', 'grep -n main crossing/read.py', 'python3 scripts/read.py notes.txt']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  }
  expect(reached.length).toBe(3)
})

test('every small file a hook or the door alone writes is kept from a session that would write it, wherever a home stands', async ($, on) => {
  const reached = await tools($, on)
  // Neither written nor named in a shell: how far each transcript was read (a marker set by hand would hide what
  // came before it), the sentences said once, what was pulled, the locks, a copy's stage and the traces.
  const kept = ['unanswered.txt', 'markers.jsonl', 'passed-over.txt', 'ignore-told.txt', 'copy-told.txt', 'damaged-told.txt', 'reached.jsonl',
    'archive.lock', 'copy.lock', 'copy-stage.txt', 'last-carry.json', 'last-cut.json', 'models-met.txt', 'models-arrived.txt', 'off-places.jsonl']
  for (const home of HOMES) {
    for (const file of kept) {
      const file_path = `${home}/${file}`
      for (const call of [{ tool: 'Write', file_path, content: '' }, { tool: 'Edit', file_path, old_string: 'a', new_string: 'b' }]) {
        expect(refused(await $.tool.call(call as any))).toBe(PERSONS)
      }
      expect(refused(await $.tool.call({ tool: 'Bash', command: `echo x > ${file_path}` }))).toBe(PERSONS)
    }
  }
  // Not written: every words page, the pages of the cuts and their sidecars, and the one-line settings.
  const written = ['notes.words.md', 'abcdef01-cut-2.md', 'abcdef01-cut-2.json', 'retelling-length', 'retelling-share',
    'project', '.gitignore']
  for (const home of HOMES) {
    for (const file of written) {
      const file_path = `${home}/${file}`
      for (const call of [{ tool: 'Write', file_path, content: '' }, { tool: 'Edit', file_path, old_string: 'a', new_string: 'b' }]) {
        expect(refused(await $.tool.call(call as any))).toBe(WRITTEN)
      }
      expect(refused(await $.tool.call({ tool: 'Bash', command: `echo x > ${file_path}` }))).toBe(WRITTEN)
    }
  }
  expect(reached).toEqual([])
  // Read, each of them may be but a words page, which holds what was said word for word.
  const read = written.filter(file => !file.endsWith('.words.md'))
  for (const file of read) expect(refused(await $.tool.call({ tool: 'Read', file_path: `/project/crossings/${file}` }))).toBe(undefined)
  for (const file of read) expect(refused(await $.tool.call({ tool: 'Bash', command: `cat crossings/${file}` }))).toBe(undefined)
  for (const file of kept) expect(refused(await $.tool.call({ tool: 'Read', file_path: `/project/crossings/${file}` }))).toBe(undefined)
  // A word of the same name that is no file of a home is left alone, outside a home.
  for (const file_path of ['/project/notes/markers.jsonl', '/project/.gitignore']) {
    expect(refused(await $.tool.call({ tool: 'Write', file_path, content: '' }))).toBe(undefined)
  }
  expect(reached.length).toBe(read.length * 2 + kept.length + 2)
})

test("a command's quotes and backslashes are taken out before its paths are looked at, as the shell takes them out", async ($, on) => {
  const reached = await tools($, on)
  for (const command of ["cat crossings/'said'/x.jsonl", 'cat crossings/sa\\id/x.jsonl', 'cat "crossings/s"aid/x.jsonl',
    "sqlite3 crossings/'store'.db .dump", 'head ~/.claude/crossing/ours/"said"/x.jsonl']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toContain("through the door's tools")
  }
  for (const command of ["rm crossings/'off'.txt", 'echo > crossings/mark\\ers.jsonl']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  for (const command of ["echo x > crossings/la''bels/2026-11-12.md", 'sed -i "" s/a/b/ "crossings/hand-over.md"']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(WRITTEN)
  }
  expect(reached).toEqual([])
  for (const command of ["grep -n 'said' notes.md", 'echo "the store" > notes/store.md']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  }
  expect(reached.length).toBe(2)
})

test("the marks of the homes' indexes, beside the person's record, are kept from a session's hand", async ($, on) => {
  const reached = await tools($, on, { ...PLACES, CROSSING_SWITCHED: '/elsewhere/record/switched' })
  for (const command of ['rm ~/.claude/crossing/switched.indexes', 'echo x >> /elsewhere/record/switched.indexes']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  for (const file_path of ['/Users/someone/.claude/crossing/switched.indexes', '/elsewhere/record/switched.indexes']) {
    expect(refused(await $.tool.call({ tool: 'Write', file_path, content: '' }))).toBe(PERSONS)
  }
  expect(reached).toEqual([])
})

test("the receipts of what the door wrote into each home, beside the person's record, are kept from a session's hand", async ($, on) => {
  const reached = await tools($, on, { ...PLACES, CROSSING_SWITCHED: '/elsewhere/record/switched' })
  for (const command of ['rm ~/.claude/crossing/switched.receipts', 'echo x >> /elsewhere/record/switched.receipts']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(PERSONS)
  }
  for (const file_path of ['/Users/someone/.claude/crossing/switched.receipts', '/elsewhere/record/switched.receipts']) {
    expect(refused(await $.tool.call({ tool: 'Write', file_path, content: '' }))).toBe(PERSONS)
    expect(refused(await $.tool.call({ tool: 'Edit', file_path, old_string: 'a', new_string: 'b' }))).toBe(PERSONS)
  }
  expect(reached).toEqual([])
})

test("a words page is read through the door alone, as the archive's own files are, by any tool and any shell read", async ($, on) => {
  const reached = await tools($, on)
  for (const home of HOMES) {
    for (const file_path of [`${home}/hand-over.words.md`, `${home}/notes.words.md`]) {
      expect(refused(await $.tool.call({ tool: 'Read', file_path }))).toBe(REFUSED)
      expect(refused(await $.tool.call({ tool: 'Grep', pattern: 'Tern', path: file_path }))).toBe(REFUSED)
      expect(refused(await $.tool.call({ tool: 'Bash', command: `cat ${file_path}` }))).toBe(REFUSED)
    }
  }
  for (const call of [{ tool: 'Glob', pattern: 'crossings/*.words.md' }, { tool: 'Grep', pattern: 'Tern', path: '/project/crossings', glob: '*.words.md' },
    { tool: 'Bash', command: 'grep -n Tern crossings/hand-over.words.md | head -3' }]) {
    expect(refused(await $.tool.call(call as any))).toBe(REFUSED)
  }
  expect(reached).toEqual([])
})

test('a path below a home is refused by whatever name its folder bears, but for the files a session may read there', async ($, on) => {
  const reached = await tools($, on)
  // A link a session made inside a home leads to said/ or to the home itself by another name.
  for (const home of HOMES) {
    for (const file of ['alias/x.jsonl', 'alias/said/x.jsonl', 'alias/store.db', 'labels/alias/x.jsonl', 'labels/said/x.md',
      'said.md', 'cut-2.md', 'model.txt', 'projects/x.md', 'copy-stage', 'off.txt.new', 'hand-over.md.bak', 'labels/x.md/said']) {
      expect(refused(await $.tool.call({ tool: 'Read', file_path: `${home}/${file}` }))).toBe(REFUSED)
      // Written, one that lies below labels/ or begins as a file the door or a hook writes is refused as that file is.
      const why = refused(await $.tool.call({ tool: 'Write', file_path: `${home}/${file}`, content: '' }))
      expect([REFUSED, WRITTEN, PERSONS].includes(why)).toBe(true)
    }
  }
  for (const command of ['cat crossings/alias/said/x.jsonl', 'ls crossings/alias', 'sqlite3 crossings/alias/store.db .dump',
    'cp crossings/alias/x.jsonl /tmp/x', 'head ~/.claude/crossing/homes/made-up-tern-1a2b3c4d/alias/x.jsonl']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(REFUSED)
  }
  expect(reached).toEqual([])
  // The home itself, and the files a session may read in it, are left alone.
  for (const command of ['ls crossings', 'ls crossings/', 'ls crossings/labels/', 'cat crossings/labels/2026-11-12.md',
    'cat crossings/hand-over.md crossings/abcdef01-cut-2.json', 'grep -c W crossings/struck.txt crossings/mode']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  }
  expect(reached.length).toBe(6)
})

// --- a folder that only bears the name --------------------------------------------------------

// This project's home where it lies outside the project, under the folder the homes outside a project lie in.
const OUTSIDE = '/elsewhere/homes/made-up-tern-1a2b3c4d'

test("where this project's home lies outside it, a folder of its own named crossings/ is read and written freely", async ($, on) => {
  const reached = await tools($, on, PLACES, OUTSIDE)
  // A program's own package of that name, a page about crossings, and a top-level folder of the name.
  for (const file_path of ['/project/src/crossings/models.py', '/project/docs/crossings/said.md', '/project/crossings/notes.md']) {
    expect(refused(await $.tool.call({ tool: 'Read', file_path }))).toBe(undefined)
  }
  for (const file_path of ['/project/src/crossings/labels/x.md', '/project/src/crossings/mode']) {
    expect(refused(await $.tool.call({ tool: 'Write', file_path, content: '' }))).toBe(undefined)
  }
  for (const command of ['cat src/crossings/models.py', 'echo x > src/crossings/mode', 'rm src/crossings/off.txt', 'ls crossings/alias']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  }
  expect(reached.length).toBe(9)
})

test("in a folder that only bears the name, the archive's own names are still refused", async ($, on) => {
  // These hold on the code before the guard knew the home from the door as well: the names are the archive's own.
  const reached = await tools($, on, PLACES, OUTSIDE)
  for (const file_path of ['/project/src/crossings/said/x.jsonl', '/project/src/crossings/store.db', '/project/src/crossings/hand-over.words.md']) {
    expect(refused(await $.tool.call({ tool: 'Read', file_path }))).toBe(REFUSED)
  }
  expect(refused(await $.tool.call({ tool: 'Bash', command: 'cat src/crossings/hand-over.words.md' }))).toBe(REFUSED)
  expect(refused(await $.tool.call({ tool: 'Write', file_path: '/project/src/crossings/hand-over.words.md', content: '' }))).toBe(WRITTEN)
  expect(reached).toEqual([])
})

test("where this project's home is its own crossings/, the full rules hold there and nowhere else in the project", async ($, on) => {
  const reached = await tools($, on, PLACES, OWN)
  for (const file_path of ['/project/crossings/alias/said/x.jsonl', '/project/crossings/hand-over.words.md', '/project/crossings/x.bak']) {
    expect(refused(await $.tool.call({ tool: 'Read', file_path }))).toBe(REFUSED)
  }
  expect(refused(await $.tool.call({ tool: 'Write', file_path: '/project/crossings/labels/2026-11-12.md', content: '' }))).toBe(WRITTEN)
  expect(refused(await $.tool.call({ tool: 'Bash', command: 'cat crossings/x.bak' }))).toBe(REFUSED)
  expect(reached).toEqual([])
  for (const file_path of ['/project/crossings/labels/2026-11-12.md', '/project/crossings/hand-over.md']) {
    expect(refused(await $.tool.call({ tool: 'Read', file_path }))).toBe(undefined)
  }
  // Another folder of the name in the same project is not its home: only the archive's own names are refused there.
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/src/crossings/models.py' }))).toBe(undefined)
  expect(refused(await $.tool.call({ tool: 'Write', file_path: '/project/src/crossings/mode', content: '' }))).toBe(undefined)
  expect(reached.length).toBe(4)
})

test("the module's own /crossings on makes the guard hold the full rules over the new home at once", async ($, on) => {
  let believed = ''
  const seen = world(on, { home: '', believed: () => believed, script: () => ({ exitCode: 0, stdout: 'Crossings is on for this project.\n', stderr: '' }) })
  mock.env(on, PLACES)
  on('tool.call', () => ({ result: 'ran' }))
  await start($)
  // Never switched on: the project's own crossings/ is a folder of that name and no more.
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/x.bak' }))).toBe(undefined)
  believed = OWN
  await say($, 'on')
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/x.bak' }))).toBe(REFUSED) // no new session needed
  believed = ''
  await say($, 'off') // whatever the door names after a switch is what the guard holds: here it names none
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/x.bak' }))).toBe(undefined)
  expect(seen.logged).toEqual([])
})

test('a home switched on from a terminal in the middle of a session is guarded by its names until the next cut', async ($, on) => {
  let believed = ''
  const seen = world(on, { home: '', believed: () => believed })
  mock.env(on, PLACES)
  on('tool.call', () => ({ result: 'ran' }))
  await start($)
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/x.bak' }))).toBe(undefined)
  // The person switches on from their own terminal; the module is not told, and the archive's names alone are refused.
  believed = OWN
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/x.bak' }))).toBe(undefined)
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/said/x.jsonl' }))).toBe(REFUSED)
  // At the next cut the module asks the door, and the full rules hold from then on.
  await $.session.compact({ trigger: 'auto', messages: BEFORE })
  expect(verbs(seen)).toEqual(['home', 'home', 'words'])
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/x.bak' }))).toBe(REFUSED)
})

test('where the door cannot be asked as the session starts, the guard knows no home, says so in one line, and goes on', async ($, on) => {
  const reached = await tools($, on, PLACES, null) // the door cannot be started
  expect(reached.ran.length).toBe(1)
  expect(reached.logged.length).toBe(1)
  expect(reached.logged[0]).toContain('the door could not be asked')
  // The names of the archive alone are refused; every other path of the project's crossings/ runs.
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/x.bak' }))).toBe(undefined)
  expect(refused(await $.tool.call({ tool: 'Write', file_path: '/project/crossings/labels/2026-11-12.md', content: '' }))).toBe(undefined)
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/said/x.jsonl' }))).toBe(REFUSED)
  expect(reached).toEqual(['Read', 'Write'])
})

test('the door is asked where the home is once as the session starts, and never at a tool call', async ($, on) => {
  const reached = await tools($, on, PLACES, OWN)
  expect(reached.ran).toEqual([['home', '--cwd', '/project']])
  for (const file_path of ['/project/crossings/said/x.jsonl', '/project/crossings/labels/2026-11-12.md', '/project/src/crossings/models.py']) {
    await $.tool.call({ tool: 'Read', file_path })
    await $.tool.call({ tool: 'Write', file_path, content: '' })
  }
  for (const command of ['cat crossings/x.bak', 'echo x > crossings/mode', 'python3 door.py look', 'ls']) await $.tool.call({ tool: 'Bash', command })
  expect(reached.ran.length).toBe(1) // no tool call started a process
  expect(reached.logged).toEqual([])
})

// --- the path from the folder the shell stands in ---------------------------------------------

// Files of this project's home by the list of the module's that holds them, and how the guard answers a call that
// names each by its whole path: a file tool's read, a file tool's write, a shell's read and a shell's write.
const LISTED = [
  { list: 'ARCHIVE', files: ['said/abcdef01.jsonl', 'store.db'], read: REFUSED, write: REFUSED, reads: REFUSED, writes: REFUSED },
  { list: 'KEPT', files: ['off.txt', 'models.txt', 'markers.jsonl'], read: undefined, write: PERSONS, reads: PERSONS, writes: PERSONS },
  { list: 'WRITTEN_BY_DOOR', files: ['struck.txt', 'labels/2026-11-12.md', 'mode', 'abcdef01-cut-2.md'], read: undefined, write: WRITTEN,
    reads: undefined, writes: WRITTEN },
  { list: 'BELOW', files: ['x.bak', 'alias/x.jsonl'], read: REFUSED, write: REFUSED, reads: REFUSED, writes: REFUSED },
]
// The calls, each with the answer it is given by the list's whole path: every file tool, and a shell's cat, ls and redirect.
type Made = (path: string) => Record<string, unknown>
test('an unfamiliar tool is checked as a writer, including nested input', async ($, on) => {
  const reached = await tools($, on)
  const call = (input: Record<string, unknown>) => $.tool.call({ tool: 'Other', ...input } as any)
  expect(refused(await call({ path: OWN + '/models.txt' }))).toBe(PERSONS)
  expect(refused(await call({ input: { targets: [OWN + '/struck.txt'] } }))).toBe(WRITTEN)
  const page = OWN + '/labels/day.md'
  expect(refused(await call({ text: 'Read ' + page + ' later.' }))).toBe(undefined)
  expect(refused(await call({ command: 'cat ' + OWN + '/mode' }))).toBe(undefined)
  expect(refused(await call({ path: 'See\t' + page, input: [page + '\n'] }))).toBe(undefined)
  expect(refused(await call({ text: page }))).toBe(WRITTEN)
  expect(refused(await call({ destination: SAID }))).toBe(REFUSED)
  expect(refused(await call({ path: '/project/src/main.py' }))).toBe(undefined)
  expect(reached).toEqual(['Other', 'Other', 'Other', 'Other'])
})

const CALLS: [string, Made, 'read' | 'write' | 'reads' | 'writes'][] = [
  ['Read', p => ({ tool: 'Read', file_path: p }), 'read'],
  ['Write', p => ({ tool: 'Write', file_path: p, content: '' }), 'write'],
  ['Edit', p => ({ tool: 'Edit', file_path: p, old_string: 'a', new_string: 'b' }), 'write'],
  ['MultiEdit', p => ({ tool: 'MultiEdit', file_path: p, edits: [] }), 'write'],
  ['NotebookEdit', p => ({ tool: 'NotebookEdit', notebook_path: p, new_source: '' }), 'write'],
  ['cat', p => ({ tool: 'Bash', command: `cat ${p}` }), 'reads'],
  ['ls', p => ({ tool: 'Bash', command: `ls -l ${p}` }), 'reads'],
  ['>', p => ({ tool: 'Bash', command: `echo x > ${p}` }), 'writes'],
]
// A shell's globs below the home, and what each is given.
const GLOBS: [string, string | undefined][] = [['cat <home>/*', REFUSED], ['ls <home>/labels/*.md', undefined],
  ['echo x > <home>/labels/*.md', WRITTEN], ['rm <home>/*.txt', REFUSED]]

// A folder beside the home, and one two below the folder that holds it, each with the path from there to the home.
for (const [cwd, step] of [['/project/sub', '../crossings'], ['/project/a/b', '../../crossings']]) {
  test(`from ${cwd}, a file of the home by ${step}/ is answered as by its whole path, with or without a leading ./`, async ($, on) => {
    const reached = await tools($, on, PLACES, OWN, cwd)
    const short = (why: unknown) => (why === REFUSED ? 'REFUSED' : why === PERSONS ? 'PERSONS' : why === WRITTEN ? 'WRITTEN' : why ?? 'runs')
    const answer = async (call: Record<string, unknown>) => short(refused(await $.tool.call(call as any)))
    const whole: string[] = []
    const relative: string[] = []
    const expected: string[] = []
    for (const { list, files, ...given } of LISTED) {
      for (const file of files) {
        for (const [name, made, kind] of CALLS) {
          for (const lead of ['', './']) {
            const said = `${list} ${name} ${lead}<home>/${file} => `
            expected.push(said + short(given[kind]))
            whole.push(said + (await answer(made(`${OWN}/${file}`))))
            relative.push(said + (await answer(made(`${lead}${step}/${file}`))))
          }
        }
      }
    }
    for (const [command, given] of GLOBS) {
      for (const lead of ['', './']) {
        const said = `${command.replace('<home>', `${lead}<home>`)} => `
        expected.push(said + short(given))
        whole.push(said + (await answer({ tool: 'Bash', command: command.replace('<home>', OWN) })))
        relative.push(said + (await answer({ tool: 'Bash', command: command.replace('<home>', `${lead}${step}`) })))
      }
    }
    expect(whole).toEqual(expected) // the whole path is answered as it was
    expect(relative.filter((said, n) => said !== whole[n])).toEqual([]) // and every path from the shell's folder as its whole path
    expect(reached.ran.length).toBe(1) // no tool call started a process
  })
}

test("from a folder beside the home, a crossings/ that is not the home's is answered by the archive's names alone, as before", async ($, on) => {
  // These hold on the code before the guard knew the home by a path that steps up.
  const reached = await tools($, on, PLACES, OUTSIDE, '/project/sub')
  for (const call of [{ tool: 'Write', file_path: '../crossings/struck.txt', content: '' }, { tool: 'Read', file_path: '../crossings/x.bak' },
    { tool: 'Bash', command: 'echo x > ../crossings/off.txt' }, { tool: 'Bash', command: 'cat ./../crossings/mode' }]) {
    expect(refused(await $.tool.call(call as any))).toBe(undefined)
  }
  for (const file_path of ['../crossings/said/x.jsonl', '../crossings/store.db', './../crossings/notes.words.md']) {
    expect(refused(await $.tool.call({ tool: 'Read', file_path }))).toBe(REFUSED)
  }
  expect(reached.length).toBe(4)
})

test("from two folders below the home's, a path that steps up past the home or beside it names no file of it", async ($, on) => {
  const reached = await tools($, on, PLACES, OWN, '/project/a/b')
  // /project/a/crossings and /crossings are folders that only bear the name.
  for (const command of ['echo x > ../crossings/struck.txt', 'echo x > ../../../crossings/off.txt', 'cat ../crossings/x.bak']) {
    expect(refused(await $.tool.call({ tool: 'Bash', command }))).toBe(undefined)
  }
  expect(refused(await $.tool.call({ tool: 'Bash', command: 'cat ../crossings/said/x.jsonl' }))).toBe(REFUSED)
  expect(reached.length).toBe(3)
})

test('from inside the home itself, its files by their whole paths are answered as before', async ($, on) => {
  const reached = await tools($, on, PLACES, OWN, '/project/crossings/labels')
  expect(refused(await $.tool.call({ tool: 'Write', file_path: '/project/crossings/struck.txt', content: '' }))).toBe(WRITTEN)
  expect(refused(await $.tool.call({ tool: 'Bash', command: 'echo x > /project/crossings/off.txt' }))).toBe(PERSONS)
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/x.bak' }))).toBe(REFUSED)
  expect(refused(await $.tool.call({ tool: 'Read', file_path: '/project/crossings/labels/2026-11-12.md' }))).toBe(undefined)
  expect(reached.length).toBe(1)
})
