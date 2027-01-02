import type { CameraView, ClubType, Handedness } from '../api/types'
import { CAMERA_VIEW_LABEL, CLUB_LABEL, HANDEDNESS_LABEL } from '../lib/labels'

export function SettingChips({ cameraView, clubType, handedness }: { cameraView: CameraView; clubType: ClubType; handedness?: Handedness }) {
  return (
    <ul className="chips" aria-label="분석 설정">
      <li>{CAMERA_VIEW_LABEL[cameraView]}</li>
      <li>{CLUB_LABEL[clubType]}</li>
      {handedness && <li>{HANDEDNESS_LABEL[handedness]}</li>}
    </ul>
  )
}
