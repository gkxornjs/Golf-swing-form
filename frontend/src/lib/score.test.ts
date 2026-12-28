import { describe, expect, it } from 'vitest'
import { isLegacyResult, scoreBand, versionLine } from './score'
import { formatMetricValue, formatBound } from './format'

describe('scoreBand (swing-metrics.md 2.5.1 bands)', () => {
  it.each([
    [100, 'GOOD'],
    [99, 'CAUTION'],
    [60, 'CAUTION'],
    [59, 'NEEDS_WORK'],
    [0, 'NEEDS_WORK'],
    [null, 'NONE'],
    [undefined, 'NONE'],
  ] as const)('%s → %s', (score, band) => {
    expect(scoreBand(score)).toBe(band)
  })
})

describe('result versions', () => {
  it('detects 0.3.x results as legacy', () => {
    expect(isLegacyResult('0.3.1')).toBe(true)
    expect(isLegacyResult('0.4.0')).toBe(false)
    expect(versionLine('0.2.0')).toBe('0.2')
  })
})

describe('formatMetricValue', () => {
  it('shows torso-length displacement as signed percent with cm hint', () => {
    const f = formatMetricValue(-0.073, 'TORSO_LENGTH')
    expect(f.main).toBe('−7.3 %')
    expect(f.unit).toBe('몸통 길이 대비')
    expect(f.hint).toContain('약 −3.6')
  })
  it('shows tempo as N : 1', () => {
    expect(formatMetricValue(3.1, 'RATIO', { interval: true }).main).toBe('3.1 : 1')
    expect(formatMetricValue(0.87, 'RATIO').main).toBe('0.87')
  })
  it('handles unavailable values', () => {
    expect(formatMetricValue(null, 'DEGREE').main).toBe('—')
  })
  it('formats bounds', () => {
    expect(formatBound(-0.05, 'TORSO_LENGTH')).toBe('−5%')
    expect(formatBound(8, 'DEGREE')).toBe('8°')
  })
})
