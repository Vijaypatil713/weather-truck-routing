import { CheckCircle2, Info, OctagonAlert } from 'lucide-react'

export default function RecommendationBanner({ result }) {
  const rec = result.recommendation
  let variant = 'alert-success'
  let Icon = CheckCircle2
  let title = 'Recommended route'
  if (rec.no_safe_route) {
    variant = 'alert-error'
    Icon = OctagonAlert
    title = 'No safe route available'
  } else if (!rec.recommended_route_id) {
    variant = 'alert-warning'
    Icon = Info
    title = 'No recommendation possible'
  }

  return (
    <div className="banner-stack">
      <div className={`alert ${variant}`} role={rec.no_safe_route ? 'alert' : 'status'}>
        <Icon size={22} />
        <div className="alert-body">
          <strong>{title}</strong>
          <p>{rec.explanation}</p>
          <details className="rule-details">
            <summary>How routes are ranked</summary>
            <ol>
              <li>Routes with No Travel segments are excluded first.</li>
              {rec.priorities.map((p) => <li key={p}>{p}</li>)}
            </ol>
          </details>
        </div>
      </div>
      {result.routes_returned < result.routes_requested && (
        <div className="alert alert-info" role="status">
          <Info size={20} />
          <div className="alert-body">
            <strong>{result.routes_returned} of {result.routes_requested} requested route alternatives available</strong>
            <p>The routing service did not return more distinct routes, so none were duplicated.</p>
          </div>
        </div>
      )}
      {result.warnings.map((warning) => (
        <div className="alert alert-warning" role="status" key={warning}>
          <Info size={20} />
          <div className="alert-body"><p>{warning}</p></div>
        </div>
      ))}
    </div>
  )
}
