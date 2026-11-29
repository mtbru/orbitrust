import { Link, Outlet } from 'react-router'
import { useApproach } from '../approach'
import { ApproachProvider } from './ApproachProvider'
import { MethodProvider } from './MethodProvider'

export function Layout() {
  return (
    <ApproachProvider>
      <Shell />
    </ApproachProvider>
  )
}

function Shell() {
  const { approach } = useApproach()
  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand">
          <img src="/logo/orbitrust-wordmark-light.svg" alt="OrbiTrust" className="brand__wordmark" />
        </Link>
      </header>
      {/* A new approach starts every page afresh: its own method texts, claims and records. */}
      <MethodProvider key={approach.id}>
        <Outlet />
      </MethodProvider>
    </div>
  )
}
