import { useMemo, useState } from 'react'
import { ArrowDown, ArrowUp, Weight } from 'lucide-react'
import { formatDateTime, formatNumber } from '../utils/format'
import { RISK, riskInfo } from '../utils/risk'

const COLUMNS = [
  { key: 'number', label: 'Checkpoint' },
  { key: 'distance_miles', label: 'Distance' },
  { key: 'eta', label: 'Arrival time' },
  { key: 'wind_mph', label: 'Wind' },
  { key: 'rain_in_hr', label: 'Rain' },
  { key: 'snow_in_hr', label: 'Snow' },
  { key: 'risk_level', label: 'Risk' },
]

export default function CheckpointTable({ route, timeZone }) {
  const [sortKey, setSortKey] = useState('number')
  const [direction, setDirection] = useState('asc')
  const [filter, setFilter] = useState('all')

  const rows = useMemo(() => {
    const filtered = route.checkpoints.filter((cp) => {
      if (filter === 'all') return true
      if (filter === 'unknown') return cp.risk_level === null
      return cp.risk_level === Number(filter)
    })
    const sign = direction === 'asc' ? 1 : -1
    return [...filtered].sort((a, b) => {
      const x = a[sortKey]
      const y = b[sortKey]
      if (x === null && y === null) return 0
      if (x === null) return 1 // unknown values always sort last
      if (y === null) return -1
      return x < y ? -sign : x > y ? sign : 0
    })
  }, [route, sortKey, direction, filter])

  const toggleSort = (key) => {
    if (key === sortKey) setDirection(direction === 'asc' ? 'desc' : 'asc')
    else {
      setSortKey(key)
      setDirection('asc')
    }
  }

  return (
    <div>
      <div className="table-toolbar">
        <label htmlFor="risk-filter">Filter by risk</label>
        <select id="risk-filter" value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="all">All checkpoints</option>
          {Object.entries(RISK).map(([level, info]) => <option key={level} value={level}>{info.label}</option>)}
          <option value="unknown">Unknown (no forecast)</option>
        </select>
        <span className="muted">Showing {rows.length} of {route.checkpoints.length}</span>
      </div>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              {COLUMNS.map((col) => (
                <th key={col.key} aria-sort={sortKey === col.key ? (direction === 'asc' ? 'ascending' : 'descending') : 'none'}>
                  <button type="button" onClick={() => toggleSort(col.key)}>
                    {col.label}
                    {sortKey === col.key && (direction === 'asc' ? <ArrowUp size={13} /> : <ArrowDown size={13} />)}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((cp) => {
              const risk = riskInfo(cp.risk_level)
              return (
                <tr key={cp.number}>
                  <td>#{cp.number}</td>
                  <td>{formatNumber(cp.distance_miles)} mi</td>
                  <td>{formatDateTime(cp.eta, timeZone)}</td>
                  {cp.forecast_available ? (
                    <>
                      <td>{formatNumber(cp.wind_mph)} mph</td>
                      <td>{formatNumber(cp.rain_in_hr, 2)} in/h</td>
                      <td>{formatNumber(cp.snow_in_hr, 2)} in/h</td>
                    </>
                  ) : (
                    <td colSpan={3} className="muted">Forecast unavailable</td>
                  )}
                  <td title={cp.explanation}>
                    <span className="risk-badge" style={{ background: risk.color }}>{risk.label}</span>
                    {cp.load_rule_applied && <Weight size={14} className="load-icon" aria-label="Raised by the truck load rule" />}
                  </td>
                </tr>
              )
            })}
            {rows.length === 0 && (
              <tr><td colSpan={COLUMNS.length} className="muted center">No checkpoints match this filter.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
