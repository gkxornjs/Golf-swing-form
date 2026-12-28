import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { ScoreCard } from './ScoreCard'
import { resultExample, catalog } from '../../mocks/contractExamples'
import type { DiagnosisSummary } from '../../api/types'

const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v))

describe('ScoreCard — overall → phase scores (decision 005)', () => {
  it('shows the overall score with the rule-based explanation and per-phase cells', () => {
    render(<ScoreCard summary={resultExample.summary} catalog={catalog} selected={null} onSelect={() => {}} />)
    expect(screen.getByRole('img', { name: '종합 89점' })).toBeInTheDocument()
    expect(screen.getByText(/규칙 기반 점수/)).toBeInTheDocument()
    const grid = screen.getByRole('group', { name: /스윙 구간별 점수/ })
    const cells = within(grid).getAllByRole('button')
    expect(cells).toHaveLength(7)
    expect(within(grid).getByRole('img', { name: '임팩트 70점' })).toHaveClass('smark-CAUTION')
    expect(within(grid).getByRole('img', { name: '어드레스 100점' })).toHaveClass('smark-GOOD')
    // phases without rules are "측정 불가", never 0
    expect(within(grid).getByRole('img', { name: '테이크어웨이 측정 불가' })).toHaveClass('smark-NONE')
  })

  it('shows the reason instead of a number when overallScore is null', () => {
    const s = clone(resultExample.summary) as DiagnosisSummary
    s.overallScore = null
    s.overallUnavailableReason = 'TOO_FEW_SCORED_RULES'
    s.overallUnavailableMessage = catalog.scoring.overallUnavailableReasons.TOO_FEW_SCORED_RULES
    render(<ScoreCard summary={s} catalog={catalog} selected={null} onSelect={() => {}} />)
    expect(screen.getByRole('img', { name: '종합 점수 없음' })).toBeInTheDocument()
    expect(screen.getByText(/4개 미만이라 종합 점수를 계산하지 않았습니다/)).toBeInTheDocument()
  })

  it('takes verdict wording from the catalog, not hard-coded text', () => {
    const c = clone(catalog)
    c.verdictLabels.CAUTION = '살펴볼 점'
    render(<ScoreCard summary={resultExample.summary} catalog={c} selected={null} onSelect={() => {}} />)
    expect(screen.getAllByText(/살펴볼 점/).length).toBeGreaterThan(0)
  })

  it('reports the selected phase', async () => {
    const onSelect = vi.fn()
    render(<ScoreCard summary={resultExample.summary} catalog={catalog} selected="IMPACT" onSelect={onSelect} />)
    expect(screen.getByRole('button', { name: /임팩트/, pressed: true })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /백스윙 탑/ }))
    expect(onSelect).toHaveBeenCalledWith('TOP')
  })
})
