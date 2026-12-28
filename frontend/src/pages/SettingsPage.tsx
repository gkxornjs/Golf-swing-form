import { useQueryClient } from '@tanstack/react-query'
import { useSettings, type ThemePref } from '../stores/settings'
import { ApiKeyGate } from '../components/ApiKeyGate'
import { Segmented } from '../components/FilterBar'

export function SettingsPage() {
  const { apiKey, clearApiKey, theme, setTheme } = useSettings()
  const qc = useQueryClient()
  const mock = import.meta.env.MODE === 'mock'
  return (
    <div className="page page-settings">
      <header className="page-head">
        <h1 className="page-title">설정</h1>
      </header>
      <section className="metrics-block">
        <h2 className="section-title">API 키</h2>
        {apiKey ? (
          <>
            <p>이 브라우저에 키가 저장되어 있습니다 (끝 네 자리 <span className="num">{apiKey.slice(-4)}</span>).</p>
            <button type="button" className="btn btn-quiet" onClick={() => { clearApiKey(); qc.clear() }}>
              키 지우기
            </button>
          </>
        ) : (
          <ApiKeyGate compact />
        )}
      </section>
      <section className="metrics-block">
        <h2 className="section-title">화면</h2>
        <Segmented<ThemePref>
          label="화면 모드"
          value={theme}
          options={[
            { value: 'system', label: '시스템' },
            { value: 'light', label: '밝게' },
            { value: 'dark', label: '어둡게' },
          ]}
          onChange={setTheme}
        />
      </section>
      {mock && (
        <section className="metrics-block">
          <h2 className="section-title">목업 모드</h2>
          <p className="hint">
            백엔드 없이 계약 예시로 돌아가는 모드입니다. 파일 이름에 long(실패), retry(재시도 가능한 실패), late(실패 뒤 완료)를 넣으면 그 상황을 볼 수 있습니다.
          </p>
          <button
            type="button"
            className="btn btn-quiet"
            onClick={async () => {
              const { db } = await import('../mocks/db')
              db.reset()
              qc.clear()
            }}
          >
            목업 데이터 처음으로
          </button>
        </section>
      )}
    </div>
  )
}
