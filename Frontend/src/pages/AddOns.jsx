import { useEffect, useState } from 'react'
import { Check, PackagePlus, ShoppingCart } from 'lucide-react'
import api, { getErrorMessage } from '../services/api'

function formatInr(amount) {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(amount)
}

export default function AddOns() {
  const [addOns, setAddOns] = useState([])
  const [orders, setOrders] = useState([])
  const [requirements, setRequirements] = useState('')
  const [selectedCode, setSelectedCode] = useState('')
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function load() {
    try {
      const [catalogue, orderList] = await Promise.all([
        api.get('/admin/add-ons'),
        api.get('/admin/add-ons/orders'),
      ])
      setAddOns(catalogue.data)
      setOrders(orderList.data)
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  async function submitOrder(event) {
    event.preventDefault()
    if (!selectedCode) {
      setError('Select an add-on first.')
      return
    }
    setSubmitting(true)
    setError('')
    setNotice('')
    try {
      let parsedRequirements = {}
      if (requirements.trim()) {
        parsedRequirements = { notes: requirements.trim() }
      }
      await api.post('/admin/add-ons/orders', {
        add_on_code: selectedCode,
        requirements: parsedRequirements,
      })
      setRequirements('')
      setSelectedCode('')
      setNotice('Add-on request submitted. The platform team will review payment and fulfilment.')
      await load()
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setSubmitting(false)
    }
  }

  if (loading) return <div className="page-loading">Loading add-ons…</div>

  return (
    <div>
      {notice && <div className="page-notice" role="status">{notice}</div>}
      {error && <div className="page-alert" role="alert">{error}</div>}

      <section className="panel">
        <div className="panel-heading">
          <div>
            <span className="eyebrow">MODULAR SERVICES</span>
            <h2>Available add-ons</h2>
            <p>Purchase services without changing your core ReceptionAI plan.</p>
          </div>
        </div>
        <div className="subscription-plans-grid">
          {addOns.map((addOn) => (
            <article className="plan-card" key={addOn.id}>
              <div className="plan-card-top">
                <div className="plan-card-title-row">
                  <h3>{addOn.name}</h3>
                  {addOn.purchased && <span className="plan-badge"><Check size={12} /> Active</span>}
                </div>
                <p>{addOn.description}</p>
              </div>
              <div className="plan-price">
                <strong>{formatInr(addOn.price_inr)}</strong>
                <span>{addOn.billing_interval ? `/ ${addOn.billing_interval}` : ' one-time'}</span>
              </div>
              <button
                type="button"
                className="button button-secondary"
                disabled={addOn.purchased}
                onClick={() => setSelectedCode(addOn.code)}
              >
                <ShoppingCart size={15} />
                {addOn.purchased ? 'Purchased' : 'Request add-on'}
              </button>
            </article>
          ))}
        </div>
      </section>

      {selectedCode && (
        <section className="panel">
          <div className="panel-heading">
            <div>
              <span className="eyebrow">PURCHASE REQUEST</span>
              <h2>Submit requirements</h2>
            </div>
          </div>
          <form className="form-grid" onSubmit={submitOrder}>
            <label className="form-grid-wide">
              Requirements
              <textarea
                value={requirements}
                onChange={(event) => setRequirements(event.target.value)}
                rows={5}
                placeholder="Describe your pages, integrations, brand, or preferred setup."
              />
            </label>
            <div className="form-grid-wide">
              <button className="button button-primary" type="submit" disabled={submitting}>
                <PackagePlus size={15} />
                {submitting ? 'Submitting…' : 'Submit request'}
              </button>
              <button className="button button-secondary" type="button" onClick={() => setSelectedCode('')}>
                Cancel
              </button>
            </div>
          </form>
        </section>
      )}

      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2>Add-on orders</h2>
            <p>Requirements and fulfilment status.</p>
          </div>
        </div>
        {orders.length ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Add-on</th>
                  <th>Status</th>
                  <th>Payment</th>
                  <th>Amount</th>
                  <th>Requested</th>
                </tr>
              </thead>
              <tbody>
                {orders.map((order) => (
                  <tr key={order.id}>
                    <td>{order.add_on_name}</td>
                    <td><span className="status-pill status-human">{order.status.replaceAll('_', ' ')}</span></td>
                    <td>{order.payment_status}</td>
                    <td>{formatInr(order.amount_inr)}</td>
                    <td>{new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(order.created_at))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-inline">No add-on orders yet.</div>
        )}
      </section>
    </div>
  )
}
