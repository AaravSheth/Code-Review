import { describe, expect, it } from 'vitest'
import { evaluateGate } from './gate'
import { zeroCounts } from './analyzers'

/**
 * This is the rule branch protection enforces, so it is worth pinning exactly.
 * Get it wrong in one direction and every pull request is blocked; wrong in the
 * other and nothing ever is, while the check still looks green.
 */
describe('evaluateGate', () => {
  const counts = (over: Partial<ReturnType<typeof zeroCounts>> = {}) => ({
    ...zeroCounts(),
    ...over,
  })

  it('blocks on a critical finding', () => {
    const v = evaluateGate({ counts: counts({ critical: 1 }), grade: 'F', filesAnalysed: 10 })
    expect(v.conclusion).toBe('failure')
    expect(v.blocking).toBe(1)
  })

  it('blocks on a high finding', () => {
    const v = evaluateGate({ counts: counts({ high: 2 }), grade: 'D', filesAnalysed: 10 })
    expect(v.conclusion).toBe('failure')
    expect(v.blocking).toBe(2)
  })

  it('counts critical and high together', () => {
    const v = evaluateGate({
      counts: counts({ critical: 2, high: 3, medium: 9, low: 40 }),
      grade: 'F',
      filesAnalysed: 30,
    })
    expect(v.blocking).toBe(5)
  })

  it('does not block on medium, low or info alone', () => {
    const v = evaluateGate({
      counts: counts({ medium: 12, low: 30, info: 50 }),
      grade: 'C',
      filesAnalysed: 20,
    })
    expect(v.conclusion).toBe('success')
    expect(v.blocking).toBe(0)
  })

  it('passes a genuinely clean review', () => {
    const v = evaluateGate({ counts: counts(), grade: 'A', filesAnalysed: 42 })
    expect(v.conclusion).toBe('success')
    expect(v.title).toContain('No blocking findings')
  })

  it('never reports success when nothing was analysed', () => {
    /*
     * The important case. A scan that inspected no files must not be green:
     * that would let an unreviewed change straight through the gate.
     */
    const v = evaluateGate({ counts: counts(), grade: 'A', filesAnalysed: 0 })
    expect(v.conclusion).not.toBe('success')
    expect(v.conclusion).toBe('neutral')
    expect(v.title).toContain('Nothing was analysed')
  })

  it('states the count in the title so the check is readable on GitHub', () => {
    expect(
      evaluateGate({ counts: counts({ high: 1 }), grade: 'D', filesAnalysed: 5 }).title
    ).toBe('1 blocking finding (grade D)')
    expect(
      evaluateGate({ counts: counts({ high: 3 }), grade: 'F', filesAnalysed: 5 }).title
    ).toBe('3 blocking findings (grade F)')
  })
})
