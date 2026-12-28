import type { Verdict } from '../api/types'
import { scoreBand, type ScoreBand } from '../lib/score'

/**
 * Verdicts are never told apart by colour alone. Each has a shape borrowed from golf scorecards
 * (circle = under par, square = over par, double square = double bogey) plus its Korean label.
 */
export function VerdictMark({ verdict, size = 14 }: { verdict: Verdict; size?: number }) {
  const s = size
  const common = { width: s, height: s, viewBox: '0 0 16 16', 'aria-hidden': true as const, className: `vmark vmark-${verdict}` }
  switch (verdict) {
    case 'GOOD':
      return (
        <svg {...common}>
          <circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" strokeWidth="2" />
        </svg>
      )
    case 'CAUTION':
      return (
        <svg {...common}>
          <rect x="2.5" y="2.5" width="11" height="11" fill="none" stroke="currentColor" strokeWidth="2" />
        </svg>
      )
    case 'NEEDS_WORK':
      return (
        <svg {...common}>
          <rect x="1" y="1" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.6" />
          <rect x="4.2" y="4.2" width="7.6" height="7.6" fill="currentColor" />
        </svg>
      )
    case 'INFO':
      return (
        <svg {...common}>
          <circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" strokeWidth="1.6" strokeDasharray="2.2 2" />
        </svg>
      )
    case 'UNAVAILABLE':
      return (
        <svg {...common}>
          <path d="M3 13L13 3" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
      )
  }
}

/** Badge = shape + label. The label comes from the data (`verdictLabel` / catalog `verdictLabels`). */
export function VerdictBadge({ verdict, label }: { verdict: Verdict; label: string }) {
  return (
    <span className={`vbadge v-${verdict}`}>
      <VerdictMark verdict={verdict} />
      <span>{label}</span>
    </span>
  )
}

/**
 * A score written into a scorecard cell: the band (GOOD / CAUTION / NEEDS_WORK) decides
 * both colour and the mark drawn around the number.
 */
export function ScoreMark({
  score,
  size = 'md',
  label,
}: {
  score: number | null | undefined
  size?: 'sm' | 'md' | 'xl'
  /** accessible text, e.g. "백스윙 탑 95점" */
  label?: string
}) {
  const band: ScoreBand = scoreBand(score)
  if (band === 'NONE') {
    return (
      <span className={`smark smark-${size} smark-NONE`} role="img" aria-label={label ?? '점수 없음'}>
        <span aria-hidden="true">—</span>
      </span>
    )
  }
  return (
    <span className={`smark smark-${size} smark-${band}`} role="img" aria-label={label ?? `${score}점`}>
      <span aria-hidden="true">{score}</span>
    </span>
  )
}
