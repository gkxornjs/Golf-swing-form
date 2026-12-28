import { useId, useMemo, useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError } from '../api/client'
import { createUploadUrl, requestAnalysis, useAnalyses, useInvalidateAnalyses } from '../api/queries'
import type { CameraView, ClubType, Handedness, AnalysisListItem } from '../api/types'
import { CameraDiagram } from '../components/CameraDiagram'
import { Icon } from '../components/Icon'
import { ScoreMark } from '../components/Verdict'
import { CAMERA_VIEW_LABEL, CLUB_LABEL } from '../lib/labels'
import { formatBytes, formatDateTime, formatDuration } from '../lib/format'
import { checkVideoFile, putToPresignedUrl, readDuration, uploadUrlRequest, UploadError, type VideoCheck, MAX_VIDEO_SECONDS } from '../lib/video'

type Step =
  | { kind: 'idle' }
  | { kind: 'presign' }
  | { kind: 'upload'; loaded: number; total: number }
  | { kind: 'request' }
  | { kind: 'error'; at: 'presign' | 'upload' | 'request'; message: string; code?: string; baselineProblem?: boolean }

const VIEW_COPY: Record<CameraView, { title: string; body: string }> = {
  FACE_ON: { title: '정면', body: '골퍼와 마주 보는 자리. 공 너머, 가슴 높이에서 몸 전체를 찍습니다.' },
  DOWN_THE_LINE: { title: '측면 후방', body: '타깃 반대쪽 뒤, 손이 지나가는 선 위에서 타깃을 향해 찍습니다.' },
}

