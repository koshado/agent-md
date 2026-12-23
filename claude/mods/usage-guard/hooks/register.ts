import type { Register, SessionRateLimit } from 'claude-code'

const WINDOWS: Record<string, { name: string; stopAt: number }> = {
  five_hour: { name: '5-hour', stopAt: 95 },
  seven_day: { name: 'weekly', stopAt: 99 },
}
const HANDOVER_CALLS = 12
const AGENT_REPORT_TOOLS = ['SubagentHandback', 'SendMessage']

const keyOf = (limit: SessionRateLimit) => `${limit.kind}@${limit.resetsAt ?? ''}`

export const register: Register = on => {
  const callsSinceTold = new Map<string, number>()
  const resumed = new Set<string>()

  const reached = (limits: readonly SessionRateLimit[]) =>
    limits.find(
      limit =>
        limit.percentUsed >= (WINDOWS[limit.kind]?.stopAt ?? Infinity) && !resumed.has(keyOf(limit)),
    )
  const describe = (limit: SessionRateLimit) =>
    `the ${WINDOWS[limit.kind]?.name} plan limit is at ${limit.percentUsed}%` +
    (limit.resetsAt ? ` (resets ${limit.resetsAt})` : '')

  on('tool.call', async ($, e, next) => {
    const limit = reached((await $.session.usage()).rateLimits)
    if (!limit) return next(e)

    if (e.agentId !== undefined) {
      if (AGENT_REPORT_TOOLS.includes(e.tool)) return next(e)
      return {
        deny: `Stop: ${describe(limit)}. Make no more tool calls. Report now: what you finished, what is left, the files you changed, and anything not yet checked.`,
      }
    }

    const key = keyOf(limit)
    const calls = callsSinceTold.get(key)
    if (calls === undefined) {
      callsSinceTold.set(key, 0)
      $.ui.toast(`Usage guard: ${describe(limit)}. Claude is writing a handover, then stopping.`)
      const text =
        `Usage guard: ${describe(limit)}. Stop the current work and start nothing new. Within ${HANDOVER_CALLS} tool calls: ` +
        'commit finished work to its branch, bring the task\'s item in `actions/` up to date, and write ' +
        '`<ws>/src/md_files/handover/<session>.md` (branch, uncommitted work, what your subagents reported, what is ' +
        'running or waiting, the next step). Then end the turn and tell the user where the handover is.'
      const ran = await next(e)
      if (ran.deny !== undefined) return { deny: `${ran.deny}\n\n${text}` }
      return { ...ran, context: [...(ran.context ?? []), text] }
    }
    callsSinceTold.set(key, calls + 1)
    if (calls < HANDOVER_CALLS) return next(e)
    return { deny: `Stop: ${describe(limit)} and the calls for the handover are used up. End the turn now.` }
  })

  on('agent.spawn', async ($, e, next) => {
    const limit = reached((await $.session.usage()).rateLimits)
    return limit ? { deny: `No new agents: ${describe(limit)}. Write the handover and stop.` } : next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    if (e.origin === undefined) {
      for (const limit of (await $.session.usage()).rateLimits) {
        if (callsSinceTold.has(keyOf(limit))) resumed.add(keyOf(limit))
      }
    }
    return next(e)
  })
}
