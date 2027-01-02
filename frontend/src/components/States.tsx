import type { ReactNode } from 'react'
import { ApiError } from '../api/client'
import { Icon } from './Icon'

export function Loading({ label = '불러오는 중' }: { label?: string }) {
  return (
    <div className="loading" role="status" aria-live="polite">
      <span className="loading-ball" aria-hidden="true" />
      <span>{label}</span>
    </div>
  )
}

export function ErrorState({ error, onRetry, title }: { error: unknown; onRetry?: () => void; title?: string }) {
  const message = error instanceof ApiError ? error.userMessage : '알 수 없는 오류가 발생했습니다.'
  const code = error instanceof ApiError ? error.code : undefined
  return (
    <div className="error-state" role="alert">
      <Icon name="alert" />
      <div>
        <p className="error-title">{title ?? '불러오지 못했습니다'}</p>
        <p>{message}</p>
        {code && <p className="error-code">오류 코드 {code}</p>}
        {onRetry && (
          <button type="button" className="btn btn-quiet" onClick={onRetry}>
            <Icon name="refresh" size={16} /> 다시 시도
          </button>
        )}
      </div>
    </div>
  )
}

export function Notice({ children, tone = 'plain', title }: { children: ReactNode; tone?: 'plain' | 'warn'; title?: string }) {
  return (
    <aside className={`notice notice-${tone}`}>
      <Icon name={tone === 'warn' ? 'alert' : 'info'} size={18} />
      <div>
        {title && <p className="notice-title">{title}</p>}
        {children}
      </div>
    </aside>
  )
}
