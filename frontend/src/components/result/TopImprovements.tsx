import type { MetricCatalog, PhaseId, TopImprovement } from '../../api/types'
import { VerdictBadge } from '../Verdict'
import { verdictText } from './labels'

export function TopImprovements({
  items,
  catalog,
  phaseLabel,
  onOpen,
}: {
  items: TopImprovement[]
  catalog?: MetricCatalog
  phaseLabel: (p: PhaseId | undefined) => string | undefined
  onOpen: (phaseId: PhaseId | undefined, metricId: string) => void
}) {
  return (
    <section className="top-imp" aria-labelledby="top-imp-title">
      <h2 id="top-imp-title" className="section-title">먼저 볼 것</h2>
      {items.length === 0 ? (
        <p className="empty-line">눈에 띄는 개선 포인트가 없습니다. 지금 자세를 유지해 보세요.</p>
      ) : (
        <ol className="top-imp-list">
          {items.map((t) => (
            <li key={t.metricId}>
              <button type="button" className="top-imp-item" onClick={() => onOpen(t.phaseId, t.metricId)}>
                <span className="ti-head">
                  <span className="ti-label">{t.label}</span>
                  <VerdictBadge verdict={t.verdict} label={verdictText(t.verdict, t.verdictLabel, catalog)} />
                </span>
                <span className="ti-feedback">{t.feedback}</span>
                <span className="ti-meta">
                  {phaseLabel(t.phaseId) && <span>{phaseLabel(t.phaseId)}</span>}
                  {typeof t.deduction === 'number' && <span className="num">−{t.deduction}점</span>}
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
