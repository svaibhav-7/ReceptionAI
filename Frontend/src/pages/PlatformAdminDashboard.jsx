import { useEffect, useMemo, useState } from 'react'
import { Building2, Check, LogOut, Plus, RefreshCw, RotateCcw, Search, Shield, Trash2, Users, X } from 'lucide-react'
import { Navigate, useNavigate } from 'react-router-dom'
import api, { getErrorMessage } from '../services/api'
import DatabaseControlPanel from '../components/DatabaseControlPanel'
import '../styles/platform-admin.css'
import ThemeToggle from '../components/ThemeToggle'

const emptyOverview = {
  businesses_total: 0,
  businesses_active: 0,
  businesses_suspended: 0,
  owners_total: 0,
  subscriptions_active: 0,
  subscriptions_past_due: 0,
}

const filterTabs = [
  { id: 'all', label: 'All' },
  { id: 'active', label: 'Active accounts' },
  { id: 'suspended', label: 'Suspended' },
  { id: 'sub_active', label: 'Active subscriptions' },
  { id: 'past_due', label: 'Past due' },
  { id: 'trial', label: 'Trial' },
]

function addMonthsIso(dateStr, months) {
  const base = dateStr ? new Date(`${dateStr}T00:00:00Z`) : new Date()
  const target = new Date(base.getTime())
  target.setUTCMonth(target.getUTCMonth() + months)
  return target.toISOString().slice(0, 10)
}

function toRowValues(business) {
  return {
    account_status: business.account_status,
    subscription_plan: business.subscription_plan || '',
    subscription_interval: business.subscription_interval || '',
    subscription_status: business.subscription_status,
    subscription_expires_at: business.subscription_expires_at?.slice(0, 10) || '',
  }
}

