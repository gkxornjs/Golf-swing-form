import { useCallback, useMemo, useRef, useState } from 'react'
import { useAnalysisDetail, useAnalysisResult, useCatalog } from '../../api/queries'
import type { AnalysisStatus, BaselineComparison, DiagnosisCheck, PhaseId } from '../../api/types'
import { isLegacyResult } from '../../lib/score'
import { formatDateTime } from '../../lib/format'
import { ErrorState, Loading, Notice } from '../States'
import { SettingChips } from '../SettingChips'
import { ScoreCard } from './ScoreCard'
import { TopImprovements } from './TopImprovements'
import { PhasePanel } from './PhasePanel'
import { SwingViewer, type SwingViewerHandle } from './SwingViewer'
import { SeriesChart } from './SeriesChart'
import { BaselineSection } from './BaselineSection'
import { LegacyResult } from './LegacyResult'

export function ResultView({ status }: { status: AnalysisStatus }) {
  const res = useAnalysisResult(status.analysisId, true)
  const catalog = useCatalog()
  const detail = useAnalysisDetail(status.analysisId, res.data?.detail.url)
  const viewer = useRef<SwingViewerHandle>(null)
  const viewerSection = useRef<HTMLElement>(null)
  const phaseSection = useRef<HTMLDivElement>(null)

  const result = res.data?.result
  const legacy = res.data ? isLegacyResult(res.data.resultSchemaVersion) : false
  const summary = result?.summary

  const initialPhase = (summary?.topImprovements?.[0]?.phaseId ?? summary?.phaseScores?.find((p) => p.score !== null)?.phaseId ?? null) as PhaseId | null
  const [phase, setPhase] = useState<PhaseId | null>(null)
  const [openMetric, setOpenMetric] = useState<string | null>(null)
  const [chartMetric, setChartMetric] = useState<string | null>(null)
  const [frame, setFrame] = useState(0)
  const selectedPhase = phase ?? initialPhase

  // default chart = first improvement point with a time series, else the first rule with one
  const chartable = useMemo(() => (result?.checks ?? []).filter((c) => c.seriesId || c.timing.kind === 'INTERVAL'), [result])
  const defaultChart = summary?.topImprovements?.find((t) => chartable.some((c) => c.metricId === t.metricId))?.metricId ?? chartable[0]?.metricId ?? null
  const chartCheck = chartable.find((c) => c.metricId === (chartMetric ?? defaultChart))

  // throttle frame updates coming from the player (chart playhead)
  const lastFrameAt = useRef(0)
  const onFrame = useCallback((f: number) => {
    const now = performance.now()
    if (now - lastFrameAt.current > 90) {
      lastFrameAt.current = now
      setFrame(f)
    }
  }, [])

  if (res.isLoading) return <Loading label="결과를 불러오는 중" />
  if (res.isError || !res.data || !result) return <ErrorState error={res.error} onRetry={() => res.refetch()} title="결과를 불러오지 못했습니다" />

  const data = res.data
  const baseline = result.baselineComparison as BaselineComparison | undefined
  const warnings = result.warnings ?? []
  const phaseLabel = (p: PhaseId | undefined) => summary?.phaseScores?.find((x) => x.phaseId === p)?.label

  function showInVideo(c: DiagnosisCheck) {
    if (c.frame == null) return
    viewer.current?.seekToFrame(c.frame)
    if (c.seriesId || c.timing.kind === 'INTERVAL') setChartMetric(c.metricId)
    viewerSection.current?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' })
  }

  function openImprovement(p: PhaseId | undefined, metricId: string) {
    if (p) setPhase(p)
    setOpenMetric(metricId)
    setChartMetric(chartable.some((c) => c.metricId === metricId) ? metricId : null)
    requestAnimationFrame(() => phaseSection.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
  }

  const ps = summary?.phaseScores?.find((p) => p.phaseId === selectedPhase)
  const phaseDef = catalog.data?.phases.find((p) => p.phaseId === selectedPhase)
  const eventFrame = phaseDef && detail.data ? detail.data.events[phaseDef.eventRange.start] : undefined

  return (
    <div className="page page-result">
      <header className="page-head result-head">
        <p className="page-kicker">{formatDateTime(data.requestedAt)}</p>
        <h1 className="page-title">스윙 진단</h1>
        <SettingChips cameraView={data.cameraView} clubType={data.clubType} handedness={data.handedness} />
      </header>

      <div className="result-layout">
        <div className="result-main">
          {legacy ? (
            <LegacyResult result={result} catalog={catalog.data} onShowInVideo={showInVideo} />
          ) : (
            summary && (
              <>
                <ScoreCard summary={summary} catalog={catalog.data} selected={selectedPhase} onSelect={(p) => { setPhase(p); setOpenMetric(null) }} />
                <TopImprovements items={summary.topImprovements} catalog={catalog.data} phaseLabel={phaseLabel} onOpen={openImprovement} />
                <div ref={phaseSection} className="phase-anchor">
                  {ps && (
                    <PhasePanel
                      phase={ps}
                      checks={result.checks}
                      catalog={catalog.data}
                      openMetric={openMetric}
                      onToggleMetric={(id) => {
                        setOpenMetric((cur) => (cur === id ? null : id))
                        if (chartable.some((c) => c.metricId === id)) setChartMetric(id)
                      }}
                      onShowInVideo={showInVideo}
                      onShowPhase={eventFrame !== undefined ? () => { viewer.current?.seekToFrame(eventFrame); viewerSection.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }) } : undefined}
                      baseline={baseline}
                    />
                  )}
                </div>
              </>
            )
          )}
        </div>

        <aside className="result-side" ref={viewerSection} aria-labelledby="viewer-title">
          <h2 id="viewer-title" className="section-title">내 스윙</h2>
          {!data.videoAvailable && (
            <Notice>
              <p>원본 영상은 업로드 30일 뒤 삭제되어 관절 스켈레톤만 보여 드립니다. 진단 결과는 그대로입니다.</p>
            </Notice>
          )}
          {detail.isLoading && <Loading label="스켈레톤 데이터를 받는 중" />}
          {detail.isError && <ErrorState error={detail.error} onRetry={() => res.refetch().then(() => detail.refetch())} title="스켈레톤을 불러오지 못했습니다" />}
          {detail.data && (
            <>
              <SwingViewer
                ref={viewer}
                detail={detail.data}
                videoUrl={data.userVideo?.url ?? null}
                focusMetricId={openMetric ?? chartCheck?.metricId ?? null}
                onFrame={onFrame}
                onVideoError={() => void res.refetch()}
              />
              {chartCheck && (
                <div className="chart-block">
                  <label className="chart-pick">
                    <span className="field-label">곡선으로 볼 지표</span>
                    <select className="input" value={chartCheck.metricId} onChange={(e) => setChartMetric(e.target.value)}>
                      {chartable.map((c) => (
                        <option key={c.metricId} value={c.metricId}>
                          {c.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <SeriesChart detail={detail.data} check={chartCheck} result={result} currentFrame={frame} onSeek={(f) => viewer.current?.seekToFrame(f)} />
                </div>
              )}
            </>
          )}
        </aside>

        <div className="result-foot">
          {baseline && <BaselineSection comparison={baseline} checks={result.checks} catalog={catalog.data} />}
          {warnings.length > 0 && (
            <Notice tone="warn" title="분석하면서 확인된 점">
              <ul className="plain-list">
                {warnings.map((w) => (
                  <li key={w.code}>{w.message}</li>
                ))}
              </ul>
            </Notice>
          )}
          <section className="fineprint" aria-label="결과를 읽을 때 알아 둘 점">
            <p>{catalog.data?.notice ?? '범위는 정답이 아니라 투어·숙련 골퍼에게서 흔히 보이는 범위입니다. 체형·클럽·스타일에 따라 범위 밖이어도 좋은 스윙일 수 있습니다.'}</p>
            <p>휴대폰 영상 한 대로 잰 2D 추정치입니다. 각도는 화면에 비친 각도이고, 체중 이동은 골반·머리 움직임으로 짐작한 값입니다.</p>
            <p>촬영 각도가 다른 분석끼리는 점수를 비교하지 마세요. 규칙 버전 {result.pipeline.rulesVersion}</p>
          </section>
        </div>
      </div>
    </div>
  )
}
