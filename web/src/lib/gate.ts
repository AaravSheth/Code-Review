/**
 * Merge-gate policy: does a review result block a pull request?
 *
 * Extracted from the webhook handler so the rule is stated in one place and can
 * be tested directly. The GitHub Check Run conclusion derived here is what
 * branch protection enforces, so getting it wrong either blocks everything or
 * silently blocks nothing.
 */

import type { SeverityCounts } from './analyzers'

export type CheckConclusion = 'success' | 'failure' | 'neutral' | 'action_required'

export type GateVerdict = {
  conclusion: CheckConclusion
  /** Findings at or above the blocking threshold. */
  blocking: number
  title: string
}

/**
 * Severities that block a merge. Critical and high only: medium and below are
 * reported but must not stop delivery, or the gate gets switched off entirely.
 */
const BLOCKING: Array<keyof SeverityCounts> = ['critical', 'high']

export function evaluateGate(args: {
  counts: SeverityCounts
  grade: string
  filesAnalysed: number
}): GateVerdict {
  const { counts, grade, filesAnalysed } = args
  const blocking = BLOCKING.reduce((n, sev) => n + (counts[sev] ?? 0), 0)

  /*
   * Nothing analysed is not a pass. Reporting success here would let an
   * unreviewed change through the gate, which is the one outcome a security
   * check must never produce. `neutral` does not block a merge but is visibly
   * not green, so it cannot be mistaken for a clean result.
   */
  if (filesAnalysed === 0) {
    return {
      conclusion: 'neutral',
      blocking: 0,
      title: 'Nothing was analysed — not a clean result',
    }
  }

  if (blocking > 0) {
    return {
      conclusion: 'failure',
      blocking,
      title: `${blocking} blocking finding${blocking === 1 ? '' : 's'} (grade ${grade})`,
    }
  }

  return {
    conclusion: 'success',
    blocking: 0,
    title: `No blocking findings (grade ${grade})`,
  }
}
