// Korean display text for request-side enums. Diagnosis wording (verdict, phase, metric labels,
// feedback, unavailable reasons) is NOT here: it comes from result.json / the catalog (decision 005 D1).
import type { CameraView, ClubType, Handedness, SwingEvent, Verdict } from '../api/types'

export const CAMERA_VIEW_LABEL: Record<CameraView, string> = {
  FACE_ON: '정면',
  DOWN_THE_LINE: '측면 후방',
}

export const CLUB_LABEL: Record<ClubType, string> = {
  DRIVER: '드라이버',
  IRON: '아이언',
  WEDGE: '웨지',
}

export const HANDEDNESS_LABEL: Record<Handedness, string> = {
  RIGHT: '오른손잡이',
  LEFT: '왼손잡이',
}

export const EVENT_LABEL: Record<SwingEvent, string> = {
  ADDRESS: '어드레스',
  TAKEAWAY_END: '테이크어웨이',
  TOP: '백스윙 탑',
  IMPACT: '임팩트',
  FINISH: '피니시',
}

export const EVENT_ORDER: SwingEvent[] = ['ADDRESS', 'TAKEAWAY_END', 'TOP', 'IMPACT', 'FINISH']

export const CONFIDENCE_LABEL = { HIGH: '측정 신뢰도 높음', MEDIUM: '측정 신뢰도 보통', LOW: '측정 신뢰도 낮음' } as const

export const EVIDENCE_LABEL = { A: '근거 강함', B: '근거 보통', C: '근거 약함' } as const

/**
 * Fallback only, for results that do not carry `verdictLabel` (result 0.3.x) when the catalog
 * is not loaded yet. Values equal the catalog `verdictLabels` (decision 005 D1).
 */
export const VERDICT_LABEL_FALLBACK: Record<Verdict, string> = {
  GOOD: '양호',
  CAUTION: '확인해 볼 점',
  NEEDS_WORK: '개선 포인트',
  INFO: '참고',
  UNAVAILABLE: '측정 불가',
}
