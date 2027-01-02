import { useMemo } from 'react'
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { AnalysisDetail, DiagnosisCheck, DiagnosisResult, MetricUnit } from '../../api/types'
import { frameAtTime } from '../../lib/overlay'
import { EVENT_LABEL, EVENT_ORDER } from '../../lib/labels'
import { checkValue } from '../../lib/format'

const toDisplay = (unit: MetricUnit, v: number) => (unit === 'TORSO_LENGTH' ? v * 100 : v)
const unitSuffix = (unit: MetricUnit) => (unit === 'TORSO_LENGTH' ? '%' : unit === 'DEGREE' ? '°' : '')

/** Time curve of the rule's source series (detail.json timeSeries), with the general range band and swing events. */
export function SeriesChart({
  detail,
  check,
  result,
  currentFrame,
  onSeek,
}: {
  detail: AnalysisDetail
  check: DiagnosisCheck
  result: DiagnosisResult
  currentFrame: number
  onSeek: (frame: number) => void
}) {
  const series = detail.timeSeries.find((s) => s.seriesId === check.seriesId)
  const baseSeries = detail.baseline?.timeSeries.find((s) => s.seriesId === check.seriesId)
  const ev = detail.events
  const t0 = Math.max(0, (detail.timeSec[ev.ADDRESS] ?? 0) - 0.4)
  const t1 = (detail.timeSec[ev.FINISH] ?? 0) + 0.4

  const data = useMemo(() => {
    if (!series) return []
    return detail.timeSec
      .map((t, i) => ({
        t,
        v: series.values[i] == null ? null : toDisplay(series.unit, series.values[i] as number),
        b: baseSeries?.values[i] == null ? null : toDisplay(series.unit, baseSeries.values[i] as number),
      }))
      .filter((d) => d.t >= t0 && d.t <= t1)
  }, [detail.timeSec, series, baseSeries, t0, t1])

  if (!check.seriesId || !series) {
    if (check.timing.kind === 'INTERVAL') return <TempoBars result={result} />
    return <p className="hint">이 지표는 시간 곡선이 없습니다.</p>
  }

  const unit = series.unit
  let band: { lo: number; hi: number } | null = null
  if (check.range) {
    const offset =
      check.timing.kind === 'CHANGE' && check.timing.baseEvent ? ((series.values[ev[check.timing.baseEvent]] as number | null) ?? 0) : 0
    band = { lo: toDisplay(unit, offset + check.range.good.min), hi: toDisplay(unit, offset + check.range.good.max) }
  }
  const mf = check.frame
  const mv = mf != null ? series.values[mf] : null
  const playT = detail.timeSec[currentFrame]
  const fmt = (n: number) => `${Number(n.toFixed(unit === 'RATIO' ? 2 : 1))}${unitSuffix(unit)}`

  return (
    <figure className="series">
      <figcaption>
        <span className="series-title">{check.label}</span>
        <span className="hint">
          {check.timing.kind === 'CHANGE' ? '어드레스 위치를 기준으로 그린 변화. 띠는 일반 범위' : '띠는 일반 범위'}
          {baseSeries ? ', 점선은 이전 스윙' : ''}
        </span>
      </figcaption>
      <div className="series-chart">
        <ResponsiveContainer width="100%" height={200}>
          <LineChart
            data={data}
            margin={{ top: 18, right: 8, bottom: 0, left: -12 }}
            onClick={(s) => {
              const x = (s as { activeLabel?: number | string } | null)?.activeLabel
              if (x != null) onSeek(frameAtTime(detail.timeSec, Number(x)))
            }}
          >
            <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
            <XAxis dataKey="t" type="number" domain={[t0, t1]} tickFormatter={(t) => `${Number(t).toFixed(1)}s`} stroke="var(--ink-3)" tick={{ fontSize: 11 }} />
            <YAxis tickFormatter={(v) => fmt(Number(v))} stroke="var(--ink-3)" tick={{ fontSize: 11 }} width={52} domain={['auto', 'auto']} />
            {band && <ReferenceArea y1={band.lo} y2={band.hi} fill="var(--v-GOOD)" fillOpacity={0.14} stroke="none" ifOverflow="extendDomain" />}
            {EVENT_ORDER.filter((e) => e !== 'TAKEAWAY_END').map((e) => (
              <ReferenceLine
                key={e}
                x={detail.timeSec[ev[e]]}
                stroke="var(--ink-3)"
                strokeDasharray="2 3"
                label={{ value: EVENT_LABEL[e], position: e === 'FINISH' ? 'insideBottomRight' : 'top', fontSize: 10, fill: 'var(--ink-2)' }}
              />
            ))}
            {playT != null && playT >= t0 && playT <= t1 && <ReferenceLine x={playT} stroke="var(--flag)" strokeWidth={2} />}
            {baseSeries && <Line dataKey="b" stroke="var(--ghost)" strokeDasharray="5 4" dot={false} strokeWidth={1.6} isAnimationActive={false} connectNulls name="이전 스윙" />}
            <Line dataKey="v" stroke="var(--ink)" dot={false} strokeWidth={2} isAnimationActive={false} connectNulls name="이번 스윙" />
            {mf != null && mv != null && (
              <ReferenceDot x={detail.timeSec[mf]} y={toDisplay(unit, mv as number)} r={5} fill={`var(--v-${check.verdict})`} stroke="var(--surface)" strokeWidth={2} />
            )}
            <Tooltip
              formatter={(v) => (typeof v === 'number' ? fmt(v) : '—')}
              labelFormatter={(t) => `${Number(t).toFixed(2)}초`}
              contentStyle={{ background: 'var(--surface)', border: '1px solid var(--rule)', borderRadius: 6, fontSize: 12 }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="series-foot">
        판정값 <strong>{checkValue(check).main}</strong>
        <span className="hint"> 그래프를 누르면 그 순간으로 영상이 이동합니다.</span>
      </p>
    </figure>
  )
}

function TempoBars({ result }: { result: DiagnosisResult }) {
  const { backswingSec, downswingSec, ratio } = result.swing.tempo
  const total = backswingSec + downswingSec
  return (
    <figure className="tempo">
      <figcaption className="series-title">템포 (백스윙 : 다운스윙)</figcaption>
      <div className="tempo-bar" role="img" aria-label={`백스윙 ${backswingSec.toFixed(2)}초, 다운스윙 ${downswingSec.toFixed(2)}초, ${ratio.toFixed(1)} 대 1`}>
        <span className="tempo-back" style={{ flexGrow: backswingSec / total }}>
          백스윙 {backswingSec.toFixed(2)}초
        </span>
        <span className="tempo-down" style={{ flexGrow: downswingSec / total }}>
          {downswingSec.toFixed(2)}초
        </span>
      </div>
      <p className="series-foot">
        <strong className="num">{ratio.toFixed(1)} : 1</strong> <span className="hint">투어 선수 평균은 대략 3.7~3.9 : 1입니다.</span>
      </p>
    </figure>
  )
}
