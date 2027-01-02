// In-memory (+ localStorage) mock state. Seeds = the list example of contracts/api/openapi.yaml,
// plus two older FACE_ON analyses so the trend chart has more than one point.
import type { AnalysisFailure, AnalysisListItem, AnalysisStatus, CameraView, ClubType, DiagnosisResult, Handedness } from '../api/types'
import { listExample } from './contractExamples'
import { buildLegacyResult, buildResult, type VARIANTS } from './results'

export type Scenario = 'ok' | 'fail' | 'retryable' | 'late'

export interface Job {
  analysisId: string
  videoId: string
  cameraView: CameraView
  clubType: ClubType
  handedness: Handedness
  baselineAnalysisId: string | null
  requestedAt: string
  scenario: Scenario
  variant: keyof typeof VARIANTS | 'legacy'
  /** seed jobs carry a fixed terminal state */
  fixed?: { status: AnalysisStatus['status']; completedAt: string | null; failure: AnalysisFailure | null }
}

export interface Video {
  videoId: string
  fileName: string
  contentType: string
  contentLength: number
  uploaded: boolean
}

/** ms after request at which a new job finishes (mock timing) */
export const TIMING = { fail: 4_000, complete: 7_000, lateComplete: 20_000 }

const KEY = 'swing-note.mock-db.v1'

function seeds(): Job[] {
  const fromExample: Job[] = listExample.items.map((it) => ({
    analysisId: it.analysisId,
    videoId: it.videoId,
    cameraView: it.cameraView,
    clubType: it.clubType,
    handedness: it.handedness,
    baselineAnalysisId: it.baselineAnalysisId,
    requestedAt: it.requestedAt,
    scenario: 'ok',
    variant: it.resultSchemaVersion?.startsWith('0.3') ? 'legacy' : 'example',
    fixed: { status: it.status, completedAt: it.completedAt, failure: it.failure },
  }))
  const extra: Job[] = [
    {
      analysisId: '2b7c8d9e-0f1a-4b2c-9d3e-4f5a6b7c8d9e',
      videoId: '1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d',
      cameraView: 'FACE_ON', clubType: 'IRON', handedness: 'RIGHT', baselineAnalysisId: null,
      requestedAt: '2026-12-26T06:10:00Z', scenario: 'ok', variant: 'older',
      fixed: { status: 'COMPLETED', completedAt: '2026-12-26T06:12:30Z', failure: null },
    },
    {
      analysisId: '3c8d9e0f-1a2b-4c3d-8e4f-5a6b7c8d9e0f',
      videoId: '1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d',
      cameraView: 'FACE_ON', clubType: 'IRON', handedness: 'RIGHT', baselineAnalysisId: null,
      requestedAt: '2026-12-27T07:20:00Z', scenario: 'ok', variant: 'middle',
      fixed: { status: 'COMPLETED', completedAt: '2026-12-27T07:22:10Z', failure: null },
    },
  ]
  return [...fromExample, ...extra]
}

interface State {
  jobs: Job[]
  videos: Video[]
}

function load(): State {
  try {
    const raw = typeof localStorage !== 'undefined' ? localStorage.getItem(KEY) : null
    if (raw) return JSON.parse(raw) as State
  } catch {
    /* ignore */
  }
  return { jobs: seeds(), videos: [] }
}

let state: State = load()

function save() {
  try {
    localStorage.setItem(KEY, JSON.stringify(state))
  } catch {
    /* ignore */
  }
}

export const db = {
  reset() {
    state = { jobs: seeds(), videos: [] }
    save()
  },
  jobs: () => state.jobs,
  job: (id: string) => state.jobs.find((j) => j.analysisId === id),
  addJob(j: Job) {
    state.jobs.unshift(j)
    save()
  },
  video: (id: string) => state.videos.find((v) => v.videoId === id),
  addVideo(v: Video) {
    state.videos.push(v)
    save()
  },
  markUploaded(id: string) {
    const v = state.videos.find((x) => x.videoId === id)
    if (v) v.uploaded = true
    save()
  },
}

