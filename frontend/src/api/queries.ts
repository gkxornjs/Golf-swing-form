import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, call, ApiError } from './client'
import type {
  AnalysisDetail,
  AnalysisStatus,
  CameraView,
  ClubType,
  AnalysisStatusCode,
  RequestAnalysisRequest,
  CreateUploadUrlRequest,
} from './types'
import { nextPollDelay } from '../lib/polling'

export const qk = {
  status: (id: string) => ['analysis', id, 'status'] as const,
  result: (id: string) => ['analysis', id, 'result'] as const,
  detail: (id: string) => ['analysis', id, 'detail'] as const,
  list: (f: object) => ['analyses', f] as const,
  catalog: ['metrics', 'catalog'] as const,
  history: (id: string, f: object) => ['metrics', id, 'history', f] as const,
}

export function useAnalysisStatus(analysisId: string, opts?: { pollMs?: (s?: AnalysisStatus) => number | false }) {
  return useQuery({
    queryKey: qk.status(analysisId),
    queryFn: () => call(api.GET('/analyses/{analysisId}', { params: { path: { analysisId } } })),
    // Polling: 3s, backs off after 5 min, stops on COMPLETED/FAILED.
    // FAILED may later turn into COMPLETED (result.json wins) — re-opening the page refetches, we follow the server.
    refetchInterval: (q) => (opts?.pollMs ?? nextPollDelay)(q.state.data),
    refetchIntervalInBackground: false,
    staleTime: 0,
    retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 3,
  })
}

export function useAnalysisResult(analysisId: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.result(analysisId),
    queryFn: () => call(api.GET('/analyses/{analysisId}/result', { params: { path: { analysisId } } })),
    enabled,
    // presigned detail URL lives 600 s — refresh the whole result before it expires
    staleTime: 8 * 60_000,
  })
}

/** detail.json is fetched straight from S3 with the presigned URL (no API key). */
export function useAnalysisDetail(analysisId: string, url: string | undefined) {
  return useQuery({
    queryKey: qk.detail(analysisId),
    enabled: !!url,
    staleTime: Infinity,
    queryFn: async (): Promise<AnalysisDetail> => {
      let res: Response
      try {
        res = await fetch(url!)
      } catch {
        throw new ApiError(0, 'NETWORK', '스윙 상세 데이터를 받지 못했습니다. 연결을 확인하세요.')
      }
      if (res.status === 403) {
        throw new ApiError(403, 'UNEXPECTED', '상세 데이터 링크가 만료되었습니다. 새로고침하면 다시 받아옵니다.')
      }
      if (!res.ok) throw new ApiError(res.status, 'UNEXPECTED', '스윙 상세 데이터를 불러오지 못했습니다.')
      return (await res.json()) as AnalysisDetail
    },
  })
}

export interface ListFilters {
  status?: AnalysisStatusCode
  cameraView?: CameraView
  clubType?: ClubType
  rulesLine?: string
  page?: number
  size?: number
}

export function useAnalyses(filters: ListFilters, enabled = true) {
  return useQuery({
    queryKey: qk.list(filters),
    queryFn: () => call(api.GET('/analyses', { params: { query: filters } })),
    enabled,
    placeholderData: keepPreviousData,
  })
}

export function useCatalog() {
  return useQuery({
    queryKey: qk.catalog,
    queryFn: () => call(api.GET('/metrics')),
    staleTime: 60 * 60_000, // server sends Cache-Control: max-age=3600 + ETag
  })
}

export interface HistoryFilters {
  cameraView?: CameraView
  clubType?: ClubType
  rulesLine?: string
  limit?: number
}

export function useMetricHistory(metricId: string | undefined, filters: HistoryFilters) {
  return useQuery({
    queryKey: qk.history(metricId ?? '', filters),
    enabled: !!metricId,
    queryFn: () =>
      call(api.GET('/metrics/{metricId}/history', { params: { path: { metricId: metricId! }, query: filters } })),
    placeholderData: keepPreviousData,
  })
}

export function createUploadUrl(body: CreateUploadUrlRequest) {
  return call(api.POST('/videos/upload-url', { body }))
}

export function requestAnalysis(videoId: string, body: RequestAnalysisRequest) {
  return call(api.POST('/videos/{videoId}/analyses', { params: { path: { videoId } }, body }))
}

export function useInvalidateAnalyses() {
  const qc = useQueryClient()
  return () => qc.invalidateQueries({ queryKey: ['analyses'] })
}

