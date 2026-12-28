import type { MetricCatalog, Verdict } from '../../api/types'
import { VERDICT_LABEL_FALLBACK } from '../../lib/labels'

/** Result's own `verdictLabel` first (decision 005), then the catalog, then the same words as fallback. */
export function verdictText(verdict: Verdict, fromResult: string | undefined, catalog: MetricCatalog | undefined): string {
  return fromResult || catalog?.verdictLabels?.[verdict] || VERDICT_LABEL_FALLBACK[verdict]
}

/** Catalog strings may contain inline markdown (`code`, **bold**). Show them as plain text. */
export function plain(md: string | undefined | null): string {
  return (md ?? '').replace(/`([^`]*)`/g, '$1').replace(/\*\*([^*]*)\*\*/g, '$1')
}