const iso = (ms: number) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z')

export function statusOf(j: Job, now = Date.now()): AnalysisStatus {
  const base = {
    analysisId: j.analysisId,
    videoId: j.videoId,
    cameraView: j.cameraView,
    clubType: j.clubType,
    handedness: j.handedness,
    baselineAnalysisId: j.baselineAnalysisId,
    requestedAt: j.requestedAt,
    publishedAt: j.requestedAt,
  }
  if (j.fixed) return { ...base, ...j.fixed }
  const t0 = Date.parse(j.requestedAt)
  const el = now - t0
  const failed = (failure: AnalysisFailure): AnalysisStatus => ({ ...base, status: 'FAILED', failure, completedAt: iso(t0 + TIMING.fail) })
  switch (j.scenario) {
    case 'fail':
      if (el > TIMING.fail)
        return failed({ errorCode: 'VIDEO_TOO_LONG', message: '영상이 15초보다 깁니다. 스윙 1회만 담아 15초 이내로 다시 촬영해 주세요.', retryable: false })
      break
    case 'retryable':
      if (el > TIMING.fail)
        return failed({ errorCode: 'INTERNAL_ERROR', message: '분석 중 일시적인 오류가 발생했습니다. 잠시 뒤 다시 분석해 주세요.', retryable: true })
      break
    case 'late':
      if (el > TIMING.lateComplete) return { ...base, status: 'COMPLETED', failure: null, completedAt: iso(t0 + TIMING.lateComplete) }
      if (el > TIMING.fail)
        return failed({ errorCode: 'PROCESSING_TIMEOUT', message: '처리 시간이 부족해 분석을 마치지 못했습니다. 다시 분석해 주세요.', retryable: true })
      break
    case 'ok':
      if (el > TIMING.complete) return { ...base, status: 'COMPLETED', failure: null, completedAt: iso(t0 + TIMING.complete) }
  }
  return { ...base, status: 'PROCESSING', failure: null, completedAt: null }
}

export function resultOf(j: Job, completedAt: string): DiagnosisResult {
  const p = {
    analysisId: j.analysisId,
    videoId: j.videoId,
    cameraView: j.cameraView,
    clubType: j.clubType,
    handedness: j.handedness,
    completedAt,
    baselineAnalysisId: j.baselineAnalysisId,
  }
  return j.variant === 'legacy' ? buildLegacyResult(p) : buildResult({ ...p, variant: j.variant })
}

export function listItemOf(j: Job, now = Date.now()): AnalysisListItem {
  const s = statusOf(j, now)
  const done = s.status === 'COMPLETED'
  const r = done ? resultOf(j, s.completedAt!) : null
  const legacy = j.variant === 'legacy'
  const rulesVersion = r?.pipeline.rulesVersion ?? null
  return {
    analysisId: s.analysisId,
    videoId: s.videoId,
    status: s.status,
    cameraView: s.cameraView,
    clubType: s.clubType,
    handedness: s.handedness,
    baselineAnalysisId: s.baselineAnalysisId,
    resultSchemaVersion: r?.schemaVersion ?? null,
    rulesVersion,
    rulesLine: rulesVersion ? rulesVersion.split('.').slice(0, 2).join('.') : null,
    summary: r
      ? {
          scoreScheme: legacy ? 'LEGACY_PASS_RATE' : 'PHASE_WEIGHTED',
          overallScore: legacy ? null : r.summary.overallScore,
          overallUnavailableReason: legacy ? null : r.summary.overallUnavailableReason,
          overallUnavailableMessage: legacy ? null : r.summary.overallUnavailableMessage,
          verdictCounts: r.summary.verdictCounts,
          phaseScores: legacy
            ? []
            : r.summary.phaseScores.map(({ phaseId, label, score, unavailableReason }) => ({ phaseId, label, score, unavailableReason })),
        }
      : null,
    failure: s.failure,
    requestedAt: s.requestedAt,
    completedAt: s.completedAt,
  }
}
