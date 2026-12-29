import { useEffect, useState } from 'react'
import { Building2, CalendarOff, CircleHelp, Clock3, Globe, MessageCircle, Plus, Save, Sparkles, Trash2 } from 'lucide-react'
import api, { getErrorMessage } from '../services/api'

const tabs = [
  { id: 'business', label: 'Business profile', icon: Building2 },
  { id: 'services', label: 'Services', icon: Clock3 },
  { id: 'assistant', label: 'AI & FAQs', icon: Sparkles },
  { id: 'closures', label: 'Closures', icon: CalendarOff },
  { id: 'website', label: 'Website', icon: Globe },
  { id: 'whatsapp', label: 'WhatsApp', icon: MessageCircle },
]

const timezoneOptions = Array.from(new Set([
  'UTC',
  'Asia/Kolkata',
  'Asia/Dubai',
  'Asia/Karachi',
  'Asia/Singapore',
  'Asia/Tokyo',
  'Australia/Sydney',
  'Europe/London',
  'Europe/Paris',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'America/Toronto',
  ...(typeof Intl.supportedValuesOf === 'function' ? Intl.supportedValuesOf('timeZone') : []),
]))

const weekdays = [
  { key: 'monday', label: 'Mon' },
  { key: 'tuesday', label: 'Tue' },
  { key: 'wednesday', label: 'Wed' },
  { key: 'thursday', label: 'Thu' },
  { key: 'friday', label: 'Fri' },
  { key: 'saturday', label: 'Sat' },
  { key: 'sunday', label: 'Sun' },
]

const assistantLanguages = [
  'English', 'Hindi', 'Telugu', 'Tamil', 'Kannada', 'Malayalam',
  'Bengali', 'Marathi', 'Gujarati', 'Punjabi', 'Urdu', 'Other',
]

function normalizeOpeningHours(rawHours) {
  const source = rawHours && typeof rawHours === 'object' ? rawHours : {}
  const normalized = {}
  for (const { key } of weekdays) {
    const intervals = Array.isArray(source[key]) ? source[key] : []
    normalized[key] = intervals
      .filter((item) => item && typeof item === 'object')
      .map((item) => ({
        open: typeof item.open === 'string' ? item.open.slice(0, 5) : '09:00',
        close: typeof item.close === 'string' ? item.close.slice(0, 5) : '17:00',
      }))
  }
  return normalized
}

function buildOpeningHoursPayload(hoursByDay) {
  const payload = {}
  for (const { key, label } of weekdays) {
    const intervals = hoursByDay[key] || []
    if (!intervals.length) continue
    const sorted = [...intervals].sort((a, b) => a.open.localeCompare(b.open))
    let previousClose = null
    for (const interval of sorted) {
      if (!interval.open || !interval.close) {
        throw new Error(`Please set both open and close times for ${label}.`)
      }
      if (interval.close <= interval.open) {
        throw new Error(`${label} closing time must be after opening time.`)
      }
      if (previousClose && interval.open < previousClose) {
        throw new Error(`${label} has overlapping time intervals.`)
      }
      previousClose = interval.close
    }
    payload[key] = sorted
  }
  return Object.keys(payload).length ? payload : null
}

