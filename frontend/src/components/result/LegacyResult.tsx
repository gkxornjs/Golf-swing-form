import { useState } from 'react'
import type { DiagnosisCheck, DiagnosisResult, MetricCatalog } from '../../api/types'
import { Notice } from '../States'
import { VerdictMark } from '../Verdict'
import { Icon } from '../Icon'
import { RuleDetail } from './RuleDetail'
import { verdictText } from './labels'

/** Results stored as 0.3.x (rules 0.1.x): no phase scores, pass-rate overall score → not shown as a score. */
export function LegacyResult({ result, catalog, onShowInVideo }: { result: DiagnosisResult; catalog?: MetricCatalog; onShowInVideo: (c: DiagnosisCheck) => void }) {
  const [open, setOpen] = useState<string | null>(null)
  return (
    <section className="legacy" aria-labelledby="legacy-title">
      <Notice title="이전 방식으로 만든 결과입니다">
        <p>이 분석은 구간별 점수가 생기기 전 규칙(버전 {result.pipeline.rulesVersion})으로 진단했습니다. 지금 점수와 계산 방식이 달라 점수는 보여 드리지 않고, 지표별 판정만 보여 드립니다.</p>
      </Notice>
      <h2 id="legacy-title" className="section-title">지표별 판정</h2>
      <ul className="rules">
        {result.checks.map((c) => (
          <li key={c.metricId} className={`rule${open === c.metricId ? ' is-open' : ''}`}>
            <button type="button" className="rule-row" aria-expanded={open === c.metricId} onClick={() => setOpen(open === c.metricId ? null : c.metricId)}>
              <span className={`rule-mark v-${c.verdict}`}><VerdictMark verdict={c.verdict} /></span>
              <span className="rule-name">
                {c.label}
                <span className={`rule-verdict v-${c.verdict}`}>{verdictText(c.verdict, c.verdictLabel, catalog)}</span>
              </span>
              <span className="rule-score" />
              <span className="rule-ded" />
              <span className="rule-chevron" aria-hidden="true"><Icon name="next" size={16} /></span>
            </button>
            {open === c.metricId && <RuleDetail check={c} catalog={catalog} onShowInVideo={onShowInVideo} />}
          </li>
        ))}
      </ul>
    </section>
  )
}
