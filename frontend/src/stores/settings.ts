import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export type ThemePref = 'system' | 'light' | 'dark'

interface SettingsState {
  apiKey: string | null
  /** true when the server rejected the stored key (401) */
  keyRejected: boolean
  theme: ThemePref
  setApiKey: (key: string) => void
  clearApiKey: () => void
  invalidateApiKey: () => void
  setTheme: (t: ThemePref) => void
}

/**
 * The API key is never bundled into the production build (it would be public).
 * - mock mode: a dummy key so the app runs without any setup
 * - dev:api: VITE_API_KEY from .env.local as a convenience (dev server only)
 * - production: entered once by the user and kept in localStorage (single-user app)
 */
function initialKey(): string | null {
  if (import.meta.env.MODE === 'mock') return 'mock-key'
  if (import.meta.env.DEV && import.meta.env.VITE_API_KEY) return import.meta.env.VITE_API_KEY
  return null
}

export const useSettings = create<SettingsState>()(
  persist(
    (set) => ({
      apiKey: initialKey(),
      keyRejected: false,
      theme: 'system',
      setApiKey: (key) => set({ apiKey: key.trim(), keyRejected: false }),
      clearApiKey: () => set({ apiKey: null, keyRejected: false }),
      invalidateApiKey: () => set({ apiKey: null, keyRejected: true }),
      setTheme: (theme) => set({ theme }),
    }),
    {
      name: 'swing-note.settings',
      partialize: (s) => ({ apiKey: s.apiKey, theme: s.theme }),
      merge: (persisted, current) => {
        const p = (persisted ?? {}) as Partial<SettingsState>
        return { ...current, ...p, apiKey: p.apiKey ?? current.apiKey }
      },
    },
  ),
)
