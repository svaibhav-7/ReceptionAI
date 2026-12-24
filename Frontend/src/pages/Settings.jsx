import { useEffect, useState } from 'react'
import { Building2, CalendarOff, CircleHelp, Clock3, MessageCircle, Plus, Save, Sparkles, Trash2 } from 'lucide-react'
import api, { getErrorMessage } from '../services/api'

const tabs = [
  { id: 'business', label: 'Business profile', icon: Building2 },
  { id: 'services', label: 'Services', icon: Clock3 },
  { id: 'assistant', label: 'AI & FAQs', icon: Sparkles },
  { id: 'closures', label: 'Closures', icon: CalendarOff },
  { id: 'whatsapp', label: 'WhatsApp', icon: MessageCircle },
]

export default function Settings() {
  const [tab, setTab] = useState('business')
  const [settings, setSettings] = useState(null)
  const [openingHoursText, setOpeningHoursText] = useState('')
  const [services, setServices] = useState([])
  const [faqs, setFaqs] = useState([])
  const [closures, setClosures] = useState([])
  const [whatsapp, setWhatsapp] = useState({ configured: false, phone_number_id: '', access_token_saved: false })
  const [whatsappForm, setWhatsappForm] = useState({ phone_number_id: '', access_token: '' })
  const [serviceForm, setServiceForm] = useState({ name: '', description: '', duration_minutes: '30', price: '0' })
  const [faqForm, setFaqForm] = useState({ question: '', answer: '' })
  const [closureForm, setClosureForm] = useState({ closed_date: '', reason: '' })
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function load() {
    try {
      const [business, serviceList, faqList, closureList, whatsappIntegration] = await Promise.all([
        api.get('/admin/settings'),
        api.get('/admin/services'),
        api.get('/admin/faqs'),
        api.get('/admin/closures'),
        api.get('/admin/whatsapp'),
      ])
      setSettings(business.data)
      setOpeningHoursText(JSON.stringify(business.data.opening_hours || {}, null, 2))
      setServices(serviceList.data)
      setFaqs(faqList.data)
      setClosures(closureList.data)
      setWhatsapp(whatsappIntegration.data)
      setWhatsappForm((current) => ({
        ...current,
        phone_number_id: whatsappIntegration.data.phone_number_id || '',
      }))
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setLoading(false)
    }
  }

  // Settings state is populated asynchronously after the API requests complete.
  // oxlint-disable-next-line react/set-state-in-effect
  useEffect(() => { load() }, [])

  function updateSettings(field, value) {
    setSettings((current) => ({ ...current, [field]: value }))
  }

  async function saveBusiness(event) {
    event.preventDefault()
    setSaving(true)
    setError('')
    setNotice('')
    try {
      let opening_hours
      try {
        opening_hours = openingHoursText.trim() ? JSON.parse(openingHoursText) : null
      } catch {
        throw new Error('Opening hours must be valid JSON.')
      }
      const { data } = await api.patch('/admin/settings', {
        name: settings.name,
        phone: settings.phone || null,
        address: settings.address || null,
        timezone: settings.timezone,
        opening_hours,
      })
      setSettings(data)
      setOpeningHoursText(JSON.stringify(data.opening_hours || {}, null, 2))
      setNotice('Business profile saved.')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSaving(false)
    }
  }

  async function savePolicy(event) {
    event.preventDefault()
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const { data } = await api.patch('/admin/settings', { appointment_policy: settings.appointment_policy || '' })
      setSettings(data)
      setNotice('Assistant instructions saved.')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSaving(false)
    }
  }

  async function createService(event) {
    event.preventDefault()
    setError('')
    setNotice('')
    try {
      const { data } = await api.post('/admin/services', {
        ...serviceForm,
        duration_minutes: Number(serviceForm.duration_minutes),
        price: Number(serviceForm.price),
      })
      setServices((items) => [...items, data].sort((a, b) => a.name.localeCompare(b.name)))
      setServiceForm({ name: '', description: '', duration_minutes: '30', price: '0' })
      setNotice('Service added.')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function toggleService(service) {
    setError('')
    try {
      if (service.is_active) {
        await api.delete(`/admin/services/${service.id}`)
        setServices((items) => items.map((item) => item.id === service.id ? { ...item, is_active: false } : item))
      } else {
        const { data } = await api.patch(`/admin/services/${service.id}`, { is_active: true })
        setServices((items) => items.map((item) => item.id === service.id ? data : item))
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function createFaq(event) {
    event.preventDefault()
    setError('')
    try {
      const { data } = await api.post('/admin/faqs', faqForm)
      setFaqs((items) => [...items, data])
      setFaqForm({ question: '', answer: '' })
      setNotice('Frequently asked question added.')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function deleteFaq(faq) {
    setError('')
    try {
      await api.delete(`/admin/faqs/${faq.id}`)
      setFaqs((items) => items.filter((item) => item.id !== faq.id))
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function createClosure(event) {
    event.preventDefault()
    setError('')
    try {
      const { data } = await api.post('/admin/closures', { ...closureForm, reason: closureForm.reason || null })
      setClosures((items) => [...items, data].sort((a, b) => a.closed_date.localeCompare(b.closed_date)))
      setClosureForm({ closed_date: '', reason: '' })
      setNotice('Closure added.')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function deleteClosure(closure) {
    setError('')
    try {
      await api.delete(`/admin/closures/${closure.id}`)
      setClosures((items) => items.filter((item) => item.id !== closure.id))
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function saveWhatsApp(event) {
    event.preventDefault()
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const { data } = await api.put('/admin/whatsapp', whatsappForm)
      setWhatsapp(data)
      setWhatsappForm((current) => ({ ...current, access_token: '' }))
      setNotice('WhatsApp integration saved. The access token is stored encrypted and won’t be shown again.')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSaving(false)
    }
  }

  async function disconnectWhatsApp() {
    if (!window.confirm('Disconnect this business’s WhatsApp integration?')) return
    setError('')
    setNotice('')
    try {
      const { data } = await api.delete('/admin/whatsapp')
      setWhatsapp(data)
      setWhatsappForm({ phone_number_id: '', access_token: '' })
      setNotice('WhatsApp disconnected. This does not revoke the token in Meta.')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  if (loading) return <div className="page-loading">Loading business settings…</div>

  return (
    <div className="page-stack">
      <div className="settings-tabs" role="tablist" aria-label="Business settings">
        {tabs.map(({ id, label, icon: Icon }) => (
          <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? 'settings-tab active' : 'settings-tab'} onClick={() => { setTab(id); setError(''); setNotice('') }}>
            <Icon size={16} />{label}
          </button>
        ))}
      </div>
      {error && <div className="page-alert" role="alert">{error}</div>}
      {notice && <div className="success-alert" role="status">{notice}</div>}

      {tab === 'business' && settings && (
        <form className="panel settings-form" onSubmit={saveBusiness}>
          <div className="panel-heading"><div><h2>Business profile</h2><p>These details are shared with customers through your receptionist.</p></div></div>
          <div className="form-grid">
            <label>Business name<input value={settings.name || ''} onChange={(event) => updateSettings('name', event.target.value)} required /></label>
            <label>Business phone<input value={settings.phone || ''} onChange={(event) => updateSettings('phone', event.target.value)} placeholder="+1 555 0100" /></label>
            <label className="form-grid-wide">Address<input value={settings.address || ''} onChange={(event) => updateSettings('address', event.target.value)} placeholder="Street, city, region" /></label>
            <label>Timezone<input value={settings.timezone || ''} onChange={(event) => updateSettings('timezone', event.target.value)} placeholder="America/New_York" required /><small className="field-help">Use an IANA timezone, e.g. Asia/Kolkata.</small></label>
            <label className="form-grid-wide">Opening hours (JSON)<textarea className="code-input" value={openingHoursText} onChange={(event) => setOpeningHoursText(event.target.value)} rows={8} spellCheck="false" /><small className="field-help">Use weekday keys and intervals like {"{\"monday\":[{\"open\":\"09:00\",\"close\":\"13:00\"}]}"}; leave a day out when closed.</small></label>
          </div>
          <div className="form-actions"><button className="button button-primary" disabled={saving}><Save size={16} />{saving ? 'Saving…' : 'Save business profile'}</button></div>
        </form>
      )}

      {tab === 'services' && (
        <div className="settings-content-grid">
          <section className="panel">
            <div className="panel-heading"><div><h2>Your services</h2><p>Active services can be booked by customers.</p></div><span className="panel-chip">{services.filter((service) => service.is_active).length} active</span></div>
            {services.length ? <div className="service-list">{services.map((service) => (
              <article className={`service-row ${service.is_active ? '' : 'service-inactive'}`} key={service.id}>
                <span className="service-mark"><Clock3 size={17} /></span>
                <span className="service-main"><strong>{service.name}</strong><small>{service.duration_minutes} min · {Number(service.price).toFixed(2)}{service.description ? ` · ${service.description}` : ''}</small></span>
                <button className={`toggle-button ${service.is_active ? 'toggle-on' : ''}`} onClick={() => toggleService(service)}>{service.is_active ? 'Active' : 'Inactive'}</button>
              </article>
            ))}</div> : <div className="empty-state"><strong>No services yet</strong><p>Add your first service to enable appointment bookings.</p></div>}
          </section>
          <form className="panel settings-form" onSubmit={createService}>
            <div className="panel-heading"><div><h2>Add a service</h2><p>Set the duration and price customers will see.</p></div><Plus size={18} /></div>
            <label>Service name<input value={serviceForm.name} onChange={(event) => setServiceForm({ ...serviceForm, name: event.target.value })} required /></label>
            <label>Description <span className="optional-label">optional</span><textarea value={serviceForm.description} onChange={(event) => setServiceForm({ ...serviceForm, description: event.target.value })} rows={3} /></label>
            <div className="form-grid form-grid-two"><label>Duration (minutes)<input type="number" min="1" max="1440" value={serviceForm.duration_minutes} onChange={(event) => setServiceForm({ ...serviceForm, duration_minutes: event.target.value })} required /></label><label>Price amount<input type="number" min="0" step="0.01" value={serviceForm.price} onChange={(event) => setServiceForm({ ...serviceForm, price: event.target.value })} required /><small className="field-help">Currency selection is not configured yet.</small></label></div>
            <button className="button button-primary"><Plus size={16} />Add service</button>
          </form>
        </div>
      )}

      {tab === 'assistant' && (
        <div className="settings-content-grid">
          <form className="panel settings-form" onSubmit={savePolicy}>
            <div className="panel-heading"><div><h2>Assistant instructions</h2><p>Share the practical details your receptionist should follow.</p></div><Sparkles size={18} /></div>
            <label>Appointment policy<textarea value={settings?.appointment_policy || ''} onChange={(event) => updateSettings('appointment_policy', event.target.value)} rows={8} placeholder="For example: Please arrive 10 minutes early. New clients should bring..." /></label>
            <small className="field-help">The assistant can answer using this guidance, your services, and saved FAQs. It cannot confirm appointments unless the customer completes the booking flow.</small>
            <button className="button button-primary" disabled={saving}><Save size={16} />Save instructions</button>
          </form>
          <section className="panel faq-panel">
            <div className="panel-heading"><div><h2>Frequently asked questions</h2><p>Answers your assistant can share with customers.</p></div><CircleHelp size={18} /></div>
            {faqs.map((faq) => <article className="faq-item" key={faq.id}><div><strong>{faq.question}</strong><p>{faq.answer}</p></div><button className="icon-button danger-icon" onClick={() => deleteFaq(faq)} aria-label={`Delete ${faq.question}`}><Trash2 size={16} /></button></article>)}
            {!faqs.length && <div className="empty-inline">No FAQs added yet.</div>}
            <form className="faq-form" onSubmit={createFaq}>
              <label>Question<input value={faqForm.question} onChange={(event) => setFaqForm({ ...faqForm, question: event.target.value })} required /></label>
              <label>Answer<textarea value={faqForm.answer} onChange={(event) => setFaqForm({ ...faqForm, answer: event.target.value })} rows={3} required /></label>
              <button className="button button-secondary"><Plus size={15} />Add FAQ</button>
            </form>
          </section>
        </div>
      )}

      {tab === 'closures' && (
        <div className="settings-content-grid">
          <section className="panel">
            <div className="panel-heading"><div><h2>Upcoming closures</h2><p>Dates when your business won’t accept bookings.</p></div></div>
            {closures.length ? <div className="service-list">{closures.map((closure) => (
              <article className="service-row" key={closure.id}><span className="service-mark closure-mark"><CalendarOff size={17} /></span><span className="service-main"><strong>{new Intl.DateTimeFormat(undefined, { dateStyle: 'full', timeZone: 'UTC' }).format(new Date(`${closure.closed_date}T12:00:00Z`))}</strong><small>{closure.reason || 'Business closed'}</small></span><button className="icon-button danger-icon" onClick={() => deleteClosure(closure)} aria-label="Remove closure"><Trash2 size={16} /></button></article>
            ))}</div> : <div className="empty-state"><strong>No closures scheduled</strong><p>Add holidays or other dates you won’t be taking appointments.</p></div>}
          </section>
          <form className="panel settings-form" onSubmit={createClosure}>
            <div className="panel-heading"><div><h2>Add a closure</h2><p>Booking availability will be disabled for this date.</p></div><CalendarOff size={18} /></div>
            <label>Date<input type="date" value={closureForm.closed_date} onChange={(event) => setClosureForm({ ...closureForm, closed_date: event.target.value })} required /></label>
            <label>Reason <span className="optional-label">optional</span><input value={closureForm.reason} onChange={(event) => setClosureForm({ ...closureForm, reason: event.target.value })} placeholder="Holiday, staff training…" /></label>
            <button className="button button-primary"><Plus size={16} />Add closure</button>
          </form>
        </div>
      )}

      {tab === 'whatsapp' && (
        <div className="settings-content-grid">
          <form className="panel settings-form" onSubmit={saveWhatsApp}>
            <div className="panel-heading"><div><h2>Connect your WhatsApp Business number</h2><p>Each business connects and manages its own Meta phone number.</p></div><MessageCircle size={18} /></div>
            <div className={`whatsapp-state ${whatsapp.configured ? 'whatsapp-connected' : ''}`} role="status">
              <span />
              <div><strong>{whatsapp.configured ? 'WhatsApp is connected' : 'WhatsApp is not connected'}</strong><small>{whatsapp.configured ? `Phone number ID: ${whatsapp.phone_number_id}` : 'Add the Cloud API credentials from your Meta app.'}</small></div>
            </div>
            <label>WhatsApp phone number ID<input value={whatsappForm.phone_number_id} onChange={(event) => setWhatsappForm({ ...whatsappForm, phone_number_id: event.target.value })} autoComplete="off" required /></label>
            <label>Cloud API access token<input type="password" value={whatsappForm.access_token} onChange={(event) => setWhatsappForm({ ...whatsappForm, access_token: event.target.value })} autoComplete="new-password" placeholder={whatsapp.access_token_saved ? 'Enter a new token to replace the saved token' : 'Paste your business access token'} required /><small className="field-help">Encrypted at rest. The token is never returned or displayed after saving.</small></label>
            <div className="whatsapp-actions"><button className="button button-primary" disabled={saving}><Save size={16} />{saving ? 'Saving…' : 'Save WhatsApp connection'}</button>{whatsapp.configured && <button className="button button-secondary" type="button" onClick={disconnectWhatsApp}>Disconnect</button>}</div>
          </form>
          <aside className="panel whatsapp-guide">
            <span className="tip-icon"><Sparkles size={18} /></span>
            <span className="eyebrow">META CLOUD API</span>
            <h2>Before you connect</h2>
            <ul>
              <li>Use a phone number ID and access token from this business’s Meta app.</li>
              <li>Set the shared webhook verify token and Meta app secret in the backend `.env`.</li>
              <li>Subscribe your WhatsApp Business Account to the `messages` webhook field.</li>
              <li>Webhook endpoint: <code>/whatsapp/webhook</code>. Meta requires a public HTTPS URL.</li>
            </ul>
            <p>See <code>Backend/WHATSAPP.md</code> for encryption-key, database migration, and Meta setup steps. Messaging rules and fees are set by Meta and may change.</p>
          </aside>
        </div>
      )}

      <section className="integration-note">
        <span className="integration-symbol">↗</span>
        <div><strong>Connected channels</strong><p>Web chat is available on your preview page. WhatsApp {whatsapp.configured ? 'is connected for this business' : 'can be connected above'}; email delivery is not configured in this development build.</p></div>
      </section>
    </div>
  )
}
