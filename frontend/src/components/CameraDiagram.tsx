import type { CameraView } from '../api/types'

/** Top-down sketch: where to put the phone for each camera view (right-handed golfer). */
export function CameraDiagram({ view }: { view: CameraView }) {
  const cam = view === 'FACE_ON' ? { x: 60, y: 12, r: 90 } : { x: 14, y: 56, r: 0 }
  return (
    <svg viewBox="0 0 120 90" className="cam-diagram" aria-hidden="true">
      {/* target line */}
      <line x1="6" y1="40" x2="104" y2="40" className="cd-line" />
      <path d="M100 36l6 4-6 4" className="cd-line" />
      <path d="M110 22v18M110 22l7 3-7 3" className="cd-flag" />
      {/* ball + golfer */}
      <circle cx="60" cy="40" r="2.6" className="cd-ball" />
      <rect x="47" y="55" width="26" height="9" rx="4" className="cd-body" />
      <circle cx="60" cy="56" r="4" className="cd-head" />
      <text x="60" y="76" className="cd-text">골퍼</text>
      <text x="110" y="52" className="cd-text">타깃</text>
      {/* camera + view cone */}
      <g transform={`translate(${cam.x} ${cam.y}) rotate(${cam.r})`}>
        <path d="M6 0 L40 -13 L40 13 Z" className="cd-cone" />
        <rect x="-7" y="-5" width="13" height="10" rx="2" className="cd-cam" />
      </g>
    </svg>
  )
}