function BusinessRow({ business, onSaved, onDeleted, onNotify, justSaved }) {
  const [values, setValues] = useState(() => toRowValues(business))
  const [saving, setSaving] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState('')

  const initial = toRowValues(business)
  const isDirty = (
    values.account_status !== initial.account_status ||
    values.subscription_plan !== initial.subscription_plan ||
    values.subscription_interval !== initial.subscription_interval ||
    values.subscription_status !== initial.subscription_status ||
    values.subscription_expires_at !== initial.subscription_expires_at
  )

  function update(event) {
    setValues((current) => ({ ...current, [event.target.name]: event.target.value }))
  }

  function resetRow() {
    setValues(initial)
    setError('')
  }

  function extendExpiry(months) {
    setValues((current) => ({
      ...current,
      subscription_expires_at: addMonthsIso(current.subscription_expires_at, months),
    }))
  }

  async function save() {
    setSaving(true)
    setError('')
    try {
      await api.patch(`/platform-admin/businesses/${business.id}`, {
        account_status: values.account_status,
        subscription_plan: values.subscription_plan || null,
        subscription_interval: values.subscription_interval || null,
        subscription_status: values.subscription_status,
        subscription_expires_at: values.subscription_expires_at
          ? `${values.subscription_expires_at}T23:59:59Z`
          : null,
      })
      await onSaved(business.id)
      onNotify?.(`Saved changes for ${business.name}.`)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSaving(false)
    }
  }

  async function removeBusiness() {
    setDeleting(true)
    setError('')
    try {
      await api.delete(`/platform-admin/businesses/${business.id}`)
      setConfirmDelete(false)
      await onDeleted?.()
      onNotify?.(`Deleted business "${business.name}" and all its associated records.`)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setDeleting(false)
    }
  }

  return (
    <article className={`platform-business-row ${isDirty ? 'is-dirty' : ''}`}>
      <div className="platform-business-summary">
        <div className="platform-business-icon"><Building2 size={17} /></div>
        <div>
          <div className="platform-business-title-line">
            <strong>{business.name}</strong>
            <span className={`platform-pill pill-${business.account_status}`}>
              {business.account_status === 'active' ? 'Active' : 'Suspended'}
            </span>
            <span className={`platform-pill pill-sub-${business.subscription_status}`}>
              {business.subscription_status.replace('_', ' ')}
            </span>
            {justSaved && !isDirty && (
              <span className="platform-saved-tag"><Check size={11} /> Saved</span>
            )}
          </div>
          <small>{business.email || 'No business email'} · ID {business.id}</small>
          <small>{business.address || 'No address'}{business.phone ? ` · ${business.phone}` : ''}</small>
          {business.owners.map((owner) => (
            <small className="platform-owner" key={owner.email}>
              Owner: {owner.name} · <a href={`mailto:${owner.email}`}>{owner.email}</a>
            </small>
          ))}
        </div>
      </div>
      <div className="platform-business-controls">
        <label>Account
          <select name="account_status" value={values.account_status} onChange={update}>
            <option value="active">Active</option>
            <option value="suspended">Suspended</option>
          </select>
        </label>
        <label>Plan
          <input name="subscription_plan" value={values.subscription_plan} onChange={update} placeholder="Plan name" />
        </label>
        <label>Billing cycle
          <select name="subscription_interval" value={values.subscription_interval} onChange={update}>
            <option value="">Not set</option>
            <option value="monthly">Monthly</option>
            <option value="yearly">Yearly</option>
          </select>
        </label>
        <label>Subscription
          <select name="subscription_status" value={values.subscription_status} onChange={update}>
            <option value="trial">Trial</option>
            <option value="active">Active</option>
            <option value="past_due">Past due</option>
            <option value="cancelled">Cancelled</option>
            <option value="expired">Expired</option>
          </select>
        </label>
        <label>
          <span className="platform-label-row">
            <span>Expires</span>
            <span className="platform-quick-dates">
              <button type="button" onClick={() => extendExpiry(1)} title="Add 1 month">+1M</button>
              <button type="button" onClick={() => extendExpiry(12)} title="Add 1 year">+1Y</button>
            </span>
          </span>
          <input type="date" name="subscription_expires_at" value={values.subscription_expires_at} onChange={update} />
        </label>
        <div className="platform-row-actions">
          {isDirty && (
            <button type="button" className="button button-secondary button-small" onClick={resetRow} title="Discard unsaved changes" disabled={saving}>
              <RotateCcw size={13} />
            </button>
          )}
          <button
            type="button"
            className={`button button-small ${isDirty ? 'button-primary' : 'button-secondary'}`}
            disabled={saving || deleting || !isDirty}
            onClick={save}
          >
            {saving ? 'Saving…' : 'Save'}
          </button>
          <button
            type="button"
            className="icon-button danger-icon-btn"
            title="Delete business"
            aria-label={`Delete ${business.name}`}
            disabled={saving || deleting}
            onClick={() => setConfirmDelete((v) => !v)}
          >
            <Trash2 size={14} />
          </button>
        </div>
      </div>
      {confirmDelete && (
        <div className="platform-delete-confirm" role="alert">
          <span>
            Permanently delete <strong>{business.name}</strong> and all its owners, customers, appointments, and chats?
          </span>
          <div className="platform-inline-confirm">
            <button
              type="button"
              className="button button-small platform-danger-btn"
              disabled={deleting}
              onClick={removeBusiness}
            >
              {deleting ? 'Deleting…' : 'Confirm delete'}
            </button>
            <button
              type="button"
              className="button button-secondary button-small"
              disabled={deleting}
              onClick={() => setConfirmDelete(false)}
            >
              Cancel
            </button>
          </div>
        </div>
      )}
      {error && <div className="page-alert platform-row-error" role="alert">{error}</div>}
    </article>
  )
}

function AddBusinessForm({ onCreated, onCancel }) {
  const [form, setForm] = useState({
    business_name: '',
    owner_name: '',
    owner_email: '',
    owner_password: '',
    phone: '',
    address: '',
  })
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  async function submit(event) {
    event.preventDefault()
    setError('')
    setSaving(true)
    try {
      await api.post('/platform-admin/businesses', {
        ...form,
        phone: form.phone || null,
        address: form.address || null,
      })
      await onCreated()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form className="platform-form-grid" onSubmit={submit}>
      <label>Business name<input required value={form.business_name} onChange={(e) => setForm({ ...form, business_name: e.target.value })} /></label>
      <label>Owner name<input required value={form.owner_name} onChange={(e) => setForm({ ...form, owner_name: e.target.value })} /></label>
      <label>Owner email<input type="email" required value={form.owner_email} onChange={(e) => setForm({ ...form, owner_email: e.target.value })} /></label>
      <label>Owner password<input type="password" minLength={12} required value={form.owner_password} onChange={(e) => setForm({ ...form, owner_password: e.target.value })} /></label>
      <label>Business phone <span className="optional-label">optional</span><input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></label>
      <label>Address <span className="optional-label">optional</span><input value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} /></label>
      {error && <div className="page-alert platform-form-wide" role="alert">{error}</div>}
      <div className="platform-form-actions platform-form-wide">
        <button type="button" className="button button-secondary" onClick={onCancel}>Cancel</button>
        <button className="button button-primary" disabled={saving}>{saving ? 'Creating…' : 'Create business'}</button>
      </div>
      <p className="platform-form-note platform-form-wide">The owner account is created immediately. Share the password securely; an owner password-change flow is not implemented yet.</p>
    </form>
  )
}

