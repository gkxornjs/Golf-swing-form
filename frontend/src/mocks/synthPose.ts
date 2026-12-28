// Synthetic face-on swing used ONLY by the mock layer (MSW detail.json) and scripts/make-mock-video.mjs.
// Event frames and the values at events match contracts/messages/analysis-result.example.json, so the
// overlay, the time-series chart and the rule cards agree with each other in mock mode.
// Kept free of TS-only runtime syntax so Node can run it with type stripping.

export type Pt = [number, number]
export type EventFrames = { ADDRESS: number; TAKEAWAY_END: number; TOP: number; IMPACT: number; FINISH: number }

export const JOINTS = [
  'NOSE', 'LEFT_SHOULDER', 'RIGHT_SHOULDER', 'LEFT_ELBOW', 'RIGHT_ELBOW', 'LEFT_WRIST', 'RIGHT_WRIST',
  'LEFT_HIP', 'RIGHT_HIP', 'LEFT_KNEE', 'RIGHT_KNEE', 'LEFT_ANKLE', 'RIGHT_ANKLE',
]
// contracts/pose/pose-sequence.md 1절
export const SKELETON_EDGES: [number, number][] = [
  [1, 2], [1, 3], [3, 5], [2, 4], [4, 6], [1, 7], [2, 8], [7, 8], [7, 9], [9, 11], [8, 10], [10, 12],
]

export const FPS = 30
export const FRAME_COUNT = 220
export const WIDTH = 360
export const HEIGHT = 640
export const EVENTS: EventFrames = { ADDRESS: 157, TAKEAWAY_END: 174, TOP: 188, IMPACT: 198, FINISH: 204 }

type Keys = [number, number][]

export interface SwingKeys {
  armAngle: Keys // deg, 0 = hands down, negative = trail side (camera left)
  shoulderTurn: Keys // shoulder width factor
  series: Record<string, Keys>
}

export const BASE_KEYS: SwingKeys = {
  armAngle: [[150, 0], [157, 0], [174, -75], [188, -135], [198, 5], [204, 150], [219, 160]],
  shoulderTurn: [[157, 1], [174, 0.8], [188, 0.45], [198, 0.9], [204, 0.4], [219, 0.38]],
  series: {
    PELVIS_SWAY: [[157, 0], [174, -0.03], [188, -0.073], [198, 0.19], [204, 0.24], [219, 0.25]],
    HEAD_SWAY: [[157, 0], [188, -0.113], [198, -0.08], [204, 0.05], [219, 0.08]],
    HEAD_LIFT: [[157, 0], [188, 0.059], [198, 0.01], [204, 0.1], [219, 0.12]],
    SHOULDER_TILT: [[150, 5.5], [157, 5.5], [188, 32], [198, 28], [204, -10], [219, -12]],
    SPINE_SIDE_BEND: [[157, 9], [188, 6], [198, 2.6], [204, -15], [219, -18]],
    LEAD_ARM_ANGLE: [[157, 172], [174, 168], [188, 127.6], [198, 170], [204, 120], [219, 110]],
    PELVIS_STANCE_POSITION: [[157, 0.5], [188, 0.35], [198, 0.7], [204, 0.87], [219, 0.88]],
  },
}

/** A slightly different swing (used as the "previous swing" in baseline comparison mocks). */
export const BASELINE_KEYS: SwingKeys = {
  ...BASE_KEYS,
  armAngle: [[150, 0], [157, 0], [174, -70], [188, -122], [198, 8], [204, 140], [219, 150]],
  series: {
    ...BASE_KEYS.series,
    PELVIS_SWAY: [[157, 0], [174, -0.05], [188, -0.12], [198, 0.14], [204, 0.2], [219, 0.21]],
    SPINE_SIDE_BEND: [[157, 9], [188, 5], [198, 0.8], [204, -14], [219, -17]],
    HEAD_SWAY: [[157, 0], [188, -0.15], [198, -0.11], [204, 0.03], [219, 0.05]],
  },
}

function smooth(t: number) {
  return t * t * (3 - 2 * t)
}

