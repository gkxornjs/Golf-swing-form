// Builds result.json variants for the mock API, starting from the contract example.
import type { BaselineComparison, CameraView, ClubType, DiagnosisCheck, DiagnosisResult, Handedness, PhaseScore, Verdict } from '../api/types'
import { catalog, resultExample } from './contractExamples'
import { BASELINE_KEYS, seriesValue } from './synthPose'

const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v))

type Override = Partial<Pick<DiagnosisCheck, 'value' | 'verdict' | 'score' | 'deviation'>>

/** Hand-written check overrides for older mock swings (scores follow swing-metrics.md 2.5.1 bands). */
export const VARIANTS: Record<string, Record<string, Override>> = {
  example: {},
  older: {
    SPINE_TILT_IMPACT: { value: 1.2, verdict: 'NEEDS_WORK', score: 30, deviation: 'BELOW' },
    PELVIS_SWAY_TOP: { value: -0.112, verdict: 'NEEDS_WORK', score: 55, deviation: 'BELOW' },
    TEMPO_RATIO: { value: 2.7, verdict: 'CAUTION', score: 80, deviation: 'BELOW' },
  },
  middle: {
    SPINE_TILT_IMPACT: { value: 5.1, verdict: 'CAUTION', score: 71, deviation: 'BELOW' },
    PELVIS_SWAY_TOP: { value: -0.081, verdict: 'CAUTION', score: 75, deviation: 'BELOW' },
  },
}

function feedbackFor(metricId: string, verdict: Verdict, deviation: DiagnosisCheck['deviation']): string | undefined {
  const m = catalog.metrics.find((x) => x.metricId === metricId)
  if (!m) return undefined
  const key = verdict === 'GOOD' ? 'GOOD' : (deviation ?? 'NO_RANGE')
  return (m.feedback as Record<string, string>)[key]
}

/** Recomputes phase / overall scores with the formulas of swing-metrics.md 2.5.3–2.5.4. */
export function recomputeSummary(r: DiagnosisResult) {
  const labels = catalog.verdictLabels
  const scored = (c: DiagnosisCheck) => c.verdict === 'GOOD' || c.verdict === 'CAUTION' || c.verdict === 'NEEDS_WORK'
  const phases: PhaseScore[] = r.summary.phaseScores.map((ps) => {
    const rules = r.checks.filter((c) => c.phaseId === ps.phaseId && scored(c))
    if (!rules.length) return ps
    const wsum = rules.reduce((a, c) => a + (c.weight ?? 0), 0)
    const score = Math.round(rules.reduce((a, c) => a + (c.weight ?? 0) * (c.score ?? 0), 0) / wsum)
    return {
      ...ps,
      score,
      deductions: rules
        .map((c) => ({
          metricId: c.metricId,
          label: c.label,
          verdict: c.verdict as 'GOOD' | 'CAUTION' | 'NEEDS_WORK',
          verdictLabel: labels[c.verdict],
          score: c.score ?? 0,
          deduction: c.deduction ?? 0,
          weight: c.weight ?? 0,
          phaseDeduction: Math.round(((c.weight ?? 0) * (c.deduction ?? 0) * 10) / wsum) / 10,
        }))
        .sort((a, b) => b.phaseDeduction - a.phaseDeduction),
    }
  })
  const withScore = phases.filter((p) => p.score !== null)
  const W = withScore.reduce((a, p) => a + p.weight, 0)
  const overall = Math.round(withScore.reduce((a, p) => a + p.weight * (p.score ?? 0), 0) / W)
  r.summary.phaseScores = phases.map((p) => ({
    ...p,
    effectiveWeight: p.score === null ? null : Math.round((p.weight / W) * 1000) / 10,
  }))
  r.summary.overallScore = overall
  const counts = { GOOD: 0, CAUTION: 0, NEEDS_WORK: 0, INFO: 0, UNAVAILABLE: 0 }
  r.checks.forEach((c) => (counts[c.verdict] += 1))
  r.summary.verdictCounts = counts
  r.summary.topImprovements = r.checks
    .filter((c) => c.verdict === 'NEEDS_WORK' || c.verdict === 'CAUTION')
    .sort((a, b) => (b.deduction ?? 0) - (a.deduction ?? 0))
    .slice(0, 3)
    .map((c) => ({
      metricId: c.metricId,
      phaseId: c.phaseId,
      label: c.label,
      verdict: c.verdict as 'NEEDS_WORK' | 'CAUTION',
      verdictLabel: c.verdictLabel,
      score: c.score ?? 0,
      deduction: c.deduction ?? 0,
      feedback: c.feedback,
    }))
}

