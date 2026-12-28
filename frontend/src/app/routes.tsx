/* eslint-disable react-refresh/only-export-components -- route table, not a component module */
import { lazy, Suspense, type ReactNode } from 'react'
import { QueryClient } from '@tanstack/react-query'
import type { RouteObject } from 'react-router-dom'
import { Layout } from './Layout'
import { UploadPage } from '../pages/UploadPage'
import { Loading } from '../components/States'
import { ApiError } from '../api/client'

// heavier screens (charts, video) are split out of the first load
const AnalysisPage = lazy(() => import('../pages/AnalysisPage').then((m) => ({ default: m.AnalysisPage })))
const AnalysesListPage = lazy(() => import('../pages/AnalysesListPage').then((m) => ({ default: m.AnalysesListPage })))
const TrendsPage = lazy(() => import('../pages/TrendsPage').then((m) => ({ default: m.TrendsPage })))
const MetricsPage = lazy(() => import('../pages/MetricsPage').then((m) => ({ default: m.MetricsPage })))
const SettingsPage = lazy(() => import('../pages/SettingsPage').then((m) => ({ default: m.SettingsPage })))
const NotFoundPage = lazy(() => import('../pages/NotFoundPage').then((m) => ({ default: m.NotFoundPage })))

const s = (node: ReactNode) => <Suspense fallback={<Loading />}>{node}</Suspense>

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (count, err) => {
          // contract errors (4xx) are final; retry network / 5xx twice
          if (err instanceof ApiError && err.status >= 400 && err.status < 500) return false
          return count < 2
        },
        refetchOnWindowFocus: false,
      },
    },
  })
}

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { path: '/', element: <UploadPage /> },
      { path: '/analyses', element: s(<AnalysesListPage />) },
      { path: '/analyses/:analysisId', element: s(<AnalysisPage />) },
      { path: '/trends', element: s(<TrendsPage />) },
      { path: '/metrics', element: s(<MetricsPage />) },
      { path: '/settings', element: s(<SettingsPage />) },
      { path: '*', element: s(<NotFoundPage />) },
    ],
  },
]
