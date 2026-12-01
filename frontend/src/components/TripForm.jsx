import { useState } from 'react'
import { Route as RouteIcon } from 'lucide-react'
import LocationInput from './LocationInput'
import { todayLocalISO } from '../utils/format'

const INTERVALS = [10, 25, 50]
const MAX_LOAD_LB = 200000

export default function TripForm({ onSubmit, loading }) {
  const [origin, setOrigin] = useState(null)
  const [destination, setDestination] = useState(null)
  const [date, setDate] = useState(todayLocalISO())
  const [time, setTime] = useState('08:00')
  const [load, setLoad] = useState('35000')
  const [interval, setInterval] = useState(25)
  const [errors, setErrors] = useState({})

  // Validate everything before calling the API.
  const validate = () => {
    const found = {}
    if (!origin) found.origin = 'Pick an origin from the suggestions.'
    if (!destination) found.destination = 'Pick a destination from the suggestions.'
    if (origin && destination && origin.latitude === destination.latitude && origin.longitude === destination.longitude) {
      found.destination = 'Destination must differ from the origin.'
    }
    if (!date) found.date = 'Choose a departure date.'
    else if (date < todayLocalISO()) found.date = 'The departure date cannot be in the past.'
    if (!time) found.time = 'Choose a departure time.'
    const weight = Number(load)
    if (load === '' || Number.isNaN(weight)) found.load = 'Enter the load weight in pounds.'
    else if (weight <= 0) found.load = 'Load weight must be a positive number.'
    else if (weight > MAX_LOAD_LB) found.load = `Load weight cannot exceed ${MAX_LOAD_LB.toLocaleString()} lb.`
    setErrors(found)
    return Object.keys(found).length === 0
  }

  const handleSubmit = (event) => {
    event.preventDefault()
    if (!validate()) return
    onSubmit({
      origin: { name: origin.name, latitude: origin.latitude, longitude: origin.longitude },
      destination: { name: destination.name, latitude: destination.latitude, longitude: destination.longitude },
      departure_datetime: `${date}T${time}:00`, // origin-local time; the server adds the time zone
      load_weight_lb: Number(load),
      checkpoint_interval_miles: Number(interval),
    })
  }

  return (
    <form className="card trip-form" onSubmit={handleSubmit} noValidate>
      <h2>Plan a trip</h2>
      <div className="form-grid">
        <LocationInput id="origin" label="Origin" place={origin} onPlaceChange={setOrigin} error={errors.origin} />
        <LocationInput id="destination" label="Destination" place={destination} onPlaceChange={setDestination} error={errors.destination} />

        <div className="field">
          <label htmlFor="date">Departure date</label>
          <input id="date" type="date" min={todayLocalISO()} value={date} onChange={(e) => setDate(e.target.value)} aria-invalid={Boolean(errors.date)} />
          {errors.date && <span className="field-error">{errors.date}</span>}
        </div>
        <div className="field">
          <label htmlFor="time">Departure time (origin local time)</label>
          <input id="time" type="time" value={time} onChange={(e) => setTime(e.target.value)} aria-invalid={Boolean(errors.time)} />
          {errors.time && <span className="field-error">{errors.time}</span>}
        </div>

        <div className="field">
          <label htmlFor="load">Truck load weight (lb)</label>
          <input id="load" type="number" min="1" step="any" inputMode="decimal" value={load} onChange={(e) => setLoad(e.target.value)} aria-invalid={Boolean(errors.load)} />
          {errors.load && <span className="field-error">{errors.load}</span>}
        </div>
        <div className="field">
          <label htmlFor="interval">Weather checkpoint interval</label>
          <select id="interval" value={interval} onChange={(e) => setInterval(e.target.value)}>
            {INTERVALS.map((miles) => (
              <option key={miles} value={miles}>Every {miles} miles{miles === 25 ? ' (default)' : ''}</option>
            ))}
          </select>
        </div>
      </div>
      <div className="form-actions">
        <button type="submit" className="btn btn-primary" disabled={loading}>
          <RouteIcon size={18} /> {loading ? 'Analyzing…' : 'Generate Safe Routes'}
        </button>
      </div>
    </form>
  )
}
