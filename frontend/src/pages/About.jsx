const WIND = [['Low', '< 25 mph'], ['Moderate', '25 – 34 mph'], ['High', '35 – 44 mph'], ['Severe', '45 – 54 mph'], ['No Travel', '55 mph or more']]
const RAIN = [['Low', '< 0.10 in/h'], ['Moderate', '0.10 – 0.25'], ['High', '> 0.25 – 0.50'], ['Severe', '> 0.50 – 1.00'], ['No Travel', '> 1.00']]
const SNOW = [['Low', '< 0.5 in/h'], ['Moderate', '0.5 – 1.0'], ['High', '> 1.0 – 2.0'], ['Severe', '> 2.0 – 3.0'], ['No Travel', '> 3.0']]

export default function About() {
  return (
    <main className="page prose">
      <h1>About this project</h1>
      <p>
        Weather-Aware Truck Routing compares up to three driving routes between two places. For each route it samples
        weather checkpoints, looks up the forecast for the hour the truck is expected to arrive there, and rates the risk
        using wind, rain, snow and the weight of the load.
      </p>

      <h2>Risk thresholds</h2>
      <div className="threshold-grid">
        {[['Wind', WIND], ['Rain', RAIN], ['Snow', SNOW]].map(([title, rows]) => (
          <div className="card" key={title}>
            <h3>{title}</h3>
            <table className="data-table">
              <tbody>{rows.map(([level, range]) => <tr key={level}><td>{level}</td><td>{range}</td></tr>)}</tbody>
            </table>
          </div>
        ))}
      </div>

      <h2>Truck load rules</h2>
      <ul>
        <li>Wind of 55 mph or more: No Travel for every load.</li>
        <li>Wind 45–54 mph with a load over 30,000 lb: No Travel.</li>
        <li>Wind 35–44 mph with a load over 40,000 lb: Severe.</li>
      </ul>
      <p>A checkpoint takes the highest risk of wind, rain, snow and the load rules.</p>

      <h2>How the recommendation works</h2>
      <ol>
        <li>Any route with a No Travel segment is excluded first.</li>
        <li>Remaining routes are ranked by fewest Severe miles, then fewest High-risk miles, then lowest distance-weighted average risk score, then shortest travel time.</li>
        <li>If every route has a No Travel segment, the app warns that no safe route is available.</li>
      </ol>
      <p>Results describe forecast weather only. They are an assessment, not a guarantee of safety, and do not replace a driver&apos;s judgement or official road closures.</p>

      <h2>Data sources</h2>
      <ul>
        <li>OpenRouteService: truck routes and alternatives</li>
        <li>Open-Meteo: hourly forecasts</li>
        <li>OpenStreetMap and Nominatim: map tiles and place search</li>
      </ul>

      <h2>Known limitations</h2>
      <ul>
        <li>Travel speed is assumed constant along a route, so ETAs are estimates.</li>
        <li>OpenRouteService often returns fewer than three alternatives, especially on long trips. Routes are never duplicated.</li>
        <li>Forecasts reach about 16 days; beyond that the segment is shown as unknown, never as Low risk.</li>
        <li>Road conditions, closures, traffic and ice are not modelled.</li>
      </ul>
    </main>
  )
}