export default function Settings() {
  const [tab, setTab] = useState('business')
  const [settings, setSettings] = useState(null)
  const [openingHours, setOpeningHours] = useState(() => normalizeOpeningHours(null))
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
      setOpeningHours(normalizeOpeningHours(business.data.opening_hours))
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

  function toggleDayOpen(dayKey) {
    setOpeningHours((current) => ({
      ...current,
      [dayKey]: current[dayKey]?.length ? [] : [{ open: '09:00', close: '17:00' }],
    }))
  }

  function updateDayInterval(dayKey, index, field, value) {
    setOpeningHours((current) => ({
      ...current,
      [dayKey]: (current[dayKey] || []).map((item, idx) =>
        idx === index ? { ...item, [field]: value } : item,
      ),
    }))
  }

  function addDayInterval(dayKey) {
    setOpeningHours((current) => {
      const existing = current[dayKey] || []
      const lastClose = existing[existing.length - 1]?.close || '13:00'
      const nextOpen = lastClose < '14:00' ? '14:00' : lastClose
      const nextClose = nextOpen < '18:00' ? '18:00' : '20:00'
      return {
        ...current,
        [dayKey]: [...existing, { open: nextOpen, close: nextClose }],
      }
    })
  }

  function removeDayInterval(dayKey, index) {
    setOpeningHours((current) => ({
      ...current,
      [dayKey]: (current[dayKey] || []).filter((_, idx) => idx !== index),
    }))
  }

  function copyMondayToWeekdays() {
    setOpeningHours((current) => {
      const monday = current.monday?.length
        ? current.monday.map((item) => ({ ...item }))
        : [{ open: '09:00', close: '17:00' }]
      return {
        ...current,
        monday,
        tuesday: monday.map((item) => ({ ...item })),
        wednesday: monday.map((item) => ({ ...item })),
        thursday: monday.map((item) => ({ ...item })),
        friday: monday.map((item) => ({ ...item })),
      }
    })
  }

  async function saveBusiness(event) {
    event.preventDefault()
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const opening_hours = buildOpeningHoursPayload(openingHours)
      const { data } = await api.patch('/admin/settings', {
        name: settings.name,
        logo_url: settings.logo_url || null,
        phone: settings.phone || null,
        address: settings.address || null,
        timezone: settings.timezone,
        opening_hours,
      })
      setSettings(data)
      setOpeningHours(normalizeOpeningHours(data.opening_hours))
      setNotice('Business profile saved.')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSaving(false)
    }
  }

  async function saveWebsite(event) {
    event.preventDefault()
    setSaving(true)
    setError('')
    setNotice('')
    try {
      if (settings.has_website === null || settings.has_website === undefined) {
        throw new Error('Choose whether your business has a website.')
      }
      if (settings.has_website && !settings.website_url?.trim()) {
        throw new Error('Enter your existing website address.')
      }
      if (!settings.has_website && typeof settings.customer_page_enabled !== 'boolean') {
        throw new Error('Choose whether you want a hosted ReceptionAI page.')
      }
      const { data } = await api.patch('/admin/settings', {
        has_website: settings.has_website,
        website_url: settings.has_website ? settings.website_url.trim() : null,
        customer_page_enabled: settings.has_website
          ? false
          : settings.customer_page_enabled,
      })
      setSettings(data)
      setNotice('Website preferences saved.')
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
      const { data } = await api.patch('/admin/settings', {
        appointment_policy: settings.appointment_policy || '',
        assistant_name: settings.assistant_name?.trim() || null,
        assistant_tone: settings.assistant_tone || 'professional',
        supported_languages: settings.supported_languages?.length
          ? settings.supported_languages
          : ['English'],
        escalation_rules: settings.escalation_rules || null,
        website_chat_enabled: Boolean(settings.website_chat_enabled),
        whatsapp_enabled: Boolean(settings.whatsapp_enabled),
      })
      setSettings(data)
      setNotice('Assistant settings saved.')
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
            <label className="form-grid-wide">Logo image URL<input type="url" value={settings.logo_url || ''} onChange={(event) => updateSettings('logo_url', event.target.value)} placeholder="https://example.com/logo.png" /><small className="field-help">Use a publicly accessible HTTPS image URL.</small></label>
            <label>Business phone<input value={settings.phone || ''} onChange={(event) => updateSettings('phone', event.target.value)} placeholder="Enter business phone number" /></label>
            <label className="form-grid-wide">Address<input value={settings.address || ''} onChange={(event) => updateSettings('address', event.target.value)} placeholder="Street, city, region" /></label>
            <label>Timezone<select value={settings.timezone || 'UTC'} onChange={(event) => updateSettings('timezone', event.target.value)} required>{!timezoneOptions.includes(settings.timezone) && <option value={settings.timezone}>{settings.timezone}</option>}{timezoneOptions.map((timezone) => <option key={timezone} value={timezone}>{timezone}</option>)}</select><small className="field-help">Used for appointment availability and reminders.</small></label>
            <div className="form-grid-wide opening-hours-field">
              <div className="opening-hours-header">
                <span className="opening-hours-title">Opening hours</span>
                <button type="button" className="opening-hours-copy" onClick={copyMondayToWeekdays}>
                  Copy Mon to Tue–Fri
                </button>
              </div>
              <div className="opening-hours-box">
                {weekdays.map(({ key, label }) => {
                  const intervals = openingHours[key] || []
                  const isOpen = intervals.length > 0
                  return (
                    <div className="opening-hours-row" key={key}>
                      <span className="opening-hours-day">{label}</span>
                      <button
                        type="button"
                        className={`toggle-button ${isOpen ? 'toggle-on' : ''}`}
                        onClick={() => toggleDayOpen(key)}
                      >
                        {isOpen ? 'Open' : 'Closed'}
                      </button>
                      {isOpen ? (
                        <div className="opening-hours-intervals">
                          {intervals.map((interval, index) => (
                            <div className="opening-hours-interval" key={index}>
                              <input
                                type="time"
                                aria-label={`${label} open time`}
                                value={interval.open}
                                onChange={(event) => updateDayInterval(key, index, 'open', event.target.value)}
                              />
                              <span className="opening-hours-sep">to</span>
                              <input
                                type="time"
                                aria-label={`${label} close time`}
                                value={interval.close}
                                onChange={(event) => updateDayInterval(key, index, 'close', event.target.value)}
                              />
                              {index === 0 ? (
                                <button
                                  type="button"
                                  className="opening-hours-mini-btn"
                                  title="Add break / second shift"
                                  onClick={() => addDayInterval(key)}
                                >
                                  +
                                </button>
                              ) : (
                                <button
                                  type="button"
                                  className="opening-hours-mini-btn"
                                  title="Remove shift"
                                  onClick={() => removeDayInterval(key, index)}
                                >
                                  ×
                                </button>
                              )}
                            </div>
                          ))}
                        </div>
                      ) : (
                        <span className="opening-hours-closed-text">Closed</span>
                      )}
                    </div>
                  )
                })}
              </div>
              <small className="field-help">Toggle days open or closed and pick your hours. Use + to add a split shift.</small>
            </div>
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
            <div className="panel-heading"><div><h2>Receptionist configuration</h2><p>Personalize its responses and choose which supported channels are active.</p></div><Sparkles size={18} /></div>
            <label>Assistant name<input value={settings?.assistant_name || ''} onChange={(event) => updateSettings('assistant_name', event.target.value)} maxLength={80} placeholder={`${settings?.name || 'Business'} Assistant`} /></label>
            <label>Tone
              <select value={settings?.assistant_tone || 'professional'} onChange={(event) => updateSettings('assistant_tone', event.target.value)}>
                <option value="professional">Professional</option>
                <option value="friendly">Friendly</option>
                <option value="warm">Warm</option>
                <option value="concise">Concise</option>
              </select>
            </label>
            <fieldset className="assistant-language-fieldset">
              <legend>Supported languages</legend>
              <div className="assistant-language-grid">
                {assistantLanguages.map((language) => {
                  const selectedLanguages = settings?.supported_languages?.length
                    ? settings.supported_languages
                    : ['English']
                  return (
                    <label className="assistant-language-option" key={language}>
                      <input
                        type="checkbox"
                        checked={selectedLanguages.includes(language)}
                        onChange={(event) => updateSettings(
                          'supported_languages',
                          event.target.checked
                            ? [...selectedLanguages, language]
                            : selectedLanguages.filter((item) => item !== language),
                        )}
                      />
                      {language}
                    </label>
                  )
                })}
              </div>
              <small className="field-help">Choose at least one. The assistant responds in a selected language when it recognizes one.</small>
            </fieldset>
            <label>Appointment policy<textarea value={settings?.appointment_policy || ''} onChange={(event) => updateSettings('appointment_policy', event.target.value)} rows={8} placeholder="For example: Please arrive 10 minutes early. New clients should bring..." /></label>
            <label>Human escalation guidance<textarea value={settings?.escalation_rules || ''} onChange={(event) => updateSettings('escalation_rules', event.target.value)} rows={4} maxLength={2000} placeholder="For example: For urgent scheduling changes, ask the customer to call during business hours." /></label>
            <small className="field-help">The assistant must not promise a human reply outside your configured business hours. Customers can use the chat’s Talk to a person action to request a handoff.</small>
            <fieldset className="assistant-channel-fieldset">
              <legend>Active customer channels</legend>
              <label className="assistant-channel-option">
                <input type="checkbox" checked={settings?.website_chat_enabled ?? true} onChange={(event) => updateSettings('website_chat_enabled', event.target.checked)} />
                <span><strong>Website chat</strong><small>Show the receptionist on the hosted customer page.</small></span>
              </label>
              <label className="assistant-channel-option">
                <input type="checkbox" checked={settings?.whatsapp_enabled ?? true} onChange={(event) => updateSettings('whatsapp_enabled', event.target.checked)} />
                <span><strong>WhatsApp</strong><small>Process inbound messages and send queued replies/reminders when connected.</small></span>
              </label>
            </fieldset>
            <small className="field-help">Email is not available in this build. Changes to channel availability stop new processing; they do not delete stored conversations.</small>
            <button className="button button-primary" disabled={saving}><Save size={16} />Save assistant settings</button>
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

      {tab === 'website' && settings && (
        <div className="settings-content-grid">
          <form className="panel settings-form" onSubmit={saveWebsite}>
            <div className="panel-heading"><div><h2>Website setup</h2><p>Choose how customers will find your ReceptionAI assistant.</p></div><Globe size={18} /></div>
            <label>Does your business already have a website?
              <select value={settings.has_website === true ? 'yes' : settings.has_website === false ? 'no' : ''} onChange={(event) => {
                const value = event.target.value
                setSettings((current) => ({
                  ...current,
                  has_website: value === '' ? null : value === 'yes',
                  website_url: value === 'yes' ? current.website_url : null,
                  customer_page_enabled: value === 'no' ? current.customer_page_enabled : null,
                }))
              }}>
                <option value="">Choose an option</option>
                <option value="yes">Yes, I have a website</option>
                <option value="no">No, I need a customer page</option>
              </select>
            </label>
            {settings.has_website === true && (
              <>
                <label>Business website URL<input type="url" value={settings.website_url || ''} onChange={(event) => updateSettings('website_url', event.target.value)} placeholder="https://example.com" required /></label>
                <p className="field-help">Your current website link is saved here. Website embedding is not configured yet; ReceptionAI can currently publish a hosted page when a business chooses that option.</p>
              </>
            )}
            {settings.has_website === false && (
              <label>Would you like ReceptionAI to publish a hosted customer page?
                <select value={settings.customer_page_enabled === true ? 'yes' : settings.customer_page_enabled === false ? 'no' : ''} onChange={(event) => {
                  const value = event.target.value
                  updateSettings('customer_page_enabled', value === '' ? null : value === 'yes')
                }}>
                  <option value="">Choose an option</option>
                  <option value="yes">Yes, publish my hosted page</option>
                  <option value="no">No, not right now</option>
                </select>
              </label>
            )}
            {settings.has_website === false && settings.customer_page_enabled === true && (
              <div className="website-preview-link"><strong>Your hosted customer page</strong><a href={`/b/${settings.slug}`} target="_blank" rel="noreferrer">{window.location.origin}/b/{settings.slug}</a><small>It uses your business profile, services, opening hours, FAQs, and assistant guidance.</small></div>
            )}
            <button className="button button-primary" disabled={saving}><Save size={16} />{saving ? 'Saving…' : 'Save website settings'}</button>
          </form>
          <section className="panel settings-form">
            <div className="panel-heading"><div><h2>Personalized from your settings</h2><p>Your hosted page and receptionist use the business information you already manage.</p></div><Sparkles size={18} /></div>
            <ul className="website-data-list">
              <li><strong>Business profile</strong><span>Name, logo, address, phone, and timezone</span></li>
              <li><strong>Services</strong><span>Active services, descriptions, duration, and prices</span></li>
              <li><strong>Opening hours and closures</strong><span>Used to display hours and check appointment availability</span></li>
              <li><strong>AI & FAQs</strong><span>Assistant policy and saved FAQ answers guide chat responses</span></li>
            </ul>
            <p className="field-help">The assistant can answer only from configured business information and its available tools. It does not claim a booking is confirmed unless the customer completes the booking flow.</p>
          </section>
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
