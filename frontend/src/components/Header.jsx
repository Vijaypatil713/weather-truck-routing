import { NavLink } from 'react-router-dom'
import { Truck } from 'lucide-react'

const STATUS = {
  checking: { text: 'Checking services…', className: 'status-checking' },
  ok: { text: 'API & weather online', className: 'status-ok' },
  degraded: { text: 'Service degraded', className: 'status-degraded' },
  offline: { text: 'Backend offline', className: 'status-offline' },
}

export default function Header({ health }) {
  const status = STATUS[health.state] ?? STATUS.checking
  const detail = [
    health.routing === 'missing_api_key' ? 'Routing API key missing on the server.' : null,
    health.weather && health.weather !== 'ok' ? `Weather service: ${health.weather}.` : null,
  ].filter(Boolean).join(' ')

  return (
    <header className="app-header">
      <div className="header-inner">
        <NavLink to="/" className="brand">
          <span className="brand-logo"><Truck size={20} /></span>
          <span className="brand-text">Weather-Aware Truck Routing</span>
        </NavLink>
        <nav className="nav" aria-label="Main">
          <NavLink to="/" end className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>Dashboard</NavLink>
          <NavLink to="/about" className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>About</NavLink>
        </nav>
        <div className={`status-pill ${status.className}`} title={detail || status.text} role="status">
          <span className="status-dot" />
          <span className="status-text">{status.text}</span>
        </div>
      </div>
    </header>
  )
}
