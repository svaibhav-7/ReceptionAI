import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Archive,
  ArchiveRestore,
  Bot,
  Calendar,
  Check,
  CheckCheck,
  Globe,
  Mail,
  MessageCircle,
  Phone,
  RotateCcw,
  Search,
  Send,
  Sparkles,
  Trash2,
  UserCheck,
  UserRound,
  X,
} from 'lucide-react'
import api, { getErrorMessage } from '../services/api'

const statusNames = {
  open: 'AI handling',
  human: 'Needs your reply',
  resolved: 'Resolved',
  closed: 'Closed',
}

const channelMeta = {
  whatsapp: { label: 'WhatsApp', icon: MessageCircle },
  email: { label: 'Email', icon: Mail },
  web: { label: 'Website', icon: Globe },
}

const inboxViews = [
  { id: 'inbox', label: 'Inbox' },
  { id: 'unread', label: 'Unread' },
  { id: 'human', label: 'Takeover' },
  { id: 'resolved', label: 'Resolved' },
  { id: 'archived', label: 'Archived' },
  { id: 'trash', label: 'Trash' },
]

export default function Conversations() {
  const [conversations, setConversations] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [messages, setMessages] = useState([])
  const [messageConversationId, setMessageConversationId] = useState(null)
  const [customerDetail, setCustomerDetail] = useState(null)
  const [loadingCustomer, setLoadingCustomer] = useState(false)
  const [channelFilter, setChannelFilter] = useState('all')
  const [viewFilter, setViewFilter] = useState('inbox')
  const [searchTerm, setSearchTerm] = useState('')
  const [reply, setReply] = useState('')
  const [summaryDraft, setSummaryDraft] = useState('')
  const [editingSummary, setEditingSummary] = useState(false)
  const [summarizing, setSummarizing] = useState(false)
  const [confirmPermanentDeleteId, setConfirmPermanentDeleteId] = useState(null)
  const [loading, setLoading] = useState(true)
  const [sending, setSending] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const queryParams = useMemo(() => {
    const params = {
      channel: channelFilter,
      search: searchTerm.trim() || undefined,
    }
    if (viewFilter === 'trash') {
      params.include_deleted = true
    } else if (viewFilter === 'archived') {
      params.archived = true
    } else {
      params.archived = false
      if (viewFilter === 'unread') params.status = 'unread'
      else if (viewFilter === 'human') params.status = 'human'
      else if (viewFilter === 'resolved') params.status = 'resolved'
    }
    return params
  }, [channelFilter, viewFilter, searchTerm])

  const loadConversations = useCallback(async () => {
    try {
      const { data } = await api.get('/admin/conversations', { params: queryParams })
      setConversations(data)
      setSelectedId((current) =>
        current && data.some((item) => item.id === current) ? current : data[0]?.id || null,
      )
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setLoading(false)
    }
  }, [queryParams])

  const loadMessages = useCallback(async (conversationId) => {
    if (!conversationId) return
    try {
      const { data } = await api.get(`/admin/conversations/${conversationId}/messages`)
      setMessages(data)
      setMessageConversationId(conversationId)
      setConversations((items) =>
        items.map((item) =>
          item.id === conversationId ? { ...item, unread_count: 0 } : item,
        ),
      )
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }, [])

  // Synchronize inbox list and active thread with backend.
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

  const selected = conversations.find((item) => item.id === selectedId) || null
  const visibleMessages = messageConversationId === selectedId ? messages : []

  useEffect(() => {
    let active = true
    async function loadCustomer(customerId) {
      setLoadingCustomer(true)
      try {
        const { data } = await api.get(`/admin/customers/${customerId}`)
        if (active) setCustomerDetail(data)
      } catch {
        if (active) setCustomerDetail(null)
      } finally {
        if (active) setLoadingCustomer(false)
      }
    }
    if (selected?.customer_id) {
      // oxlint-disable-next-line react/set-state-in-effect
      loadCustomer(selected.customer_id)
    }
    return () => { active = false }
  }, [selected?.customer_id, selected?.id])

  const visibleCustomerDetail =
    selected?.customer_id && customerDetail?.id === selected.customer_id ? customerDetail : null

  const totalUnread = useMemo(
    () => conversations.reduce((sum, item) => sum + (item.unread_count || 0), 0),
    [conversations],
  )

  async function patchConversation(payload, successMessage) {
    if (!selected) return
    setError('')
    try {
      const { data } = await api.patch(`/admin/conversations/${selected.id}`, payload)
      setConversations((items) => items.map((item) => (item.id === data.id ? data : item)))
      if (successMessage) setNotice(successMessage)
      await loadConversations()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function sendReply(event) {
    event.preventDefault()
    if (!reply.trim() || !selected) return
    setSending(true)
    setError('')
    try {
      const { data } = await api.post(`/admin/conversations/${selected.id}/messages`, {
        content: reply.trim(),
      })
      setMessages((items) => [...items, data])
      setReply('')
      setNotice('Reply sent — human takeover is active.')
      await loadConversations()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSending(false)
    }
  }

  async function generateSummary() {
    if (!selected) return
    setSummarizing(true)
    setError('')
    try {
      const { data } = await api.post(`/admin/conversations/${selected.id}/summary`)
      setConversations((items) =>
        items.map((item) =>
          item.id === selected.id
            ? { ...item, summary: data.summary, summary_updated_at: data.summary_updated_at }
            : item,
        ),
      )
      setSummaryDraft(data.summary)
      setNotice('Conversation summary updated.')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSummarizing(false)
    }
  }

  async function saveSummaryEdit(event) {
    event.preventDefault()
    await patchConversation({ summary: summaryDraft }, 'Summary saved.')
    setEditingSummary(false)
  }

  async function moveToTrash() {
    if (!selected) return
    setError('')
    try {
      await api.delete(`/admin/conversations/${selected.id}`)
      setNotice('Moved to Trash (30-day retention).')
      await loadConversations()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function restoreFromTrash() {
    if (!selected) return
    setError('')
    try {
      await api.post(`/admin/conversations/${selected.id}/restore`)
      setNotice('Conversation restored from Trash.')
      await loadConversations()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  async function deletePermanently() {
    if (!selected) return
    setError('')
    try {
      await api.delete(`/admin/conversations/${selected.id}`, { params: { permanent: true } })
      setConfirmPermanentDeleteId(null)
      setNotice('Conversation permanently deleted.')
      await loadConversations()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    }
  }

  const selectedChannel = channelMeta[selected?.channel] || channelMeta.web
  const SelectedChannelIcon = selectedChannel.icon

  return (
    <div className="crm-inbox-layout">
      {/* Left column: Search, Filters & Conversation List */}
      <section className="panel conversation-list">
        <div className="conversation-list-head">
          <div>
            <h2>CRM Inbox</h2>
            <p>
              {conversations.length} conversation{conversations.length === 1 ? '' : 's'}
              {totalUnread > 0 ? ` · ${totalUnread} unread` : ''}
            </p>
          </div>
          <MessageCircle size={19} />
        </div>

        <div className="conversation-filter-bar">
          <div className="inbox-search-wrap">
            <Search size={13} className="inbox-search-icon" />
            <input
              aria-label="Search conversations"
              placeholder="Search customer name or phone"
              value={searchTerm}
              onChange={(event) => setSearchTerm(event.target.value)}
            />
            {searchTerm && (
              <button
                type="button"
                className="inbox-search-clear"
                aria-label="Clear search"
                onClick={() => setSearchTerm('')}
              >
                <X size={12} />
              </button>
            )}
          </div>

          <div className="inbox-channel-pills" role="group" aria-label="Filter by channel">
            {[
              { id: 'all', label: 'All' },
              { id: 'whatsapp', label: 'WhatsApp' },
              { id: 'web', label: 'Website' },
              { id: 'email', label: 'Email' },
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                className={`inbox-pill ${channelFilter === item.id ? 'is-active' : ''}`}
                onClick={() => setChannelFilter(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>

          <div className="inbox-view-tabs" role="tablist" aria-label="Inbox views">
            {inboxViews.map((item) => (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={viewFilter === item.id}
                className={`inbox-view-tab ${viewFilter === item.id ? 'is-active' : ''}`}
                onClick={() => setViewFilter(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>

        {error && <div className="page-alert compact-alert" role="alert">{error}</div>}
        {notice && (
          <div className="inbox-notice" role="status">
            <span>{notice}</span>
            <button type="button" aria-label="Dismiss" onClick={() => setNotice('')}><X size={12} /></button>
          </div>
        )}

        {loading ? (
          <div className="page-loading">Loading conversations…</div>
        ) : conversations.length === 0 ? (
          <div className="empty-state">
            <div className="empty-icon"><MessageCircle size={20} /></div>
            <strong>No conversations found</strong>
            <p>Try switching channel/view filters or clearing your search.</p>
          </div>
        ) : (
          <div className="conversation-items">
            {conversations.map((conversation) => {
              const ch = channelMeta[conversation.channel] || channelMeta.web
              const isUnread = (conversation.unread_count || 0) > 0
              return (
                <button
                  className={`conversation-item ${selectedId === conversation.id ? 'conversation-item-active' : ''} ${isUnread ? 'conversation-item-unread' : ''}`}
                  key={conversation.id}
                  onClick={() => setSelectedId(conversation.id)}
                >
                  <span className={`conversation-avatar channel-avatar channel-${conversation.channel || 'web'}`}>
                    {conversation.customer_name.slice(0, 1).toUpperCase()}
                  </span>
                  <span className="conversation-item-copy">
                    <span className="conversation-item-top">
                      <strong>{conversation.customer_name}</strong>
                      <span className="conversation-item-time">
                        {isUnread && <span className="unread-badge">{conversation.unread_count}</span>}
                        <small>
                          {new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' }).format(
                            new Date(conversation.last_message_at || conversation.created_at),
                          )}
                        </small>
                      </span>
                    </span>
                    {conversation.customer_phone && (
                      <span className="conversation-customer-phone">{conversation.customer_phone}</span>
                    )}
                    <span className="conversation-preview">
                      {conversation.latest_message || 'No messages yet'}
                    </span>
                    <span className="conversation-meta">
                      <span className={`conversation-channel channel-label-${conversation.channel || 'web'}`}>
                        {ch.label}
                      </span>
                      <span className={`conversation-status status-${conversation.status}`}>
                        {statusNames[conversation.status] || conversation.status}
                      </span>
                    </span>
                  </span>
                </button>
              )
            })}
          </div>
        )}
      </section>

      {/* Center column: Thread & AI-to-human handover */}
      <section className="panel conversation-thread">
        {selected ? (
          <>
            <header className="thread-header">
              <div className="thread-person">
                <span className={`conversation-avatar channel-avatar channel-${selected.channel || 'web'}`}>
                  <SelectedChannelIcon size={16} />
                </span>
                <span>
                  <strong>{selected.customer_name}</strong>
                  <small>
                    {selectedChannel.label}
                    {selected.customer_phone ? ` · ${selected.customer_phone}` : ''}
                    {` · #${selected.id}`}
                  </small>
                </span>
              </div>

              <div className="thread-actions">
                <span className={`status-pill status-${selected.status}`}>
                  {statusNames[selected.status] || selected.status}
                </span>

                {!selected.deleted_at ? (
                  <>
                    {selected.status === 'open' && (
                      <button
                        type="button"
                        className="button button-primary button-small"
                        onClick={() => patchConversation({ status: 'human' }, 'Human takeover enabled. AI replies are paused.')}
                      >
                        <UserCheck size={14} /> Take over
                      </button>
                    )}
                    {selected.status === 'human' && (
                      <button
                        type="button"
                        className="button button-secondary button-small"
                        onClick={() => patchConversation({ status: 'open' }, 'Handed back to AI Receptionist.')}
                      >
                        <Bot size={14} /> Hand back to AI
                      </button>
                    )}
                    {selected.status !== 'resolved' && selected.status !== 'closed' && (
                      <button
                        type="button"
                        className="button button-secondary button-small"
                        onClick={() => patchConversation({ status: 'resolved' }, 'Conversation marked as resolved.')}
                      >
                        <CheckCheck size={14} /> Mark resolved
                      </button>
                    )}
                    {(selected.status === 'resolved' || selected.status === 'closed') && (
                      <button
                        type="button"
                        className="button button-secondary button-small"
                        onClick={() => patchConversation({ status: 'open' }, 'Conversation reopened for AI handling.')}
                      >
                        <RotateCcw size={14} /> Reopen
                      </button>
                    )}
                    <button
                      type="button"
                      className="icon-button"
                      onClick={() =>
                        patchConversation(
                          { is_archived: !selected.is_archived },
                          selected.is_archived ? 'Conversation unarchived.' : 'Conversation archived.',
                        )
                      }
                      aria-label={selected.is_archived ? 'Unarchive conversation' : 'Archive conversation'}
                      title={selected.is_archived ? 'Unarchive' : 'Archive'}
                    >
                      {selected.is_archived ? <ArchiveRestore size={16} /> : <Archive size={16} />}
                    </button>
                    <button
                      type="button"
                      className="icon-button danger-icon-btn"
                      onClick={moveToTrash}
                      aria-label="Delete conversation"
                      title="Move to Trash (30-day retention)"
                    >
                      <Trash2 size={16} />
                    </button>
                  </>
                ) : (
                  <>
                    <button
                      type="button"
                      className="button button-secondary button-small"
                      onClick={restoreFromTrash}
                    >
                      <RotateCcw size={14} /> Restore
                    </button>
                    {confirmPermanentDeleteId === selected.id ? (
                      <div className="inline-confirm-group">
                        <button
                          type="button"
                          className="button button-small danger-solid-btn"
                          onClick={deletePermanently}
                        >
                          Confirm delete
                        </button>
                        <button
                          type="button"
                          className="button button-secondary button-small"
                          onClick={() => setConfirmPermanentDeleteId(null)}
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        className="button button-small danger-solid-btn"
                        onClick={() => setConfirmPermanentDeleteId(selected.id)}
                      >
                        <Trash2 size={14} /> Delete forever
                      </button>
                    )}
                  </>
                )}
              </div>
            </header>

            {selected.deleted_at ? (
              <div className="handover-banner banner-trash">
                <Trash2 size={14} />
                <span>
                  In Trash — retention until{' '}
                  {selected.retention_until
                    ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(selected.retention_until))
                    : '30 days'}. Restore to continue replying.
                </span>
              </div>
            ) : selected.status === 'human' ? (
              <div className="handover-banner banner-human">
                <UserCheck size={14} />
                <span>Human takeover active — AI replies are paused. You are responding personally.</span>
              </div>
            ) : selected.status === 'open' ? (
              <div className="handover-banner banner-ai">
                <Bot size={14} />
                <span>AI Receptionist is handling this chat. Click Take over or send a reply to step in.</span>
              </div>
            ) : null}

            <div className="thread-messages">
              {visibleMessages.map((message) => (
                <div className={`message-row message-${message.sender}`} key={message.id}>
                  <div className="message-bubble">
                    <span className="message-sender">
                      {message.sender === 'owner'
                        ? 'You (Owner)'
                        : message.sender === 'assistant'
                          ? 'ReceptionAI'
                          : selected.customer_name}
                    </span>
                    <p>{message.content}</p>
                    <time>
                      {new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(
                        new Date(message.created_at),
                      )}
                    </time>
                  </div>
                </div>
              ))}
              {!visibleMessages.length && <div className="empty-state"><strong>No messages yet</strong></div>}
            </div>

            <form className="reply-form" onSubmit={sendReply}>
              <textarea
                value={reply}
                onChange={(event) => setReply(event.target.value)}
                placeholder={
                  selected.deleted_at
                    ? 'Restore this conversation to reply'
                    : selected.status === 'closed'
                      ? 'Reopen this conversation to reply'
                      : 'Write a personal reply (automatically switches to human takeover)…'
                }
                disabled={selected.status === 'closed' || Boolean(selected.deleted_at)}
                rows={2}
              />
              <button
                className="button button-primary"
                disabled={sending || selected.status === 'closed' || Boolean(selected.deleted_at) || !reply.trim()}
              >
                <Send size={16} /> {sending ? 'Sending…' : 'Send reply'}
              </button>
            </form>
          </>
        ) : (
          <div className="thread-empty">
            <span className="empty-icon"><MessageCircle size={22} /></span>
            <h2>Select a conversation</h2>
            <p>Choose a customer chat to view its summary, details, and reply.</p>
          </div>
        )}
      </section>

      {/* Right column: CRM Customer Details, Summary & Appointment History */}
      <aside className="panel crm-sidebar">
        {selected ? (
          <>
            <div className="crm-card">
              <div className="crm-card-head">
                <h3>Customer details</h3>
                <UserRound size={15} />
              </div>
              <div className="crm-customer-name">{selected.customer_name}</div>
              <div className="crm-detail-list">
                <div>
                  <Phone size={13} />
                  <span>{selected.customer_phone || visibleCustomerDetail?.phone || 'No phone on file'}</span>
                </div>
                <div>
                  <Mail size={13} />
                  <span>{selected.customer_email || visibleCustomerDetail?.email || 'No email on file'}</span>
                </div>
                <div>
                  <SelectedChannelIcon size={13} />
                  <span>Channel: {selectedChannel.label}</span>
                </div>
              </div>
            </div>

            <div className="crm-card">
              <div className="crm-card-head">
                <h3>Conversation summary</h3>
                <div className="crm-summary-actions">
                  <button
                    type="button"
                    className="crm-link-btn"
                    disabled={summarizing}
                    onClick={generateSummary}
                  >
                    <Sparkles size={12} /> {summarizing ? 'Summarizing…' : selected.summary ? 'Refresh' : 'Summarize'}
                  </button>
                  {!editingSummary && (
                    <button
                      type="button"
                      className="crm-link-btn"
                      onClick={() => {
                        setSummaryDraft(selected.summary || '')
                        setEditingSummary(true)
                      }}
                    >
                      Edit
                    </button>
                  )}
                </div>
              </div>
              {editingSummary ? (
                <form className="crm-summary-form" onSubmit={saveSummaryEdit}>
                  <textarea
                    rows={4}
                    value={summaryDraft}
                    onChange={(event) => setSummaryDraft(event.target.value)}
                    placeholder="Add notes or a summary for this conversation…"
                  />
                  <div className="crm-summary-form-actions">
                    <button type="button" className="button button-secondary button-small" onClick={() => setEditingSummary(false)}>
                      Cancel
                    </button>
                    <button className="button button-primary button-small">
                      <Check size={12} /> Save
                    </button>
                  </div>
                </form>
              ) : (
                <p className="crm-summary-text">
                  {selected.summary || 'No summary yet. Click Summarize to generate one from the chat history.'}
                </p>
              )}
            </div>

            <div className="crm-card crm-appointments-card">
              <div className="crm-card-head">
                <h3>Appointment history</h3>
                <Calendar size={15} />
              </div>
              {loadingCustomer ? (
                <p className="crm-muted">Loading appointments…</p>
              ) : visibleCustomerDetail?.appointments?.length ? (
                <div className="crm-appointment-list">
                  {visibleCustomerDetail.appointments.map((appt) => (
                    <div className="crm-appointment-item" key={appt.id}>
                      <div>
                        <strong>{appt.service_name}</strong>
                        <small>
                          {new Intl.DateTimeFormat(undefined, {
                            month: 'short',
                            day: 'numeric',
                            hour: 'numeric',
                            minute: '2-digit',
                          }).format(new Date(appt.start_time))}
                        </small>
                      </div>
                      <span className={`status-pill status-${appt.status}`}>{appt.status}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="crm-muted">No appointments recorded for this customer yet.</p>
              )}
            </div>
          </>
        ) : (
          <div className="crm-empty">
            <UserRound size={20} />
            <p>Customer profile, AI summary, and appointment history appear here.</p>
          </div>
        )}
      </aside>
    </div>
  )
}
