import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAnalyses } from '../api/queries'
import type { AnalysisListItem, CameraView, ClubType } from '../api/types'
import { ErrorState, Loading } from '../components/States'
import { ScoreMark } from '../components/Verdict'
import { Segmented } from '../components/FilterBar'
import { clubOptions, viewOptions } from '../lib/filterOptions'
import { SettingChips } from '../components/SettingChips'
import { formatDateTime } from '../lib/format'
import { scoreBand } from '../lib/score'
import { Icon } from '../components/Icon'

const PAGE = 20

export function AnalysesListPage() {
  const [view, setView] = useState<CameraView | 'ALL'>('ALL')
  const [club, setClub] = useState<ClubType | 'ALL'>('ALL')
  const [page, setPage] = useState(0)
  const q = useAnalyses({ cameraView: view === 'ALL' ? undefined : view, clubType: club === 'ALL' ? undefined : club, page, size: PAGE })

  return (
    <div className="page page-list">
      <header className="page-head">
        <h1 className="page-title">내 분석</h1>
        <p className="lede">최근 요청한 순서입니다. 촬영 각도가 다르면 점수를 나란히 비교하지 마세요.</p>
      </header>
      <div className="filters">
        <Segmented label="촬영 각도" value={view} options={viewOptions(true)} onChange={(v) => { setView(v); setPage(0) }} />
        <Segmented label="클럽" value={club} options={clubOptions} onChange={(v) => { setClub(v); setPage(0) }} />
      </div>
      {q.isLoading && <Loading />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data && q.data.items.length === 0 && (
        <div className="empty">
          <p>조건에 맞는 분석이 없습니다.</p>
          <Link to="/" className="btn btn-primary">
            <Icon name="camera" size={18} /> 새 분석 요청
          </Link>
        </div>
      )}
      {q.data && q.data.items.length > 0 && (
        <>
          <ul className="analysis-list" aria-busy={q.isFetching}>
            {q.data.items.map((it) => (
              <AnalysisRow key={it.analysisId} item={it} />
            ))}
          </ul>
          {q.data.totalPages > 1 && (
            <nav className="pager" aria-label="페이지">
              <button type="button" className="btn btn-quiet btn-sm" disabled={page === 0} onClick={() => setPage(page - 1)}>
                이전
              </button>
              <span className="num">
                {page + 1} / {q.data.totalPages}
              </span>
              <button type="button" className="btn btn-quiet btn-sm" disabled={page + 1 >= q.data.totalPages} onClick={() => setPage(page + 1)}>
                다음
              </button>
            </nav>
          )}
        </>
      )}
    </div>
  )
}

function AnalysisRow({ item }: { item: AnalysisListItem }) {
  const s = item.summary
  const scheme = s?.scoreScheme
  return (
    <li>
      <Link to={`/analyses/${item.analysisId}`} className={`arow arow-${item.status}`}>
        <span className="arow-score">
          {item.status === 'COMPLETED' && scheme === 'PHASE_WEIGHTED' && <ScoreMark score={s?.overallScore} size="md" label={s?.overallScore == null ? '종합 점수 없음' : `종합 ${s.overallScore}점`} />}
          {item.status === 'COMPLETED' && scheme !== 'PHASE_WEIGHTED' && <span className="arow-legacy">이전 방식</span>}
          {item.status === 'FAILED' && <span className="arow-status st-failed">실패</span>}
          {(item.status === 'PENDING' || item.status === 'PROCESSING') && <span className="arow-status st-run">분석 중</span>}
        </span>
        <span className="arow-body">
          <span className="arow-date">{formatDateTime(item.requestedAt)}</span>
          <SettingChips cameraView={item.cameraView} clubType={item.clubType} />
          {item.status === 'COMPLETED' && scheme === 'PHASE_WEIGHTED' && s && s.phaseScores.length > 0 && (
            <span className="strip" role="img" aria-label={s.phaseScores.map((p) => `${p.label} ${p.score ?? '측정 불가'}`).join(', ')}>
              {s.phaseScores.map((p, i) => (
                <span key={p.phaseId} className={`strip-cell b-${scoreBand(p.score)}`} title={`${p.label} ${p.score ?? '측정 불가'}`}>
                  <span className="strip-label" aria-hidden="true">{p.phaseId === 'WHOLE_SWING' ? '전체' : i + 1}</span>
                  <span className="num">{p.score ?? '–'}</span>
                </span>
              ))}
            </span>
          )}
          {item.status === 'COMPLETED' && s?.overallScore == null && s?.overallUnavailableMessage && <span className="arow-note">{s.overallUnavailableMessage}</span>}
          {item.status === 'FAILED' && item.failure && <span className="arow-note">{item.failure.message}</span>}
        </span>
        <Icon name="next" size={18} />
      </Link>
    </li>
  )
}
