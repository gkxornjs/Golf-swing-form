import type { Verdict } from '../api/types'

/**
 * Score → verdict band, using the rule-score definition of swing-metrics.md 2.5.1:
 * GOOD = 100, CAUTION = 60–99, NEEDS_WORK = 0–59. Phase and overall scores are weighted
 * averages of rule scores, so the same bands keep colours consistent with verdict meaning.
 */
export type ScoreBand = 'GOOD' | 'CAUTION' | 'NEEDS_WORK' | 'NONE'

export function scoreBand(score: number | null | undefined): ScoreBand {
  if (score === null || score === undefined || Number.isNaN(score)) return 'NONE'
  if (score >= 100) return 'GOOD'
  if (score >= 60) return 'CAUTION'
  return 'NEEDS_WORK'
}

export function bandToVerdict(b: ScoreBand): Verdict {
  return b === 'NONE' ? 'UNAVAILABLE' : b
}

/** Major.minor of a semver-ish string ("0.4.0" → "0.4"). */
export function versionLine(v: string | null | undefined): string | null {
  const m = v?.match(/^(\d+)\.(\d+)/)
  return m ? `${m[1]}.${m[2]}` : null
}

/** Results 0.3.x carry the legacy pass-rate summary without phase scores (contract 0.4.0). */
export function isLegacyResult(resultSchemaVersion: string | null | undefined): boolean {
  return versionLine(resultSchemaVersion) === '0.3'
}