export function UploadPage() {
  const navigate = useNavigate()
  const invalidate = useInvalidateAnalyses()
  const fileInput = useRef<HTMLInputElement>(null)
  const ids = { view: useId(), club: useId(), hand: useId(), file: useId(), base: useId() }

  const [cameraView, setCameraView] = useState<CameraView>('FACE_ON')
  const [clubType, setClubType] = useState<ClubType>('IRON')
  const [handedness, setHandedness] = useState<Handedness>('RIGHT')
  const [compare, setCompare] = useState(false)
  const [baselineId, setBaselineId] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [check, setCheck] = useState<VideoCheck | null>(null)
  const [checking, setChecking] = useState(false)
  const [step, setStep] = useState<Step>({ kind: 'idle' })
  /** keeps the uploaded video so a rejected analysis request doesn't force a re-upload */
  const [uploadedVideoId, setUploadedVideoId] = useState<string | null>(null)

  const candidates = useAnalyses({ status: 'COMPLETED', cameraView, size: 50 }, compare)
  const sortedCandidates = useMemo(() => {
    const items = candidates.data?.items ?? []
    // F-3: same club first
    return [...items].sort((a, b) => Number(b.clubType === clubType) - Number(a.clubType === clubType))
  }, [candidates.data, clubType])

  const busy = step.kind === 'presign' || step.kind === 'upload' || step.kind === 'request'
  const blocking = (check?.issues.length ?? 0) > 0

  async function onFile(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0] ?? null
    setFile(f)
    setCheck(null)
    setUploadedVideoId(null)
    setStep({ kind: 'idle' })
    if (!f) return
    setChecking(true)
    try {
      setCheck(await checkVideoFile(f, readDuration))
    } finally {
      setChecking(false)
    }
  }

  async function sendAnalysis(videoId: string, withBaseline: boolean) {
    setStep({ kind: 'request' })
    try {
      const status = await requestAnalysis(videoId, {
        cameraView,
        clubType,
        handedness,
        baselineAnalysisId: withBaseline && compare ? baselineId : null,
      })
      void invalidate()
      navigate(`/analyses/${status.analysisId}`)
    } catch (err) {
      const e = err instanceof ApiError ? err : null
      setStep({
        kind: 'error',
        at: 'request',
        message: e?.userMessage ?? '분석을 요청하지 못했습니다.',
        code: e?.code,
        baselineProblem: !!e && String(e.code).startsWith('BASELINE_'),
      })
    }
  }

  async function onSubmit(ev: FormEvent) {
    ev.preventDefault()
    if (!file || !check?.contentType || blocking || busy) return
    if (uploadedVideoId) return sendAnalysis(uploadedVideoId, true)
    setStep({ kind: 'presign' })
    let presigned
    try {
      presigned = await createUploadUrl(uploadUrlRequest(file, check.contentType))
    } catch (err) {
      const e = err instanceof ApiError ? err : null
      return setStep({ kind: 'error', at: 'presign', message: e?.userMessage ?? '업로드를 준비하지 못했습니다.', code: e?.code })
    }
    setStep({ kind: 'upload', loaded: 0, total: file.size })
    try {
      await putToPresignedUrl(presigned.uploadUrl, file, presigned.uploadHeaders, (loaded, total) =>
        setStep({ kind: 'upload', loaded, total }),
      )
    } catch (err) {
      const message = err instanceof UploadError ? err.message : '영상 업로드에 실패했습니다.'
      return setStep({ kind: 'error', at: 'upload', message })
    }
    setUploadedVideoId(presigned.videoId)
    await sendAnalysis(presigned.videoId, true)
  }

  const progress = step.kind === 'upload' ? Math.round((step.loaded / Math.max(1, step.total)) * 100) : null

  return (
    <div className="page page-upload">
      <header className="page-head">
        <h1 className="page-title">스윙 한 번을 올려 주세요</h1>
        <p className="lede">영상을 올리면 자세를 재서 구간별 점수와 고칠 점을 알려 드립니다. 보통 1~3분 걸립니다.</p>
      </header>

      <form onSubmit={onSubmit} className="upload-form" noValidate>
        <fieldset className="field">
          <legend className="field-label" id={ids.view}>어디에서 찍었나요?</legend>
          <div className="view-options" role="radiogroup" aria-labelledby={ids.view}>
            {(['FACE_ON', 'DOWN_THE_LINE'] as const).map((v) => (
              <label key={v} className={`view-option${cameraView === v ? ' is-on' : ''}`}>
                <input type="radio" name="cameraView" value={v} checked={cameraView === v} onChange={() => { setCameraView(v); setBaselineId(null) }} disabled={busy} />
                <CameraDiagram view={v} />
                <span className="view-title">{VIEW_COPY[v].title}</span>
                <span className="view-body">{VIEW_COPY[v].body}</span>
              </label>
            ))}
          </div>
          <p className="hint">촬영 각도마다 재는 지표가 다릅니다. 실제로 찍은 각도를 골라야 결과가 맞습니다.</p>
        </fieldset>

        <div className="field-row">
          <fieldset className="field">
            <legend className="field-label" id={ids.club}>클럽</legend>
            <div className="segmented" role="radiogroup" aria-labelledby={ids.club}>
              {(['DRIVER', 'IRON', 'WEDGE'] as const).map((c) => (
                <label key={c} className={clubType === c ? 'is-on' : ''}>
                  <input type="radio" name="clubType" value={c} checked={clubType === c} onChange={() => setClubType(c)} disabled={busy} />
                  {CLUB_LABEL[c]}
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset className="field">
            <legend className="field-label" id={ids.hand}>타석</legend>
            <div className="segmented" role="radiogroup" aria-labelledby={ids.hand}>
              {(['RIGHT', 'LEFT'] as const).map((h) => (
                <label key={h} className={handedness === h ? 'is-on' : ''}>
                  <input type="radio" name="handedness" value={h} checked={handedness === h} onChange={() => setHandedness(h)} disabled={busy} />
                  {h === 'RIGHT' ? '오른손 (우타)' : '왼손 (좌타)'}
                </label>
              ))}
            </div>
          </fieldset>
        </div>

        <details className="guide" open>
          <summary>촬영 전에 확인하세요</summary>
          <ul className="guide-list">
            <li><strong>삼각대에 고정하고 수평을 맞추세요.</strong> 화면이 기울면 기울기 점수가 그만큼 틀어집니다.</li>
            <li><strong>머리부터 발끝까지</strong> 한 화면에 들어오게 찍으세요. 클럽 끝이 조금 잘려도 괜찮습니다.</li>
            <li><strong>{MAX_VIDEO_SECONDS}초 이내</strong>, 스윙은 한 번만. 어드레스 1~2초 전에 시작해 피니시 뒤에 멈추세요.</li>
            <li>{cameraView === 'FACE_ON' ? '정면: 공 너머 정면, 손~가슴 높이에 둡니다.' : '측면 후방: 타깃 라인 뒤, 손이 지나가는 선 위, 손 높이에 둡니다.'} 슬로모션은 쓰지 마세요.</li>
          </ul>
        </details>

        <div className="field">
          <span className="field-label" id={ids.file}>스윙 영상</span>
          <label className={`dropzone${file ? ' has-file' : ''}${blocking ? ' is-bad' : ''}`}>
            <input
              ref={fileInput}
              type="file"
              accept="video/mp4,video/quicktime,.mp4,.mov"
              onChange={onFile}
              disabled={busy}
              aria-labelledby={ids.file}
              aria-describedby={`${ids.file}-hint`}
            />
            <Icon name="upload" size={26} />
            {file ? (
              <span className="dz-file">
                <span className="dz-name">{file.name}</span>
                <span className="dz-meta">
                  {formatBytes(file.size)}
                  {check?.durationSec != null && <> / {formatDuration(check.durationSec)}</>}
                </span>
              </span>
            ) : (
              <span className="dz-empty">영상 고르기 또는 촬영하기</span>
            )}
          </label>
          <p className="hint" id={`${ids.file}-hint`}>mp4 또는 mov, 200 MB 이하, {MAX_VIDEO_SECONDS}초 이내</p>
          {checking && <p className="hint" role="status">영상 길이를 확인하는 중…</p>}
          {check?.issues.map((i) => (
            <p key={i.kind} className="field-error" role="alert">{i.message}</p>
          ))}
          {check?.durationUnknown && !blocking && (
            <p className="field-warn" role="status">이 브라우저에서는 영상 길이를 읽지 못했습니다. {MAX_VIDEO_SECONDS}초를 넘으면 분석이 실패하니 확인하고 올려 주세요.</p>
          )}
        </div>

        <fieldset className="field compare">
          <legend className="sr-only">이전 스윙과 비교</legend>
          <label className="switch">
            <input type="checkbox" checked={compare} onChange={(e) => { setCompare(e.target.checked); if (!e.target.checked) setBaselineId(null) }} disabled={busy} />
            <span>이전 내 스윙과 비교하기 <span className="opt">선택</span></span>
          </label>
          {compare && (
            <div className="baseline-pick" id={ids.base}>
              <p className="hint">같은 촬영 각도({CAMERA_VIEW_LABEL[cameraView]})로 끝난 분석만 고를 수 있습니다. 같은 클럽이 먼저 보입니다.</p>
              {candidates.isLoading && <p className="hint">불러오는 중…</p>}
              {candidates.isError && <p className="field-error">이전 분석 목록을 불러오지 못했습니다.</p>}
              {candidates.data && sortedCandidates.length === 0 && <p className="hint">비교할 수 있는 이전 분석이 없습니다.</p>}
              <ul className="baseline-list" role="radiogroup" aria-label="비교할 이전 분석">
                {sortedCandidates.map((a) => (
                  <BaselineOption key={a.analysisId} item={a} checked={baselineId === a.analysisId} onPick={() => setBaselineId(a.analysisId)} sameClub={a.clubType === clubType} />
                ))}
              </ul>
            </div>
          )}
        </fieldset>

        <div className="submit-area">
          {busy || step.kind === 'error' ? <UploadSteps step={step} progress={progress} /> : null}
          {step.kind === 'error' && (
            <div className="field-error-box" role="alert">
              <p>{step.message}</p>
              {step.code && <p className="error-code">오류 코드 {step.code}</p>}
              {step.baselineProblem && uploadedVideoId && (
                <button type="button" className="btn btn-quiet" onClick={() => { setCompare(false); setBaselineId(null); void sendAnalysis(uploadedVideoId, false) }}>
                  비교 없이 분석 요청
                </button>
              )}
            </div>
          )}
          <button type="submit" className="btn btn-primary btn-block" disabled={!file || !check?.contentType || blocking || busy || checking || (compare && !baselineId)}>
            {uploadedVideoId ? '분석 다시 요청' : '올리고 분석 요청'}
          </button>
          {compare && !baselineId && <p className="hint center">비교할 이전 분석을 고르거나 비교를 끄세요.</p>}
          <p className="hint center">
            찍은 영상이 아직 없나요? <Link to="/metrics">어떤 자세를 재는지</Link> 먼저 볼 수 있습니다.
          </p>
        </div>
      </form>
    </div>
  )
}

function BaselineOption({ item, checked, onPick, sameClub }: { item: AnalysisListItem; checked: boolean; onPick: () => void; sameClub: boolean }) {
  const legacy = item.summary?.scoreScheme !== 'PHASE_WEIGHTED'
  return (
    <li>
      <label className={`baseline-option${checked ? ' is-on' : ''}`}>
        <input type="radio" name="baseline" checked={checked} onChange={onPick} />
        <span className="bo-main">
          <span>{formatDateTime(item.requestedAt)}</span>
          <span className="bo-sub">{CLUB_LABEL[item.clubType]}{sameClub ? '' : ' (다른 클럽)'}</span>
        </span>
        {legacy ? <span className="bo-legacy">이전 방식</span> : <ScoreMark score={item.summary?.overallScore} size="sm" />}
      </label>
    </li>
  )
}

const STEPS = [
  { key: 'presign', label: '업로드 준비' },
  { key: 'upload', label: '영상 올리기' },
  { key: 'request', label: '분석 요청' },
] as const

function UploadSteps({ step, progress }: { step: Step; progress: number | null }) {
  const current = step.kind === 'error' ? step.at : step.kind
  const idx = STEPS.findIndex((s) => s.key === current)
  return (
    <ol className="steps" aria-label="진행 단계">
      {STEPS.map((s, i) => {
        const state = i < idx ? 'done' : i === idx ? (step.kind === 'error' ? 'error' : 'active') : 'todo'
        return (
          <li key={s.key} className={`step step-${state}`} aria-current={state === 'active' ? 'step' : undefined}>
            <span className="step-dot" aria-hidden="true">{state === 'done' ? <Icon name="check" size={14} /> : i + 1}</span>
            <span className="step-label">{s.label}</span>
            {s.key === 'upload' && state === 'active' && progress !== null && (
              <span className="step-progress">
                <progress max={100} value={progress} aria-label="업로드 진행률" />
                <span>{progress}%</span>
              </span>
            )}
          </li>
        )
      })}
    </ol>
  )
}
