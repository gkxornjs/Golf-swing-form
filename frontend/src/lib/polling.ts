import type { AnalysisStatus, AnalysisStatusCode } from '../api/types'

/** Contract: recommended poll interval 3s; stop on COMPLETED / FAILED. */
export const POLL_INTERVAL_MS = 3_000
/** Contract recommends backing off after 5 minutes of PROCESSING and showing a delay notice. */
export const SLOW_AFTER_MS = 5 * 60_000
export const SLOW_POLL_INTERVAL_MS = 15_000

export function isTerminal(status: AnalysisStatusCode | undefined): boolean {
  return status === 'COMPLETED' || status === 'FAILED'
}

/** Elapsed ms since the job was queued (publishedAt) or created (requestedAt). */
export function elapsedMs(s: Pick<AnalysisStatus, 'requestedAt' | 'publishedAt'>, now = Date.now()): number {
  const start = Date.parse(s.publishedAt ?? s.requestedAt)
  return Number.isFinite(start) ? Math.max(0, now - start) : 0
}

export function isDelayed(s: AnalysisStatus | undefined, now = Date.now()): boolean {
  return !!s && !isTerminal(s.status) && elapsedMs(s, now) > SLOW_AFTER_MS
}

/** Next poll delay for TanStack Query's refetchInterval, or false to stop polling. */
export function nextPollDelay(s: AnalysisStatus | undefined, now = Date.now()): number | false {
  if (!s) return POLL_INTERVAL_MS
  if (isTerminal(s.status)) return false
  return isDelayed(s, now) ? SLOW_POLL_INTERVAL_MS : POLL_INTERVAL_MS
}
