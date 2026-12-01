# API documentation

Base URL (local): `http://127.0.0.1:8000/api`
All responses are JSON. Errors always look like:

```json
{ "error": { "code": "validation_error", "message": "Some inputs are invalid.", "details": { "load_weight_lb": ["Ensure this value is greater than or equal to 1."] } } }
```

| Status | Meaning |
|-------:|---------|
| 400 | Invalid input (`validation_error`, `departure_in_past`, `query_too_short`) |
| 422 | Valid input but not routable (`no_road_found`, `too_many_checkpoints`, `route_too_long`) |
| 429 | Rate limit (ours, OpenRouteService, Open-Meteo or Nominatim) |
| 502 / 504 | An external service failed or timed out (retry) |
| 503 | Server not configured (`ors_not_configured`, `ors_key_rejected`) |

## GET `/health/`
```json
{ "status": "ok", "time": "2026-11-29T05:00:00+00:00",
  "services": { "routing": "configured", "weather": "ok" } }
```
`routing` is `configured` or `missing_api_key`. `weather` is `ok`, `degraded` or `unavailable` (cached 5 minutes).

## GET `/geocode/?q=Denver`
Place suggestions from Nominatim (cached 24 h). `q` must have 3-200 characters.
```json
{ "results": [ { "name": "Denver, Colorado, United States", "latitude": 39.7392, "longitude": -104.9903 } ] }
```

## POST `/trips/analyze/`
Request:
```json
{
  "origin":      { "name": "Denver, CO",         "latitude": 39.7392, "longitude": -104.9903 },
  "destination": { "name": "Salt Lake City, UT", "latitude": 40.7608, "longitude": -111.8910 },
  "departure_datetime": "2026-12-01T08:00:00",
  "load_weight_lb": 35000,
  "checkpoint_interval_miles": 25
}
```
- `departure_datetime` without an offset is read as **origin local time**; with an offset (`Z`, `+05:30`) it is used as given.
- `load_weight_lb`: 1 - 200,000. `checkpoint_interval_miles`: 10, 25 or 50 (default 25).
- Past departures (more than 1 hour ago) are rejected. A route may have at most 150 checkpoints.

Response (abridged):
```json
{
  "trip_id": 12,
  "inputs": { "origin": {}, "destination": {}, "departure_utc": "2026-12-01T15:00:00Z",
              "timezone": "America/Denver", "load_weight_lb": 35000, "checkpoint_interval_miles": 25 },
  "routes_requested": 3,
  "routes_returned": 2,
  "routes": [{
    "id": "route-1", "name": "Route A", "status": "recommended",
    "distance_miles": 520.4, "duration_seconds": 28100, "eta": "2026-12-01T22:48:20Z",
    "geometry": [[39.73, -104.99], "..."],
    "checkpoint_count": 22,
    "notes": ["Recommended: lowest assessed weather risk"],
    "summary": { "low_miles": 400.1, "moderate_miles": 60.0, "high_miles": 30.0, "severe_miles": 30.3,
                 "no_travel_miles": 0.0, "unknown_miles": 0.0, "known_miles": 520.4, "unknown_pct": 0.0,
                 "average_risk_score": 1.58, "overall_risk": "Severe", "has_no_travel": false },
    "checkpoints": [{
      "number": 1, "latitude": 39.7392, "longitude": -104.9903, "distance_miles": 0.0, "segment_miles": 12.5,
      "eta": "2026-12-01T15:00:00Z", "forecast_time": "2026-12-01T15:00:00Z", "forecast_available": true,
      "wind_mph": 12.3, "rain_in_hr": 0.0, "snow_in_hr": 0.0,
      "risk_level": 1, "risk_label": "Low", "wind_level": 1, "rain_level": 1, "snow_level": 1,
      "load_rule_applied": false, "explanation": "Wind 12.3 mph = Low; ...",
      "geometry_start": 0, "geometry_end": 40,
      "hourly": { "wind_mph": [49 values], "rain_in_hr": [], "snow_in_hr": [], "level": [], "wind_level": [], "rain_level": [], "snow_level": [] }
    }]
  }],
  "recommendation": { "recommended_route_id": "route-1", "no_safe_route": false, "forecast_unavailable": false,
                      "ranking": ["route-1", "route-2"], "excluded_route_ids": [], "explanation": "...", "priorities": [] },
  "forecast": { "source": "Open-Meteo", "heatmap_start": "2026-12-01T15:00:00Z", "heatmap_hours": 48,
                "checkpoints_total": 44, "checkpoints_with_forecast": 44, "unavailable_pct": 0.0, "assumptions": [] },
  "warnings": []
}
```
Notes
- `risk_level` is 1-5 (Low, Moderate, High, Severe, No Travel) or `null` when the forecast is unavailable.
- `hourly` has 49 entries (hour 0 to 48 from `heatmap_start`); `null` = forecast unavailable. It feeds the heatmap slider.
- `status` is `recommended`, `alternative` or `not_recommended` (the route has No Travel segments).
- If every route has No Travel segments, `recommended_route_id` is `null` and `no_safe_route` is `true`.

## GET `/weather/forecast/?latitude=39.74&longitude=-104.99&hours=48&start=2026-12-01T15:00:00Z`
Hourly series for one point (`hours` 1-120, default 48; `start` optional, default current hour).
```json
{ "latitude": 39.74, "longitude": -104.99, "source": "Open-Meteo",
  "units": { "wind": "mph", "rain": "in/h", "snow": "in/h" },
  "times": ["2026-12-01T15:00:00Z", "..."], "wind_mph": [], "rain_in_hr": [], "snow_in_hr": [] }
```

## GET `/trips/`
The 20 most recent saved analyses (id, origin, destination, departure, load, recommended route, created time).
