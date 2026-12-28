import type { DiagnosisCheck } from '../api/types'
import { formatBound, checkValue } from '../lib/format'

type Range = NonNullable<DiagnosisCheck['range']>

/**
 * Measured value against the general range:
 *   caution band (hatched) ⊃ good band (solid) and a marker for the value.
 * The scale covers the caution band plus margin; values outside are pinned to the edge with an arrow.
 */
export function RangeBar({ check, baselineValue }: { check: Pick<DiagnosisCheck, 'value' | 'unit' | 'range' | 'verdict' | 'timing'>; baselineValue?: number | null }) {
  const range = check.range as Range | null
  if (!range) return <p className="hint">이 지표는 기준 범위 없이 참고값으로만 보여 줍니다.</p>
  const interval = check.timing?.kind === 'INTERVAL'
  const span = range.caution.max - range.caution.min
  let lo = range.caution.min - span * 0.35
  let hi = range.caution.max + span * 0.35
  const vals = [check.value, baselineValue].filter((v): v is number => typeof v === 'number')
  for (const v of vals) {
    // grow the scale a little for moderate outliers, pin extreme ones
    if (v < lo && v > lo - span) lo = v - span * 0.08
    if (v > hi && v < hi + span) hi = v + span * 0.08
  }
  const pos = (v: number) => Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100))
  const value = check.value
  const fv = checkValue(check)
  const pinned = value !== null && (value < lo || value > hi)

  return (
    <div className="rangebar" role="group" aria-label={`측정값 ${fv.main}, 일반 범위 ${formatBound(range.good.min, check.unit, interval)}~${formatBound(range.good.max, check.unit, interval)}`}>
      <div className="rangebar-track" aria-hidden="true">
        <span className="rb-caution" style={{ left: `${pos(range.caution.min)}%`, width: `${pos(range.caution.max) - pos(range.caution.min)}%` }} />
        <span className="rb-good" style={{ left: `${pos(range.good.min)}%`, width: `${pos(range.good.max) - pos(range.good.min)}%` }} />
        {typeof baselineValue === 'number' && <span className="rb-baseline" style={{ left: `${pos(baselineValue)}%` }} title="이전 스윙" />}
        {value !== null && (
          <span className={`rb-value v-${check.verdict}${pinned ? ' rb-pinned' : ''}`} style={{ left: `${pos(value)}%` }}>
            <span className="rb-value-label">{fv.main}</span>
          </span>
        )}
      </div>
      <div className="rangebar-scale" aria-hidden="true">
        <span style={{ left: `${pos(range.good.min)}%` }}>{formatBound(range.good.min, check.unit, interval)}</span>
        <span style={{ left: `${pos(range.good.max)}%` }}>{formatBound(range.good.max, check.unit, interval)}</span>
      </div>
      <div className="rangebar-legend">
        <span><i className="lg lg-good" aria-hidden="true" /> 일반 범위</span>
        <span><i className="lg lg-caution" aria-hidden="true" /> 확인 구간 {formatBound(range.caution.min, check.unit, interval)}~{formatBound(range.caution.max, check.unit, interval)}</span>
        {typeof baselineValue === 'number' && <span><i className="lg lg-baseline" aria-hidden="true" /> 이전 스윙</span>}
      </div>
    </div>
  )
}
