// Renders public/mock/swing.webm from the synthetic pose (src/mocks/synthPose.ts) so the mock
// overlay lines up with a "golfer" in the video. Needs ffmpeg. Output is committed (small, VP9).
// Usage: npm run mock:video
import { spawn } from 'node:child_process'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { poseAt, BASE_KEYS, FRAME_COUNT, FPS, WIDTH, HEIGHT } from '../src/mocks/synthPose.ts'

const out = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../public/mock/swing.webm')
await mkdir(path.dirname(out), { recursive: true })

const W = WIDTH, H = HEIGHT
const bg = Buffer.alloc(W * H * 3)
for (let y = 0; y < H; y++) {
  for (let x = 0; x < W; x++) {
    const i = (y * W + x) * 3
    let c
    if (y < H * 0.62) {
      const t = y / (H * 0.62) // sky → distant tree line
      c = [196 - 40 * t, 214 - 30 * t, 222 - 50 * t]
      if (y > H * 0.55) c = [92, 122, 96]
    } else {
      const t = (y - H * 0.62) / (H * 0.38) // turf
      const stripe = Math.floor((x + y * 0.6) / 40) % 2 ? 6 : -6
      c = [70 + 20 * t + stripe, 120 + 25 * t + stripe, 78 + 10 * t]
    }
    if (y > H * 0.84 && y < H * 0.9 && x > W * 0.3 && x < W * 0.7) c = [58, 92, 66] // mat
    bg[i] = c[0]; bg[i + 1] = c[1]; bg[i + 2] = c[2]
  }
}

function segment(buf, a, b, r, col) {
  const ax = a[0] * W, ay = a[1] * H, bx = b[0] * W, by = b[1] * H
  const minX = Math.max(0, Math.floor(Math.min(ax, bx) - r)), maxX = Math.min(W - 1, Math.ceil(Math.max(ax, bx) + r))
  const minY = Math.max(0, Math.floor(Math.min(ay, by) - r)), maxY = Math.min(H - 1, Math.ceil(Math.max(ay, by) + r))
  const dx = bx - ax, dy = by - ay, l2 = dx * dx + dy * dy || 1
  for (let y = minY; y <= maxY; y++) for (let x = minX; x <= maxX; x++) {
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / l2))
    const d = Math.hypot(x - (ax + t * dx), y - (ay + t * dy))
    if (d <= r) { const i = (y * W + x) * 3; buf[i] = col[0]; buf[i + 1] = col[1]; buf[i + 2] = col[2] }
  }
}

const SHIRT = [44, 62, 92], PANTS = [70, 70, 76], SKIN = [214, 170, 140], CLUB = [30, 30, 30]
const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', `${W}x${H}`, '-r', String(FPS), '-i', '-',
  '-c:v', 'libvpx-vp9', '-b:v', '0', '-crf', '42', '-row-mt', '1', '-deadline', 'good', '-cpu-used', '4', '-pix_fmt', 'yuv420p', out], { stdio: ['pipe', 'inherit', 'inherit'] })

for (let f = 0; f < FRAME_COUNT; f++) {
  const p = poseAt(BASE_KEYS, f)
  const buf = Buffer.from(bg)
  const [nose, lSh, rSh, lEl, rEl, lWr, rWr, lHip, rHip, lKn, rKn, lAnk, rAnk] = p
  const hipMid = [(lHip[0] + rHip[0]) / 2, (lHip[1] + rHip[1]) / 2]
  const shMid = [(lSh[0] + rSh[0]) / 2, (lSh[1] + rSh[1]) / 2]
  segment(buf, lHip, lKn, 11, PANTS); segment(buf, lKn, lAnk, 10, PANTS)
  segment(buf, rHip, rKn, 11, PANTS); segment(buf, rKn, rAnk, 10, PANTS)
  segment(buf, shMid, hipMid, 26, SHIRT); segment(buf, lSh, rSh, 12, SHIRT); segment(buf, lHip, rHip, 13, PANTS)
  // club: from hands, continuing the forearm direction
  const hx = (lWr[0] + rWr[0]) / 2, hy = (lWr[1] + rWr[1]) / 2
  const vx = hx - shMid[0], vy = hy - shMid[1], vl = Math.hypot(vx, vy) || 1
  segment(buf, [hx, hy], [hx + (vx / vl) * 0.3, hy + (vy / vl) * 0.3 * (W / H) * 1.6], 2, CLUB)
  segment(buf, lSh, lEl, 8, SHIRT); segment(buf, lEl, lWr, 7, SKIN)
  segment(buf, rSh, rEl, 8, SHIRT); segment(buf, rEl, rWr, 7, SKIN)
  segment(buf, [nose[0], nose[1] + 0.035], shMid, 7, SKIN)
  segment(buf, nose, nose, 21, SKIN)
  if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r))
}
ff.stdin.end()
await new Promise((r) => ff.on('close', r))
console.log('wrote', path.relative(process.cwd(), out))
