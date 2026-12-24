import { useCallback, useEffect, useState } from 'react'
import { CalendarDays, Filter, List, RotateCw } from 'lucide-react'
import AppointmentTable from '../components/AppointmentTable'
import { addCalendarDays, dateKeyAt } from '../utils/dateTime'
import api, { getErrorMessage } from '../services/api'

export default function Appointments() {
  const [appointments, setAppointments] = useState([])
  const [timezone, setTimezone] = useState('UTC')
  const [status, setStatus] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [viewMode, setViewMode] = useState('list')
  const [today, setToday] = useState(() => new Date().toISOString().slice(0, 10))
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const load = useCallback(async () => {
    try {
      const [result, settings] = await Promise.all([
        api.get('/admin/appointments', {
          params: {
            ...(status ? { status } : {}),
            ...(startDate ? { start_date: startDate } : {}),
            ...(endDate ? { end_date: endDate } : {}),
            limit: 500,
          },
        }),
        api.get('/admin/settings'),
      ])
      setAppointments(result.data)
      const zone = settings.data.timezone || 'UTC'
      setTimezone(zone)
      setToday(dateKeyAt(new Date().toISOString(), zone))
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setLoading(false)
    }
  }, [status, startDate, endDate])

  // Loading state is updated asynchronously after the API request completes.
  // oxlint-disable-next-line react/set-state-in-effect
  useEffect(() => { load() }, [load])

  function refresh() {
    setError('')
    setLoading(true)
    load()
  }

  async function cancel(appointment) {
    if (!window.confirm(`Cancel ${appointment.customer_name}’s ${appointment.service_name} appointment?`)) return
    setError('')
    setNotice('')
    try {
      await api.patch(`/admin/appointments/${appointment.id}`, { status: 'cancelled' })
      setNotice('Appointment cancelled.')
      await load()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  const weekStart = startDate || today
  const weekDays = Array.from({ length: 7 }, (_, index) => addCalendarDays(weekStart, index))

  return (
    <div className="page-stack">
      <div className="page-toolbar">
        <div className="toolbar-copy"><span className="toolbar-icon"><CalendarDays size={18} /></span><span><strong>All appointments</strong><small>Review or cancel bookings for your business.</small></span></div>
        <button className="button button-secondary" onClick={refresh} disabled={loading}><RotateCw size={15} /> Refresh</button>
      </div>

      <section className="panel filter-panel">
        <div className="filter-title"><Filter size={16} /><strong>Filter bookings</strong></div>
        <div className="filters">
          <label>Status<select value={status} onChange={(event) => setStatus(event.target.value)}><option value="">All statuses</option><option value="confirmed">Confirmed</option><option value="cancelled">Cancelled</option></select></label>
          <label>From<input type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} /></label>
          <label>Through<input type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)} /></label>
          <button className="button button-primary filter-apply" onClick={refresh}>Apply filters</button>
        </div>
      </section>

      {error && <div className="page-alert" role="alert">{error}</div>}
      {notice && <div className="success-alert" role="status">{notice}</div>}
      <section className="panel">
        <div className="panel-heading">
          <div><h2>Booking list</h2><p>{appointments.length} appointment{appointments.length === 1 ? '' : 's'} found</p></div>
          <div className="appointment-view-controls">
            <span className="panel-chip">{status || 'All bookings'}</span>
            <div className="view-toggle" role="group" aria-label="Appointment view">
              <button className={viewMode === 'list' ? 'view-toggle-active' : ''} onClick={() => setViewMode('list')} aria-pressed={viewMode === 'list'}><List size={14} />List</button>
              <button className={viewMode === 'week' ? 'view-toggle-active' : ''} onClick={() => setViewMode('week')} aria-pressed={viewMode === 'week'}><CalendarDays size={14} />Week</button>
            </div>
          </div>
        </div>
        {loading ? <div className="page-loading">Loading appointments…</div> : (
          viewMode === 'list' ? (
            <AppointmentTable appointments={appointments} timezone={timezone} onCancel={cancel} />
          ) : (
            <div className="week-calendar-scroll">
              <div className="week-calendar">
                {weekDays.map((date) => {
                  const dayAppointments = appointments.filter((appointment) => dateKeyAt(appointment.start_time, timezone) === date)
                  return (
                    <section className="calendar-day" key={date}>
                      <div className="calendar-day-heading">
                        <strong>{new Intl.DateTimeFormat(undefined, { weekday: 'short', timeZone: 'UTC' }).format(new Date(`${date}T12:00:00Z`))}</strong>
                        <span>{new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' }).format(new Date(`${date}T12:00:00Z`))}</span>
                      </div>
                      {dayAppointments.length ? dayAppointments.map((appointment) => (
                        <article className="calendar-appointment" key={appointment.id}>
                          <span>{new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit', timeZone: timezone }).format(new Date(appointment.start_time))}</span>
                          <strong>{appointment.customer_name}</strong>
                          <small>{appointment.service_name}</small>
                          <span className={`status-pill status-${appointment.status}`}>{appointment.status}</span>
                          {appointment.status === 'confirmed' && <button className="subtle-cancel" onClick={() => cancel(appointment)}>Cancel</button>}
                        </article>
                      )) : <p className="calendar-empty">No bookings</p>}
                    </section>
                  )
                })}
              </div>
            </div>
          )
        )}
      </section>
    </div>
  )
}
