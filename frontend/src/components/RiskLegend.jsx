import { RISK, UNKNOWN } from '../utils/risk'

export default function RiskLegend({ showUnknown = true }) {
  const items = [...Object.values(RISK), ...(showUnknown ? [UNKNOWN] : [])]
  return (
    <ul className="legend" aria-label="Risk legend">
      {items.map((item) => (
        <li key={item.label}>
          <span className="legend-swatch" style={{ background: item.color }} />
          {item.label}
        </li>
      ))}
    </ul>
  )
}
