import { useCatalog } from '../api/queries'
import type { MetricDefinition, Verdict } from '../api/types'
import { ErrorState, Loading, Notice } from '../components/States'
import { VerdictMark } from '../components/Verdict'
import { plain } from '../components/result/labels'
import { formatBound } from '../lib/format'
import { CAMERA_VIEW_LABEL, CONFIDENCE_LABEL, EVENT_LABEL, EVIDENCE_LABEL } from '../lib/labels'
import { Icon } from '../components/Icon'

const VERDICTS: Verdict[] = ['GOOD', 'CAUTION', 'NEEDS_WORK', 'INFO', 'UNAVAILABLE']
const VERDICT_HELP: Record<Verdict, string> = {
  GOOD: '일반 범위 안',
  CAUTION: '범위를 조금 벗어남',
  NEEDS_WORK: '범위를 많이 벗어남',
  INFO: '측정 신뢰도가 낮거나 기준이 없어 점수에 넣지 않음',
  UNAVAILABLE: '관절이 가려지는 등으로 재지 못함',
}

export function MetricsPage() {
  const q = useCatalog()
  if (q.isLoading) return <Loading />
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const c = q.data
  return (
    <div className="page page-metrics">
      <header className="page-head">
        <h1 className="page-title">무엇을 재나요</h1>
        <p className="lede">스윙을 일곱 구간으로 나누고, 구간마다 영상으로 잴 수 있는 자세 기준을 범위와 비교합니다.</p>
      </header>
      <Notice>
        <p>{c.notice}</p>
      </Notice>

      <section aria-labelledby="verdict-title" className="metrics-block">
        <h2 id="verdict-title" className="section-title">판정</h2>
        <ul className="verdict-legend">
          {VERDICTS.map((v) => (
            <li key={v} className={`v-${v}`}>
              <VerdictMark verdict={v} size={16} />
              <strong>{c.verdictLabels[v]}</strong>
              <span>{VERDICT_HELP[v]}</span>
            </li>
          ))}
        </ul>
        <p className="hint">
          규칙 점수는 일반 범위면 100점, 확인 구간 끝에서 {c.scoring.ruleScore.cautionEdge}점이고 그보다 멀어질수록 0점까지 내려갑니다. 구간 점수는 규칙 점수의 가중 평균,
          종합 점수는 구간 점수의 가중 평균입니다. 점수를 매긴 규칙이 {c.scoring.overall.minScoredRules}개 미만이면 종합 점수를 내지 않습니다.
        </p>
      </section>

      {c.phases.map((p, i) => {
        const metrics = c.metrics.filter((m) => m.phaseId === p.phaseId)
        return (
          <section key={p.phaseId} className="metrics-block phase-block" aria-labelledby={`ph-${p.phaseId}`}>
            <header className="phase-block-head">
              <span className={`phase-no${p.phaseId === 'WHOLE_SWING' ? ' phase-no-text' : ''}`} aria-hidden="true">{p.phaseId === 'WHOLE_SWING' ? '전체' : i + 1}</span>
              <div>
                <h2 id={`ph-${p.phaseId}`} className="section-title">{p.label}</h2>
                <p className="phase-desc">{p.description}</p>
              </div>
              <span className="phase-w">비중 <span className="num">{p.weight}</span></span>
            </header>
            {p.unmeasuredReason && <p className="phase-na-text">{p.unmeasuredReason}</p>}
            {metrics.map((m) => (
              <MetricItem key={m.metricId} m={m} sources={c.sources} />
            ))}
          </section>
        )
      })}
    </div>
  )
}

function MetricItem({ m, sources }: { m: MetricDefinition; sources: { sourceId: string; citation: string; url: string; type: string }[] }) {
  const interval = m.timing.kind === 'INTERVAL'
  const ranges = m.range ? (Object.entries(m.range) as [string, { good: { min: number; max: number }; caution: { min: number; max: number } }][]) : []
  return (
    <details className="metric">
      <summary>
        <span className="metric-name">{m.label}</span>
        <span className="metric-tags">
          {m.cameraViews.map((v) => (
            <span key={v} className="tag">{CAMERA_VIEW_LABEL[v]}</span>
          ))}
          {m.infoOnly && <span className="tag tag-info">참고</span>}
        </span>
      </summary>
      <div className="metric-body">
        <p>
          <strong>언제</strong>{' '}
          {m.timing.kind === 'AT_EVENT'
            ? `${EVENT_LABEL[m.timing.event]} 순간`
            : m.timing.kind === 'CHANGE' && m.timing.baseEvent
              ? `${EVENT_LABEL[m.timing.baseEvent]}에서 ${EVENT_LABEL[m.timing.event]}까지 바뀐 양`
              : '어드레스부터 임팩트까지 시간'}
        </p>
        <p><strong>계산</strong> {plain(m.calculation)}</p>
        {ranges.length > 0 && (
          <table className="range-table">
            <thead>
              <tr>
                <th scope="col">클럽</th>
                <th scope="col">일반 범위</th>
                <th scope="col">확인 구간</th>
              </tr>
            </thead>
            <tbody>
              {ranges.map(([club, r]) => (
                <tr key={club}>
                  <th scope="row">{club === 'DRIVER' ? '드라이버' : club === 'IRON' ? '아이언·웨지' : '전체'}</th>
                  <td className="num">{formatBound(r.good.min, m.unit, interval)} ~ {formatBound(r.good.max, m.unit, interval)}</td>
                  <td className="num">{formatBound(r.caution.min, m.unit, interval)} ~ {formatBound(r.caution.max, m.unit, interval)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p><strong>범위 근거</strong> {plain(m.rangeBasis)}</p>
        <p><strong>측정</strong> {CONFIDENCE_LABEL[m.confidence]}, {EVIDENCE_LABEL[m.evidenceLevel]}. {plain(m.confidenceNote)}</p>
        <p><strong>2D 영상 한계</strong> {plain(m.limitations2d)}</p>
        <ul className="sources">
          {m.sourceIds.map((id) => {
            const s = sources.find((x) => x.sourceId === id)
            return (
              <li key={id}>
                {s ? (
                  <a href={s.url} target="_blank" rel="noreferrer noopener">
                    {plain(s.citation.split(' — ')[0])} <Icon name="link" size={13} />
                  </a>
                ) : (
                  id
                )}
                {s && <span className="src-type">{s.type}</span>}
              </li>
            )
          })}
        </ul>
      </div>
    </details>
  )
}
