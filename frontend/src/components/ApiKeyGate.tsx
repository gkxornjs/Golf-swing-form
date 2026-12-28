import { useState, type FormEvent } from 'react'
import { useSettings } from '../stores/settings'

/** F-1: the key is entered once and kept in this browser (localStorage). Never bundled. */
export function ApiKeyGate({ compact = false }: { compact?: boolean }) {
  const { keyRejected, setApiKey } = useSettings()
  const [value, setValue] = useState('')

  function submit(e: FormEvent) {
    e.preventDefault()
    if (value.trim()) setApiKey(value)
  }

  return (
    <section className={compact ? 'keygate keygate-compact' : 'keygate'} aria-labelledby="keygate-title">
      <h1 id="keygate-title" className="page-title">
        {keyRejected ? 'API 키를 다시 입력하세요' : 'API 키를 입력하세요'}
      </h1>
      <p className="lede">
        {keyRejected
          ? '서버가 저장된 키를 받지 않았습니다. 키가 바뀌었는지 확인하세요.'
          : '이 앱은 한 사람만 쓰도록 잠겨 있습니다. 서버에 설정한 키를 한 번 입력하면 이 브라우저에 저장됩니다.'}
      </p>
      <form onSubmit={submit} className="keygate-form">
        <label htmlFor="api-key" className="field-label">
          API 키
        </label>
        <input
          id="api-key"
          type="password"
          autoComplete="current-password"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className="input"
          aria-invalid={keyRejected || undefined}
          aria-describedby="api-key-hint"
        />
        <p id="api-key-hint" className="hint">
          키는 이 기기의 브라우저 저장소에만 남습니다. 공용 기기에서는 쓰지 마세요.
        </p>
        <button type="submit" className="btn btn-primary" disabled={!value.trim()}>
          키 저장
        </button>
      </form>
    </section>
  )
}
