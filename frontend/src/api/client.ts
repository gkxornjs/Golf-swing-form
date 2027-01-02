import createClient, { type Middleware } from 'openapi-fetch'
import type { paths } from './generated/openapi'
import type { Problem } from './types'
import { useSettings } from '../stores/settings'

/**
 * Client-side error codes in addition to the contract's `ErrorCode`.
 * - NETWORK: request never reached a server (offline, DNS, CORS)
 * - SERVER_UNAVAILABLE: 502/503/504 without problem+json (EC2 stopped behind CloudFront)
 * - UNEXPECTED: anything else that is not a contract problem response
 */
export type ClientErrorCode = 'NETWORK' | 'SERVER_UNAVAILABLE' | 'UNEXPECTED'

export class ApiError extends Error {
  readonly status: number
  readonly code: Problem['code'] | ClientErrorCode
  readonly problem?: Problem

  constructor(status: number, code: ApiError['code'], message: string, problem?: Problem) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.problem = problem
  }

  /** Message that can be shown to the user as-is (Korean). */
  get userMessage(): string {
    return this.message
  }
}

const FALLBACK_MESSAGES: Record<ClientErrorCode, string> = {
  NETWORK: '서버에 연결하지 못했습니다. 인터넷 연결을 확인한 뒤 다시 시도하세요.',
  SERVER_UNAVAILABLE: '분석 서버가 꺼져 있거나 응답하지 않습니다. 잠시 뒤 다시 시도하세요.',
  UNEXPECTED: '알 수 없는 오류가 발생했습니다. 잠시 뒤 다시 시도하세요.',
}

export function resolveBaseUrl(raw = import.meta.env.VITE_API_BASE_URL || '/api/v1'): string {
  if (/^https?:\/\//.test(raw)) return raw.replace(/\/$/, '')
  const origin = typeof window !== 'undefined' ? window.location.origin : 'http://localhost'
  return origin + (raw.startsWith('/') ? raw : `/${raw}`).replace(/\/$/, '')
}

function isProblem(body: unknown): body is Problem {
  return typeof body === 'object' && body !== null && 'code' in body && 'status' in body
}

/** Turns any failed response into an ApiError, branching on `code` (contract), not on HTTP status. */
export async function toApiError(response: Response, parsed?: unknown): Promise<ApiError> {
  let body: unknown = parsed
  if (body === undefined && !response.bodyUsed) {
    try {
      body = await response.clone().json()
    } catch {
      /* not JSON (e.g. CloudFront HTML error page) */
    }
  }
  if (isProblem(body)) {
    return new ApiError(response.status, body.code, body.detail || body.title || FALLBACK_MESSAGES.UNEXPECTED, body)
  }
  if ([502, 503, 504].includes(response.status)) {
    return new ApiError(response.status, 'SERVER_UNAVAILABLE', FALLBACK_MESSAGES.SERVER_UNAVAILABLE)
  }
  return new ApiError(response.status, 'UNEXPECTED', `${FALLBACK_MESSAGES.UNEXPECTED} (HTTP ${response.status})`)
}

const authMiddleware: Middleware = {
  onRequest({ request }) {
    const key = useSettings.getState().apiKey
    if (key) request.headers.set('X-API-Key', key)
    return request
  },
  onResponse({ response }) {
    if (response.status === 401) {
      // F-1: 401 → back to the key screen
      useSettings.getState().invalidateApiKey()
    }
    return response
  },
}

export function createApiClient(baseUrl = resolveBaseUrl()) {
  // resolve fetch per call so test interceptors / polyfills installed later are honoured
  const client = createClient<paths>({ baseUrl, fetch: (req) => globalThis.fetch(req) })
  client.use(authMiddleware)
  return client
}

export const api = createApiClient()

/**
 * Unwraps an openapi-fetch call: returns data or throws ApiError.
 * Network failures (fetch rejects) become ApiError('NETWORK').
 */
export async function call<T>(promise: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  let res: { data?: T; error?: unknown; response: Response }
  try {
    res = await promise
  } catch (e) {
    if (e instanceof ApiError) throw e
    throw new ApiError(0, 'NETWORK', FALLBACK_MESSAGES.NETWORK)
  }
  if (!res.response.ok) throw await toApiError(res.response, res.error)
  return res.data as T
}

export { FALLBACK_MESSAGES }
