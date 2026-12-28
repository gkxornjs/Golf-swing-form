import type { AnalysisDetail } from '../api/types'
import {
  BASE_KEYS, BASELINE_KEYS, EVENTS, FPS, FRAME_COUNT, HEIGHT, JOINTS, SKELETON_EDGES, WIDTH,
  poseAt, round, seriesValue, visibilityAt, type Pt, type SwingKeys,
} from './synthPose'

const FACE_ON_SERIES = [
  ['LEAD_ARM_ANGLE', 'DEGREE', 'LOW'],
  ['SPINE_SIDE_BEND', 'DEGREE', 'MEDIUM'],
  ['SHOULDER_TILT', 'DEGREE', 'MEDIUM'],
  ['PELVIS_SWAY', 'TORSO_LENGTH', 'MEDIUM'],
  ['HEAD_SWAY', 'TORSO_LENGTH', 'HIGH'],
  ['HEAD_LIFT', 'TORSO_LENGTH', 'HIGH'],
  ['PELVIS_STANCE_POSITION', 'RATIO', 'MEDIUM'],
] as const

const frames = Array.from({ length: FRAME_COUNT }, (_, f) => f)
const rp = (p: Pt): [number, number] => [round(p[0]), round(p[1])]
const mid = (a: Pt, b: Pt): Pt => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]

function series(keys: SwingKeys, id: string) {
  return frames.map((f) => (f < EVENTS.ADDRESS - 40 ? null : round(seriesValue(keys, id, f) ?? 0, 3)))
}

/** Small synthetic detail.json in the AI contract shape ($defs/analysisDetail). */
export function buildDetail(analysisId: string, schemaVersion: string, baselineAnalysisId?: string | null): AnalysisDetail {
  const poses = frames.map((f) => poseAt(BASE_KEYS, f))
  const S = 0.22
  const handMid = (pose: Pt[]) => mid(pose[5], pose[6])
  const pelvisOf = (pose: Pt[]) => mid(pose[7], pose[8])
  const addrPelvis = pelvisOf(poses[EVENTS.ADDRESS])
  const handPathPoints = frames
    .slice(EVENTS.ADDRESS, EVENTS.FINISH + 1)
    .map((f) => {
      const h = handMid(poses[f])
      const pv = pelvisOf(poses[f])
      return [round((h[0] - pv[0]) / S, 3), round(-(h[1] - pv[1]) / S, 3)] as [number, number]
    })

  const topPose = poses[EVENTS.TOP]
  const impPose = poses[EVENTS.IMPACT]
  const detail: AnalysisDetail = {
    schemaVersion,
    analysisId,
    joints: JOINTS as AnalysisDetail['joints'],
    skeletonEdges: SKELETON_EDGES,
    video: { width: WIDTH, height: HEIGHT, fps: FPS, frameCount: FRAME_COUNT, durationSec: round(FRAME_COUNT / FPS, 3) },
    timeSec: frames.map((f) => round(f / FPS, 3)),
    landmarks: poses.map((p) => p.map(rp)) as AnalysisDetail['landmarks'],
    visibility: frames.map((f) => visibilityAt(f)) as AnalysisDetail['visibility'],
    events: { ...EVENTS },
    timeSeries: FACE_ON_SERIES.map(([seriesId, unit, confidence]) => ({
      seriesId,
      unit,
      confidence,
      values: series(BASE_KEYS, seriesId),
    })),
    handPath: { startFrame: EVENTS.ADDRESS, points: handPathPoints },
    checkOverlays: [
      {
        metricId: 'PELVIS_SWAY_TOP',
        frame: EVENTS.TOP,
        shapes: [
          { kind: 'LINE', role: 'BASE', points: [rp([addrPelvis[0], 0.44]), rp([addrPelvis[0], 0.62])] },
          { kind: 'POINT', role: 'MEASURED', points: [rp(pelvisOf(topPose))] },
        ],
      },
      {
        metricId: 'SPINE_TILT_IMPACT',
        frame: EVENTS.IMPACT,
        shapes: [
          { kind: 'LINE', role: 'BASE', points: [rp(pelvisOf(impPose)), rp([pelvisOf(impPose)[0], 0.24])] },
          { kind: 'LINE', role: 'MEASURED', points: [rp(pelvisOf(impPose)), rp(mid(impPose[1], impPose[2]))] },
        ],
      },
      {
        metricId: 'HEAD_SWAY_TOP',
        frame: EVENTS.TOP,
        shapes: [
          { kind: 'LINE', role: 'BASE', points: [rp([poses[EVENTS.ADDRESS][0][0], 0.12]), rp([poses[EVENTS.ADDRESS][0][0], 0.28])] },
          { kind: 'POINT', role: 'MEASURED', points: [rp(topPose[0])] },
        ],
      },
    ],
  }

  if (baselineAnalysisId) {
    const basePoses = frames.map((f) => poseAt(BASELINE_KEYS, f))
    detail.baseline = {
      baselineAnalysisId,
      video: { ...detail.video },
      timeSec: detail.timeSec,
      alignment: { path: frames.slice(EVENTS.ADDRESS, EVENTS.FINISH + 1).map((f) => [f, f] as [number, number]) },
      overlay: {
        landmarks: frames.map((f) => {
          if (f < EVENTS.ADDRESS || f > EVENTS.FINISH + 10) return null
          // projected onto the current pelvis centre so only posture differences show
          const cur = pelvisOf(poses[f])
          const b = pelvisOf(basePoses[f])
          return basePoses[f].map((pt) => rp([pt[0] - b[0] + cur[0], pt[1] - b[1] + cur[1]]))
        }) as NonNullable<AnalysisDetail['baseline']>['overlay']['landmarks'],
      },
      timeSeries: FACE_ON_SERIES.map(([seriesId]) => ({ seriesId, values: series(BASELINE_KEYS, seriesId) })),
      handPath: { startFrame: EVENTS.ADDRESS, points: handPathPoints.map(([x, y]) => [round(x * 0.95, 3), round(y * 0.92, 3)]) },
    }
  }
  return detail
}

export { BASELINE_KEYS, EVENTS }
