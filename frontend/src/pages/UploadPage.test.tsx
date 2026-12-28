import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import { renderRoute } from '../test/render'
import { server } from '../test/setup'

const durations = new Map<string, number | null>()
vi.mock('../lib/video', async (orig) => {
  const m = await orig<typeof import('../lib/video')>()
  return { ...m, readDuration: async (f: File) => durations.get(f.name) ?? null }
})

function file(name: string, type = 'video/mp4', bytes = 2048) {
  return new File([new Uint8Array(bytes)], name, { type })
}

describe('upload flow', () => {
  it('blocks a video longer than 15 s before uploading', async () => {
    durations.set('long.mp4', 22)
    renderRoute('/')
    await userEvent.upload(screen.getByLabelText('스윙 영상'), file('long.mp4'))
    expect(await screen.findByText(/22.0초입니다. 15초 이내로/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '올리고 분석 요청' })).toBeDisabled()
  })

  it('presign → PUT with signed headers → analysis request → progress page', async () => {
    durations.set('ok.mp4', 6)
    const put = vi.fn()
    server.events.on('request:start', ({ request }) => {
      if (request.method === 'PUT') put(request.headers.get('Content-Type'))
    })
    const { router } = renderRoute('/')
    await userEvent.click(screen.getByRole('radio', { name: /드라이버/ }))
    await userEvent.upload(screen.getByLabelText('스윙 영상'), file('ok.mp4'))
    const submit = await screen.findByRole('button', { name: '올리고 분석 요청' })
    await waitFor(() => expect(submit).toBeEnabled())
    await userEvent.click(submit)
    await waitFor(() => expect(router.state.location.pathname).toMatch(/^\/analyses\/[0-9a-f-]{36}$/))
    expect(put).toHaveBeenCalledWith('video/mp4')
    expect(await screen.findByText('드라이버')).toBeInTheDocument()
    server.events.removeAllListeners()
  })

  it('shows the server message for a rejected baseline and offers to continue without it', async () => {
    durations.set('cmp.mp4', 5)
    server.use(
      http.post('*/api/v1/videos/:videoId/analyses', async ({ request }) => {
        const body = (await request.json()) as { baselineAnalysisId?: string | null }
        if (body.baselineAnalysisId)
          return HttpResponse.json(
            { type: 'about:blank', title: 'Unprocessable Entity', status: 422, code: 'BASELINE_VIEW_MISMATCH', detail: '비교할 이전 분석과 촬영 각도가 다릅니다.', timestamp: '2026-12-31T09:31:00Z' },
            { status: 422, headers: { 'Content-Type': 'application/problem+json' } },
          )
        return HttpResponse.json(
          { analysisId: '8f2a3b4c-6d7e-4f8a-9b0c-1d2e3f4a5b6c', videoId: '4e0b1c2d-5f6a-4b7c-9d8e-0f1a2b3c4d5e', cameraView: 'FACE_ON', clubType: 'IRON', handedness: 'RIGHT', baselineAnalysisId: null, status: 'PROCESSING', failure: null, requestedAt: '2026-12-31T09:31:00Z', publishedAt: '2026-12-31T09:31:00Z', completedAt: null },
          { status: 202 },
        )
      }),
    )
    const { router } = renderRoute('/')
    await userEvent.upload(screen.getByLabelText('스윙 영상'), file('cmp.mp4'))
    await userEvent.click(screen.getByRole('checkbox', { name: /이전 내 스윙과 비교하기/ }))
    const options = await screen.findAllByRole('radio', { name: /12월/ })
    await userEvent.click(options[0])
    await userEvent.click(screen.getByRole('button', { name: '올리고 분석 요청' }))
    expect(await screen.findByText('비교할 이전 분석과 촬영 각도가 다릅니다.')).toBeInTheDocument()
    expect(screen.getByText(/BASELINE_VIEW_MISMATCH/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: '비교 없이 분석 요청' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/analyses/8f2a3b4c-6d7e-4f8a-9b0c-1d2e3f4a5b6c'))
  })
})
