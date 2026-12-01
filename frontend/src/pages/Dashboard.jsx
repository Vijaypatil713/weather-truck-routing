import { useCallback, useMemo, useState } from 'react'
import { analyzeTrip, getErrorMessage } from '../services/api'
import TripForm from '../components/TripForm'
import ErrorMessage from '../components/ErrorMessage'
import LoadingSpinner from '../components/LoadingSpinner'
import RecommendationBanner from '../components/RecommendationBanner'
import RouteCard from '../components/RouteCard'
import RouteMap from '../components/RouteMap'
import CheckpointTable from '../components/CheckpointTable'
import WeatherCharts from '../components/WeatherCharts'
import WeatherHeatmap from '../components/WeatherHeatmap'

export default function Dashboard() {
  const [result, setResult] = useState(null)
  const [selectedId, setSelectedId] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [lastPayload, setLastPayload] = useState(null)

  const run = useCallback(async (payload) => {
    setLastPayload(payload)
    setLoading(true)
    setError('')
    try {
      const data = await analyzeTrip(payload)
      setResult(data)
      // Start with the recommended route selected (or the first one).
      setSelectedId(data.recommendation.recommended_route_id ?? data.routes[0].id)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  const selected = useMemo(
    () => (result ? result.routes.find((r) => r.id === selectedId) ?? result.routes[0] : null),
    [result, selectedId],
  )

  return (
    <main className="page">
      <section className="hero">
        <h1>Find the route with the lowest assessed weather risk</h1>
        <p>Forecasts are matched to the time you will actually reach each checkpoint, then adjusted for the weight of your load.</p>
      </section>

      <TripForm onSubmit={run} loading={loading} />

      {error && <ErrorMessage message={error} onRetry={lastPayload ? () => run(lastPayload) : undefined} />}
      {loading && <LoadingSpinner label="Generating routes and downloading forecasts…" />}

      {result && selected && !loading && (
        <>
          <RecommendationBanner result={result} />

          <section aria-labelledby="routes-title">
            <h2 id="routes-title">Route options</h2>
            <div className="route-grid">
              {result.routes.map((route, index) => (
                <RouteCard
                  key={route.id}
                  route={route}
                  index={index}
                  selected={route.id === selected.id}
                  onSelect={setSelectedId}
                  timeZone={result.inputs.timezone}
                />
              ))}
            </div>
            {selected.notes.length > 0 && (
              <ul className="notes">
                {selected.notes.map((note) => <li key={note}>{note}</li>)}
              </ul>
            )}
          </section>

          <section className="card">
            <h2>Map</h2>
            <RouteMap result={result} selectedId={selected.id} onSelect={setSelectedId} />
          </section>

          <section className="card">
            <h2>Checkpoint details · {selected.name}</h2>
            <CheckpointTable route={selected} timeZone={result.inputs.timezone} />
          </section>

          <section className="card">
            <h2>Weather analytics</h2>
            <WeatherCharts result={result} route={selected} />
          </section>

          <section className="card">
            <h2>Weather heatmap · {selected.name}</h2>
            <WeatherHeatmap route={selected} result={result} />
          </section>
        </>
      )}
    </main>
  )
}
