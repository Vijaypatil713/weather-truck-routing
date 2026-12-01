import { memo, useEffect, useMemo } from 'react'
import L from 'leaflet'
import { CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer, useMap } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import { formatDateTime, formatMiles, formatNumber } from '../utils/format'
import { ROUTE_COLORS, riskInfo } from '../utils/risk'
import RiskLegend from './RiskLegend'

// Zooms the map to the given points whenever `signature` changes.
export function FitBounds({ points, signature }) {
  const map = useMap()
  useEffect(() => {
    if (points.length > 0) map.fitBounds(L.latLngBounds(points), { padding: [30, 30] })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, signature])
  return null
}

// divIcon avoids the broken default marker images that bundlers cause.
const pin = (letter, className) =>
  L.divIcon({ className: 'pin-wrapper', html: `<span class="pin ${className}">${letter}</span>`, iconSize: [30, 30], iconAnchor: [15, 15] })
const originIcon = pin('A', 'pin-origin')
const destinationIcon = pin('B', 'pin-destination')

function CheckpointPopup({ cp, timeZone }) {
  const risk = riskInfo(cp.risk_level)
  return (
    <div className="popup">
      <strong>Checkpoint {cp.number}</strong>
      <div className="popup-row">{cp.latitude.toFixed(4)}, {cp.longitude.toFixed(4)}</div>
      <div className="popup-row">Distance: {formatMiles(cp.distance_miles)}</div>
      <div className="popup-row">ETA: {formatDateTime(cp.eta, timeZone)}</div>
      {cp.forecast_available ? (
        <>
          <div className="popup-row">Wind: {formatNumber(cp.wind_mph)} mph</div>
          <div className="popup-row">Rain: {formatNumber(cp.rain_in_hr, 2)} in/h</div>
          <div className="popup-row">Snow: {formatNumber(cp.snow_in_hr, 2)} in/h</div>
        </>
      ) : (
        <div className="popup-row popup-warn">Forecast unavailable for this time</div>
      )}
      <div className="popup-risk" style={{ background: risk.color }}>{risk.label}</div>
      <p className="popup-explain">{cp.explanation}</p>
    </div>
  )
}

function RouteMap({ result, selectedId, onSelect }) {
  const { origin, destination, timezone } = result.inputs
  const selected = result.routes.find((r) => r.id === selectedId) ?? result.routes[0]

  // Draw the selected route last so it sits on top of the others.
  const ordered = useMemo(
    () => [...result.routes].sort((a, b) => (a.id === selected.id) - (b.id === selected.id)),
    [result.routes, selected.id],
  )
  const bounds = useMemo(
    () => [[origin.latitude, origin.longitude], [destination.latitude, destination.longitude], ...result.routes.flatMap((r) => r.geometry)],
    [result.routes, origin, destination],
  )
  const signature = result.routes.map((r) => `${r.id}:${r.distance_miles}`).join('|')

  return (
    <div className="map-block">
      <MapContainer center={[origin.latitude, origin.longitude]} zoom={6} className="map" scrollWheelZoom>
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" />
        <FitBounds points={bounds} signature={signature} />

        {ordered.map((route) => {
          const index = result.routes.indexOf(route)
          const isSelected = route.id === selected.id
          return (
            <Polyline
              key={route.id}
              positions={route.geometry}
              pathOptions={{ color: ROUTE_COLORS[index % ROUTE_COLORS.length], weight: isSelected ? 7 : 4, opacity: isSelected ? 0.9 : 0.5 }}
              eventHandlers={{ click: () => onSelect(route.id) }}
            >
              <Popup>{route.name}: {formatMiles(route.distance_miles)}. Click the route to select it.</Popup>
            </Polyline>
          )
        })}

        {selected.checkpoints.map((cp) => (
          <CircleMarker
            key={`${selected.id}-${cp.number}`}
            center={[cp.latitude, cp.longitude]}
            radius={8}
            pathOptions={{ color: '#ffffff', weight: 2, fillColor: riskInfo(cp.risk_level).color, fillOpacity: 1 }}
          >
            <Popup><CheckpointPopup cp={cp} timeZone={timezone} /></Popup>
          </CircleMarker>
        ))}

        <Marker position={[origin.latitude, origin.longitude]} icon={originIcon}><Popup>Origin: {origin.name}</Popup></Marker>
        <Marker position={[destination.latitude, destination.longitude]} icon={destinationIcon}><Popup>Destination: {destination.name}</Popup></Marker>
      </MapContainer>
      <div className="map-footer">
        <RiskLegend />
        <ul className="legend" aria-label="Route colors">
          {result.routes.map((route, i) => (
            <li key={route.id}><span className="legend-line" style={{ background: ROUTE_COLORS[i % ROUTE_COLORS.length] }} />{route.name}</li>
          ))}
        </ul>
      </div>
    </div>
  )
}

export default memo(RouteMap)
