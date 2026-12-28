import { Link } from 'react-router-dom'

export function NotFoundPage() {
  return (
    <div className="page">
      <h1 className="page-title">없는 화면입니다</h1>
      <p className="lede">주소가 바뀌었거나 지워진 분석일 수 있습니다.</p>
      <Link to="/analyses" className="btn btn-primary">내 분석으로</Link>
    </div>
  )
}
