import { Link } from 'react-router'

export function NotFound() {
  return (
    <main className="page">
      <h1 className="page-title">No page here</h1>
      <p>
        <Link to="/">Check a building</Link>.
      </p>
    </main>
  )
}
