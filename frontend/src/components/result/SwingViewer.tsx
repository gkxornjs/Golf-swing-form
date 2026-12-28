import { useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState, type Ref } from 'react'
import type { AnalysisDetail, SwingEvent } from '../../api/types'
import { drawOverlay, frameAtTime, type OverlayStyle } from '../../lib/overlay'
import { EVENT_LABEL, EVENT_ORDER } from '../../lib/labels'
import { Icon } from '../Icon'

export interface SwingViewerHandle {
  seekToFrame: (frame: number) => void
}

const RATES = [1, 0.5, 0.25] as const

function readStyle(el: HTMLElement): OverlayStyle {
  const cs = getComputedStyle(el)
  const v = (n: string, d: string) => cs.getPropertyValue(n).trim() || d
  return {
    bone: v('--ov-bone', '#f2c94c'),
    boneOutline: v('--ov-outline', 'rgba(10,20,16,.85)'),
    ghost: v('--ov-ghost', '#8fd3ff'),
    base: v('--ov-base', '#ffffff'),
    measured: v('--ov-measured', '#ff8a65'),
  }
}

export function SwingViewer({
  detail,
  videoUrl,
  focusMetricId,
  onFrame,
  onVideoError,
  ref,
}: {
  detail: AnalysisDetail
  videoUrl: string | null
  focusMetricId: string | null
  onFrame?: (frame: number) => void
  onVideoError?: () => void
  ref?: Ref<SwingViewerHandle>
}) {
  const boxRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const styleRef = useRef<OverlayStyle | null>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  const [frame, setFrame] = useState(detail.events.ADDRESS)
  const [playing, setPlaying] = useState(false)
  const [rate, setRate] = useState<(typeof RATES)[number]>(0.5)
  const [ghost, setGhost] = useState(!!detail.baseline)
  const [videoFailed, setVideoFailed] = useState(false)
  const useVideo = !!videoUrl && !videoFailed
  const last = detail.video.frameCount - 1
  const clockRef = useRef({ t: detail.timeSec[detail.events.ADDRESS] ?? 0 })

  // canvas size follows the box (which keeps the video's aspect ratio → no letterbox)
  useLayoutEffect(() => {
    const el = boxRef.current
    if (!el) return
    const ro = new ResizeObserver(([e]) => setSize({ w: e.contentRect.width, h: e.contentRect.height }))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  useEffect(() => {
    const c = canvasRef.current
    if (!c || !size.w) return
    const dpr = window.devicePixelRatio || 1
    c.width = Math.round(size.w * dpr)
    c.height = Math.round(size.h * dpr)
    const ctx = c.getContext('2d')
    if (!ctx) return
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    styleRef.current = readStyle(boxRef.current!)
    drawOverlay(ctx, detail, frame, size.w, size.h, styleRef.current, { ghost, focusMetricId })
  }, [detail, frame, size, ghost, focusMetricId])

  useEffect(() => onFrame?.(frame), [frame, onFrame])

  // playback loop: the <video> clock when there is a video, an internal clock otherwise
  useEffect(() => {
    if (!playing) return
    let raf = 0
    let prev = performance.now()
    const v = videoRef.current
    const tick = (now: number) => {
      if (useVideo && v) {
        setFrame(frameAtTime(detail.timeSec, v.currentTime))
      } else {
        clockRef.current.t += ((now - prev) / 1000) * rate
        const end = detail.timeSec[last]
        if (clockRef.current.t >= end) {
          clockRef.current.t = end
          setPlaying(false)
        }
        setFrame(frameAtTime(detail.timeSec, clockRef.current.t))
      }
      prev = now
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [playing, useVideo, rate, detail.timeSec, last])

  useEffect(() => {
    if (videoRef.current) videoRef.current.playbackRate = rate
  }, [rate, useVideo])

  const seekToFrame = useCallback(
    (f: number) => {
      const target = Math.max(0, Math.min(last, Math.round(f)))
      const t = detail.timeSec[target] ?? 0
      setPlaying(false)
      const v = videoRef.current
      if (useVideo && v) {
        v.pause()
        // a hair past the frame start so the decoder shows that frame
        v.currentTime = t + 0.001
      }
      clockRef.current.t = t
      setFrame(target)
    },
    [detail.timeSec, last, useVideo],
  )

  useImperativeHandle(ref, () => ({ seekToFrame }), [seekToFrame])

  function togglePlay() {
    const v = videoRef.current
    if (playing) {
      v?.pause()
      setPlaying(false)
      return
    }
    // replay from address when at the end
    if (frame >= last - 1) seekToFrame(detail.events.ADDRESS)
    if (useVideo && v) {
      v.playbackRate = rate
      void v.play().then(() => setPlaying(true)).catch(() => setPlaying(false))
    } else setPlaying(true)
  }

  const aspect = `${detail.video.width} / ${detail.video.height}`
  const currentEvent = EVENT_ORDER.find((e) => detail.events[e] === frame)

  return (
    <div className="viewer">
      <div className={`viewer-stage${useVideo ? '' : ' no-video'}`} ref={boxRef} style={{ aspectRatio: aspect, ['--ar' as string]: detail.video.width / detail.video.height }}>
        {useVideo && (
          <video
            ref={videoRef}
            src={videoUrl!}
            playsInline
            muted
            preload="auto"
            onPause={() => setPlaying(false)}
            onEnded={() => setPlaying(false)}
            onSeeked={(e) => !playing && setFrame(frameAtTime(detail.timeSec, e.currentTarget.currentTime))}
            onLoadedData={(e) => {
              e.currentTarget.currentTime = (detail.timeSec[frame] ?? 0) + 0.001
            }}
            onError={() => {
              setVideoFailed(true)
              onVideoError?.()
            }}
            aria-label="내 스윙 영상"
          />
        )}
        <canvas ref={canvasRef} className="viewer-canvas" role="img" aria-label={`관절 스켈레톤, ${frame + 1}번째 프레임${currentEvent ? `, ${EVENT_LABEL[currentEvent]}` : ''}`} />
        {currentEvent && <span className="viewer-tag">{EVENT_LABEL[currentEvent]}</span>}
      </div>

      <div className="viewer-controls">
        <button type="button" className="icon-btn" onClick={() => seekToFrame(frame - 1)} aria-label="이전 프레임">
          <Icon name="back" />
        </button>
        <button type="button" className="icon-btn icon-btn-strong" onClick={togglePlay} aria-label={playing ? '일시정지' : '재생'}>
          <Icon name={playing ? 'pause' : 'play'} />
        </button>
        <button type="button" className="icon-btn" onClick={() => seekToFrame(frame + 1)} aria-label="다음 프레임">
          <Icon name="next" />
        </button>
        <input
          type="range"
          className="scrub"
          min={0}
          max={last}
          value={frame}
          onChange={(e) => seekToFrame(Number(e.target.value))}
          aria-label="프레임 위치"
          aria-valuetext={`${(detail.timeSec[frame] ?? 0).toFixed(2)}초`}
        />
        <button
          type="button"
          className="rate-btn"
          onClick={() => setRate(RATES[(RATES.indexOf(rate) + 1) % RATES.length])}
          aria-label={`재생 속도 ${rate}배. 눌러서 바꾸기`}
        >
          {rate}×
        </button>
      </div>

      <div className="event-jumps" role="group" aria-label="스윙 시점으로 이동">
        {EVENT_ORDER.map((e: SwingEvent) => (
          <button key={e} type="button" className={detail.events[e] === frame ? 'is-on' : ''} onClick={() => seekToFrame(detail.events[e])}>
            {EVENT_LABEL[e]}
          </button>
        ))}
      </div>

      {detail.baseline && (
        <label className="switch switch-sm">
          <input type="checkbox" checked={ghost} onChange={(e) => setGhost(e.target.checked)} />
          <span><i className="lg lg-ghost" aria-hidden="true" /> 이전 스윙 자세 겹쳐 보기</span>
        </label>
      )}
    </div>
  )
}
