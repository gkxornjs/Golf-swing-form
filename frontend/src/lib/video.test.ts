import { describe, expect, it } from 'vitest'
import { checkVideoFile, resolveContentType, MAX_VIDEO_BYTES } from './video'

function fakeFile(name: string, type: string, size: number): File {
  const f = new File(['x'], name, { type })
  Object.defineProperty(f, 'size', { value: size })
  return f
}
const reader = (d: number | null) => async () => d

describe('pre-upload video checks (decision 003 D3)', () => {
  it('accepts a short mp4', async () => {
    const r = await checkVideoFile(fakeFile('a.mp4', 'video/mp4', 10_000_000), reader(6.2))
    expect(r.issues).toEqual([])
    expect(r.contentType).toBe('video/mp4')
    expect(r.durationSec).toBe(6.2)
  })

  it('rejects videos longer than 15 seconds', async () => {
    const r = await checkVideoFile(fakeFile('a.mov', 'video/quicktime', 1000), reader(21.4))
    expect(r.issues.map((i) => i.kind)).toEqual(['DURATION'])
    expect(r.issues[0].message).toContain('21.4초')
  })

  it('allows exactly 15 seconds', async () => {
    const r = await checkVideoFile(fakeFile('a.mp4', 'video/mp4', 1000), reader(15))
    expect(r.issues).toEqual([])
  })

  it('rejects files over 200 MiB and other formats', async () => {
    const big = await checkVideoFile(fakeFile('a.mp4', 'video/mp4', MAX_VIDEO_BYTES + 1), reader(5))
    expect(big.issues.map((i) => i.kind)).toContain('SIZE')
    const webm = await checkVideoFile(fakeFile('a.webm', 'video/webm', 1000), reader(5))
    expect(webm.issues.map((i) => i.kind)).toEqual(['TYPE'])
    expect(webm.durationSec).toBeNull()
  })

  it('does not block when the browser cannot read the duration, but flags it', async () => {
    const r = await checkVideoFile(fakeFile('a.mov', 'video/quicktime', 1000), reader(null))
    expect(r.issues).toEqual([])
    expect(r.durationUnknown).toBe(true)
  })

  it('infers the signed Content-Type from the extension when File.type is empty', () => {
    expect(resolveContentType({ name: 'IMG_0001.MOV', type: '' })).toBe('video/quicktime')
    expect(resolveContentType({ name: 'clip.mp4', type: '' })).toBe('video/mp4')
    expect(resolveContentType({ name: 'clip.avi', type: '' })).toBeNull()
  })
})
