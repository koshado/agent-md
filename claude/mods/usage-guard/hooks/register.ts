import type { Register, SessionRateLimit } from 'claude-code'

const WINDOWS: Record<string, { name: string; noAgentsAt: number; stopAt: number }> = {
  five_hour: { name: '5-hour', noAgentsAt: 85, stopAt: 90 },
  seven_day: { name: 'weekly', noAgentsAt: 99, stopAt: 99 },
}
const HANDOVER_CALLS = 20
const REPORT_TOOLS = ['SubagentHandback', 'SendMessage', 'StructuredOutput']
const NOTES_TOOLS = ['Read', 'Write', 'Edit']
const NOT_THE_USER = [
  'task-notification', 'scheduled-trigger', 'peer', 'peer-send-message', 'projects-relay', 'channel', 'coordinator',
  'observer', 'observer-activity', 'auto-continuation', 'plugin',
]

export const register: Register = on => {
  const stops = new Map<string, { calls: number; isResumed: boolean }>()

  const reached = (limits: readonly SessionRateLimit[], threshold: 'noAgentsAt' | 'stopAt') => {
    for (const limit of limits) {
      if (limit.percentUsed < (WINDOWS[limit.kind]?.stopAt ?? Infinity)) stops.delete(limit.kind)
    }
    return limits.find(
      limit => limit.percentUsed >= (WINDOWS[limit.kind]?.[threshold] ?? Infinity) && !stops.get(limit.kind)?.isResumed,
    )
  }
  const describe = (limit: SessionRateLimit) =>
    `the ${WINDOWS[limit.kind]?.name} plan limit is at ${limit.percentUsed}%` +
    (limit.resetsAt ? ` (resets ${limit.resetsAt})` : '')

  on('tool.call', async ($, e, next) => {
    const limit = reached((await $.session.usage()).rateLimits, 'stopAt')
    if (!limit) return next(e)

    if (e.agentId !== undefined) {
      if (REPORT_TOOLS.includes(e.tool)) return next(e)
      return {
        deny:
          `Stop: ${describe(limit)}. The only tool call left to you is the one that delivers your report ` +
          '(`SubagentHandback`, if you have it). Report now: what you finished, what is left, the files you changed, ' +
          'and anything not yet checked.',
      }
    }

    const stop = stops.get(limit.kind)
    if (stop === undefined) {
      stops.set(limit.kind, { calls: 0, isResumed: false })
      $.ui.toast(`Usage guard: ${describe(limit)}. Claude is writing a handover, then stopping.`)
      const text =
        `Usage guard: ${describe(limit)}. Stop the current work and start nothing new. In a few tool calls: write ` +
        '`<ws>/src/md_files/handover/<session>.md` (branch, uncommitted work, what your subagents reported, what is ' +
        'running or waiting, the next step), commit finished work to its branch, and bring the task\'s item in ' +
        '`actions/` up to date. Then end the turn and tell the user where the handover is.'
      const ran = await next(e)
      if (ran.deny !== undefined) return { deny: `${ran.deny}\n\n${text}` }
      return { ...ran, context: [...(ran.context ?? []), text] }
    }
    const path = 'file_path' in e && typeof e.file_path === 'string' ? e.file_path : ''
    if (NOTES_TOOLS.includes(e.tool) && path.includes('/md_files/')) return next(e)
    stop.calls += 1
    if (stop.calls <= HANDOVER_CALLS) return next(e)
    return {
      deny: `Stop: ${describe(limit)}. Only files under \`md_files/\` can still be read or written. Finish the handover and end the turn.`,
    }
  })

  on('agent.spawn', async ($, e, next) => {
    const { rateLimits } = await $.session.usage()
    const stop = reached(rateLimits, 'stopAt')
    if (stop) return { deny: `No new agents: ${describe(stop)}. Write the handover and stop.` }
    const limit = reached(rateLimits, 'noAgentsAt')
    if (!limit) return next(e)
    return {
      deny:
        `No new agents: ${describe(limit)}. Let the agents that are already running finish, and do small work in the ` +
        'main session.',
    }
  })

  on('prompt.submit', async ($, e, next) => {
    const isNewTurnByUser = e.turnId === undefined && e.isMeta !== true && !NOT_THE_USER.includes(e.origin.kind)
    if (isNewTurnByUser) for (const stop of stops.values()) stop.isResumed = true
    return next(e)
  })
}