export function interp(keys: Keys, f: number): number {
  if (f <= keys[0][0]) return keys[0][1]
  for (let i = 1; i < keys.length; i++) {
    const [f1, v1] = keys[i]
    const [f0, v0] = keys[i - 1]
    if (f <= f1) return v0 + (v1 - v0) * smooth((f - f0) / (f1 - f0))
  }
  return keys[keys.length - 1][1]
}

const deg = (d: number) => (d * Math.PI) / 180
const S = 0.22 // torso length in normalized image units (shoulder mid y .30 → hip mid y .52)

export function seriesValue(keys: SwingKeys, id: string, f: number): number | null {
  const k = keys.series[id]
  if (!k) return null
  const wobble = Math.sin(f * 0.7 + id.length) * (id.includes('ANGLE') || id.includes('TILT') || id.includes('BEND') ? 0.15 : 0.0015)
  return interp(k, f) + wobble
}

export function poseAt(keys: SwingKeys, f: number): Pt[] {
  const sway = interp(keys.series.PELVIS_SWAY, f)
  const headSway = interp(keys.series.HEAD_SWAY, f)
  const headLift = interp(keys.series.HEAD_LIFT, f)
  const tilt = deg(interp(keys.series.SHOULDER_TILT, f))
  const bend = deg(interp(keys.series.SPINE_SIDE_BEND, f))
  const turn = interp(keys.shoulderTurn, f)
  const arm = deg(interp(keys.armAngle, f))

  const pelvis: Pt = [0.5 + sway * S, 0.52]
  const hipHalf = 0.05 * (0.6 + 0.4 * Math.min(1, turn + 0.2))
  const shMid: Pt = [pelvis[0] - Math.sin(bend) * S, pelvis[1] - Math.cos(bend) * S]
  const shHalf = 0.075 * turn + 0.012
  const lSh: Pt = [shMid[0] + shHalf, shMid[1] - Math.sin(tilt) * shHalf]
  const rSh: Pt = [shMid[0] - shHalf, shMid[1] + Math.sin(tilt) * shHalf]
  const nose: Pt = [0.5 + headSway * S - Math.sin(bend) * 0.02, 0.2 - headLift * S]

  const R = 0.27
  const hands: Pt = [shMid[0] + R * Math.sin(arm), shMid[1] + R * Math.cos(arm)]
  const elbow = (sh: Pt, out: number): Pt => {
    const mx = (sh[0] + hands[0]) / 2
    const my = (sh[1] + hands[1]) / 2
    const dx = hands[0] - sh[0]
    const dy = hands[1] - sh[1]
    const len = Math.hypot(dx, dy) || 1
    return [mx - (dy / len) * out, my + (dx / len) * out]
  }
  const atTop = Math.max(0, -Math.sin(arm))
  const lEl = elbow(lSh, 0.012 + 0.02 * atTop)
  const rEl = elbow(rSh, -(0.02 + 0.04 * atTop))
  const lWr: Pt = [hands[0] + 0.008, hands[1]]
  const rWr: Pt = [hands[0] - 0.008, hands[1] + 0.012]
  const lHip: Pt = [pelvis[0] + hipHalf, pelvis[1]]
  const rHip: Pt = [pelvis[0] - hipHalf, pelvis[1]]
  const lAnk: Pt = [0.575, 0.85]
  const rAnk: Pt = [0.425, 0.85]
  const lKn: Pt = [(lHip[0] + lAnk[0]) / 2 + 0.012 + sway * S * 0.3, 0.685]
  const rKn: Pt = [(rHip[0] + rAnk[0]) / 2 - 0.012 + sway * S * 0.3, 0.685]
  return [nose, lSh, rSh, lEl, rEl, lWr, rWr, lHip, rHip, lKn, rKn, lAnk, rAnk]
}

export function visibilityAt(f: number): number[] {
  // lead wrist hidden behind the head/club near the top → < 0.5 (drawn faded)
  const hidden = f >= 184 && f <= 191
  return JOINTS.map((_, j) => (hidden && (j === 5 || j === 6) ? 0.42 : 0.96))
}

export function round(n: number, d = 4) {
  const p = 10 ** d
  return Math.round(n * p) / p
}
