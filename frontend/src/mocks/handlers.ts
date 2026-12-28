import { http, HttpResponse, delay } from 'msw'
import type { CreateUploadUrlRequest, ErrorCode, MetricHistoryItem, Problem, RequestAnalysisRequest } from '../api/types'
import { catalog, problemExamples, uploadUrlExample } from './contractExamples'
import { db, listItemOf, resultOf, statusOf, type Scenario } from './db'
import { buildDetail } from './detail'

const API = '*/api/v1'
const S3 = '*/__mock-s3'
/** set by tests to skip artificial latency */
export const mockConfig = { latency: 250, uploadLatency: 1400, videoUrl: '/mock/swing.webm' }

const uuid = () => crypto.randomUUID()
const nowIso = () => new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')

function problem(status: number, code: ErrorCode, detail: string, instance: string, extra?: Partial<Problem>) {
  const titles: Record<number, string> = { 400: 'Bad Request', 401: 'Unauthorized', 404: 'Not Found', 409: 'Conflict', 422: 'Unprocessable Entity' }
  return HttpResponse.json(
    { type: 'about:blank', title: titles[status] ?? 'Error', status, detail, instance, code, timestamp: nowIso(), ...extra } satisfies Problem,
    { status, headers: { 'Content-Type': 'application/problem+json' } },
  )
}

function authFails(request: Request) {
  return !request.headers.get('X-API-Key')
}

const unauthorized = (path: string) => problem(401, 'UNAUTHORIZED', problemExamples.unauthorized.detail!, path)

/** File-name keywords pick a scenario so every state can be tried in the browser. */
function scenarioFor(fileName: string): Scenario {
  const n = fileName.toLowerCase()
  if (n.includes('long') || n.includes('fail')) return 'fail'
  if (n.includes('retry')) return 'retryable'
  if (n.includes('late')) return 'late'
  return 'ok'
}

