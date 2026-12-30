import { useEffect, useState } from 'react'
import { ArrowRight, CalendarDays, MessageCircle, Sparkles, UsersRound } from 'lucide-react'
import { Link } from 'react-router-dom'
import AppointmentTable from '../components/AppointmentTable'
import StatsCard from '../components/StatsCard'
import api, { getErrorMessage } from '../services/api'

const weekdays = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

function dateInTimezone(timezone) {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: timezone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date())
  const value = Object.fromEntries(parts.map(({ type, value: part }) => [type, part]))
  return `${value.year}-${value.month}-${value.day}`
}

function addDays(date, amount) {
  const result = new Date(`${date}T12:00:00Z`)
  result.setUTCDate(result.getUTCDate() + amount)
  return result.toISOString().slice(0, 10)
}

function dateAt(value, timezone) {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: timezone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date(value))
  const date = Object.fromEntries(parts.map(({ type, value: part }) => [type, part]))
  return `${date.year}-${date.month}-${date.day}`
}

export default function Dashboard() {
  const [overview, setOverview] = useState(null)
  const [websiteSettings, setWebsiteSettings] = useState(null)
  const [week, setWeek] = useState([])
  const [timezone, setTimezone] = useState('UTC')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    async function load() {
      try {
        const [summary, settings] = await Promise.all([
          api.get('/admin/overview'),
          api.get('/admin/settings'),
        ])
        const zone = settings.data.timezone || 'UTC'
        const start = dateInTimezone(zone)
        const end = addDays(start, 6)
        const { data: appointments } = await api.get('/admin/appointments', {
          params: { start_date: start, end_date: end, limit: 500 },
        })
        setOverview(summary.data)
        setWebsiteSettings(settings.data)
        setTimezone(zone)
        setWeek(appointments.filter((item) => item.status === 'confirmed'))
      } catch (requestError) {
        setError(getErrorMessage(requestError))
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [])

  const days = Array.from({ length: 7 }, (_, index) => {
    const date = addDays(dateInTimezone(timezone), index)
    const count = week.filter((item) => dateAt(item.start_time, timezone) === date).length
    const label = weekdays[new Date(`${date}T12:00:00`).getDay()]
    return { date, label, count }
  })
  const maxCount = Math.max(1, ...days.map((day) => day.count))
  const websiteUrl = websiteSettings?.has_website && websiteSettings.website_url
    ? websiteSettings.website_url
    : websiteSettings?.has_website === false && websiteSettings.customer_page_enabled
      ? `/b/${websiteSettings.slug}`
      : null

  function openWebsitePrompt() {
    window.alert('Please opt for website services in Business & AI settings before opening your business website.')
  }

  if (loading) return <div className="page-loading">Preparing your overview…</div>
  if (error) return <div className="page-alert" role="alert">{error}</div>

  return (
    <div className="page-stack">
      <section className="welcome-banner">
        <div>
          <span className="welcome-kicker"><Sparkles size={14} /> YOUR BUSINESS AT A GLANCE</span>
          <h2>A little more room to focus.</h2>
          <p>Your receptionist is keeping an eye on the details. Here’s the latest.</p>
        </div>
        <div className="welcome-actions">
          {websiteUrl ? (
            <a className="button button-light" href={websiteUrl} target="_blank" rel="noopener noreferrer">
              Open business website <ArrowRight size={16} />
            </a>
          ) : (
            <button className="button button-light" type="button" onClick={openWebsitePrompt}>
              Open business website <ArrowRight size={16} />
            </button>
          )}
          <Link className="button button-light" to="/app/appointments">View appointments <ArrowRight size={16} /></Link>
        </div>
        <div className="welcome-orbit orbit-one" />
        <div className="welcome-orbit orbit-two" />
      </section>

      <section className="stats-grid" aria-label="Business overview">
        <StatsCard label="Today’s appointments" value={overview?.appointments_today} note="Confirmed for today" icon={CalendarDays} tone="peach" />
        <StatsCard label="Upcoming bookings" value={overview?.upcoming_appointments} note="All future appointments" icon={CalendarDays} tone="sage" />
        <StatsCard label="Customers" value={overview?.customers_total} note="People in your directory" icon={UsersRound} tone="lavender" />
        <StatsCard label="Needs your attention" value={overview?.human_takeovers} note={`${overview?.open_conversations || 0} open AI conversations`} icon={MessageCircle} tone="rose" />
      </section>

      <section className="dashboard-grid">
        <article className="panel weekly-panel">
          <div className="panel-heading">
            <div><h2>Bookings this week</h2><p>Confirmed visits over the next seven days</p></div>
            <span className="panel-chip">{week.length} total</span>
          </div>
          <div className="week-chart" role="img" aria-label="Confirmed appointments per day for the next seven days">
            {days.map((day) => (
              <div className="chart-column" key={day.date}>
                <span className="chart-count">{day.count || ''}</span>
                <div className="chart-track"><div className="chart-bar" style={{ height: `${Math.max(4, (day.count / maxCount) * 100)}%` }} /></div>
                <span className="chart-day">{day.label}</span>
              </div>
            ))}
          </div>
        </article>

        <article className="panel tip-panel">
          <span className="tip-icon"><Sparkles size={18} /></span>
          <span className="eyebrow">A GOOD NEXT STEP</span>
          <h2>Make your assistant sound like you.</h2>
          <p>Add your services, opening hours, and a few frequently asked questions. Your receptionist can use them to give customers helpful, accurate answers.</p>
          <Link to="/app/settings" className="text-link">Set up your assistant <ArrowRight size={15} /></Link>
        </article>
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div><h2>Coming up next</h2><p>Your next confirmed appointments</p></div>
          <Link to="/app/appointments" className="text-link">See all <ArrowRight size={15} /></Link>
        </div>
        <AppointmentTable appointments={overview?.next_appointments || []} timezone={timezone} compact />
      </section>
    </div>
  )
}
