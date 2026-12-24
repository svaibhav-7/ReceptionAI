import { useEffect, useState } from 'react'
import { ArrowDown, ArrowRight, Clock3, MapPin, Phone, Sparkles, Star } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import ChatWidget from '../components/ChatWidget'
import api, { getErrorMessage } from '../services/api'

export default function DemoClinic() {
  const params = useParams()
  const businessId = Number(params.businessId || import.meta.env.VITE_DEMO_BUSINESS_ID || 1)
  const [business, setBusiness] = useState(null)
  const [services, setServices] = useState([])
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    Promise.all([
      api.get(`/public/businesses/${businessId}`),
      api.get(`/public/businesses/${businessId}/services`),
    ]).then(([businessResult, serviceResult]) => {
      if (active) {
        setBusiness(businessResult.data)
        setServices(serviceResult.data)
      }
    }).catch((requestError) => {
      if (active) setError(getErrorMessage(requestError))
    })
    return () => { active = false }
  }, [businessId])

  if (error) {
    return (
      <main className="demo-error">
        <Link to="/login" className="brand"><span className="brand-mark">r</span><span>reception<span className="brand-light">ai</span></span></Link>
        <div className="demo-error-card"><span className="eyebrow">CUSTOMER CHAT PREVIEW</span><h1>We couldn’t load this business.</h1><p>{error}</p><p>Sign in to your dashboard to find your business ID, then open <code>/demo/{'{businessId}'}</code>.</p><Link className="button button-primary" to="/login">Go to dashboard <ArrowRight size={16} /></Link></div>
      </main>
    )
  }

  if (!business) return <div className="full-screen-loading">Loading business preview…</div>

  return (
    <main className="clinic-site">
      <div className="clinic-topline"><span><Sparkles size={14} /> A warm welcome, every time</span><Link to="/login">Business owner? Sign in <ArrowRight size={14} /></Link></div>
      <header className="clinic-nav">
        <a className="clinic-wordmark" href="#home">{business.name}<span>care, made personal</span></a>
        <nav><a href="#services">Services</a><a href="#about">Our approach</a><button onClick={() => document.querySelector('.chat-launcher')?.click()}>Book a visit <ArrowRight size={15} /></button></nav>
      </header>
      <section className="clinic-hero" id="home">
        <div className="clinic-hero-copy">
          <span className="clinic-eyebrow"><span /> A little care goes a long way</span>
          <h1>Feel good about<br /><em>your next visit.</em></h1>
          <p>Thoughtful care, kind people, and a little more time for you. We’d love to welcome you in.</p>
          <div className="clinic-hero-actions"><button onClick={() => document.querySelector('.chat-launcher')?.click()}>Find a time <ArrowRight size={16} /></button><a href="#services">Explore services <ArrowDown size={16} /></a></div>
          <div className="clinic-proof"><span className="proof-stars"><Star /><Star /><Star /><Star /><Star /></span><span>Personal care, from people who care</span></div>
        </div>
        <div className="clinic-hero-art" aria-label="Soft abstract illustration of a plant and a sun">
          <div className="clinic-sun" />
          <div className="clinic-plant"><i /><i /><i /><i /><b /></div>
          <div className="clinic-vase" />
          <div className="clinic-art-caption"><span><Sparkles size={15} /></span><div><strong>Here for you</strong><small>Every step of the way</small></div></div>
        </div>
        <div className="clinic-scroll"><span /> SCROLL TO EXPLORE</div>
      </section>
      <section className="clinic-details">
        <div className="clinic-detail"><span><Clock3 size={18} /></span><div><strong>Hours that work for you</strong><small>Chat with us to find an available time.</small></div></div>
        <div className="clinic-detail"><span><MapPin size={18} /></span><div><strong>Come as you are</strong><small>{business.address || 'Get in touch for our location.'}</small></div></div>
        <div className="clinic-detail"><span><Phone size={18} /></span><div><strong>Real people, real care</strong><small>{business.phone || 'Message us if you need a hand.'}</small></div></div>
      </section>
      <section className="clinic-services" id="services">
        <div className="clinic-section-heading"><span className="clinic-eyebrow">HERE TO HELP</span><h2>Care that fits <em>your life.</em></h2><p>A few ways we can help you feel your best.</p></div>
        {services.length ? <div className="clinic-service-grid">{services.map((service, index) => (
          <article className={`clinic-service-card clinic-service-${index % 3}`} key={service.id}><span className="clinic-service-number">0{index + 1}</span><div className="clinic-service-icon"><Sparkles size={20} /></div><h3>{service.name}</h3><p>{service.description || 'A thoughtful, personalized visit with our team.'}</p><small>{service.duration_minutes} min <span>·</span> {Number(service.price).toFixed(2)}</small><button onClick={() => document.querySelector('.chat-launcher')?.click()}>Ask about this service <ArrowRight size={14} /></button></article>
        ))}</div> : <div className="clinic-no-services">Services are being prepared. Start a chat and we’ll be happy to help.</div>}
      </section>
      <section className="clinic-about" id="about"><span className="clinic-eyebrow">A LITTLE ABOUT US</span><h2>Good care begins with <em>feeling heard.</em></h2><p>From your first question to your next visit, we’re here to make things feel a little easier. Tell us what you need, and we’ll help you find the right next step.</p><button onClick={() => document.querySelector('.chat-launcher')?.click()}>Say hello <ArrowRight size={15} /></button></section>
      <footer className="clinic-footer"><a className="clinic-wordmark" href="#home">{business.name}<span>care, made personal</span></a><span>{business.name}</span><span>Website chat by ReceptionAI</span></footer>
      <ChatWidget businessId={businessId} business={business} />
    </main>
  )
}
