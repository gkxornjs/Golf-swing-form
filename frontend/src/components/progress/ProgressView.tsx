import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError } from '../../api/client'
import { requestAnalysis, useInvalidateAnalyses } from '../../api/queries'
import type { AnalysisStatus } from '../../api/types'
import { failureAction, failureGuide } from '../../lib/failures'
import { elapsedMs, isDelayed } from '../../lib/polling'
import { formatDateTime } from '../../lib/format'
import { Icon } from '../Icon'
import { Notice } from '../States'
import { SettingChips } from '../SettingChips'

const STATUS_LABEL: Record<AnalysisStatus['status'], string> = {
  PENDING: '대기 중',
  PROCESSING: '분석 중',
  COMPLETED: '완료',
  FAILED: '실패',
}

function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!active) return
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [active])
  return now
}

function formatElapsed(ms: number) {
  const s = Math.floor(ms / 1000)
  const m = Math.floor(s / 60)
  return m > 0 ? `${m}분 ${s % 60}초` : `${s}초`
}

export function ProgressView({ status, onRecheck, rechecking }: { status: AnalysisStatus; onRecheck: () => void; rechecking: boolean }) {
  const running = status.status === 'PENDING' || status.status === 'PROCESSING'
  const now = useNow(running)
  return (
    <div className="page page-progress">
      <header className="page-head">
        <p className="page-kicker">{formatDateTime(status.requestedAt)} 요청</p>
        <h1 className="page-title" aria-live="polite">
          {status.status === 'FAILED' ? '분석하지 못했습니다' : status.status === 'PENDING' ? '분석을 기다리는 중입니다' : '스윙을 분석하고 있습니다'}
        </h1>
        <SettingChips cameraView={status.cameraView} clubType={status.clubType} handedness={status.handedness} />
      </header>

      <ol className="track" aria-label="분석 진행 상태">
        <TrackStep label="요청됨" state="done" />
        <TrackStep label={status.status === 'FAILED' ? '분석' : STATUS_LABEL[status.status]} state={status.status === 'FAILED' ? 'error' : running ? 'active' : 'done'} />
        <TrackStep label={status.status === 'FAILED' ? '실패' : '완료'} state={status.status === 'FAILED' ? 'error' : 'todo'} />
      </ol>

      {running ? (
        <Running status={status} now={now} />
      ) : (
        <Failed status={status} onRecheck={onRecheck} rechecking={rechecking} />
      )}
    </div>
  )
}

function TrackStep({ label, state }: { label: string; state: 'done' | 'active' | 'todo' | 'error' }) {
  return (
    <li className={`track-step track-${state}`} aria-current={state === 'active' ? 'step' : undefined}>
      <span className="track-dot" aria-hidden="true">
        {state === 'done' && <Icon name="check" size={14} />}
        {state === 'error' && '!'}
      </span>
      <span>{label}</span>
    </li>
  )
}

function Running({ status, now }: { status: AnalysisStatus; now: number }) {
  const delayed = isDelayed(status, now)
  return (
    <section className="running" aria-live="polite">
      <div className="putt" aria-hidden="true">
        <span className="putt-ball" />
        <span className="putt-cup" />
      </div>
      <p className="running-time">
        <span className="num">{formatElapsed(elapsedMs(status, now))}</span> 지났습니다
      </p>
      <p className="lede">관절 위치를 찾고, 스윙 구간을 나누고, 기준 범위와 비교합니다. 보통 1~3분 걸립니다.</p>
      <p className="hint">이 화면을 닫아도 분석은 계속됩니다. 나중에 <Link to="/analyses">내 분석</Link>에서 열어 보세요.</p>
      {delayed && (
        <Notice tone="warn" title="처리가 늦어지고 있습니다">
          <p>서버가 바쁘거나 다시 시도하는 중일 수 있습니다. 확인 간격을 늘려 계속 지켜봅니다. 2시간 안에 끝나지 않으면 실패로 바뀝니다.</p>
        </Notice>
      )}
    </section>
  )
}

function Failed({ status, onRecheck, rechecking }: { status: AnalysisStatus; onRecheck: () => void; rechecking: boolean }) {
  const navigate = useNavigate()
  const invalidate = useInvalidateAnalyses()
  const [retrying, setRetrying] = useState(false)
  const [retryError, setRetryError] = useState<string | null>(null)
  const failure = status.failure ?? { errorCode: 'UNKNOWN', message: '실패 사유를 받지 못했습니다.', retryable: true }
  const guide = failureGuide(failure)
  const action = failureAction(failure)

  async function retry() {
    setRetrying(true)
    setRetryError(null)
    try {
      const next = await requestAnalysis(status.videoId, {
        cameraView: status.cameraView,
        clubType: status.clubType,
        handedness: status.handedness,
        baselineAnalysisId: status.baselineAnalysisId,
      })
      void invalidate()
      navigate(`/analyses/${next.analysisId}`)
    } catch (e) {
      setRetryError(e instanceof ApiError ? e.userMessage : '다시 요청하지 못했습니다.')
    } finally {
      setRetrying(false)
    }
  }

  return (
    <section className="failed">
      <div className="failed-card" role="alert">
        <h2 className="section-title">{guide.title}</h2>
        <p>{failure.message}</p>
        {guide.tips.length > 0 && (
          <ul className="tips">
            {guide.tips.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        )}
        <p className="error-code">오류 코드 {failure.errorCode}</p>
      </div>
      <div className="actions">
        {action === 'RETRY_ANALYSIS' ? (
          <button type="button" className="btn btn-primary" onClick={retry} disabled={retrying}>
            <Icon name="refresh" size={18} /> {retrying ? '요청하는 중…' : '같은 영상으로 다시 분석'}
          </button>
        ) : (
          <Link to="/" className="btn btn-primary">
            <Icon name="camera" size={18} /> 다시 찍어서 올리기
          </Link>
        )}
        <button type="button" className="btn btn-quiet" onClick={onRecheck} disabled={rechecking}>
          상태 다시 확인
        </button>
      </div>
      {retryError && <p className="field-error" role="alert">{retryError}</p>}
      <p className="hint">드물게 실패로 표시된 뒤에 결과가 도착해 완료로 바뀌는 경우가 있습니다. 그때는 이 화면을 다시 열면 결과가 보입니다.</p>
    </section>
  )
}
