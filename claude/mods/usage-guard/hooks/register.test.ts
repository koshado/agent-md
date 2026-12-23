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
    for (let i = 0; i < 12; i++) {
      const ran = await $.tool.call(bash)
      expect(ran.deny).toBe(undefined)
      expect(ran.context).toBe(undefined)
    }
    expect((await $.tool.call(bash)).deny).toMatch(/End the turn now/)
    expect(toasts.length).toBe(1)
  })
}

test('a subagent is stopped at once but can still report', async ($: any, on: any) => {
  engine(on, () => usage(96))
  expect((await $.tool.call({ ...bash, agentId: 'a1' })).deny).toMatch(/Report now/)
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

test('the user can carry on after the stop, a notification cannot', async ($: any, on: any) => {
  engine(on, () => usage(97))
  await $.tool.call(bash)
  for (let i = 0; i < 12; i++) await $.tool.call(bash)
  await $.prompt.submit({ text: 'agent finished', origin: { kind: 'task-notification' } })
  expect((await $.tool.call(bash)).deny).toMatch(/End the turn now/)
  await $.prompt.submit({ text: 'continue anyway' })
  expect((await $.tool.call(bash)).deny).toBe(undefined)
})
