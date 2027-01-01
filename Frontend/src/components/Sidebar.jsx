import {
  CalendarDays,
  ChartNoAxesCombined,
  CreditCard,
  MessageCircle,
  PackagePlus,
  Settings,
  UsersRound,
} from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'

const links = [
  { to: '/app', label: 'Overview', icon: ChartNoAxesCombined, end: true },
  { to: '/app/appointments', label: 'Appointments', icon: CalendarDays },
  { to: '/app/customers', label: 'Customers', icon: UsersRound },
  { to: '/app/conversations', label: 'Conversations', icon: MessageCircle },
  { to: '/app/subscription', label: 'Subscription', icon: CreditCard },
  { to: '/app/add-ons', label: 'Add-ons', icon: PackagePlus },
  { to: '/app/settings', label: 'Business & AI', icon: Settings },
]

export default function Sidebar({ open, onNavigate }) {
  const { user } = useAuth()

  return (
    <>
      {open && <button className="sidebar-backdrop" aria-label="Close menu" onClick={onNavigate} />}
      <aside className={`sidebar ${open ? 'sidebar-open' : ''}`}>
        <NavLink to="/app" className="brand" onClick={onNavigate}>
          <span className="brand-mark">r</span>
          <span>reception<span className="brand-light">ai</span></span>
        </NavLink>

        <div className="workspace-label">WORKSPACE</div>
        <nav className="side-nav" aria-label="Dashboard">
          {links.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              onClick={onNavigate}
              className={({ isActive }) => `side-link ${isActive ? 'side-link-active' : ''}`}
            >
              <Icon size={18} strokeWidth={1.8} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="help-card">
            <div className="help-dot"><MessageCircle size={16} /></div>
            <strong>Need a hand?</strong>
            <p>Your receptionist is ready when you are.</p>
            <NavLink to={`/demo/${user?.business_id}`} onClick={onNavigate}>Preview your website chat <span aria-hidden="true">↗</span></NavLink>
          </div>
          <div className="sidebar-foot">ReceptionAI <span>·</span> early access</div>
        </div>
      </aside>
    </>
  )
}
