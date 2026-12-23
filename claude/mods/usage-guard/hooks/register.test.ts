import { expect, test } from 'claude-code/testing'

const RESETS = '2099-01-01T00:00:00Z'
const usage = (fiveHour: number, sevenDay = 10) => ({
  value: {
    startedAt: 0,
    context: { windowTokens: 1_000_000 },
    rateLimits: [
      { kind: 'five_hour', percentUsed: fiveHour, resetsAt: RESETS },
      { kind: 'seven_day', percentUsed: sevenDay, resetsAt: RESETS },
    ],
  },
})

const engine = (on: any, read: () => unknown) => {
  const toasts: string[] = []
  on('session.usage', () => read())
  on('ui.toast', (_: unknown, e: any) => (toasts.push(e.text), { value: undefined }))
  on('tool.call', () => ({ result: {} }))
  on('agent.spawn', () => ({ model: 'opus' }))
  on('prompt.submit', (_: unknown, e: any) => ({ text: e.text }))
  return toasts
}
const bash = { tool: 'Bash', command: 'ls' } as const

test('below both limits nothing changes', async ($: any, on: any) => {
  const toasts = engine(on, () => usage(94.9, 98.9))
  const ran = await $.tool.call(bash)
  expect(ran.deny).toBe(undefined)
  expect(ran.context).toBe(undefined)
  expect(toasts.length).toBe(0)
})

for (const [name, reading] of [['5-hour', usage(95)], ['weekly', usage(10, 99)]] as const) {
  test(`the ${name} limit asks once for a handover, then stops`, async ($: any, on: any) => {
    const toasts = engine(on, () => reading)
    const first = await $.tool.call(bash)
    expect(first.deny).toBe(undefined)
    expect(first.context.join()).toMatch(new RegExp(`${name} plan limit`))
    expect(first.context.join()).toMatch(/handover/)
    for (let i = 0; i < 20; i++) {
      const ran = await $.tool.call(bash)
      expect(ran.deny).toBe(undefined)
      expect(ran.context).toBe(undefined)
    }
    expect((await $.tool.call(bash)).deny).toMatch(/end the turn/)
    expect(toasts.length).toBe(1)
  })
}

test('a subagent is stopped at once but can still report', async ($: any, on: any) => {
  engine(on, () => usage(96))
  expect((await $.tool.call({ ...bash, agentId: 'a1' })).deny).toMatch(/SubagentHandback/)
  expect((await $.tool.call({ tool: 'SendMessage', to: 'main', message: 'done', agentId: 'a1' })).deny).toBe(undefined)
})

test('no new agents start past the limit', async ($: any, on: any) => {
  let reading = usage(50)
  engine(on, () => reading)
  const spawn = { tool_use_id: 't', prompt: 'p', description: 'd', subagentType: 'general-purpose' }
  expect((await $.agent.spawn(spawn)).deny).toBe(undefined)
  reading = usage(97)
  expect((await $.agent.spawn(spawn)).deny).toMatch(/No new agents/)
})

const stopped = async ($: any) => {
  for (let i = 0; i < 21; i++) await $.tool.call(bash)
  expect((await $.tool.call(bash)).deny).toMatch(/end the turn/)
}

for (const kind of ['composer', 'bridge', 'sdk', 'unclassified']) {
  test(`a ${kind} message lets the session carry on`, async ($: any, on: any) => {
    engine(on, () => usage(97))
    await stopped($)
    await $.prompt.submit({ text: 'continue anyway', wait: false, origin: { kind } })
    const ran = await $.tool.call(bash)
    expect(ran.deny).toBe(undefined)
    expect(ran.context).toBe(undefined)
  })
}

test('a notification or a message typed during the handover does not resume', async ($: any, on: any) => {
  engine(on, () => usage(97))
  await stopped($)
  await $.prompt.submit({ text: 'agent finished', wait: false, origin: { kind: 'task-notification' } })
  await $.prompt.submit({ text: 'idle notice', wait: false, isMeta: true, origin: { kind: 'unclassified' } })
  await $.prompt.submit({ text: 'and this', wait: false, turnId: 't1', origin: { kind: 'composer' } })
  expect((await $.tool.call(bash)).deny).toMatch(/end the turn/)
})

test('the notes can be written even after a large parallel batch', async ($: any, on: any) => {
  engine(on, () => usage(97))
  await Promise.all(Array.from({ length: 40 }, () => $.tool.call(bash)))
  expect((await $.tool.call(bash)).deny).toMatch(/end the turn/)
  const note = { tool: 'Write', file_path: '/ws/src/md_files/handover/a.md', content: 'x' }
  expect((await $.tool.call(note)).deny).toBe(undefined)
  expect((await $.tool.call({ ...note, file_path: '/ws/src/vision/a.cpp' })).deny).toMatch(/md_files/)
})

test('the next window starts fresh, whatever its reset time reads', async ($: any, on: any) => {
  let reading = usage(97)
  engine(on, () => reading)
  await stopped($)
  reading = usage(3)
  expect((await $.tool.call(bash)).deny).toBe(undefined)
  reading = usage(95)
  expect((await $.tool.call(bash)).context.join()).toMatch(/handover/)
})
