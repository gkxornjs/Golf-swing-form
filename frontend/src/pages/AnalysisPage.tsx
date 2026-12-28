import { useParams } from 'react-router-dom'
import { useAnalysisStatus } from '../api/queries'
import { ErrorState, Loading } from '../components/States'
import { ProgressView } from '../components/progress/ProgressView'
import { ResultView } from '../components/result/ResultView'

export function AnalysisPage() {
  const { analysisId = '' } = useParams()
  const status = useAnalysisStatus(analysisId)

  if (status.isLoading) return <Loading label="분석 상태를 확인하는 중" />
  if (status.isError && !status.data) return <ErrorState error={status.error} onRetry={() => status.refetch()} title="분석을 열지 못했습니다" />
  const s = status.data!
  // The server state is followed as-is: a FAILED job may become COMPLETED later (result.json wins).
  if (s.status === 'COMPLETED') return <ResultView status={s} />
  return <ProgressView status={s} onRecheck={() => status.refetch()} rechecking={status.isFetching} />
}
