import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { renderRoute } from '../../test/render'

const EXAMPLE = '/analyses/7e1f2a3b-5c6d-4e7f-8a9b-0c1d2e3f4a5b'

describe('result screen', () => {
  it('opens on the top improvement phase with rule scores, deductions and verdict labels', async () => {
    renderRoute(EXAMPLE)
    expect(await screen.findByRole('img', { name: '종합 89점' })).toBeInTheDocument()
    const panel = await screen.findByRole('region', { name: '임팩트' })
    const rules = within(panel).getByRole('list', { name: /규칙별 점수와 감점/ })
    const first = within(rules).getAllByRole('button')[0]
    expect(first).toHaveTextContent('임팩트 상체 기울기(축 기울기)')
    expect(first).toHaveTextContent('개선 포인트')
    expect(first).toHaveTextContent('39점')
    expect(within(first).getByLabelText('구간 점수에서 30.5점 감점')).toBeInTheDocument()

    await userEvent.click(first)
    expect(within(panel).getAllByText('2.6°').length).toBeGreaterThan(0)
    expect(within(panel).getByRole('group', { name: /일반 범위 8°~20°/ })).toBeInTheDocument()
    expect(within(panel).getByText(/머리를 볼 뒤에 두고/)).toBeInTheDocument()
  })

  it('explains unmeasured phases instead of scoring them', async () => {
    renderRoute(EXAMPLE)
    await userEvent.click(await screen.findByRole('button', { name: /^다운스윙/ }))
    const panel = screen.getByRole('region', { name: '다운스윙' })
    expect(within(panel).getByText('측정 불가')).toBeInTheDocument()
    expect(within(panel).getByText(/샬로잉은 클럽 샤프트를 추적해야/)).toBeInTheDocument()
  })

  it('shows INFO rules as excluded from the score', async () => {
    renderRoute(EXAMPLE)
    await userEvent.click(await screen.findByRole('button', { name: /^백스윙 탑/ }))
    const panel = screen.getByRole('region', { name: '백스윙 탑' })
    const info = within(panel).getByRole('button', { name: /탑 리드 팔 각도/ })
    expect(info).toHaveTextContent('참고')
    expect(info).toHaveTextContent('점수 제외')
  })

  it('hides scores of legacy (0.3.x) results', async () => {
    renderRoute('/analyses/6d0e1f2a-4b5c-4d6e-9f8a-7b6c5d4e3f2a')
    expect(await screen.findByText('이전 방식으로 만든 결과입니다')).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: /종합/ })).not.toBeInTheDocument()
  })

  it('tells the user when the original video has been deleted', async () => {
    renderRoute('/analyses/2b7c8d9e-0f1a-4b2c-9d3e-4f5a6b7c8d9e')
    expect(await screen.findByText(/원본 영상은 업로드 30일 뒤 삭제되어/)).toBeInTheDocument()
  })
})