export const handlers = [
  http.get(`${API}/metrics`, async ({ request }) => {
    if (authFails(request)) return unauthorized('/api/v1/metrics')
    await delay(mockConfig.latency)
    return HttpResponse.json(catalog, { headers: { ETag: '"mock-catalog-0.2.0"', 'Cache-Control': 'private, max-age=3600' } })
  }),

  http.get(`${API}/metrics/:metricId/history`, async ({ request, params }) => {
    if (authFails(request)) return unauthorized(new URL(request.url).pathname)
    await delay(mockConfig.latency)
    const metricId = String(params.metricId)
    if (!catalog.metrics.some((m) => m.metricId === metricId))
      return problem(404, 'METRIC_NOT_FOUND', '지표를 찾을 수 없습니다.', new URL(request.url).pathname)
    const q = new URL(request.url).searchParams
    const limit = Number(q.get('limit') ?? 30)
    const items: MetricHistoryItem[] = []
    for (const j of db.jobs()) {
      const s = statusOf(j)
      if (s.status !== 'COMPLETED') continue
      if (q.get('cameraView') && q.get('cameraView') !== j.cameraView) continue
      if (q.get('clubType') && q.get('clubType') !== j.clubType) continue
      const r = resultOf(j, s.completedAt!)
      const rulesLine = r.pipeline.rulesVersion.split('.').slice(0, 2).join('.')
      if (q.get('rulesLine') && q.get('rulesLine') !== rulesLine) continue
      const check = r.checks.find((c) => c.metricId === metricId)
      if (!check) continue
      items.push({
        analysisId: j.analysisId, videoId: j.videoId, cameraView: j.cameraView, clubType: j.clubType,
        resultSchemaVersion: r.schemaVersion, rulesVersion: r.pipeline.rulesVersion, rulesLine,
        requestedAt: j.requestedAt, completedAt: s.completedAt!, check,
      })
    }
    items.sort((a, b) => b.completedAt.localeCompare(a.completedAt))
    return HttpResponse.json({ metricId, items: items.slice(0, limit).reverse() })
  }),

  http.get(`${API}/analyses`, async ({ request }) => {
    if (authFails(request)) return unauthorized('/api/v1/analyses')
    await delay(mockConfig.latency)
    const q = new URL(request.url).searchParams
    const page = Number(q.get('page') ?? 0)
    const size = Number(q.get('size') ?? 20)
    let items = db
      .jobs()
      .map((j) => listItemOf(j))
      .sort((a, b) => b.requestedAt.localeCompare(a.requestedAt))
    const status = q.get('status')
    const rulesLine = q.get('rulesLine')
    if (status) items = items.filter((i) => i.status === status)
    if (q.get('cameraView')) items = items.filter((i) => i.cameraView === q.get('cameraView'))
    if (q.get('clubType')) items = items.filter((i) => i.clubType === q.get('clubType'))
    if (rulesLine) items = items.filter((i) => i.status === 'COMPLETED' && i.rulesLine === rulesLine)
    return HttpResponse.json({
      items: items.slice(page * size, page * size + size),
      page,
      size,
      totalElements: items.length,
      totalPages: Math.max(1, Math.ceil(items.length / size)),
    })
  }),

  http.get(`${API}/analyses/:analysisId`, async ({ request, params }) => {
    if (authFails(request)) return unauthorized(new URL(request.url).pathname)
    await delay(mockConfig.latency)
    const j = db.job(String(params.analysisId))
    if (!j) return problem(404, 'ANALYSIS_NOT_FOUND', problemExamples.notFound.detail!, new URL(request.url).pathname)
    return HttpResponse.json(statusOf(j))
  }),

  http.get(`${API}/analyses/:analysisId/result`, async ({ request, params }) => {
    if (authFails(request)) return unauthorized(new URL(request.url).pathname)
    await delay(mockConfig.latency)
    const path = new URL(request.url).pathname
    const j = db.job(String(params.analysisId))
    if (!j) return problem(404, 'ANALYSIS_NOT_FOUND', problemExamples.notFound.detail!, path)
    const s = statusOf(j)
    if (s.status !== 'COMPLETED') return problem(409, 'ANALYSIS_NOT_COMPLETED', `분석이 아직 완료되지 않았습니다. (현재 상태 ${s.status})`, path)
    const r = resultOf(j, s.completedAt!)
    const origin = new URL(request.url).origin
    const exp = new Date(Date.now() + 600_000).toISOString().replace(/\.\d{3}Z$/, 'Z')
    // the "older" seed pretends its original video passed the 30-day retention
    const videoAvailable = j.variant !== 'older'
    return HttpResponse.json({
      analysisId: j.analysisId, videoId: j.videoId, status: 'COMPLETED',
      cameraView: j.cameraView, clubType: j.clubType, handedness: j.handedness, baselineAnalysisId: j.baselineAnalysisId,
      resultSchemaVersion: r.schemaVersion,
      rulesLine: r.pipeline.rulesVersion.split('.').slice(0, 2).join('.'),
      result: r,
      detail: { url: `${origin}/__mock-s3/results/${j.analysisId}/detail.json`, expiresAt: exp },
      videoAvailable,
      userVideo: videoAvailable ? { url: `${origin}${mockConfig.videoUrl}`, expiresAt: exp } : null,
      requestedAt: j.requestedAt, completedAt: s.completedAt!,
    })
  }),

  http.get(`${S3}/results/:analysisId/detail.json`, async ({ params }) => {
    await delay(mockConfig.latency)
    const j = db.job(String(params.analysisId))
    if (!j) return new HttpResponse('<Error><Code>NoSuchKey</Code></Error>', { status: 404 })
    const schemaVersion = j.variant === 'legacy' ? '0.3.1' : '0.4.0'
    return HttpResponse.json(buildDetail(j.analysisId, schemaVersion, j.baselineAnalysisId))
  }),

  http.post(`${API}/videos/upload-url`, async ({ request }) => {
    if (authFails(request)) return unauthorized('/api/v1/videos/upload-url')
    await delay(mockConfig.latency)
    const body = (await request.json()) as CreateUploadUrlRequest
    const path = '/api/v1/videos/upload-url'
    if (!['video/mp4', 'video/quicktime'].includes(body.contentType))
      return problem(400, 'UNSUPPORTED_CONTENT_TYPE', 'mp4 또는 mov 영상만 올릴 수 있습니다.', path)
    if (!(body.contentLength >= 1)) return problem(400, 'VALIDATION_FAILED', '파일 크기가 올바르지 않습니다.', path)
    if (body.contentLength > 209_715_200)
      return problem(400, 'FILE_TOO_LARGE', problemExamples.fileTooLarge.detail!, path, { errors: problemExamples.fileTooLarge.errors })
    const videoId = uuid()
    db.addVideo({ videoId, fileName: body.fileName, contentType: body.contentType, contentLength: body.contentLength, uploaded: false })
    const ext = body.contentType === 'video/mp4' ? 'mp4' : 'mov'
    return HttpResponse.json(
      {
        ...uploadUrlExample,
        videoId,
        uploadUrl: `${new URL(request.url).origin}/__mock-s3/uploads/${videoId}.${ext}?X-Amz-SignedHeaders=content-length%3Bcontent-type%3Bhost`,
        uploadHeaders: { 'Content-Type': body.contentType },
        contentLength: body.contentLength,
        expiresAt: new Date(Date.now() + 900_000).toISOString().replace(/\.\d{3}Z$/, 'Z'),
      },
      { status: 201 },
    )
  }),

  http.put(`${S3}/uploads/:file`, async ({ request, params }) => {
    const videoId = String(params.file).split('.')[0]
    const v = db.video(videoId)
    if (!v) return new HttpResponse('<Error><Code>AccessDenied</Code></Error>', { status: 403 })
    if (request.headers.get('Content-Type') !== v.contentType)
      return new HttpResponse('<Error><Code>SignatureDoesNotMatch</Code></Error>', { status: 403 })
    await delay(mockConfig.uploadLatency)
    db.markUploaded(videoId)
    return new HttpResponse(null, { status: 200, headers: { ETag: '"mock"' } })
  }),

  http.post(`${API}/videos/:videoId/analyses`, async ({ request, params }) => {
    if (authFails(request)) return unauthorized(new URL(request.url).pathname)
    await delay(mockConfig.latency)
    const path = new URL(request.url).pathname
    const v = db.video(String(params.videoId))
    if (!v) return problem(404, 'VIDEO_NOT_FOUND', '영상을 찾을 수 없습니다.', path)
    const body = (await request.json()) as RequestAnalysisRequest
    if (!body.cameraView || !body.clubType) return problem(400, 'VALIDATION_FAILED', '촬영 각도와 클럽을 골라 주세요.', path)
    if (body.baselineAnalysisId) {
      const b = db.job(body.baselineAnalysisId)
      const field = [{ field: 'baselineAnalysisId', reason: '' }]
      if (!b) return problem(422, 'BASELINE_NOT_FOUND', '비교할 이전 분석을 찾을 수 없습니다.', path, { errors: field })
      const bs = statusOf(b)
      if (bs.status !== 'COMPLETED')
        return problem(422, 'BASELINE_NOT_COMPLETED', `비교할 이전 분석이 완료되지 않았습니다. (현재 상태 ${bs.status})`, path, {
          errors: problemExamples.baselineNotCompleted.errors,
        })
      if (b.cameraView !== body.cameraView)
        return problem(
          422, 'BASELINE_VIEW_MISMATCH',
          `비교할 이전 분석(${b.cameraView})과 이번 촬영 각도(${body.cameraView})가 다릅니다. 같은 각도의 분석을 골라 주세요.`,
          path, { errors: [{ field: 'baselineAnalysisId', reason: `cameraView가 ${body.cameraView}인 분석이어야 합니다.` }] },
        )
    }
    if (!v.uploaded) return problem(409, 'UPLOAD_NOT_FOUND', problemExamples.uploadNotFound.detail!, path)
    const handedness = body.handedness ?? 'RIGHT'
    const baselineAnalysisId = body.baselineAnalysisId ?? null
    const existing = db
      .jobs()
      .find(
        (j) => j.videoId === v.videoId && j.cameraView === body.cameraView && j.clubType === body.clubType &&
          j.handedness === handedness && j.baselineAnalysisId === baselineAnalysisId && statusOf(j).status === 'PROCESSING',
      )
    if (existing) return HttpResponse.json(statusOf(existing), { status: 200 })
    const analysisId = uuid()
    db.addJob({
      analysisId, videoId: v.videoId, cameraView: body.cameraView, clubType: body.clubType, handedness,
      baselineAnalysisId, requestedAt: new Date().toISOString(), scenario: scenarioFor(v.fileName), variant: 'example',
    })
    return HttpResponse.json(statusOf(db.job(analysisId)!), { status: 202, headers: { Location: `/api/v1/analyses/${analysisId}` } })
  }),
]
