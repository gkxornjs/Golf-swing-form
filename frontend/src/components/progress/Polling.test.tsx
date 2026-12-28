import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { renderRoute } from '../../test/render'
import { db, TIMING, type Scenario } from '../../mocks/db'
import { server } from '../../test/setup'

// shrink the contract's 3 s poll interval for the test (the rule itself is tested in polling.test.ts)
vi.mock('../../lib/polling', async (orig) => {
  const m = await orig<typeof import('../../lib/polling')>()
  return { ...m, nextPollDelay: (s: Parameters<typeof m.nextPollDelay>[0]) => (m.nextPollDelay(s) === false ? false : 40) }
})

const saved = { ...TIMING }
beforeEach(() => Object.assign(TIMING, { fail: 120, complete: 1500, lateComplete: 600 }))
afterEach(() => Object.assign(TIMING, saved))

function addJob(scenario: Scenario) {
  const id = crypto.randomUUID()
  db.addJob({
    analysisId: id,
    videoId: '3d9a0b1c-4e5f-4a6b-8c7d-9e0f1a2b3c4d',
    cameraView: 'FACE_ON',
    clubType: 'IRON',
    handedness: 'RIGHT',
    baselineAnalysisId: null,
    requestedAt: new Date().toISOString(),
    scenario,
    variant: 'example',
  })
  return id
}

function countStatusCalls() {
  const calls = { n: 0 }
  server.events.on('request:start', ({ request }) => {
    if (/\/analyses\/[^/]+$/.test(new URL(request.url).pathname)) calls.n++
  })
  return calls
}

describe('status polling', () => {
  it('PROCESSING → COMPLETED: shows progress, then the result', async () => {
    renderRoute(`/analyses/${addJob('ok')}`)
    expect(await screen.findByRole('heading', { name: '스윙을 분석하고 있습니다' }, { timeout: 1400 })).toBeInTheDocument()
    expect(screen.getByText('분석 중')).toBeInTheDocument()
    expect(await screen.findByRole('img', { name: '종합 89점' }, { timeout: 4000 })).toBeInTheDocument()
  })

  it('FAILED (not retryable): stops polling and asks to re-shoot', async () => {
    const calls = countStatusCalls()
    renderRoute(`/analyses/${addJob('fail')}`)
    expect(await screen.findByRole('heading', { name: '분석하지 못했습니다' }, { timeout: 3000 })).toBeInTheDocument()
    expect(screen.getByText('영상이 15초보다 깁니다')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /다시 찍어서 올리기/ })).toBeInTheDocument()
    const n = calls.n
    await new Promise((r) => setTimeout(r, 250))
    expect(calls.n).toBe(n)
    server.events.removeAllListeners()
  })

  it('FAILED (retryable): offers re-analysis of the same video', async () => {
    renderRoute(`/analyses/${addJob('retryable')}`)
    expect(await screen.findByRole('button', { name: /같은 영상으로 다시 분석/ }, { timeout: 3000 })).toBeInTheDocument()
    expect(screen.getByText(/INTERNAL_ERROR/)).toBeInTheDocument()
  })

  it('FAILED → COMPLETED: re-checking follows the server state', async () => {
    renderRoute(`/analyses/${addJob('late')}`)
    expect(await screen.findByRole('heading', { name: '분석하지 못했습니다' }, { timeout: 3000 })).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 650))
    await userEvent.click(screen.getByRole('button', { name: '상태 다시 확인' }))
    expect(await screen.findByRole('img', { name: '종합 89점' }, { timeout: 3000 })).toBeInTheDocument()
  })

  it('shows API errors (404) on the analysis page', async () => {
    server.use(http.get('*/api/v1/analyses/:id', () => new Response(JSON.stringify({ type: 'about:blank', title: 'Not Found', status: 404, code: 'ANALYSIS_NOT_FOUND', detail: '분석을 찾을 수 없습니다.', timestamp: '2026-12-24T09:30:00Z' }), { status: 404, headers: { 'Content-Type': 'application/problem+json' } })))
    renderRoute('/analyses/00000000-0000-4000-8000-000000000000')
    expect(await screen.findByText('분석을 찾을 수 없습니다.')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByText(/ANALYSIS_NOT_FOUND/)).toBeInTheDocument())
  })
})
