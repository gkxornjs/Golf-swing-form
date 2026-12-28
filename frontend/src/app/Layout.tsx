import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { useSettings, type ThemePref } from '../stores/settings'
import { useApplyTheme } from './useTheme'
import { ApiKeyGate } from '../components/ApiKeyGate'
import { Icon } from '../components/Icon'

const NAV = [
  { to: '/', label: '새 분석', icon: 'camera', end: true },
  { to: '/analyses', label: '내 분석', icon: 'list', end: false },
  { to: '/trends', label: '추이', icon: 'trend', end: false },
  { to: '/metrics', label: '지표', icon: 'book', end: false },
] as const

const NEXT_THEME: Record<ThemePref, ThemePref> = { system: 'light', light: 'dark', dark: 'system' }
const THEME_LABEL: Record<ThemePref, string> = { system: '시스템 설정', light: '밝게', dark: '어둡게' }

export function Layout() {
  useApplyTheme()
  const { apiKey, theme, setTheme } = useSettings()
  const { pathname } = useLocation()
  const needsKey = !apiKey && pathname !== '/settings'

  return (
    <div className="shell">
      <a className="skip-link" href="#main">본문으로 건너뛰기</a>
      <header className="topbar">
        <NavLink to="/" className="brand" aria-label="스윙 노트 처음으로">
          <svg viewBox="0 0 24 24" aria-hidden="true" className="brand-mark">
            <path d="M7 21V3l11 4-11 4" />
            <circle cx="16" cy="19" r="2.4" />
          </svg>
          <span>스윙 노트</span>
        </NavLink>
        <nav className="nav-top" aria-label="주요 메뉴">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end}>
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="topbar-tools">
          <button
            type="button"
            className="icon-btn"
            onClick={() => setTheme(NEXT_THEME[theme])}
            aria-label={`화면 모드: ${THEME_LABEL[theme]}. 눌러서 ${THEME_LABEL[NEXT_THEME[theme]]}(으)로 바꾸기`}
            title={`화면 모드: ${THEME_LABEL[theme]}`}
          >
            <Icon name={theme === 'dark' ? 'moon' : theme === 'light' ? 'sun' : 'auto'} />
          </button>
          <NavLink to="/settings" className="icon-btn" aria-label="설정">
            <Icon name="key" />
          </NavLink>
        </div>
      </header>

      <main id="main" className="main">{needsKey ? <ApiKeyGate /> : <Outlet />}</main>

      <nav className="nav-bottom" aria-label="주요 메뉴">
        {NAV.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end}>
            <Icon name={n.icon} />
            <span>{n.label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  )
}
