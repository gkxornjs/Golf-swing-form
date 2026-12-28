import { describe, expect, it } from 'vitest'
import type { AnalysisStatus } from '../api/types'
import { nextPollDelay, POLL_INTERVAL_MS, SLOW_POLL_INTERVAL_MS, isDelayed } from './polling'

const base: AnalysisStatus = {
  analysisId: '7e1f2a3b-5c6d-4e7f-8a9b-0c1d2e3f4a5b',
  videoId: '3d9a0b1c-4e5f-4a6b-8c7d-9e0f1a2b3c4d',
  cameraView: 'FACE_ON',
  clubType: 'IRON',
  handedness: 'RIGHT',
  baselineAnalysisId: null,
  status: 'PROCESSING',
  failure: null,
  requestedAt: '2026-12-24T09:31:00Z',
  publishedAt: '2026-12-24T09:31:00Z',
  completedAt: null,
}
const t0 = Date.parse('2026-12-24T09:31:00Z')

describe('poll interval (contract: 3 s, back off after 5 min, stop on terminal)', () => {
  it('polls every 3 s while PENDING/PROCESSING', () => {
    expect(nextPollDelay(undefined)).toBe(POLL_INTERVAL_MS)
    expect(nextPollDelay({ ...base, status: 'PENDING', publishedAt: null }, t0 + 1000)).toBe(POLL_INTERVAL_MS)
    expect(nextPollDelay(base, t0 + 60_000)).toBe(POLL_INTERVAL_MS)
  })
  it('backs off and reports delay after 5 minutes', () => {
    expect(nextPollDelay(base, t0 + 5 * 60_000 + 1)).toBe(SLOW_POLL_INTERVAL_MS)
    expect(isDelayed(base, t0 + 6 * 60_000)).toBe(true)
  })
  it('stops on COMPLETED and FAILED', () => {
    expect(nextPollDelay({ ...base, status: 'COMPLETED' }, t0)).toBe(false)
    expect(nextPollDelay({ ...base, status: 'FAILED', failure: { errorCode: 'X', message: 'm', retryable: false } }, t0)).toBe(false)
  })
})
