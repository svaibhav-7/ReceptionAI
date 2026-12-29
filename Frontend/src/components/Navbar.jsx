import { ExternalLink, LogOut, Menu } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import ThemeToggle from './ThemeToggle'

const titles = {
  '/app': ['Good to see you', 'Here’s what’s happening with your business today.'],
  '/app/appointments': ['Appointments', 'Keep track of upcoming visits and booking status.'],
  '/app/customers': ['Customers', 'Get to know the people who visit your business.'],
  '/app/conversations': ['Conversations', 'Follow up with customers and step in when needed.'],
  '/app/subscription': ['Subscription & billing', 'Manage your plan, payment checkout, and renewal status.'],
  '/app/settings': ['Business & AI settings', 'Shape how your AI receptionist represents your business.'],
}

export default function Navbar({ onMenu }) {
  const { user, logout } = useAuth()
  const location = useLocation()
  const [title, subtitle] = titles[location.pathname] || titles['/app']
  const initials = user?.full_name?.split(/\s+/).slice(0, 2).map((part) => part[0]).join('').toUpperCase() || 'U'

  return (
    <header className="topbar">
      <button className="icon-button mobile-menu" onClick={onMenu} aria-label="Open menu">
        <Menu size={20} />
      </button>
      <div className="page-heading">
        <h1>{title}{location.pathname === '/app' && user?.full_name ? `, ${user.full_name.split(' ')[0]}` : ''}</h1>
        <p>{subtitle}</p>
      </div>
      <div className="topbar-actions">
        <ThemeToggle />
        <Link className="icon-button preview-link" to={`/demo/${user?.business_id}`} aria-label="Preview your customer website" title="Preview your customer website"><ExternalLink size={17} /></Link>
        <Link className="icon-button" to="/login" onClick={logout} aria-label="Sign out" title="Sign out"><LogOut size={17} /></Link>
        <div className="topbar-divider" />
        <div className="user-chip">
          <span className="avatar">{initials}</span>
          <span className="user-details"><strong>{user?.full_name}</strong><small>{user?.business_name}</small></span>
        </div>
      </div>
    </header>
  )
}
