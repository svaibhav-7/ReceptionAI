import { useEffect, useRef, useState } from 'react'
import { CalendarDays, Check, ChevronLeft, MessageCircle, Phone, Send, Sparkles, X } from 'lucide-react'
import api, { getErrorMessage } from '../services/api'
import { dateKeyAt, formatDateTime } from '../utils/dateTime'

function readChat(businessId) {
  try {
    const saved = sessionStorage.getItem(`receptionai_chat_${businessId}`)
    return saved ? JSON.parse(saved) : null
  } catch {
    return null
  }
}

export default function ChatWidget({ businessId, business: suppliedBusiness }) {
  const saved = readChat(businessId)
  const [business, setBusiness] = useState(suppliedBusiness || null)
  const [services, setServices] = useState([])
  const [open, setOpen] = useState(false)
  const [bookingOpen, setBookingOpen] = useState(false)
  const [messages, setMessages] = useState(saved?.messages || [])
  const [conversationId, setConversationId] = useState(saved?.conversationId || null)
  const [conversationToken, setConversationToken] = useState(saved?.conversationToken || null)
  const [conversationStatus, setConversationStatus] = useState(saved?.status || 'open')
  const [lastMessageId, setLastMessageId] = useState(saved?.lastMessageId || 0)
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [supportPhone, setSupportPhone] = useState('')
  const [selectedService, setSelectedService] = useState('')
  const [bookingDate, setBookingDate] = useState('')
  const [slots, setSlots] = useState([])
  const [selectedSlot, setSelectedSlot] = useState('')
  const [availabilityMessage, setAvailabilityMessage] = useState('')
  const [loadingSlots, setLoadingSlots] = useState(false)
  const [booking, setBooking] = useState(false)
  const [bookingResult, setBookingResult] = useState(null)
  const [today, setToday] = useState(() => new Date().toISOString().slice(0, 10))
  const feedRef = useRef(null)
  const assistantName = business?.assistant_name?.trim()
    || `${business?.name || 'ReceptionAI'} Assistant`

  useEffect(() => {
    let active = true
    async function loadPublicInfo() {
      try {
        const [businessResult, serviceResult] = await Promise.all([
          suppliedBusiness ? Promise.resolve({ data: suppliedBusiness }) : api.get(`/public/businesses/${businessId}`),
          api.get(`/public/businesses/${businessId}/services`),
        ])
        if (active) {
          setBusiness(businessResult.data)
          setServices(serviceResult.data)
          setSupportPhone(businessResult.data.phone || '')
          setToday(dateKeyAt(new Date().toISOString(), businessResult.data.timezone || 'UTC'))
        }
      } catch (requestError) {
        if (active) setError(getErrorMessage(requestError))
      }
    }
    loadPublicInfo()
    return () => { active = false }
  }, [businessId, suppliedBusiness])

  useEffect(() => {
    sessionStorage.setItem(`receptionai_chat_${businessId}`, JSON.stringify({
      conversationId,
      conversationToken,
      status: conversationStatus,
      lastMessageId,
      messages,
    }))
  }, [businessId, conversationId, conversationToken, conversationStatus, lastMessageId, messages])

  useEffect(() => {
    if (!open || !feedRef.current) return
    feedRef.current.scrollTop = feedRef.current.scrollHeight
  }, [open, messages, sending, bookingOpen])

  useEffect(() => {
    if (!open || conversationStatus !== 'human' || !conversationId || !conversationToken) return undefined
    const timer = window.setInterval(async () => {
      try {
        const { data } = await api.get(`/chatbot/conversations/${conversationId}/messages`, {
          headers: { 'X-Conversation-Token': conversationToken },
          params: { after_id: lastMessageId },
        })
        if (data.length) {
          setMessages((items) => [...items, ...data.map((item) => ({ sender: 'owner', content: item.content }))])
          setLastMessageId(data[data.length - 1].id)
        }
      } catch (requestError) {
        setError(getErrorMessage(requestError))
      }
    }, 4000)
    return () => window.clearInterval(timer)
  }, [open, conversationStatus, conversationId, conversationToken, lastMessageId])

  useEffect(() => {
    if (!bookingOpen || !selectedService || !bookingDate) return undefined
    let active = true
    api.get('/appointments/availability', {
      params: { business_id: businessId, service_id: selectedService, date: bookingDate },
    }).then(({ data }) => {
      if (!active) return
      setSlots(data.available_slots || [])
      setSelectedSlot('')
      setAvailabilityMessage(
        !data.configured
          ? 'Booking hours are not configured yet. Please contact the business.'
          : data.closed
            ? 'The business is closed on this date.'
            : data.available_slots.length
              ? ''
              : 'No appointment times are available. Try another date.',
      )
    }).catch((requestError) => {
      if (active) {
        setSlots([])
        setAvailabilityMessage(getErrorMessage(requestError))
      }
    }).finally(() => {
      if (active) setLoadingSlots(false)
    })
    return () => { active = false }
  }, [bookingOpen, businessId, selectedService, bookingDate])

  async function sendMessage(event) {
    event.preventDefault()
    const content = input.trim()
    if (!content || sending) return
    setError('')
    setSending(true)
    try {
      const { data } = await api.post(`/chatbot/${businessId}/message`, {
        message: content,
        ...(conversationId && conversationToken ? {
          conversation_id: conversationId,
          conversation_token: conversationToken,
        } : {}),
      })
      setConversationId(data.conversation_id)
      if (data.conversation_token) setConversationToken(data.conversation_token)
      setConversationStatus(data.conversation_status)
      setMessages((items) => [...items, { sender: 'customer', content }, { sender: 'assistant', content: data.reply }])
      setInput('')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSending(false)
    }
  }

  async function requestHuman() {
    if (!conversationId || !conversationToken) {
      setError('Send a message first so the business can find your conversation.')
      return
    }
    setError('')
    try {
      const { data } = await api.post(
        `/chatbot/conversations/${conversationId}/handoff`,
        { reason: 'Customer requested human support.' },
        { headers: { 'X-Conversation-Token': conversationToken } },
      )
      setConversationStatus(data.status)
      if (data.support_phone) setSupportPhone(data.support_phone)
      setMessages((items) => [...items, { sender: 'assistant', content: 'I’ve let the business team know you’d like a person to help. You can leave a message here, and they’ll reply as soon as they can.' }])
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function bookAppointment(event) {
    event.preventDefault()
    if (!selectedSlot) return
    setBooking(true)
    setError('')
    try {
      const form = new FormData(event.currentTarget)
      const { data } = await api.post('/appointments', {
        business_id: Number(businessId),
        service_id: Number(selectedService),
        customer_name: form.get('customer_name'),
        customer_phone: form.get('customer_phone'),
        customer_email: form.get('customer_email') || null,
        start_time: selectedSlot,
      })
      setBookingResult(data)
      setBookingOpen(false)
      setMessages((items) => [...items, { sender: 'assistant', content: `Your ${services.find((service) => service.id === Number(selectedService))?.name || 'appointment'} is confirmed. Your booking reference is #${data.id}.` }])
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setBooking(false)
    }
  }

  async function copyToken() {
    if (bookingResult?.management_token) {
      try {
        await navigator.clipboard.writeText(bookingResult.management_token)
        setError('Management key copied.')
      } catch {
        setError('Copy was blocked. Select and copy the management key above.')
      }
    }
  }

  function openBooking() {
    setBookingOpen(true)
    if (selectedService && bookingDate) setLoadingSlots(true)
    setError('')
  }

  function changeService(value) {
    setSelectedService(value)
    setSlots([])
    setSelectedSlot('')
    setAvailabilityMessage('')
    setLoadingSlots(Boolean(value && bookingDate))
  }

  function changeBookingDate(value) {
    setBookingDate(value)
    setSlots([])
    setSelectedSlot('')
    setAvailabilityMessage('')
    setLoadingSlots(Boolean(value && selectedService))
  }

  return (
    <div className="chat-widget">
      {open && (
        <section className="chat-panel" aria-label={`${business?.name || 'Business'} chat`}>
          <header className="chat-header">
            {bookingOpen ? (
              <button className="chat-header-back" onClick={() => setBookingOpen(false)} aria-label="Back to chat"><ChevronLeft size={19} /></button>
            ) : <span className="chat-brand-icon"><Sparkles size={17} /></span>}
            <div className="chat-header-copy"><strong>{bookingOpen ? 'Book an appointment' : assistantName}</strong><small>{bookingOpen ? 'Choose a service and a time' : conversationStatus === 'human' ? 'A member of the team will reply' : 'Usually replies right away'}</small></div>
            <button className="chat-close" onClick={() => setOpen(false)} aria-label="Close chat"><X size={18} /></button>
          </header>

          <div className="chat-feed" ref={feedRef}>
            {bookingOpen ? (
              bookingResult ? (
                <div className="booking-confirmation">
                  <span className="booking-check"><Check size={24} /></span>
                  <h3>You’re all booked.</h3>
                  <p>Keep this management key somewhere safe. It is shown only once and is needed to manage your appointment.</p>
                  <div className="management-token"><code>{bookingResult.management_token}</code><button onClick={copyToken} aria-label="Copy management key">Copy</button></div>
                  {error && <div className="chat-error" role="status">{error}</div>}
                  <button className="button button-secondary" onClick={() => { setBookingResult(null); setBookingOpen(false) }}>Back to chat</button>
                </div>
              ) : (
                <form className="booking-form" onSubmit={bookAppointment}>
                  <label>Service<select value={selectedService} onChange={(event) => changeService(event.target.value)} required><option value="">Choose a service</option>{services.map((service) => <option value={service.id} key={service.id}>{service.name} · {service.duration_minutes} min · {Number(service.price).toFixed(2)}</option>)}</select></label>
                  <label>Date<input type="date" min={today} value={bookingDate} onChange={(event) => changeBookingDate(event.target.value)} required /></label>
                  {selectedService && bookingDate && (
                    <label>Available time
                      <select value={selectedSlot} onChange={(event) => setSelectedSlot(event.target.value)} disabled={loadingSlots || !slots.length} required>
                        <option value="">{loadingSlots ? 'Checking availability…' : 'Choose a time'}</option>
                        {slots.map((slot) => <option key={slot} value={slot}>{formatDateTime(slot, business?.timezone || 'UTC')}</option>)}
                      </select>
                      {availabilityMessage && <small className="availability-note">{availabilityMessage}</small>}
                    </label>
                  )}
                  <div className="booking-divider" />
                  <label>Your name<input name="customer_name" autoComplete="name" required /></label>
                  <label>Phone number<input name="customer_phone" type="tel" autoComplete="tel" required /></label>
                  <label>Email <span className="optional-label">optional</span><input name="customer_email" type="email" autoComplete="email" /></label>
                  {error && <div className="chat-error" role="alert">{error}</div>}
                  <button className="button button-primary booking-submit" disabled={booking || !selectedSlot}>{booking ? 'Confirming…' : 'Confirm appointment'}<CalendarDays size={15} /></button>
                </form>
              )
            ) : (
              <>
                <div className="chat-welcome">
                  <span className="chat-welcome-icon"><Sparkles size={18} /></span>
                  <strong>Hi there, I’m {assistantName}. How can I help?</strong>
                  <p>Ask me a question, or book a time that works for you.</p>
                  <button onClick={openBooking} disabled={!services.length}><CalendarDays size={14} />Book an appointment</button>
                  {!services.length && <small>Online booking is not set up yet.</small>}
                </div>
                {messages.map((message, index) => (
                  <div key={`${message.sender}-${index}`} className={`chat-message chat-message-${message.sender}`}>
                    <p>{message.content}</p>
                  </div>
                ))}
                {sending && <div className="chat-message chat-message-assistant chat-typing"><i /><i /><i /></div>}
                {conversationStatus === 'human' && <div className="human-note"><span />A person from the team will reply here.</div>}
                {bookingResult && (
                  <div className="chat-success"><Check size={15} />Booking #{bookingResult.id} confirmed. <button onClick={() => setBookingOpen(true)}>View key</button></div>
                )}
              </>
            )}
          </div>

          {!bookingOpen && (
            <div className="chat-bottom">
              {error && <div className="chat-error" role="alert">{error}</div>}
              <form className="chat-compose" onSubmit={sendMessage}>
                <input value={input} onChange={(event) => setInput(event.target.value)} placeholder="Write a message…" aria-label="Message" disabled={sending} />
                <button type="submit" disabled={!input.trim() || sending} aria-label="Send message"><Send size={17} /></button>
              </form>
              <div className="chat-quick-actions">
                <button onClick={openBooking} disabled={!services.length}><CalendarDays size={13} />Book a visit</button>
                <button onClick={requestHuman} disabled={conversationStatus === 'human'}><MessageCircle size={13} />{conversationStatus === 'human' ? 'Human requested' : 'Talk to a person'}</button>
                {supportPhone && <a href={`tel:${supportPhone}`}><Phone size={13} />Call</a>}
              </div>
              <div className="chat-powered">Powered by <strong>ReceptionAI</strong></div>
            </div>
          )}
        </section>
      )}
      <button className={`chat-launcher ${open ? 'chat-launcher-active' : ''}`} onClick={() => setOpen((value) => !value)} aria-label={open ? 'Close chat' : 'Open chat'}>
        {open ? <X size={22} /> : <><MessageCircle size={21} /><span>Chat with us</span></>}
      </button>
    </div>
  )
}
