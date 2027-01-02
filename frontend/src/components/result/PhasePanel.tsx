import { useEffect, useRef } from 'react'
import type { BaselineComparison, DiagnosisCheck, MetricCatalog, PhaseScore } from '../../api/types'
import { ScoreMark, VerdictMark, VerdictBadge } from '../Verdict'
import { Icon } from '../Icon'
import { RuleDetail } from './RuleDetail'
import { verdictText } from './labels'

export function PhasePanel({
  phase,
  checks,
  catalog,
  openMetric,
  onToggleMetric,
  onShowInVideo,
  onShowPhase,
  baseline,
}: {
  phase: PhaseScore
  checks: DiagnosisCheck[]
  catalog?: MetricCatalog
  openMetric: string | null
  onToggleMetric: (id: string) => void
  onShowInVideo: (c: DiagnosisCheck) => void
  onShowPhase?: () => void
  baseline?: BaselineComparison
}) {
  const def = catalog?.phases.find((p) => p.phaseId === phase.phaseId)
  const inPhase = checks.filter((c) => c.phaseId === phase.phaseId)
  const scoredIds = new Set(phase.deductions.map((d) => d.metricId))
  const unscored = inPhase.filter((c) => !scoredIds.has(c.metricId))
  const headRef = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    headRef.current?.focus({ preventScroll: true })
  }, [phase.phaseId])

  const row = (metricId: string, content: React.ReactNode, extraClass = '') => {
    const c = inPhase.find((x) => x.metricId === metricId)
    const open = openMetric === metricId
    const bv = baseline?.checks.find((b) => b.metricId === metricId)?.baselineValue
    return (
      <li key={metricId} className={`rule${open ? ' is-open' : ''} ${extraClass}`}>
        <button type="button" className="rule-row" aria-expanded={open} onClick={() => onToggleMetric(metricId)}>
          {content}
          <span className="rule-chevron" aria-hidden="true"><Icon name="next" size={16} /></span>
        </button>
        {open && c && <RuleDetail check={c} catalog={catalog} baselineValue={bv} onShowInVideo={onShowInVideo} />}
      </li>
    )
  }

  return (
    <section className="phase-panel" aria-labelledby="phase-title">
      <header className="phase-head">
        <div>
          <h2 id="phase-title" className="section-title" tabIndex={-1} ref={headRef}>{phase.label}</h2>
          {def && <p className="phase-desc">{def.description}</p>}
        </div>
        <ScoreMark score={phase.score} size="md" label={phase.score === null ? '측정 불가' : `${phase.label} ${phase.score}점`} />
      </header>

      {phase.score === null ? (
        <div className="phase-na">
          <VerdictBadge verdict="UNAVAILABLE" label={verdictText('UNAVAILABLE', undefined, catalog)} />
          <p>{phase.unavailableMessage ?? def?.unmeasuredReason ?? '이 구간은 점수를 매기지 않았습니다.'}</p>
        </div>
      ) : (
        <p className="phase-weight">
          종합 점수에서 이 구간 비중 <span className="num">{phase.effectiveWeight ?? phase.weight}%</span>
          <span className="sep" aria-hidden="true" />
          규칙 {phase.scoredRuleCount}개로 계산
        </p>
      )}

      {onShowPhase && (
        <button type="button" className="btn btn-quiet btn-sm phase-video" onClick={onShowPhase}>
          <Icon name="play" size={14} /> 이 구간 영상 보기
        </button>
      )}

      {(phase.deductions.length > 0 || unscored.length > 0) && (
        <ul className="rules" aria-label={`${phase.label} 규칙별 점수와 감점`}>
          {phase.deductions.map((d) =>
            row(
              d.metricId,
              <>
                <span className={`rule-mark v-${d.verdict}`}><VerdictMark verdict={d.verdict} /></span>
                <span className="rule-name">
                  {d.label}
                  <span className={`rule-verdict v-${d.verdict}`}>{verdictText(d.verdict, d.verdictLabel, catalog)}</span>
                </span>
                <span className="rule-score">
                  <span className="num">{d.score}</span>점
                </span>
                <span className="rule-ded" aria-label={`구간 점수에서 ${d.phaseDeduction}점 감점`}>
                  {d.phaseDeduction > 0 ? <>구간 <span className="num">−{d.phaseDeduction}</span></> : <span className="muted">감점 없음</span>}
                </span>
              </>,
            ),
          )}
          {unscored.map((c) =>
            row(
              c.metricId,
              <>
                <span className={`rule-mark v-${c.verdict}`}><VerdictMark verdict={c.verdict} /></span>
                <span className="rule-name">
                  {c.label}
                  <span className={`rule-verdict v-${c.verdict}`}>{verdictText(c.verdict, c.verdictLabel, catalog)}</span>
                </span>
                <span className="rule-score muted">점수 제외</span>
                <span className="rule-ded" />
              </>,
              'is-unscored',
            ),
          )}
        </ul>
      )}
    </section>
  )
}
