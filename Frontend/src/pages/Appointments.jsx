import { useCallback, useEffect, useState } from 'react'
import { CalendarDays, Filter, List, Plus, RotateCw, X } from 'lucide-react'
import AppointmentTable from '../components/AppointmentTable'
import { addCalendarDays, dateKeyAt, formatTime } from '../utils/dateTime'
import api, { getErrorMessage } from '../services/api'

function BookingModal({
  mode,
  services,
  timezone,
  initialAppointment,
  today,
  onClose,
  onSaved,
}) {
  const activeServices = services.filter((s) => s.is_active)
  const [serviceId, setServiceId] = useState(() =>
    initialAppointment?.service_id
      ? String(initialAppointment.service_id)
      : String(activeServices[0]?.id || ''),
  )
  const [dateValue, setDateValue] = useState(() =>
    initialAppointment?.start_time
      ? dateKeyAt(initialAppointment.start_time, timezone)
      : today,
  )
  const [slots, setSlots] = useState([])
  const [selectedSlot, setSelectedSlot] = useState('')
  const [slotNotice, setSlotNotice] = useState('')
  const [loadingSlots, setLoadingSlots] = useState(false)
  const [customerName, setCustomerName] = useState(initialAppointment?.customer_name || '')
  const [customerPhone, setCustomerPhone] = useState(initialAppointment?.customer_phone || '')
  const [customerEmail, setCustomerEmail] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    async function loadSlots() {
      if (!serviceId || !dateValue) return
      setLoadingSlots(true)
      setSlotNotice('')
      try {
        const { data } = await api.get('/admin/appointments/availability', {
          params: {
            service_id: Number(serviceId),
            requested_date: dateValue,
            ...(mode === 'reschedule' && initialAppointment?.id
              ? { exclude_appointment_id: initialAppointment.id }
              : {}),
          },
        })
        if (!active) return
        setSlots(data.slots || [])
        setSelectedSlot((data.slots && data.slots[0]) || '')
        if (!data.configured) {
          setSlotNotice('Configure opening hours in Business & AI settings first.')
        } else if (data.closed) {
          setSlotNotice('Business is closed on this date.')
        } else if (!data.slots?.length) {
          setSlotNotice('No open slots left on this date.')
        }
      } catch (requestError) {
        if (active) setError(getErrorMessage(requestError))
      } finally {
        if (active) setLoadingSlots(false)
      }
    }
    loadSlots()
    return () => { active = false }
  }, [serviceId, dateValue, mode, initialAppointment?.id])

  async function submit(event) {
    event.preventDefault()
    if (!selectedSlot) {
      setError('Please select an available time slot.')
      return
    }
    setSaving(true)
    setError('')
    try {
      if (mode === 'create') {
        await api.post('/admin/appointments', {
          service_id: Number(serviceId),
          customer_name: customerName.trim(),
          customer_phone: customerPhone.trim(),
          customer_email: customerEmail.trim() || null,
          start_time: selectedSlot,
        })
        await onSaved('Appointment created.')
      } else {
        await api.patch(`/admin/appointments/${initialAppointment.id}`, {
          start_time: selectedSlot,
        })
        await onSaved('Appointment rescheduled.')
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="checkout-backdrop" role="dialog" aria-modal="true" aria-label={mode === 'create' ? 'New appointment' : 'Reschedule appointment'}>
      <form className="checkout-modal appointment-modal" onSubmit={submit}>
        <div className="checkout-modal-head">
          <div>
            <span className="eyebrow">{mode === 'create' ? 'WALK-IN / PHONE BOOKING' : 'RESCHEDULE'}</span>
            <h3>{mode === 'create' ? 'Book new appointment' : `Reschedule ${initialAppointment.customer_name}`}</h3>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>

        {error && <div className="page-alert" role="alert">{error}</div>}

        {mode === 'create' && (
          <div className="appointment-modal-grid">
            <label>
              Service
              <select value={serviceId} onChange={(e) => setServiceId(e.target.value)} required>
                {activeServices.map((s) => (
                  <option key={s.id} value={s.id}>{s.name} ({s.duration_minutes} min)</option>
                ))}
              </select>
            </label>
            <label>
              Customer name
              <input value={customerName} onChange={(e) => setCustomerName(e.target.value)} required placeholder="Full name" />
            </label>
            <label>
              Phone number
              <input value={customerPhone} onChange={(e) => setCustomerPhone(e.target.value)} required placeholder="+91..." />
            </label>
            <label>
              Email <span className="optional-label">optional</span>
              <input type="email" value={customerEmail} onChange={(e) => setCustomerEmail(e.target.value)} placeholder="customer@example.com" />
            </label>
          </div>
        )}

        <div className="appointment-modal-grid">
          <label>
            Date
            <input type="date" value={dateValue} onChange={(e) => setDateValue(e.target.value)} required />
          </label>
          <label>
            Available time ({timezone})
            {loadingSlots ? (
              <span className="crm-muted">Checking slots…</span>
            ) : slots.length ? (
              <select value={selectedSlot} onChange={(e) => setSelectedSlot(e.target.value)} required>
                {slots.map((slot) => (
                  <option key={slot} value={slot}>{formatTime(slot, timezone)}</option>
                ))}
              </select>
            ) : (
              <span className="crm-muted">{slotNotice || 'No slots available.'}</span>
            )}
          </label>
        </div>

        <div className="checkout-actions">
          <button type="button" className="button button-secondary" onClick={onClose}>Cancel</button>
          <button className="button button-primary" disabled={saving || !selectedSlot || (mode === 'create' && !activeServices.length)}>
            {saving ? 'Saving…' : mode === 'create' ? 'Book appointment' : 'Confirm reschedule'}
          </button>
        </div>
      </form>
    </div>
  )
}

export default function Appointments() {
  const [appointments, setAppointments] = useState([])
  const [services, setServices] = useState([])
  const [timezone, setTimezone] = useState('UTC')
  const [status, setStatus] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [viewMode, setViewMode] = useState('list')
  const [modalState, setModalState] = useState(null)
  const [today, setToday] = useState(() => new Date().toISOString().slice(0, 10))
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const load = useCallback(async () => {
    try {
      const [result, settings, serviceList] = await Promise.all([
        api.get('/admin/appointments', {
          params: {
            ...(status ? { status } : {}),
            ...(startDate ? { start_date: startDate } : {}),
            ...(endDate ? { end_date: endDate } : {}),
            limit: 500,
          },
        }),
        api.get('/admin/settings'),
        api.get('/admin/services'),
      ])
      setAppointments(result.data)
      setServices(serviceList.data || [])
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

  async function updateStatus(appointment, nextStatus, message) {
    setError('')
    setNotice('')
    try {
      await api.patch(`/admin/appointments/${appointment.id}`, { status: nextStatus })
      setNotice(message)
      await load()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function cancel(appointment) {
    if (!window.confirm(`Cancel ${appointment.customer_name}’s ${appointment.service_name} appointment?`)) return
    await updateStatus(appointment, 'cancelled', 'Appointment cancelled.')
  }

  const weekStart = startDate || today
  const weekDays = Array.from({ length: 7 }, (_, index) => addCalendarDays(weekStart, index))

  return (
    <div className="page-stack">
      <div className="page-toolbar">
        <div className="toolbar-copy"><span className="toolbar-icon"><CalendarDays size={18} /></span><span><strong>All appointments</strong><small>Create, reschedule, complete, or cancel bookings.</small></span></div>
        <div className="appointment-toolbar-btns">
          <button type="button" className="button button-primary" onClick={() => setModalState({ mode: 'create', appointment: null })}>
            <Plus size={15} /> New appointment
          </button>
          <button type="button" className="button button-secondary" onClick={refresh} disabled={loading}><RotateCw size={15} /> Refresh</button>
        </div>
      </div>

      <section className="panel filter-panel">
        <div className="filter-title"><Filter size={16} /><strong>Filter bookings</strong></div>
        <div className="filters">
          <label>Status<select value={status} onChange={(event) => setStatus(event.target.value)}><option value="">All statuses</option><option value="confirmed">Confirmed</option><option value="completed">Completed</option><option value="no_show">No-show</option><option value="cancelled">Cancelled</option></select></label>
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
            <div className="view-switch" role="group" aria-label="Appointment view">
              <button
                type="button"
                className={viewMode === 'list' ? 'view-active' : ''}
                onClick={() => setViewMode('list')}
              >
                <List size={14} /> List
              </button>
              <button
                type="button"
                className={viewMode === 'week' ? 'view-active' : ''}
                onClick={() => setViewMode('week')}
              >
                <CalendarDays size={14} /> Week
              </button>
            </div>
            <span className="panel-chip">{timezone}</span>
          </div>
        </div>
        {loading ? <div className="page-loading">Loading appointments…</div> : viewMode === 'week' ? (
          <div className="week-calendar-grid">
            {weekDays.map((day) => {
              const dayBookings = appointments.filter((item) => dateKeyAt(item.start_time, timezone) === day)
              return (
                <article className={`week-day-card ${day === today ? 'week-day-today' : ''}`} key={day}>
                  <header>
                    <strong>{new Intl.DateTimeFormat(undefined, { weekday: 'short', month: 'short', day: 'numeric', timeZone: 'UTC' }).format(new Date(`${day}T12:00:00Z`))}</strong>
                    <small>{dayBookings.length}</small>
                  </header>
                  <div className="week-day-list">
                    {dayBookings.length ? dayBookings.map((booking) => (
                      <div className={`week-booking-item status-${booking.status}`} key={booking.id}>
                        <strong>{formatTime(booking.start_time, timezone)} · {booking.customer_name}</strong>
                        <small>{booking.service_name} · {booking.status}</small>
                      </div>
                    )) : <p className="week-day-empty">No bookings</p>}
                  </div>
                </article>
              )
            })}
          </div>
        ) : (
          <AppointmentTable
            appointments={appointments}
            timezone={timezone}
            onComplete={(item) => updateStatus(item, 'completed', 'Appointment marked as completed.')}
            onNoShow={(item) => updateStatus(item, 'no_show', 'Appointment marked as no-show.')}
            onReschedule={(item) => setModalState({ mode: 'reschedule', appointment: item })}
            onCancel={cancel}
          />
        )}
      </section>

      {modalState && (
        <BookingModal
          mode={modalState.mode}
          services={services}
          timezone={timezone}
          initialAppointment={modalState.appointment}
          today={today}
          onClose={() => setModalState(null)}
          onSaved={async (msg) => {
            setModalState(null)
            setNotice(msg)
            await load()
          }}
        />
      )}
    </div>
  )
}
