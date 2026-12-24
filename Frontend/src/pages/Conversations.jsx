import { useCallback, useEffect, useState } from 'react'
import { MessageCircle, Send, UserRound, X } from 'lucide-react'
import api, { getErrorMessage } from '../services/api'

const statusNames = { open: 'AI handling', human: 'Needs your reply', closed: 'Closed' }

export default function Conversations() {
  const [conversations, setConversations] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [messages, setMessages] = useState([])
  const [messageConversationId, setMessageConversationId] = useState(null)
  const [reply, setReply] = useState('')
  const [loading, setLoading] = useState(true)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')

  const loadConversations = useCallback(async () => {
    try {
      const { data } = await api.get('/admin/conversations')
      setConversations(data)
      setSelectedId((current) => current && data.some((item) => item.id === current) ? current : data[0]?.id || null)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setLoading(false)
    }
  }, [])

  const loadMessages = useCallback(async (conversationId) => {
    if (!conversationId) return
    try {
      const { data } = await api.get(`/admin/conversations/${conversationId}/messages`)
      setMessages(data)
      setMessageConversationId(conversationId)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }, [])

  // These effects synchronize the view with remote inbox data.
  // oxlint-disable-next-line react/set-state-in-effect
  useEffect(() => { loadConversations() }, [loadConversations])
  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect
    loadMessages(selectedId)
  }, [selectedId, loadMessages])
  useEffect(() => {
    const timer = window.setInterval(() => {
      loadConversations()
      if (selectedId) loadMessages(selectedId)
    }, 10000)
    return () => window.clearInterval(timer)
  }, [loadConversations, loadMessages, selectedId])

  const selected = conversations.find((item) => item.id === selectedId)
  const visibleMessages = messageConversationId === selectedId ? messages : []

  async function changeStatus(status) {
    setError('')
    try {
      const { data } = await api.patch(`/admin/conversations/${selectedId}`, { status })
      setConversations((items) => items.map((item) => item.id === data.id ? data : item))
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function sendReply(event) {
    event.preventDefault()
    if (!reply.trim()) return
    setSending(true)
    setError('')
    try {
      const { data } = await api.post(`/admin/conversations/${selectedId}/messages`, { content: reply.trim() })
      setMessages((items) => [...items, data])
      setReply('')
      await loadConversations()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="conversation-layout">
      <section className="panel conversation-list">
        <div className="conversation-list-head"><div><h2>Inbox</h2><p>{conversations.length} conversation{conversations.length === 1 ? '' : 's'}</p></div><MessageCircle size={19} /></div>
        {error && <div className="page-alert compact-alert" role="alert">{error}</div>}
        {loading ? <div className="page-loading">Loading conversations…</div> : conversations.length === 0 ? (
          <div className="empty-state"><div className="empty-icon"><MessageCircle size={20} /></div><strong>It’s quiet here</strong><p>Customer chats will appear in your inbox.</p></div>
        ) : (
          <div className="conversation-items">
            {conversations.map((conversation) => (
              <button
                className={`conversation-item ${selectedId === conversation.id ? 'conversation-item-active' : ''}`}
                key={conversation.id}
                onClick={() => setSelectedId(conversation.id)}
              >
                <span className="conversation-avatar">{conversation.customer_name.slice(0, 1).toUpperCase()}</span>
                <span className="conversation-item-copy">
                  <span className="conversation-item-top"><strong>{conversation.customer_name}</strong><small>{new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' }).format(new Date(conversation.created_at))}</small></span>
                  <span className="conversation-preview">{conversation.latest_message || 'No messages yet'}</span>
                  <span className={`conversation-status status-${conversation.status}`}>{statusNames[conversation.status] || conversation.status}</span>
                </span>
              </button>
            ))}
          </div>
        )}
      </section>

      <section className="panel conversation-thread">
        {selected ? (
          <>
            <header className="thread-header">
              <div className="thread-person"><span className="conversation-avatar"><UserRound size={17} /></span><span><strong>{selected.customer_name}</strong><small>Conversation #{selected.id}</small></span></div>
              <div className="thread-actions">
                <span className={`status-pill status-${selected.status}`}>{statusNames[selected.status]}</span>
                {selected.status === 'open' && <button className="button button-secondary button-small" onClick={() => changeStatus('human')}>Take over</button>}
                {selected.status !== 'closed' && <button className="icon-button" onClick={() => changeStatus('closed')} aria-label="Close conversation" title="Close conversation"><X size={17} /></button>}
                {selected.status === 'closed' && <button className="button button-secondary button-small" onClick={() => changeStatus('open')}>Reopen</button>}
              </div>
            </header>

            <div className="thread-messages">
              {visibleMessages.map((message) => (
                <div className={`message-row message-${message.sender}`} key={message.id}>
                  <div className="message-bubble">
                    <span className="message-sender">{message.sender === 'owner' ? 'You' : message.sender === 'assistant' ? 'ReceptionAI' : selected.customer_name}</span>
                    <p>{message.content}</p>
                    <time>{new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(new Date(message.created_at))}</time>
                  </div>
                </div>
              ))}
              {!visibleMessages.length && <div className="empty-state"><strong>No messages yet</strong></div>}
            </div>

            <form className="reply-form" onSubmit={sendReply}>
              <textarea value={reply} onChange={(event) => setReply(event.target.value)} placeholder={selected.status === 'closed' ? 'Reopen this conversation to reply' : 'Write a thoughtful reply…'} disabled={selected.status === 'closed'} rows={2} />
              <button className="button button-primary" disabled={sending || selected.status === 'closed' || !reply.trim()}><Send size={16} /> {sending ? 'Sending…' : 'Send reply'}</button>
            </form>
          </>
        ) : (
          <div className="thread-empty"><span className="empty-icon"><MessageCircle size={22} /></span><h2>Select a conversation</h2><p>Choose a customer chat to see its messages and reply.</p></div>
        )}
      </section>
    </div>
  )
}
