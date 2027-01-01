import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  Check,
  CreditCard,
  ShieldCheck,
  Sparkles,
  X,
  Zap,
} from 'lucide-react'
import api, { getErrorMessage } from '../services/api'

let razorpayScriptPromise

function formatInr(amount) {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(amount)
}

function loadRazorpayScript() {
  if (window.Razorpay) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = 'https://checkout.razorpay.com/v1/checkout.js'
    script.async = true
    script.onload = () => (window.Razorpay ? resolve() : reject(new Error('Razorpay failed to load.')))
    script.onerror = () => reject(new Error('Could not load Razorpay Checkout.'))
    document.head.appendChild(script)
  })
}

function loadRazorpayCheckout() {
  if (window.Razorpay) return Promise.resolve()
  if (razorpayScriptPromise) return razorpayScriptPromise

  razorpayScriptPromise = new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = 'https://checkout.razorpay.com/v1/checkout.js'
    script.async = true
    script.onload = () => resolve()
    script.onerror = () => {
      razorpayScriptPromise = null
      reject(new Error('Could not load Razorpay Checkout. Please try again.'))
    }
    document.body.appendChild(script)
  })
  return razorpayScriptPromise
}

export default function Subscription() {
  const [overview, setOverview] = useState(null)
  const [interval, setInterval] = useState('monthly')
  const [checkoutOrder, setCheckoutOrder] = useState(null)
  const [startingPlan, setStartingPlan] = useState('')
  const [verifying, setVerifying] = useState(false)
  const [paymentProof, setPaymentProof] = useState(null)
  const [loading, setLoading] = useState(true)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const loadSubscription = useCallback(async () => {
    try {
      const { data } = await api.get('/admin/subscription')
      setOverview(data)
      if (data.subscription_interval === 'yearly') setInterval('yearly')
    } catch (requestError) {
      setError(getErrorMessage(requestError))
    } finally {
      setLoading(false)
    }
  }, [])

  // Fetch subscription overview on mount.
  // oxlint-disable-next-line react/set-state-in-effect
  useEffect(() => { loadSubscription() }, [loadSubscription])

  async function startCheckout(planId) {
    setStartingPlan(planId)
    setError('')
    setNotice('')
    try {
      const { data } = await api.post('/admin/subscription/checkout', {
        plan: planId,
        interval,
      })
      if (data.gateway === 'sandbox') {
        setCheckoutOrder(data)
        return
      }

      await loadRazorpayCheckout()
      const checkout = new window.Razorpay({
        key: data.key_id,
        amount: data.amount_inr * 100,
        currency: data.currency,
        name: 'ReceptionAI',
        description: `${data.plan} ${data.interval} subscription`,
        order_id: data.order_id,
        handler: (result) => verifyPayment({
          order_id: data.order_id,
          payment_id: result.razorpay_payment_id,
          signature: result.razorpay_signature,
        }),
        modal: {
          ondismiss: () => setNotice('Checkout closed. No payment was confirmed.'),
        },
        theme: { color: '#487252' },
      })
      checkout.on('payment.failed', (result) => {
        const reason = result.error?.description || 'Payment was declined.'
        verifyPayment({
          order_id: data.order_id,
          simulate_failure: true,
          failure_reason: reason,
        })
      })
      checkout.open()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : getErrorMessage(requestError))
    } finally {
      setStartingPlan('')
    }
  }

  async function verifyPayment(proof) {
    setVerifying(true)
    setError('')
    try {
      const { data } = await api.post('/admin/subscription/verify', {
        ...proof,
      })
      setOverview(data.subscription)
      setCheckoutOrder(null)
      setPaymentProof(null)
      if (data.status === 'paid') {
        setNotice(data.message)
      } else {
        setError(`Payment failed: ${data.message}`)
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError))
      setPaymentProof(proof)
      await loadSubscription()
    } finally {
      setVerifying(false)
    }
  }

  async function openRazorpayCheckout() {
    if (!checkoutOrder) return
    setVerifying(true)
    setError('')
    try {
      await loadRazorpayScript()
      const rzp = new window.Razorpay({
        key: checkoutOrder.key_id,
        amount: checkoutOrder.amount_inr * 100,
        currency: checkoutOrder.currency,
        name: 'ReceptionAI',
        description: `${checkoutOrder.plan} (${checkoutOrder.interval})`,
        order_id: checkoutOrder.order_id,
        handler: async (response) => {
          try {
            const { data } = await api.post('/admin/subscription/verify', {
              order_id: response.razorpay_order_id || checkoutOrder.order_id,
              payment_id: response.razorpay_payment_id,
              signature: response.razorpay_signature,
            })
            setOverview(data.subscription)
            setCheckoutOrder(null)
            setNotice(data.message)
          } catch (verifyError) {
            setError(getErrorMessage(verifyError))
            await loadSubscription()
          } finally {
            setVerifying(false)
          }
        },
        modal: {
          ondismiss: () => setVerifying(false),
        },
      })
      rzp.on('payment.failed', (failure) => {
        setError(failure?.error?.description || 'Payment failed in Razorpay.')
        setVerifying(false)
      })
      rzp.open()
    } catch (sdkError) {
      setError(getErrorMessage(sdkError))
      setVerifying(false)
    }
  }

  async function completeSandboxPayment(simulateFailure) {
    if (!checkoutOrder) return
    await verifyPayment({
      order_id: checkoutOrder.order_id,
      payment_id: simulateFailure ? null : checkoutOrder.sandbox_payment_id,
      signature: simulateFailure ? null : checkoutOrder.sandbox_signature,
      simulate_failure: simulateFailure,
      failure_reason: simulateFailure ? 'Payment declined during checkout.' : undefined,
    })
  }

  if (loading) return <div className="page-loading">Loading subscription & billing…</div>

  const currentPlan = overview?.subscription_plan
  const statusLabel = overview?.subscription_status || 'trial'

  return (
    <div className="subscription-page">
      {notice && (
        <div className="page-notice" role="status">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice('')} aria-label="Dismiss"><X size={14} /></button>
        </div>
      )}
      {error && <div className="page-alert" role="alert">{error}</div>}
      {paymentProof && (
        <button
          type="button"
          className="button button-secondary"
          disabled={verifying}
          onClick={() => verifyPayment(paymentProof)}
        >
          Retry payment verification
        </button>
      )}

      {/* Current Subscription & Renewal Monitoring */}
      <section className="panel subscription-status-panel">
        <div className="subscription-status-head">
          <div>
            <span className="eyebrow">SUBSCRIPTION & RENEWAL MONITORING</span>
            <h2>
              {currentPlan
                ? `${currentPlan.charAt(0).toUpperCase() + currentPlan.slice(1)} plan`
                : 'Trial workspace'}
            </h2>
            <p>
              {overview?.subscription_expires_at
                ? statusLabel === 'past_due'
                  ? `Payment is overdue. Your ${overview.grace_days_remaining} day${overview.grace_days_remaining === 1 ? '' : 's'} grace period remains.`
                  : `Valid until ${new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(overview.subscription_expires_at))}${overview.days_remaining !== null ? ` (${overview.days_remaining} day${overview.days_remaining === 1 ? '' : 's'} remaining)` : ''}`
                : 'Choose a plan below to activate your subscription and unlock full AI channels.'}
            </p>
          </div>
          <div className="subscription-badges">
            <span className={`status-pill status-${statusLabel === 'active' ? 'confirmed' : statusLabel === 'expired' ? 'cancelled' : 'human'}`}>
              {statusLabel.replace('_', ' ')}
            </span>
            <span className={`status-pill ${overview?.account_status === 'active' ? 'status-confirmed' : 'status-cancelled'}`}>
              Business: {overview?.account_status || 'active'}
            </span>
          </div>
        </div>

        <div className="subscription-health-grid">
          <div className="subscription-health-item">
            <Zap size={16} />
            <div>
              <strong>Website AI Chat</strong>
              <small>{overview?.website_chat_enabled ? 'Enabled & active' : 'Disabled'}</small>
            </div>
          </div>
          <div className="subscription-health-item">
            <Sparkles size={16} />
            <div>
              <strong>WhatsApp AI & Reminders</strong>
              <small>{overview?.whatsapp_enabled ? 'Enabled & active' : 'Disabled'}</small>
            </div>
          </div>
          <div className="subscription-health-item">
            <ShieldCheck size={16} />
            <div>
              <strong>Payment Verification</strong>
              <small>HMAC-SHA256 signature verification</small>
            </div>
          </div>
        </div>

        {(overview?.is_expiring_soon || statusLabel === 'past_due' || statusLabel === 'expired') && (
          <div className="subscription-renewal-alert">
            <AlertTriangle size={15} />
            <span>
              {statusLabel === 'past_due'
                ? `Payment is overdue. Access remains active for ${overview.grace_days_remaining} more day(s). Renew now to avoid interruption.`
                : statusLabel === 'expired'
                ? 'Your subscription has expired. Renew below to keep AI receptionist features active.'
                : `Your subscription renews in ${overview.days_remaining} day(s). Renew early to extend without interruption.`}
            </span>
          </div>
        )}
      </section>

      {/* Plan Selection */}
      <section className="panel">
        <div className="subscription-plans-head">
          <div>
            <h2>Choose a plan</h2>
            <p>{overview?.pricing_note || 'Proposed launch prices (INR) — subject to final pricing.'}</p>
          </div>
          <div className="billing-cycle-toggle" role="group" aria-label="Billing cycle">
            <button
              type="button"
              className={interval === 'monthly' ? 'is-active' : ''}
              onClick={() => setInterval('monthly')}
            >
              Monthly
            </button>
            <button
              type="button"
              className={interval === 'yearly' ? 'is-active' : ''}
              onClick={() => setInterval('yearly')}
            >
              Yearly <span className="save-tag">Save ~17%</span>
            </button>
          </div>
        </div>

        <div className="subscription-plans-grid">
          {(overview?.plans || []).map((plan) => {
            const price = interval === 'monthly' ? plan.monthly_inr : plan.yearly_inr
            const isCurrent =
              currentPlan === plan.id &&
              overview?.subscription_interval === interval &&
              overview?.subscription_status === 'active'
            return (
              <article
                className={`plan-card ${plan.popular ? 'plan-card-popular' : ''} ${isCurrent ? 'plan-card-current' : ''}`}
                key={plan.id}
              >
                <div className="plan-card-top">
                  <div className="plan-card-title-row">
                    <h3>{plan.name}</h3>
                    {plan.popular && <span className="plan-badge">Popular</span>}
                  </div>
                  <p>{plan.tagline}</p>
                </div>
                <div className="plan-price">
                  <strong>{formatInr(price)}</strong>
                  <span>/ {interval === 'monthly' ? 'month' : 'year'}</span>
                </div>
                <ul className="plan-features">
                  {plan.features.map((feature) => (
                    <li key={feature}><Check size={14} /> {feature}</li>
                  ))}
                </ul>
                <button
                  type="button"
                  className={`button ${plan.popular || isCurrent ? 'button-primary' : 'button-secondary'}`}
                  disabled={startingPlan === plan.id}
                  onClick={() => startCheckout(plan.id)}
                >
                  <CreditCard size={15} />
                  {startingPlan === plan.id
                    ? 'Creating order…'
                    : isCurrent
                      ? 'Renew plan'
                      : 'Choose & pay'}
                </button>
              </article>
            )
          })}
        </div>
      </section>

      {/* Payment History */}
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2>Payment history</h2>
            <p>All checkout attempts, signature verifications, and renewals.</p>
          </div>
        </div>
        {overview?.transactions?.length ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Order ID</th>
                  <th>Plan</th>
                  <th>Cycle</th>
                  <th>Amount</th>
                  <th>Gateway</th>
                  <th>Status</th>
                  <th>Date</th>
                </tr>
              </thead>
              <tbody>
                {overview.transactions.map((tx) => (
                  <tr key={tx.id}>
                    <td><code>{tx.order_id}</code></td>
                    <td style={{ textTransform: 'capitalize' }}>{tx.plan}</td>
                    <td style={{ textTransform: 'capitalize' }}>{tx.interval}</td>
                    <td>{formatInr(tx.amount_inr)}</td>
                    <td style={{ textTransform: 'capitalize' }}>{tx.gateway}</td>
                    <td>
                      <span className={`status-pill status-${tx.status === 'paid' ? 'confirmed' : tx.status === 'failed' ? 'cancelled' : 'human'}`}>
                        {tx.status}
                      </span>
                    </td>
                    <td>{new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(tx.created_at))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-inline">No payment transactions yet.</div>
        )}
      </section>

      {/* Checkout Modal */}
      {checkoutOrder && (
        <div className="checkout-backdrop" role="dialog" aria-modal="true" aria-label="Payment checkout">
          <div className="checkout-modal">
            <div className="checkout-modal-head">
              <div>
                <span className="eyebrow">PAYMENT CHECKOUT</span>
                <h3>Complete subscription payment</h3>
              </div>
              <button type="button" className="icon-button" onClick={() => setCheckoutOrder(null)} aria-label="Close">
                <X size={16} />
              </button>
            </div>
            <div className="checkout-summary">
              <div><span>Order ID</span><code>{checkoutOrder.order_id}</code></div>
              <div><span>Plan</span><strong style={{ textTransform: 'capitalize' }}>{checkoutOrder.plan} ({checkoutOrder.interval})</strong></div>
              <div><span>Amount</span><strong>{formatInr(checkoutOrder.amount_inr)}</strong></div>
              <div><span>Gateway</span><strong style={{ textTransform: 'capitalize' }}>{checkoutOrder.gateway}</strong></div>
            </div>
            <p className="checkout-note">
              {checkoutOrder.gateway === 'sandbox'
                ? 'Sandbox checkout mode: test either a verified payment (activates business & enables AI features) or a failed payment.'
                : 'Proceed to verify your payment signature.'}
            </p>
            <div className="checkout-actions">
              {checkoutOrder.gateway === 'razorpay' ? (
                <button
                  type="button"
                  className="button button-primary"
                  disabled={verifying}
                  onClick={openRazorpayCheckout}
                >
                  <ShieldCheck size={15} />
                  {verifying ? 'Processing…' : `Pay ${formatInr(checkoutOrder.amount_inr)} with Razorpay`}
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    className="button button-secondary"
                    disabled={verifying}
                    onClick={() => completeSandboxPayment(true)}
                  >
                    Simulate failed payment
                  </button>
                  <button
                    type="button"
                    className="button button-primary"
                    disabled={verifying}
                    onClick={() => completeSandboxPayment(false)}
                  >
                    <ShieldCheck size={15} />
                    {verifying ? 'Verifying signature…' : `Pay ${formatInr(checkoutOrder.amount_inr)} & verify`}
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
