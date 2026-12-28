/// <reference types="vitest/config" />
import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'node:path'
import { rm } from 'node:fs/promises'

// Modes
//  - mock (npm run dev): MSW serves the API from contract examples. No backend needed.
//  - api  (npm run dev:api): /api is proxied to a running backend (VITE_API_PROXY_TARGET, default http://localhost:8080).
//  - production (npm run build): same-origin /api/v1 behind CloudFront. Mocks are excluded from the bundle.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const proxyTarget = env.VITE_API_PROXY_TARGET || 'http://localhost:8080'
  return {
    plugins: [
      react(),
      {
        // public/ also holds mock-only assets (MSW worker, synthetic swing video); keep them out of real builds
        name: 'strip-mock-assets',
        apply: 'build',
        async closeBundle() {
          if (mode === 'mock') return
          await rm(path.resolve(__dirname, 'dist/mockServiceWorker.js'), { force: true })
          await rm(path.resolve(__dirname, 'dist/mock'), { recursive: true, force: true })
        },
      },
    ],
    server: {
      port: 5173,
      // contracts/ (examples, catalog) are read by the mock layer
      fs: { allow: [path.resolve(__dirname, '..')] },
      proxy: mode === 'api' ? { '/api': { target: proxyTarget, changeOrigin: true } } : undefined,
    },
    build: { outDir: 'dist', sourcemap: true, chunkSizeWarningLimit: 900 },
    test: {
      globals: true,
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
      css: false,
      include: ['src/**/*.test.{ts,tsx}'],
    },
  }
})
