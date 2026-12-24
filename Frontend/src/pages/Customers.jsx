import { useEffect, useState } from 'react'
import { ArrowUpRight, Search, UsersRound, X } from 'lucide-react'
import AppointmentTable from '../components/AppointmentTable'
import api, { getErrorMessage } from '../services/api'

export default function Customers() {
  const [customers, setCustomers] = useState([])
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState(null)
  const [timezone, setTimezone] = useState('UTC')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    async function load() {
      setLoading(true)
      setError('')
      try {
        const [list, settings] = await Promise.all([
          api.get('/admin/customers', { params: { ...(search ? { search } : {}), limit: 500 } }),
          api.get('/admin/settings'),
        ])
        setCustomers(list.data)
        setTimezone(settings.data.timezone || 'UTC')
      } catch (requestError) {
        setError(getErrorMessage(requestError))
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [search])

  async function openCustomer(customer) {
    setSelected({ ...customer, loading: true })
    try {
      const { data } = await api.get(`/admin/customers/${customer.id}`)
      setSelected(data)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
      setSelected(null)
    }
  }

  return (
    <>
      <div className="page-stack">
        <div className="page-toolbar">
          <div className="toolbar-copy"><span className="toolbar-icon"><UsersRound size={18} /></span><span><strong>Your customer directory</strong><small>Customer profiles and appointment history in one place.</small></span></div>
          <span className="panel-chip">{customers.length} customers</span>
        </div>

        <section className="panel">
          <div className="panel-heading">
            <div><h2>Customers</h2><p>Search by name, email address, or phone number.</p></div>
            <form className="table-search" onSubmit={(event) => { event.preventDefault(); setSearch(query.trim()) }}>
              <Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Find a customer" aria-label="Find a customer" />
              <button type="submit">Search</button>
            </form>
          </div>
          {error && <div className="page-alert" role="alert">{error}</div>}
          {loading ? <div className="page-loading">Loading customers…</div> : customers.length === 0 ? (
            <div className="empty-state"><div className="empty-icon"><UsersRound size={21} /></div><strong>No customers found</strong><p>New customers appear after their first booking or chat.</p></div>
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead><tr><th>Customer</th><th>Contact</th><th>Appointments</th><th>Last visit</th><th /></tr></thead>
                <tbody>{customers.map((customer) => (
                  <tr key={customer.id} className="clickable-row" onClick={() => openCustomer(customer)}>
                    <td><span className="customer-cell-avatar">{customer.full_name.slice(0, 1).toUpperCase()}</span><span className="table-primary">{customer.full_name}</span></td>
                    <td><span>{customer.email || customer.phone || 'Contact not provided'}</span></td>
                    <td>{customer.appointment_count}</td>
                    <td>{customer.last_appointment ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeZone: timezone }).format(new Date(customer.last_appointment)) : 'No visits yet'}</td>
                    <td className="row-action"><ArrowUpRight size={16} /></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </section>
      </div>
      {selected && (
        <div className="drawer-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setSelected(null) }}>
          <aside className="detail-drawer" aria-label="Customer details">
            <button className="drawer-close icon-button" onClick={() => setSelected(null)} aria-label="Close customer details"><X size={19} /></button>
            <span className="drawer-avatar">{selected.full_name.slice(0, 1).toUpperCase()}</span>
            <span className="eyebrow">CUSTOMER PROFILE</span>
            <h2>{selected.full_name}</h2>
            <p className="drawer-contact">{selected.email || 'No email'}{selected.phone ? ` · ${selected.phone}` : ''}</p>
            {selected.loading ? <div className="page-loading">Loading history…</div> : (
              <>
                <div className="drawer-stats"><div><strong>{selected.appointment_count}</strong><small>Appointments</small></div><div><strong>{selected.last_appointment ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeZone: timezone }).format(new Date(selected.last_appointment)) : '—'}</strong><small>Most recent visit</small></div></div>
                <h3 className="drawer-section-title">Appointment history</h3>
                <AppointmentTable appointments={selected.appointments || []} timezone={timezone} />
              </>
            )}
          </aside>
        </div>
      )}
    </>
  )
}
