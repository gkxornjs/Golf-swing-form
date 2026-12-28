import type { DiagnosisCheck, MetricUnit } from '../api/types'

const NBSP = ' '
const MINUS = '−'

function signed(n: number, digits: number): string {
  const s = Math.abs(n).toFixed(digits)
  if (Number(s) === 0) return s
  return (n < 0 ? MINUS : '+') + s
}

/** Body-relative displacement assumption from swing-metrics.md 1.2 (S ≈ 50 cm, AI estimate). */
export const TORSO_CM_ASSUMED = 50

export interface FormattedValue {
  main: string
  unit: string
  hint?: string
}

/**
 * Formats a metric value for display.
 *  DEGREE        5.5°
 *  TORSO_LENGTH  −7.3 %  (몸통 길이 대비, 약 −3.7 cm)
 *  RATIO         3.1 : 1 for intervals (tempo), plain otherwise
 */
export function formatMetricValue(
  value: number | null | undefined,
  unit: MetricUnit,
  opts: { interval?: boolean } = {},
): FormattedValue {
  if (value === null || value === undefined) return { main: '—', unit: '' }
  switch (unit) {
    case 'DEGREE':
      return { main: `${value.toFixed(1)}°`, unit: '2D 각도' }
    case 'TORSO_LENGTH': {
      const pct = value * 100
      const cm = value * TORSO_CM_ASSUMED
      return {
        main: `${signed(pct, 1)}${NBSP}%`,
        unit: '몸통 길이 대비',
        hint: `약 ${signed(cm, 1)}${NBSP}cm (몸통 길이 ${TORSO_CM_ASSUMED}${NBSP}cm 가정)`,
      }
    }
    case 'RATIO':
      return opts.interval
        ? { main: `${value.toFixed(1)}${NBSP}:${NBSP}1`, unit: '백스윙 : 다운스윙' }
        : { main: value.toFixed(2), unit: '비율' }
  }
}

export function formatBound(value: number, unit: MetricUnit, interval = false): string {
  switch (unit) {
    case 'DEGREE':
      return `${trim(value, 1)}°`
    case 'TORSO_LENGTH':
      return `${trim(value * 100, 1)}%`
    case 'RATIO':
      return interval ? `${trim(value, 1)}:1` : trim(value, 2)
  }
}

function trim(n: number, d: number) {
  return Number(n.toFixed(d))
    .toString()
    .replace('-', MINUS)
}

export function checkValue(c: Pick<DiagnosisCheck, 'value' | 'unit' | 'timing'>): FormattedValue {
  return formatMetricValue(c.value, c.unit, { interval: c.timing?.kind === 'INTERVAL' })
}

const dateFmt = new Intl.DateTimeFormat('ko-KR', {
  month: 'long',
  day: 'numeric',
  weekday: 'short',
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'Asia/Seoul',
})
const shortDateFmt = new Intl.DateTimeFormat('ko-KR', { month: 'numeric', day: 'numeric', timeZone: 'Asia/Seoul' })

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : dateFmt.format(d)
}

export function formatShortDate(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const parts = shortDateFmt.formatToParts(d)
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? ''
  return `${get('month')}/${get('day')}`
}

export function formatBytes(n: number): string {
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

export function formatDuration(sec: number): string {
  return `${sec.toFixed(1)}초`
}
