import { ArrowUpRight, Clock3 } from 'lucide-react'
import { formatDateTime } from '../utils/dateTime'

export default function AppointmentTable({ appointments = [], timezone, compact = false, onCancel }) {
  if (!appointments.length) {
    return (
      <div className="empty-state">
        <div className="empty-icon"><Clock3 size={21} /></div>
        <strong>No appointments yet</strong>
        <p>New bookings will show up here.</p>
      </div>
    )
  }

  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            <th>Customer</th>
            <th>Service</th>
            <th>Date & time</th>
            {!compact && <th>Contact</th>}
            <th>Status</th>
            {(compact || onCancel) && <th aria-label={compact ? 'Open' : 'Actions'} />}
          </tr>
        </thead>
        <tbody>
          {appointments.map((appointment) => (
            <tr key={appointment.id}>
              <td><span className="table-primary">{appointment.customer_name}</span></td>
              <td>{appointment.service_name}</td>
              <td>{formatDateTime(appointment.start_time, timezone)}</td>
              {!compact && <td>{appointment.customer_phone || '—'}</td>}
              <td><span className={`status-pill status-${appointment.status}`}>{appointment.status}</span></td>
              {(compact || onCancel) && (
                <td className="row-action">
                  {compact ? <ArrowUpRight size={16} /> : appointment.status === 'confirmed' && (
                    <button className="subtle-cancel" onClick={() => onCancel(appointment)}>Cancel</button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