export interface ResultParams {
  analysisId: string
  videoId: string
  cameraView: CameraView
  clubType: ClubType
  handedness: Handedness
  completedAt: string
  variant: keyof typeof VARIANTS
  baselineAnalysisId?: string | null
}

export function buildResult(p: ResultParams): DiagnosisResult {
  const r = clone(resultExample)
  r.analysisId = p.analysisId
  r.videoId = p.videoId
  r.cameraView = p.cameraView
  r.clubType = p.clubType
  r.handedness = { value: p.handedness, assumed: false }
  r.completedAt = p.completedAt
  r.detailRef = { ...r.detailRef, key: `results/${p.analysisId}/detail.json` }
  r.poseRef = { ...r.poseRef, key: `results/${p.analysisId}/pose.json` }
  const ov = VARIANTS[p.variant]
  if (Object.keys(ov).length) {
    r.checks = r.checks.map((c) => {
      const o = ov[c.metricId]
      if (!o) return c
      const verdict = o.verdict ?? c.verdict
      const score = o.score ?? c.score
      return {
        ...c,
        ...o,
        verdictLabel: catalog.verdictLabels[verdict],
        deduction: score === null ? null : 100 - score,
        feedback: feedbackFor(c.metricId, verdict, o.deviation ?? c.deviation) ?? c.feedback,
      }
    })
    recomputeSummary(r)
  }
  if (p.baselineAnalysisId) {
    r.baselineComparison = buildBaselineComparison(r, p.baselineAnalysisId) as unknown as DiagnosisResult['baselineComparison']
  }
  return r
}

function verdictOf(c: DiagnosisCheck, v: number | null): Verdict {
  if (v === null) return 'UNAVAILABLE'
  if (!c.range || c.verdict === 'INFO') return c.verdict
  if (v >= c.range.good.min && v <= c.range.good.max) return 'GOOD'
  if (v >= c.range.caution.min && v <= c.range.caution.max) return 'CAUTION'
  return 'NEEDS_WORK'
}

function buildBaselineComparison(r: DiagnosisResult, baselineAnalysisId: string): BaselineComparison {
  const frameOf = (c: DiagnosisCheck) => c.frame ?? 0
  return {
    baselineAnalysisId,
    baselineCompletedAt: '2026-12-24T09:33:10Z',
    orientation: { baselineHandedness: 'RIGHT', mirrored: false },
    baselinePoseQuality: { detectedFrameRatio: 0.98, interpolatedRatio: 0.02 },
    similarityScore: 78.4,
    events: r.swing.events.map((e) => ({ ...e, baselineFrame: e.frame, baselineTimeSec: e.timeSec })),
    phases: [],
    baselineTempo: { backswingSec: 0.95, downswingSec: 0.33, ratio: 2.9 },
    checks: r.checks.map((c) => {
      const raw = c.seriesId ? seriesValue(BASELINE_KEYS, c.seriesId, frameOf(c)) : c.value === null ? null : 2.9
      const digits = c.unit === 'TORSO_LENGTH' ? 3 : c.unit === 'RATIO' ? 2 : 1
      const baselineValue = raw === null ? null : Number(raw.toFixed(digits))
      return {
        metricId: c.metricId as BaselineComparison['checks'][number]['metricId'],
        value: c.value,
        baselineValue,
        diff: c.value === null || baselineValue === null ? null : Number((c.value - baselineValue).toFixed(digits)),
        verdict: c.verdict,
        baselineVerdict: verdictOf(c, baselineValue),
      }
    }),
    series: [],
    handPath: { confidence: 'MEDIUM', phases: [] },
  }
}

/** A result stored by the previous pipeline (result 0.3.x, rules 0.1.x) — no phase scores. */
export function buildLegacyResult(p: Omit<ResultParams, 'variant'>): DiagnosisResult {
  const r = buildResult({ ...p, variant: 'example' }) as unknown as Record<string, any> // eslint-disable-line @typescript-eslint/no-explicit-any
  r.schemaVersion = '0.3.1'
  r.pipeline = { ...r.pipeline, pipelineVersion: '0.3.1', rulesVersion: '0.1.1' }
  r.summary = {
    overallScore: 83,
    verdictCounts: r.summary.verdictCounts,
    topImprovements: r.summary.topImprovements.map(({ metricId, label, verdict, feedback }: Record<string, unknown>) => ({
      metricId, label, verdict, feedback,
    })),
  }
  r.checks = r.checks.map((c: Record<string, unknown>) => {
    const { phaseId: _a, verdictLabel: _b, score: _c, deduction: _d, weight: _e, ...rest } = c
    return rest
  })
  return r as unknown as DiagnosisResult
}
