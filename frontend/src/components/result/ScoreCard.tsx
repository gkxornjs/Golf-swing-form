import type { DiagnosisSummary, MetricCatalog, PhaseId, Verdict } from '../../api/types'
import { ScoreMark, VerdictMark } from '../Verdict'
import { verdictText } from './labels'

const COUNT_ORDER: Verdict[] = ['GOOD', 'CAUTION', 'NEEDS_WORK', 'INFO', 'UNAVAILABLE']

export function ScoreCard({
  summary,
  catalog,
  selected,
  onSelect,
}: {
  summary: DiagnosisSummary
  catalog?: MetricCatalog
  selected: PhaseId | null
  onSelect: (p: PhaseId) => void
}) {
  const vt = (v: Verdict) => verdictText(v, undefined, catalog)
  return (
    <section className="scorecard" aria-labelledby="overall-title">
      <div className="overall">
        <div className="overall-score">
          <h2 id="overall-title" className="overall-label">종합 점수</h2>
          {summary.overallScore !== null ? (
            <ScoreMark score={summary.overallScore} size="xl" label={`종합 ${summary.overallScore}점`} />
          ) : (
            <ScoreMark score={null} size="xl" label="종합 점수 없음" />
          )}
        </div>
        <div className="overall-copy">
          {summary.overallScore === null ? (
            <p className="overall-why">{summary.overallUnavailableMessage ?? '종합 점수를 계산하지 않았습니다.'}</p>
          ) : (
            <p>
              <strong>규칙 기반 점수</strong>입니다. 자세 기준 범위에 얼마나 드는지를 구간별로 묶어 계산했고, 실력 점수는 아닙니다.
            </p>
          )}
          <ul className="counts" aria-label="판정별 개수">
            {COUNT_ORDER.filter((v) => summary.verdictCounts[v] > 0).map((v) => (
              <li key={v} className={`v-${v}`}>
                <VerdictMark verdict={v} />
                <span>{vt(v)}</span>
                <span className="num">{summary.verdictCounts[v]}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className="card-grid" role="group" aria-label="스윙 구간별 점수. 구간을 누르면 규칙별 감점을 봅니다">
        {summary.phaseScores.map((p, i) => (
          <button
            key={p.phaseId}
            type="button"
            className={`card-col${selected === p.phaseId ? ' is-on' : ''}${p.score === null ? ' is-na' : ''}`}
            aria-pressed={selected === p.phaseId}
            onClick={() => onSelect(p.phaseId)}
          >
            <span className="cc-no" aria-hidden="true">{p.phaseId === 'WHOLE_SWING' ? '전체' : i + 1}</span>
            <span className="cc-label">{p.label}</span>
            <span className="cc-score">
              <ScoreMark score={p.score} size="md" label={p.score === null ? `${p.label} 측정 불가` : `${p.label} ${p.score}점`} />
            </span>
          </button>
        ))}
      </div>
      <p className="card-legend" aria-label="점수 표시 방법">
        <span className="v-GOOD"><VerdictMark verdict="GOOD" /> 100 {vt('GOOD')}</span>
        <span className="v-CAUTION"><VerdictMark verdict="CAUTION" /> 60–99 {vt('CAUTION')}</span>
        <span className="v-NEEDS_WORK"><VerdictMark verdict="NEEDS_WORK" /> 0–59 {vt('NEEDS_WORK')}</span>
        <span className="v-UNAVAILABLE"><VerdictMark verdict="UNAVAILABLE" /> 측정 안 함</span>
      </p>
    </section>
  )
}
