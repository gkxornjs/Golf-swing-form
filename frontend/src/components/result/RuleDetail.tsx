import type { DiagnosisCheck, MetricCatalog } from '../../api/types'
import { checkValue } from '../../lib/format'
import { CONFIDENCE_LABEL, EVIDENCE_LABEL, EVENT_LABEL } from '../../lib/labels'
import { Icon } from '../Icon'
import { RangeBar } from '../RangeBar'
import { plain } from './labels'

const CONF_NOTE: Record<string, string> = {
  LOW_VISIBILITY_JOINT: '관절이 잘 보이지 않는 프레임이 있었습니다',
  IMPACT_UNCERTAIN: '임팩트 시점이 불확실합니다',
  ADDRESS_NOT_STABLE: '어드레스 자세가 안정적이지 않았습니다',
  FPS_METADATA_SUSPECT: '영상 프레임 속도 정보가 의심스럽습니다',
}

export function RuleDetail({
  check,
  catalog,
  baselineValue,
  onShowInVideo,
}: {
  check: DiagnosisCheck
  catalog?: MetricCatalog
  baselineValue?: number | null
  onShowInVideo?: (check: DiagnosisCheck) => void
}) {
  const v = checkValue(check)
  const def = catalog?.metrics.find((m) => m.metricId === check.metricId)
  const sources = check.sourceIds.map((id) => ({ id, src: catalog?.sources.find((s) => s.sourceId === id) }))
  const notes = (check.confidenceNotes ?? []) as string[]
  const timingText =
    check.timing.kind === 'AT_EVENT'
      ? `${EVENT_LABEL[check.timing.event]} 순간`
      : check.timing.kind === 'CHANGE' && check.timing.baseEvent
        ? `${EVENT_LABEL[check.timing.baseEvent]} 대비 ${EVENT_LABEL[check.timing.event]}에서 바뀐 양`
        : '백스윙 시간 ÷ 다운스윙 시간'

  return (
    <div className={`rule-detail v-${check.verdict}`}>
      <div className="rd-value">
        <span className="rd-num">{v.main}</span>
        <span className="rd-unit">
          {v.unit}
          {v.hint && <span className="rd-hint">{v.hint}</span>}
        </span>
      </div>
      <p className="rd-timing">{timingText}</p>
      {check.verdict !== 'UNAVAILABLE' && <RangeBar check={check} baselineValue={baselineValue} />}
      <p className="rd-feedback">{check.feedback}</p>
      <dl className="rd-meta">
        <div>
          <dt>측정</dt>
          <dd>{CONFIDENCE_LABEL[check.confidence]}</dd>
        </div>
        <div>
          <dt>기준</dt>
          <dd>
            {EVIDENCE_LABEL[check.evidenceLevel]}
            {check.range && check.range.clubBasis !== 'ALL' && <> ({check.range.clubBasis === 'DRIVER' ? '드라이버' : '아이언'} 범위)</>}
          </dd>
        </div>
      </dl>
      {notes.length > 0 && (
        <ul className="rd-notes">
          {notes.map((n) => (
            <li key={n}>{CONF_NOTE[n] ?? n}</li>
          ))}
        </ul>
      )}
      <div className="rd-actions">
        {check.frame !== null && onShowInVideo && (
          <button type="button" className="btn btn-quiet btn-sm" onClick={() => onShowInVideo(check)}>
            <Icon name="play" size={14} /> 영상에서 보기
          </button>
        )}
      </div>
      <details className="rd-more">
        <summary>재는 방법과 근거</summary>
        {def ? (
          <div className="rd-more-body">
            <p><strong>계산</strong> {plain(def.calculation)}</p>
            <p><strong>범위 근거</strong> {plain(def.rangeBasis)}</p>
            <p><strong>2D 영상 한계</strong> {plain(def.limitations2d)}</p>
          </div>
        ) : (
          <p className="hint">지표 설명을 불러오지 못했습니다.</p>
        )}
        <ul className="sources">
          {sources.map(({ id, src }) => (
            <li key={id}>
              {src ? (
                <a href={src.url} target="_blank" rel="noreferrer noopener">
                  {plain(src.citation.split(' — ')[0])}
                  <Icon name="link" size={13} />
                </a>
              ) : (
                <span>{id}</span>
              )}
              {src && <span className="src-type">{src.type}</span>}
            </li>
          ))}
        </ul>
      </details>
    </div>
  )
}
