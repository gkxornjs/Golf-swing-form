import { Link } from 'react-router-dom'
import type { BaselineComparison, DiagnosisCheck, MetricCatalog } from '../../api/types'
import { formatMetricValue } from '../../lib/format'
import { VerdictMark } from '../Verdict'
import { verdictText } from './labels'

export function BaselineSection({ comparison, checks, catalog }: { comparison: BaselineComparison; checks: DiagnosisCheck[]; catalog?: MetricCatalog }) {
  const rows = comparison.checks
    .map((b) => ({ b, c: checks.find((c) => c.metricId === b.metricId) }))
    .filter((r): r is { b: BaselineComparison['checks'][number]; c: DiagnosisCheck } => !!r.c && r.c.verdict !== 'INFO')
  return (
    <section className="baseline" aria-labelledby="baseline-title">
      <h2 id="baseline-title" className="section-title">이전 스윙과 비교</h2>
      <p className="lede">
        <Link to={`/analyses/${comparison.baselineAnalysisId}`}>비교한 이전 분석</Link>과 자세가 얼마나 닮았는지는{' '}
        <strong className="num">{Math.round(comparison.similarityScore)}</strong>/100입니다. 닮은 정도일 뿐 좋고 나쁨은 아닙니다.
      </p>
      {comparison.orientation.mirrored && <p className="hint">타석 방향이 달라 좌우를 뒤집어 비교했습니다.</p>}
      <table className="cmp-table">
        <caption className="sr-only">지표별 이전 값과 이번 값</caption>
        <thead>
          <tr>
            <th scope="col">지표</th>
            <th scope="col">이전</th>
            <th scope="col">이번</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ b, c }) => {
            const interval = c.timing.kind === 'INTERVAL'
            const prev = formatMetricValue(b.baselineValue, c.unit, { interval })
            const now = formatMetricValue(b.value, c.unit, { interval })
            return (
              <tr key={b.metricId}>
                <th scope="row">{c.label}</th>
                <td className={`v-${b.baselineVerdict}`}>
                  <VerdictMark verdict={b.baselineVerdict} /> <span className="num">{prev.main}</span>
                  <span className="sr-only"> {verdictText(b.baselineVerdict, undefined, catalog)}</span>
                </td>
                <td className={`v-${b.verdict}`}>
                  <VerdictMark verdict={b.verdict} /> <span className="num">{now.main}</span>
                  <span className="sr-only"> {verdictText(b.verdict, c.verdictLabel, catalog)}</span>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </section>
  )
}
