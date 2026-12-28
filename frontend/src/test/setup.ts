import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, beforeEach, vi } from 'vitest'
import { handlers, mockConfig } from '../mocks/handlers'
import { db } from '../mocks/db'
import { useSettings } from '../stores/settings'

export const server = setupServer(...handlers)

// jsdom gaps
class RO {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= RO as unknown as typeof ResizeObserver
HTMLCanvasElement.prototype.getContext = vi.fn(() => null) as unknown as HTMLCanvasElement['getContext']
Element.prototype.scrollIntoView ??= vi.fn()
window.matchMedia ??= ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} })) as unknown as typeof window.matchMedia
HTMLMediaElement.prototype.pause = vi.fn()

beforeAll(() => {
  mockConfig.latency = 0
  mockConfig.uploadLatency = 0
  server.listen({ onUnhandledFrame: 'error' })
})
beforeEach(() => {
  localStorage.clear()
  db.reset()
  useSettings.setState({ apiKey: 'test-key', keyRejected: false })
})
afterEach(() => {
  cleanup()
  server.resetHandlers()
})
afterAll(() => server.close())
