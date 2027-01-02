import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { server } from '../test/setup'
import { api, call, ApiError } from './client'
import { useSettings } from '../stores/settings'

describe('API client error handling', () => {
  it('sends X-API-Key and returns data', async () => {
    let seen: string | null = null
    server.use(
      http.get('*/api/v1/analyses/:id', ({ request }) => {
        seen = request.headers.get('X-API-Key')
        return HttpResponse.json({ ok: true })
      }),
    )
    await call(api.GET('/analyses/{analysisId}', { params: { path: { analysisId: 'a' } } }))
    expect(seen).toBe('test-key')
  })

  it('branches on problem+json `code`, keeping the server message', async () => {
    const err = await call(api.GET('/analyses/{analysisId}/result', { params: { path: { analysisId: '5c9d0e1f-3a4b-4c5d-8e7f-6a5b4c3d2e1f' } } })).catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err.code).toBe('ANALYSIS_NOT_COMPLETED')
    expect(err.status).toBe(409)
    expect(err.userMessage).toContain('완료되지 않았습니다')
  })

  it('maps 502/504 HTML pages to SERVER_UNAVAILABLE', async () => {
    server.use(http.get('*/api/v1/metrics', () => new HttpResponse('<html>Bad gateway</html>', { status: 504, headers: { 'Content-Type': 'text/html' } })))
    const err = await call(api.GET('/metrics')).catch((e) => e)
    expect(err.code).toBe('SERVER_UNAVAILABLE')
    expect(err.userMessage).toContain('서버가 꺼져')
  })

  it('maps network failures to NETWORK', async () => {
    server.use(http.get('*/api/v1/metrics', () => HttpResponse.error()))
    const err = await call(api.GET('/metrics')).catch((e) => e)
    expect(err.code).toBe('NETWORK')
  })

  it('drops the stored key on 401 so the key screen comes back', async () => {
    useSettings.setState({ apiKey: null })
    const err = await call(api.GET('/metrics')).catch((e) => e)
    expect(err.code).toBe('UNAUTHORIZED')
    expect(useSettings.getState().keyRejected).toBe(true)
  })
})
