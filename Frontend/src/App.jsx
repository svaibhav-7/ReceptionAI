import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './auth/useAuth'
import DashboardLayout from './components/DashboardLayout'
import Appointments from './pages/Appointments'
import Conversations from './pages/Conversations'
import Customers from './pages/Customers'
import Dashboard from './pages/Dashboard'
import DemoClinic from './pages/DemoClinic'
import Login from './pages/Login'
import Settings from './pages/Settings'

function PrivateWorkspace() {
  const { user, ready } = useAuth()
  if (!ready) return <div className="full-screen-loading">Loading your workspace…</div>
  if (!user) return <Navigate to="/login" replace />
  return <DashboardLayout />
}

function HomeRedirect() {
  const { user, ready } = useAuth()
  if (!ready) return <div className="full-screen-loading">Loading your workspace…</div>
  return <Navigate to={user ? '/app' : '/login'} replace />
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<HomeRedirect />} />
      <Route path="/login" element={<Login />} />
      <Route path="/demo" element={<DemoClinic />} />
      <Route path="/demo/:businessId" element={<DemoClinic />} />
      <Route path="/app" element={<PrivateWorkspace />}>
        <Route index element={<Dashboard />} />
        <Route path="appointments" element={<Appointments />} />
        <Route path="customers" element={<Customers />} />
        <Route path="conversations" element={<Conversations />} />
        <Route path="settings" element={<Settings />} />
      </Route>
      <Route path="*" element={<HomeRedirect />} />
    </Routes>
  )
}
