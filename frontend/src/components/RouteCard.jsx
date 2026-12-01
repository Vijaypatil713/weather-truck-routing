import { AlertOctagon, CheckCircle2, Clock, Gauge, Route as RouteIcon, TriangleAlert } from 'lucide-react'
import { formatDateTime, formatDuration, formatMiles, formatNumber } from '../utils/format'
import { ROUTE_COLORS } from '../utils/risk'

const STATUS = {
  recommended: { text: 'Recommended · lowest assessed weather risk', className: 'badge-green', Icon: CheckCircle2 },
  alternative: { text: 'Alternative', className: 'badge-gray', Icon: RouteIcon },
  not_recommended: { text: 'Not recommended', className: 'badge-red', Icon: AlertOctagon },
}

export default function RouteCard({ route, index, selected, onSelect, timeZone }) {
  const s = route.summary
  const status = STATUS[route.status] ?? STATUS.alternative
  const classes = ['route-card', selected ? 'selected' : '', route.status === 'recommended' ? 'recommended' : ''].join(' ')

  return (
    <button type="button" className={classes} onClick={() => onSelect(route.id)} aria-pressed={selected}>
      <div className="route-card-top">
        <span className="route-swatch" style={{ background: ROUTE_COLORS[index % ROUTE_COLORS.length] }} />
        <h3>{route.name}</h3>
      </div>
      <span className={`badge ${status.className}`}><status.Icon size={14} /> {status.text}</span>

      <dl className="route-stats">
        <div><dt><RouteIcon size={14} /> Distance</dt><dd>{formatMiles(route.distance_miles)}</dd></div>
        <div><dt><Clock size={14} /> Duration</dt><dd>{formatDuration(route.duration_seconds)}</dd></div>
        <div className="wide"><dt>ETA</dt><dd>{formatDateTime(route.eta, timeZone)}</dd></div>
        <div><dt>Severe miles</dt><dd>{formatNumber(s.severe_miles)}</dd></div>
        <div><dt>High-risk miles</dt><dd>{formatNumber(s.high_miles)}</dd></div>
        <div><dt><Gauge size={14} /> Avg risk score</dt><dd>{s.average_risk_score === null ? 'Unknown' : `${formatNumber(s.average_risk_score, 2)} / 5`}</dd></div>
        <div><dt>Checkpoints</dt><dd>{route.checkpoint_count}</dd></div>
      </dl>

      {s.has_no_travel && (
        <p className="route-warning danger"><AlertOctagon size={14} /> No Travel segments: {formatNumber(s.no_travel_miles)} mi</p>
      )}
      {s.unknown_pct > 0 && (
        <p className="route-warning caution"><TriangleAlert size={14} /> Forecast unavailable for {s.unknown_pct}% of this route</p>
      )}
    </button>
  )
}
