import type { CameraView, ClubType } from '../api/types'
import { CAMERA_VIEW_LABEL, CLUB_LABEL } from './labels'

export const viewOptions = (withAll: boolean) => [
  ...(withAll ? [{ value: 'ALL' as const, label: '전체' }] : []),
  ...(['FACE_ON', 'DOWN_THE_LINE'] as CameraView[]).map((v) => ({ value: v, label: CAMERA_VIEW_LABEL[v] })),
]

export const clubOptions = [
  { value: 'ALL' as const, label: '전체' },
  ...(['DRIVER', 'IRON', 'WEDGE'] as ClubType[]).map((c) => ({ value: c, label: CLUB_LABEL[c] })),
]
