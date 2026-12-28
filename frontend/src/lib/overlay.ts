import type { AnalysisDetail } from '../api/types'

type Pt = [number, number] | null

export interface OverlayStyle {
  bone: string
  boneOutline: string
  ghost: string
  base: string
  measured: string
}

/** Nearest frame index for a video time (timeSec is ascending). */
export function frameAtTime(timeSec: number[], t: number): number {
  let lo = 0
  let hi = timeSec.length - 1
  if (hi < 0) return 0
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (timeSec[mid] < t) lo = mid + 1
    else hi = mid
  }
  if (lo > 0 && Math.abs(timeSec[lo - 1] - t) <= Math.abs(timeSec[lo] - t)) return lo - 1
  return lo
}

function drawSkeleton(
  ctx: CanvasRenderingContext2D,
  pts: Pt[],
  vis: number[] | null,
  edges: [number, number][],
  w: number,
  h: number,
  color: string,
  outline: string | null,
  dashed: boolean,
) {
  const px = (p: [number, number]) => [p[0] * w, p[1] * h] as const
  const lw = Math.max(2, Math.min(w, h) * 0.008)
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  for (const pass of outline ? ['outline', 'fill'] : ['fill']) {
    for (const [a, b] of edges) {
      const pa = pts[a]
      const pb = pts[b]
      if (!pa || !pb) continue
      const low = vis ? Math.min(vis[a] ?? 1, vis[b] ?? 1) < 0.5 : false
      ctx.setLineDash(dashed || low ? [lw * 2, lw * 1.6] : [])
      ctx.globalAlpha = low ? 0.45 : 1
      ctx.strokeStyle = pass === 'outline' ? outline! : color
      ctx.lineWidth = pass === 'outline' ? lw + 3 : lw
      const [ax, ay] = px(pa)
      const [bx, by] = px(pb)
      ctx.beginPath()
      ctx.moveTo(ax, ay)
      ctx.lineTo(bx, by)
      ctx.stroke()
    }
  }
  ctx.setLineDash([])
  pts.forEach((p, i) => {
    if (!p) return
    const low = vis ? (vis[i] ?? 1) < 0.5 : false
    ctx.globalAlpha = low ? 0.45 : 1
    const [x, y] = px(p)
    const r = i === 0 ? lw * 2.2 : lw * 1.05
    ctx.beginPath()
    ctx.arc(x, y, r, 0, Math.PI * 2)
    if (outline) {
      ctx.fillStyle = outline
      ctx.fill()
      ctx.beginPath()
      ctx.arc(x, y, r - 1.2, 0, Math.PI * 2)
    }
    ctx.fillStyle = color
    if (dashed) {
      ctx.strokeStyle = color
      ctx.lineWidth = 1.5
      ctx.stroke()
    } else ctx.fill()
  })
  ctx.globalAlpha = 1
}

export function drawOverlay(
  ctx: CanvasRenderingContext2D,
  detail: AnalysisDetail,
  frame: number,
  w: number,
  h: number,
  style: OverlayStyle,
  opts: { ghost: boolean; focusMetricId: string | null },
) {
  ctx.clearRect(0, 0, w, h)
  const f = Math.max(0, Math.min(frame, detail.landmarks.length - 1))
  const edges = detail.skeletonEdges as [number, number][]

  const ghost = opts.ghost ? detail.baseline?.overlay.landmarks[f] : null
  if (ghost) drawSkeleton(ctx, ghost as Pt[], null, edges, w, h, style.ghost, null, true)

  drawSkeleton(ctx, detail.landmarks[f] as Pt[], detail.visibility[f] as number[], edges, w, h, style.bone, style.boneOutline, false)

  // judgement guides for the focused rule (only near its frame)
  const co = detail.checkOverlays?.find((o) => o.metricId === opts.focusMetricId)
  if (co && Math.abs(co.frame - f) <= 2) {
    for (const s of co.shapes) {
      const color = s.role === 'BASE' ? style.base : style.measured
      const pts = s.points.filter((p): p is [number, number] => !!p).map((p) => [p[0] * w, p[1] * h] as const)
      ctx.strokeStyle = color
      ctx.fillStyle = color
      ctx.lineWidth = 2.5
      ctx.setLineDash(s.role === 'BASE' ? [7, 5] : [])
      if (s.kind === 'LINE' && pts.length === 2) {
        ctx.beginPath()
        ctx.moveTo(pts[0][0], pts[0][1])
        ctx.lineTo(pts[1][0], pts[1][1])
        ctx.stroke()
      } else if (pts[0]) {
        ctx.beginPath()
        ctx.arc(pts[0][0], pts[0][1], 9, 0, Math.PI * 2)
        ctx.stroke()
        ctx.beginPath()
        ctx.arc(pts[0][0], pts[0][1], 3, 0, Math.PI * 2)
        ctx.fill()
      }
    }
    ctx.setLineDash([])
  }
}