function AdminManagement({ admins, onChanged, currentAdminId, onNotify }) {
  const [showForm, setShowForm] = useState(false)
  const [form, setForm] = useState({ full_name: '', email: '', password: '' })
  const [confirmRemoveId, setConfirmRemoveId] = useState(null)
  const [removingId, setRemovingId] = useState(null)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  async function addAdmin(event) {
    event.preventDefault()
    setSaving(true)
    setError('')
    try {
      await api.post('/platform-admin/admins', form)
      const addedEmail = form.email
      setForm({ full_name: '', email: '', password: '' })
      setShowForm(false)
      await onChanged()
      onNotify?.(`Added platform administrator ${addedEmail}.`)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSaving(false)
    }
  }

  async function removeAdmin(item) {
    setRemovingId(item.id)
    setError('')
    try {
      await api.delete(`/platform-admin/admins/${item.id}`)
      setConfirmRemoveId(null)
      await onChanged()
      onNotify?.(`Removed platform administrator ${item.email}.`)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setRemovingId(null)
    }
  }

  return (
    <section className="platform-panel">
      <div className="platform-panel-heading">
        <div><h2>Platform administrators</h2><p>Only super admins can add or remove administrators.</p></div>
        <button className="button button-secondary" onClick={() => setShowForm((value) => !value)}>
          <Plus size={15} /> {showForm ? 'Close' : 'Add admin'}
        </button>
      </div>
      {error && <div className="page-alert" role="alert">{error}</div>}
      {showForm && (
        <>
          <form className="platform-admin-create" onSubmit={addAdmin}>
            <label>Name<input required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></label>
            <label>Email<input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
            <label>Initial password<input type="password" minLength={12} required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></label>
            <button className="button button-primary" disabled={saving}>{saving ? 'Adding…' : 'Add administrator'}</button>
          </form>
          <p className="platform-form-note">The account can sign in immediately. Password reset and forced password rotation are not implemented yet.</p>
        </>
      )}
      <div className="platform-admin-list">
        {admins.map((item) => (
          <div className="platform-admin-item" key={item.id}>
            <span className="platform-admin-avatar"><Shield size={16} /></span>
            <span><strong>{item.full_name}</strong><small>{item.email}{item.is_super_admin ? ' · Super admin' : ' · Admin'}</small></span>
            {item.id !== currentAdminId && (
              confirmRemoveId === item.id ? (
                <div className="platform-inline-confirm">
                  <button
                    type="button"
                    className="button button-small platform-danger-btn"
                    disabled={removingId === item.id}
                    onClick={() => removeAdmin(item)}
                  >
                    {removingId === item.id ? 'Removing…' : 'Confirm'}
                  </button>
                  <button
                    type="button"
                    className="button button-secondary button-small"
                    disabled={removingId === item.id}
                    onClick={() => setConfirmRemoveId(null)}
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <button type="button" className="subtle-cancel" onClick={() => setConfirmRemoveId(item.id)}>Remove</button>
              )
            )}
          </div>
        ))}
      </div>
    </section>
  )
}

