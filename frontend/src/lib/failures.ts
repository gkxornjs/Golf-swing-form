import type { AnalysisFailure } from '../api/types'

export type FailureAction = 'RETRY_ANALYSIS' | 'RESHOOT' | 'WAIT'

export interface FailureGuide {
  title: string
  /** what the user can do, in addition to the server's own `failure.message` */
  tips: string[]
}

/**
 * Korean guidance per failure code (AI error codes + backend-only codes).
 * Unknown codes still show `failure.message` (contract: AnalysisFailureCode is not a closed enum).
 */
const GUIDES: Record<string, FailureGuide> = {
  VIDEO_TOO_LONG: { title: '영상이 15초보다 깁니다', tips: ['스윙 1회와 앞뒤 1~2초만 담아 다시 촬영하세요.', '휴대폰 편집 기능으로 잘라서 올려도 됩니다.'] },
  VIDEO_TOO_SHORT: { title: '영상이 너무 짧습니다', tips: ['어드레스부터 피니시까지 모두 담기게 촬영하세요.'] },
  VIDEO_UNSUPPORTED: { title: '분석할 수 없는 영상 형식입니다', tips: ['초당 24프레임 이상, mp4 또는 mov로 촬영하세요.', '슬로모션 영상은 일반 속도로 바꿔서 올리세요.'] },
  VIDEO_DECODE_FAILED: { title: '영상을 읽지 못했습니다', tips: ['파일이 손상됐을 수 있습니다. 다시 내보내거나 다시 촬영하세요.'] },
  VIDEO_NOT_FOUND: { title: '업로드한 영상을 찾지 못했습니다', tips: ['영상을 다시 올려 주세요.'] },
  POSE_NOT_DETECTED: { title: '사람을 찾지 못했습니다', tips: ['머리부터 발끝까지 화면에 들어오게 촬영하세요.', '밝은 곳에서, 배경과 옷 색이 구분되게 촬영하면 좋습니다.'] },
  LOW_POSE_QUALITY: { title: '관절이 잘 보이지 않습니다', tips: ['몸이 가려지지 않게, 카메라를 조금 더 멀리 두세요.', '헐렁한 옷보다 몸에 붙는 옷이 잘 인식됩니다.'] },
  SWING_NOT_DETECTED: { title: '스윙 동작을 찾지 못했습니다', tips: ['스윙 1회 전체(어드레스~피니시)가 담겼는지 확인하세요.', '연습 스윙 여러 번보다 한 번만 담는 편이 좋습니다.'] },
  INVALID_REQUEST: { title: '분석 요청이 올바르지 않습니다', tips: ['새로 업로드해서 다시 요청하세요.'] },
  PROCESSING_TIMEOUT: { title: '분석 시간이 초과됐습니다', tips: ['같은 영상으로 다시 분석하면 대부분 해결됩니다.'] },
  INTERNAL_ERROR: { title: '분석 중 일시적인 오류가 났습니다', tips: ['같은 영상으로 다시 분석해 보세요.'] },
  ANALYSIS_TIMEOUT: { title: '분석이 너무 오래 걸려 중단됐습니다', tips: ['같은 영상으로 다시 분석해 보세요.'] },
  QUEUE_PUBLISH_FAILED: { title: '분석 요청을 전달하지 못했습니다', tips: ['같은 영상으로 다시 분석해 보세요.'] },
  RESULT_INVALID: { title: '분석 결과를 읽지 못했습니다', tips: ['서버 버전 문제일 수 있습니다. 관리자가 확인한 뒤 다시 반영될 수 있습니다.'] },
}

export function failureGuide(f: AnalysisFailure): FailureGuide {
  return GUIDES[f.errorCode] ?? { title: '분석하지 못했습니다', tips: [] }
}

/** `retryable` decides between "다시 분석" and "다시 촬영·업로드" (contract AnalysisFailure.retryable). */
export function failureAction(f: AnalysisFailure): FailureAction {
  return f.retryable ? 'RETRY_ANALYSIS' : 'RESHOOT'
}
