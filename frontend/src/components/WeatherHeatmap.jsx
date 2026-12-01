import { Fragment, useMemo, useState } from 'react'
import { Circle, MapContainer, Polyline, TileLayer, Tooltip } from 'react-leaflet'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import 'leaflet/dist/leaflet.css'
import { addHoursISO, formatDateTime, formatNumber } from '../utils/format'
import { riskInfo } from '../utils/risk'
import { FitBounds } from './RouteMap'
import RiskLegend from './RiskLegend'

// Each layer says which per-hour risk array to color by and which value to show.
const LAYERS = {
  level: { label: 'Combined risk (incl. load rules)', levelKey: 'level' },
  wind: { label: 'Wind', levelKey: 'wind_level', valueKey: 'wind_mph', unit: 'mph', digits: 1 },
  rain: { label: 'Rain', levelKey: 'rain_level', valueKey: 'rain_in_hr', unit: 'in/h', digits: 2 },
  snow: { label: 'Snow', levelKey: 'snow_level', valueKey: 'snow_in_hr', unit: 'in/h', digits: 2 },
}

// All 49 hourly values per checkpoint already arrived with the analysis,
// so moving the slider never calls an API - it only re-colors the corridor.
export default function WeatherHeatmap({ route, result }) {
  const [layerId, setLayerId] = useState('level')
  const [hour, setHour] = useState(0)
  const layer = LAYERS[layerId]
  const { forecast, inputs } = result
  const maxHour = forecast.heatmap_hours
  const glowRadius = Math.max(inputs.checkpoint_interval_miles * 1609.344 * 0.45, 3000)

  const segments = useMemo(
    () =>
      route.checkpoints.map((cp) => ({
        cp,
        level: cp.hourly[layer.levelKey][hour],
        path: route.geometry.slice(cp.geometry_start, cp.geometry_end + 1),
      })),
    [route, layer, hour],
  )
  const known = segments.filter((s) => s.level !== null).length
  const timestamp = formatDateTime(addHoursISO(forecast.heatmap_start, hour), inputs.timezone)

  return (
    <div>
      <div className="heatmap-controls">
        <div className="field">
          <label htmlFor="layer">Weather layer</label>
          <select id="layer" value={layerId} onChange={(e) => setLayerId(e.target.value)}>
            {Object.entries(LAYERS).map(([id, item]) => <option key={id} value={id}>{item.label}</option>)}
          </select>
        </div>
        <div className="field slider-field">
          <label htmlFor="hour">Forecast time: <strong>{timestamp}</strong> <span className="muted">(+{hour} h)</span></label>
          <div className="slider-row">
            <button type="button" className="btn btn-icon" onClick={() => setHour(Math.max(0, hour - 1))} disabled={hour === 0} aria-label="Previous hour"><ChevronLeft size={18} /></button>
            <input id="hour" type="range" min="0" max={maxHour} step="1" value={hour} onChange={(e) => setHour(Number(e.target.value))} />
            <button type="button" className="btn btn-icon" onClick={() => setHour(Math.min(maxHour, hour + 1))} disabled={hour === maxHour} aria-label="Next hour"><ChevronRight size={18} /></button>
          </div>
        </div>
      </div>

      {known === 0 && (
        <div className="alert alert-warning" role="status">
          <div className="alert-body"><p>Forecast data is unavailable for this time (it is beyond the available forecast range or Open-Meteo returned no data).</p></div>
        </div>
      )}

      <MapContainer center={route.geometry[0]} zoom={6} className="map map-heat" scrollWheelZoom>
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" />
        <FitBounds points={route.geometry} signature={route.id} />
        {segments.map(({ cp, level, path }) => {
          const color = riskInfo(level).color
          const value = layer.valueKey ? cp.hourly[layer.valueKey][hour] : null
          return (
            <Fragment key={cp.number}>
              <Circle center={[cp.latitude, cp.longitude]} radius={glowRadius} pathOptions={{ stroke: false, fillColor: color, fillOpacity: level === null ? 0.05 : 0.2 }} />
              <Polyline
                positions={path}
                pathOptions={{ color, weight: 11, opacity: level === null ? 0.5 : 0.9, lineCap: 'round', dashArray: level === null ? '2 12' : undefined }}
              >
                <Tooltip sticky>
                  <strong>Checkpoint {cp.number}</strong> · {formatNumber(cp.distance_miles)} mi<br />
                  {level === null
                    ? 'Forecast unavailable'
                    : `${riskInfo(level).label}${value !== null && layer.unit ? ` · ${formatNumber(value, layer.digits)} ${layer.unit}` : ''}`}
                </Tooltip>
              </Polyline>
            </Fragment>
          )
        })}
      </MapContainer>
      <div className="map-footer">
        <RiskLegend />
      </div>
      <p className="muted small">
        The heatmap shows conditions along the whole corridor at one moment in time (0–{maxHour} h from the departure hour).
        The checkpoint table and risk summary use each checkpoint&apos;s own estimated arrival time instead.
      </p>
    </div>
  )
}