export default function PlatformAdminDashboard() {
  const navigate = useNavigate()
  const [admin, setAdmin] = useState(null)
  const [overview, setOverview] = useState(emptyOverview)
  const [businesses, setBusinesses] = useState([])
  const [admins, setAdmins] = useState([])
  const [addOnOrders, setAddOnOrders] = useState([])
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [activeFilter, setActiveFilter] = useState('all')
  const [showBusinessForm, setShowBusinessForm] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const [savedBusinessId, setSavedBusinessId] = useState(null)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  const filteredBusinesses = useMemo(() => {
    const term = search.trim().toLowerCase()
    return businesses.filter((business) => {
      if (activeFilter === 'active' && business.account_status !== 'active') return false
      if (activeFilter === 'suspended' && business.account_status !== 'suspended') return false
      if (activeFilter === 'sub_active' && business.subscription_status !== 'active') return false
      if (activeFilter === 'past_due' && business.subscription_status !== 'past_due') return false
      if (activeFilter === 'trial' && business.subscription_status !== 'trial') return false
      if (!term) return true
      const haystack = [
        business.name,
        business.email,
        business.phone,
        business.address,
        ...business.owners.map((owner) => `${owner.name} ${owner.email}`),
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
      return haystack.includes(term)
    })
  }, [businesses, activeFilter, search])

  async function loadBusinesses(term = query) {
    const { data } = await api.get('/platform-admin/businesses', { params: { search: term || undefined } })
    setBusinesses(data)
  }

  async function loadAdmins() {
    const { data } = await api.get('/platform-admin/admins')
    setAdmins(data)
  }

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const { data: currentAdmin } = await api.get('/platform-admin/auth/me')
        const [overviewResponse, businessResponse, addOnResponse] = await Promise.all([
          api.get('/platform-admin/overview'),
          api.get('/platform-admin/businesses'),
          api.get('/platform-admin/add-ons/orders'),
        ])
        const adminsResponse = currentAdmin.is_super_admin
          ? await api.get('/platform-admin/admins')
          : { data: [] }
        if (!active) return
        setAdmin(currentAdmin)
        setOverview(overviewResponse.data)
        setBusinesses(businessResponse.data)
        setAddOnOrders(addOnResponse.data)
        setAdmins(adminsResponse.data)
      } catch (requestError) {
        if (!active) return
        localStorage.removeItem('receptionai_platform_admin_token')
        setError(getErrorMessage(requestError))
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    return () => { active = false }
  }, [])

  if (!localStorage.getItem('receptionai_platform_admin_token')) {
    return <Navigate to="/platform-admin/login" replace />
  }

  function logout() {
    localStorage.removeItem('receptionai_platform_admin_token')
    navigate('/platform-admin/login', { replace: true })
  }

  async function refresh(savedId = null) {
    setError('')
    setRefreshing(true)
    if (savedId) setSavedBusinessId(savedId)
    try {
      const { data } = await api.get('/platform-admin/overview')
      setOverview(data)
      await loadBusinesses()
      const addOnResponse = await api.get('/platform-admin/add-ons/orders')
      setAddOnOrders(addOnResponse.data)
      if (admin?.is_super_admin) await loadAdmins()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setRefreshing(false)
    }
  }

  async function searchBusinesses(event) {
    event.preventDefault()
    setQuery(search)
    try {
      await loadBusinesses(search)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function clearSearch() {
    setSearch('')
    setQuery('')
    try {
      await loadBusinesses('')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function updateAddOnOrder(orderId, status) {
    setError('')
    try {
      await api.patch(`/platform-admin/add-ons/orders/${orderId}`, {
        status,
        payment_status: status === 'completed' ? 'paid' : 'pending',
      })
      setNotice('Add-on order status updated.')
      await refresh()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  if (loading) return <div className="full-screen-loading">Loading platform controls…</div>

  return (
    <main className="platform-admin-page">
      <header className="platform-admin-header">
        <div className="platform-admin-brand">
          <span className="brand-mark">r</span>
          <span>reception<span className="brand-light">ai</span><small>PLATFORM CONTROL</small></span>
        </div>
        <div className="platform-admin-user">
          <span>{admin?.full_name}<small>{admin?.email}</small></span>
          <ThemeToggle />
          <button className="button button-secondary button-small" onClick={logout}><LogOut size={14} /> Sign out</button>
        </div>
      </header>
      <div className="platform-admin-content">
        <div className="platform-title-row">
          <div><span className="eyebrow">CONTROL CENTER</span><h1>Platform administration</h1><p>Manage businesses, account access, subscriptions, and platform admins.</p></div>
          <button className="button button-secondary" onClick={refresh} disabled={refreshing}>
            <RefreshCw size={15} className={refreshing ? 'spin-icon' : ''} /> {refreshing ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
        {notice && (
          <div className="platform-notice" role="status">
            <span><Check size={14} /> {notice}</span>
            <button type="button" aria-label="Dismiss notice" onClick={() => setNotice('')}><X size={14} /></button>
          </div>
        )}
        {error && <div className="page-alert" role="alert">{error}</div>}

        <section className="platform-metrics">
          <Metric icon={Building2} label="Businesses" value={overview.businesses_total} active={activeFilter === 'all'} onClick={() => setActiveFilter('all')} />
          <Metric icon={Users} label="Business owners" value={overview.owners_total} />
          <Metric icon={Shield} label="Active accounts" value={overview.businesses_active} active={activeFilter === 'active'} onClick={() => setActiveFilter(activeFilter === 'active' ? 'all' : 'active')} />
          <Metric icon={Building2} label="Suspended" value={overview.businesses_suspended} active={activeFilter === 'suspended'} onClick={() => setActiveFilter(activeFilter === 'suspended' ? 'all' : 'suspended')} />
          <Metric icon={Shield} label="Active subscriptions" value={overview.subscriptions_active} active={activeFilter === 'sub_active'} onClick={() => setActiveFilter(activeFilter === 'sub_active' ? 'all' : 'sub_active')} />
          <Metric icon={Shield} label="Past due" value={overview.subscriptions_past_due} active={activeFilter === 'past_due'} onClick={() => setActiveFilter(activeFilter === 'past_due' ? 'all' : 'past_due')} />
        </section>

        <section className="platform-panel">
          <div className="platform-panel-heading">
            <div><h2>Businesses</h2><p>Owner contact details and manually managed account/subscription status.</p></div>
            <button className="button button-primary" onClick={() => setShowBusinessForm((value) => !value)}>
              <Plus size={15} /> {showBusinessForm ? 'Close form' : 'Add business'}
            </button>
          </div>
          {showBusinessForm && (
            <div className="platform-add-business">
              <h3>Create a business and owner account</h3>
              <AddBusinessForm
                onCancel={() => setShowBusinessForm(false)}
                onCreated={async () => {
                  setShowBusinessForm(false)
                  await refresh()
                  setNotice('Business and owner account created.')
                }}
              />
            </div>
          )}
          <div className="platform-toolbar">
            <form className="platform-search" onSubmit={searchBusinesses}>
              <div className="platform-search-input-wrap">
                <Search size={14} className="platform-search-icon" />
                <input
                  aria-label="Search businesses"
                  placeholder="Filter by business, owner, email, or phone"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                />
                {(search || query) && (
                  <button type="button" className="platform-search-clear" aria-label="Clear search" onClick={clearSearch}>
                    <X size={13} />
                  </button>
                )}
              </div>
              <button className="button button-secondary button-small">Search</button>
            </form>
            <div className="platform-filter-chips" role="tablist" aria-label="Filter businesses">
              {filterTabs.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  aria-selected={activeFilter === item.id}
                  className={`platform-chip ${activeFilter === item.id ? 'is-active' : ''}`}
                  onClick={() => setActiveFilter(item.id)}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>
          <div className="platform-business-list">
            {filteredBusinesses.map((business) => (
              <BusinessRow
                business={business}
                key={`${business.id}-${business.account_status}-${business.subscription_plan || ''}-${business.subscription_interval || ''}-${business.subscription_status}-${business.subscription_expires_at || ''}`}
                justSaved={savedBusinessId === business.id}
                onSaved={refresh}
                onDeleted={refresh}
                onNotify={setNotice}
              />
            ))}
            {!filteredBusinesses.length && (
              <div className="empty-state">
                <strong>No businesses match</strong>
                <p>Try clearing the filter or search term, or add a new business.</p>
              </div>
            )}
          </div>
          <p className="platform-form-note">Suspending an account blocks owner login, the public page, website chat, new bookings, and WhatsApp processing/reminders. Existing records are retained; this does not permanently delete customer data.</p>
        </section>

        <section className="platform-panel">
          <div className="platform-panel-heading">
            <div><h2>Add-on orders</h2><p>Review requests and update fulfilment status.</p></div>
          </div>
          {addOnOrders.length ? (
            <div className="platform-business-list">
              {addOnOrders.map((order) => (
                <div className="platform-business-row" key={order.id}>
                  <div className="platform-business-primary">
                    <strong>{order.business_name}</strong>
                    <span>{order.add_on_name} · {order.payment_status}</span>
                  </div>
                  <select
                    value={order.status}
                    onChange={(event) => updateAddOnOrder(order.id, event.target.value)}
                    aria-label={`Status for ${order.add_on_name}`}
                  >
                    <option value="requirements_submitted">Requirements submitted</option>
                    <option value="payment_pending">Payment pending</option>
                    <option value="paid">Paid</option>
                    <option value="in_development">In development</option>
                    <option value="review">Review</option>
                    <option value="completed">Completed</option>
                    <option value="cancelled">Cancelled</option>
                  </select>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-state"><strong>No add-on orders</strong><p>New business requests will appear here.</p></div>
          )}
        </section>

        {admin?.is_super_admin && (
          <>
            <AdminManagement admins={admins} onChanged={loadAdmins} currentAdminId={admin.id} onNotify={setNotice} />
            <DatabaseControlPanel onNotify={setNotice} />
          </>
        )}
        <p className="platform-billing-note">Subscription information is manual tracking only. No payments, renewals, or invoices are processed by this dashboard.</p>
      </div>
    </main>
  )
}

function Metric({ icon: Icon, label, value, active = false, onClick }) {
  const Tag = onClick ? 'button' : 'article'
  return (
    <Tag
      type={onClick ? 'button' : undefined}
      className={`platform-metric ${onClick ? 'is-clickable' : ''} ${active ? 'is-active' : ''}`}
      onClick={onClick}
    >
      <span><Icon size={16} /></span>
      <div><small>{label}</small><strong>{value}</strong></div>
    </Tag>
  )
}
