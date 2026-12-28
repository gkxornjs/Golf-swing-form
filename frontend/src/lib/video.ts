import type { CreateUploadUrlRequest } from '../api/types'

/** Decision 003 D3 / OpenAPI "업로드 제약" */
export const MAX_VIDEO_BYTES = 209_715_200 // 200 MiB
export const MAX_VIDEO_SECONDS = 15
export const ALLOWED_TYPES = ['video/mp4', 'video/quicktime'] as const
export type AllowedType = (typeof ALLOWED_TYPES)[number]

export type VideoIssue =
  | { kind: 'TYPE'; message: string }
  | { kind: 'SIZE'; message: string }
  | { kind: 'EMPTY'; message: string }
  | { kind: 'DURATION'; message: string }

export interface VideoCheck {
  contentType: AllowedType | null
  durationSec: number | null
  /** blocking problems */
  issues: VideoIssue[]
  /** non-blocking: duration could not be read in this browser */
  durationUnknown: boolean
}

/** Resolves the signed Content-Type. Some browsers leave File.type empty for .mov. */
export function resolveContentType(file: Pick<File, 'type' | 'name'>): AllowedType | null {
  if ((ALLOWED_TYPES as readonly string[]).includes(file.type)) return file.type as AllowedType
  if (file.type === '' || file.type === 'application/octet-stream') {
    const ext = file.name.toLowerCase().split('.').pop()
    if (ext === 'mp4' || ext === 'm4v') return 'video/mp4'
    if (ext === 'mov' || ext === 'qt') return 'video/quicktime'
  }
  return null
}

export type DurationReader = (file: File) => Promise<number | null>

/** Reads duration from metadata with a hidden <video>. Returns null if the browser can't decode it (e.g. HEVC .mov). */
export const readDuration: DurationReader = (file) =>
  new Promise((resolve) => {
    const url = URL.createObjectURL(file)
    const v = document.createElement('video')
    v.preload = 'metadata'
    v.muted = true
    const done = (d: number | null) => {
      clearTimeout(timer)
      URL.revokeObjectURL(url)
      v.removeAttribute('src')
      resolve(d)
    }
    const timer = setTimeout(() => done(null), 8000)
    v.onloadedmetadata = () => done(Number.isFinite(v.duration) ? v.duration : null)
    v.onerror = () => done(null)
    v.src = url
  })

export async function checkVideoFile(file: File, read: DurationReader = readDuration): Promise<VideoCheck> {
  const issues: VideoIssue[] = []
  const contentType = resolveContentType(file)
  if (!contentType) issues.push({ kind: 'TYPE', message: 'mp4 또는 mov 영상만 올릴 수 있습니다.' })
  if (file.size === 0) issues.push({ kind: 'EMPTY', message: '빈 파일입니다. 다른 영상을 골라 주세요.' })
  if (file.size > MAX_VIDEO_BYTES)
    issues.push({ kind: 'SIZE', message: `파일이 200 MB를 넘습니다 (${(file.size / 1048576).toFixed(0)} MB). 화질을 낮추거나 잘라서 올리세요.` })

  let durationSec: number | null = null
  if (contentType && file.size > 0) durationSec = await read(file)
  if (durationSec !== null && durationSec > MAX_VIDEO_SECONDS) {
    issues.push({
      kind: 'DURATION',
      message: `영상이 ${durationSec.toFixed(1)}초입니다. 15초 이내로 잘라서 올리세요.`,
    })
  }
  return { contentType, durationSec, issues, durationUnknown: contentType !== null && durationSec === null }
}

export function uploadUrlRequest(file: File, contentType: AllowedType): CreateUploadUrlRequest {
  return { fileName: file.name.slice(0, 255), contentType, contentLength: file.size }
}

export class UploadError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/**
 * PUT the file to the presigned S3 URL. Headers from `uploadHeaders` are copied as-is.
 * Content-Length is set by the browser from the body and must equal the signed `contentLength`.
 */
export function putToPresignedUrl(
  url: string,
  file: Blob,
  headers: Record<string, string>,
  onProgress: (loaded: number, total: number) => void,
  signal?: AbortSignal,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', url)
    for (const [k, v] of Object.entries(headers)) xhr.setRequestHeader(k, v)
    xhr.upload.onprogress = (e) => onProgress(e.loaded, e.lengthComputable ? e.total : file.size)
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(file.size, file.size)
        resolve()
      } else if (xhr.status === 403) {
        reject(new UploadError(403, '업로드 링크가 만료됐거나 파일이 바뀌었습니다. 다시 올려 주세요.'))
      } else {
        reject(new UploadError(xhr.status, `영상 업로드에 실패했습니다 (HTTP ${xhr.status}). 다시 시도하세요.`))
      }
    }
    xhr.onerror = () => reject(new UploadError(0, '업로드 중 연결이 끊겼습니다. 네트워크를 확인하고 다시 시도하세요.'))
    xhr.onabort = () => reject(new UploadError(-1, '업로드를 취소했습니다.'))
    signal?.addEventListener('abort', () => xhr.abort())
    xhr.send(file)
  })
}
