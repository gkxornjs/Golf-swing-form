import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useAnalyses, useCatalog, useMetricHistory } from '../api/queries'
import type { CameraView, ClubType, MetricHistoryItem, Verdict } from '../api/types'
import { Segmented } from '../components/FilterBar'
import { clubOptions, viewOptions } from '../lib/filterOptions'
import { ErrorState, Loading, Notice } from '../components/States'
import { VerdictMark } from '../components/Verdict'
import { verdictText } from '../components/result/labels'
import { checkValue, formatShortDate } from '../lib/format'
import { CLUB_LABEL } from '../lib/labels'
import { versionLine } from '../lib/score'

type Mode = 'value' | 'score'

export function TrendsPage() {
  const catalog = useCatalog()
  const navigate = useNavigate()
  const [view, setView] = useState<CameraView>('FACE_ON')
  const [club, setClub] = useState<ClubType | 'ALL'>('ALL')
  const [metricId, setMetricId] = useState<string | null>(null)
  const [mode, setMode] = useState<Mode>('value')
  const [line, setLine] = useState<string | null>(null)

  const completed = useAnalyses({ status: 'COMPLETED', cameraView: view, size: 50 })
  const lines = useMemo(() => {
    const s = new Set<string>()
    completed.data?.items.forEach((i) => i.rulesLine && s.add(i.rulesLine))
    const cur = versionLine(catalog.data?.catalogVersion)
    if (cur) s.add(cur)
    return [...s].sort().reverse()
  }, [completed.data, catalog.data])
  const rulesLine = line ?? versionLine(catalog.data?.catalogVersion) ?? lines[0] ?? undefined

  const metrics = useMemo(() => (catalog.data?.metrics ?? []).filter((m) => m.cameraViews.includes(view)), [catalog.data, view])
  const metric = metrics.find((m) => m.metricId === metricId) ?? metrics.find((m) => !m.infoOnly) ?? metrics[0]
  const history = useMetricHistory(metric?.metricId, {
    cameraView: view,
    clubType: club === 'ALL' ? undefined : club,
    rulesLine,
    limit: 30,
  })

  const items = useMemo(() => history.data?.items ?? [], [history.data])
  const unit = items[0]?.check.unit ?? metric?.unit ?? 'DEGREE'
  const disp = (v: number) => (unit === 'TORSO_LENGTH' ? v * 100 : v)
  const data = items.map((it, i) => ({
    i,
    date: formatShortDate(it.completedAt),
    v: it.check.value == null ? null : disp(it.check.value),
    s: (it.check.score as number | null | undefined) ?? null,
    verdict: it.check.verdict,
    it,
  }))
  // a range band is drawn only if every point was judged with the same band
  const ranges = new Set(items.map((i) => JSON.stringify(i.check.range?.good ?? null)))
  const band = ranges.size === 1 && items[0]?.check.range ? items[0].check.range.good : null
  const suffix = unit === 'TORSO_LENGTH' ? '%' : unit === 'DEGREE' ? '°' : ''

  if (catalog.isLoading) return <Loading />
  if (catalog.isError) return <ErrorState error={catalog.error} onRetry={() => catalog.refetch()} />

  return (
    <div className="page page-trends">
      <header className="page-head">
        <h1 className="page-title">지표 추이</h1>
        <p className="lede">같은 지표가 분석마다 어떻게 바뀌었는지 봅니다. 같은 촬영 각도, 같은 규칙 버전끼리만 이어 그립니다.</p>
      </header>

      <div className="filters">
        <Segmented label="촬영 각도" value={view} options={viewOptions(false)} onChange={(v) => { setView(v as CameraView); setMetricId(null) }} />
        <Segmented label="클럽" value={club} options={clubOptions} onChange={setClub} />
        <label className="filter">
          <span className="filter-label">지표</span>
          <select className="input" value={metric?.metricId ?? ''} onChange={(e) => setMetricId(e.target.value)}>
            {metrics.map((m) => (
              <option key={m.metricId} value={m.metricId}>
                {m.label}
                {m.infoOnly ? ' (참고)' : ''}
              </option>
            ))}
          </select>
        </label>
        {lines.length > 1 && (
          <label className="filter">
            <span className="filter-label">규칙 버전</span>
            <select className="input" value={rulesLine} onChange={(e) => setLine(e.target.value)}>
              {lines.map((l) => (
                <option key={l} value={l}>
                  {l}.x{l === versionLine(catalog.data?.catalogVersion) ? ' (현재)' : ''}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      <Segmented
        label="보기"
        value={mode}
        options={[
          { value: 'value', label: '측정값' },
          { value: 'score', label: '규칙 점수' },
        ]}
        onChange={setMode}
      />

      {history.isLoading && <Loading />}
      {history.isError && <ErrorState error={history.error} onRetry={() => history.refetch()} />}
      {history.data && items.length === 0 && (
        <div className="empty">
          <p>이 조건으로 측정한 분석이 아직 없습니다.</p>
          <Link to="/" className="btn btn-primary">새 분석 요청</Link>
        </div>
      )}
      {items.length > 0 && (
        <>
          {items.length === 1 && <Notice><p>분석이 하나뿐이라 아직 추이를 그릴 수 없습니다. 같은 각도로 몇 번 더 분석해 보세요.</p></Notice>}
          <figure className="trend-chart">
            <figcaption className="sr-only">{metric?.label} 추이</figcaption>
            <ResponsiveContainer width="100%" height={260}>
              <LineChart
                data={data}
                margin={{ top: 16, right: 16, bottom: 4, left: -8 }}
                onClick={(s) => {
                  const idx = (s as { activeTooltipIndex?: number } | null)?.activeTooltipIndex
                  if (idx != null && data[idx]) navigate(`/analyses/${data[idx].it.analysisId}`)
                }}
              >
                <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                <XAxis dataKey="date" stroke="var(--ink-3)" tick={{ fontSize: 11 }} />
                {mode === 'value' ? (
                  <YAxis stroke="var(--ink-3)" tick={{ fontSize: 11 }} tickFormatter={(v) => `${Number(Number(v).toFixed(1))}${suffix}`} domain={['auto', 'auto']} width={52} />
                ) : (
                  <YAxis stroke="var(--ink-3)" tick={{ fontSize: 11 }} domain={[0, 100]} width={40} />
                )}
                {mode === 'value' && band && <ReferenceArea y1={disp(band.min)} y2={disp(band.max)} fill="var(--v-GOOD)" fillOpacity={0.14} ifOverflow="extendDomain" />}
                {mode === 'score' && <ReferenceArea y1={60} y2={100} fill="var(--v-CAUTION)" fillOpacity={0.06} />}
                <Line
                  dataKey={mode === 'value' ? 'v' : 's'}
                  stroke="var(--ink)"
                  strokeWidth={2}
                  isAnimationActive={false}
                  connectNulls
                  dot={(p) => {
                    const { key, ...rest } = p as DotProps & { key?: string }
                    return <TrendDot key={key} {...rest} />
                  }}
                  activeDot={false}
                />
                <Tooltip
                  formatter={(v) => (typeof v === 'number' ? (mode === 'value' ? `${v.toFixed(1)}${suffix}` : `${v}점`) : '—')}
                  contentStyle={{ background: 'var(--surface)', border: '1px solid var(--rule)', borderRadius: 6, fontSize: 12 }}
                />
              </LineChart>
            </ResponsiveContainer>
            <p className="hint">
              {mode === 'value' ? (band ? '띠는 일반 범위입니다.' : '분석마다 판정 범위가 달라(클럽 등) 범위 띠를 그리지 않았습니다.') : '규칙 점수는 같은 규칙 버전 안에서만 비교할 수 있습니다.'}{' '}
              점을 누르면 그 분석으로 이동합니다.
            </p>
          </figure>
          <HistoryTable items={items} catalog={catalog.data} />
        </>
      )}
    </div>
  )
}

interface DotProps {
  cx?: number
  cy?: number
  index?: number
  payload?: { verdict: Verdict }
}

function TrendDot({ cx, cy, payload }: DotProps) {
  if (cx == null || cy == null || !payload) return null
  const v = payload.verdict
  const c = `var(--v-${v})`
  if (v === 'CAUTION' || v === 'NEEDS_WORK')
    return (
      <g>
        <rect x={cx - 5} y={cy - 5} width={10} height={10} fill="var(--surface)" stroke={c} strokeWidth={2} />
        {v === 'NEEDS_WORK' && <rect x={cx - 2.5} y={cy - 2.5} width={5} height={5} fill={c} />}
      </g>
    )
  return <circle cx={cx} cy={cy} r={5} fill="var(--surface)" stroke={c} strokeWidth={2} strokeDasharray={v === 'INFO' ? '2 2' : undefined} />
}

function HistoryTable({ items, catalog }: { items: MetricHistoryItem[]; catalog?: Parameters<typeof verdictText>[2] }) {
  return (
    <table className="hist-table">
      <caption className="sr-only">분석별 측정값</caption>
      <thead>
        <tr>
          <th scope="col">날짜</th>
          <th scope="col">클럽</th>
          <th scope="col">측정값</th>
          <th scope="col">판정</th>
        </tr>
      </thead>
      <tbody>
        {[...items].reverse().map((it) => (
          <tr key={it.analysisId}>
            <th scope="row">
              <Link to={`/analyses/${it.analysisId}`}>{formatShortDate(it.completedAt)}</Link>
            </th>
            <td>{CLUB_LABEL[it.clubType]}</td>
            <td className="num">{checkValue(it.check).main}</td>
            <td className={`v-${it.check.verdict}`}>
              <VerdictMark verdict={it.check.verdict} /> {verdictText(it.check.verdict, it.check.verdictLabel, catalog)}
              {typeof it.check.score === 'number' && <span className="muted"> {it.check.score}점</span>}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
