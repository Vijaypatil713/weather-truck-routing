"""
Business logic that glues everything together (no HTTP / Django view code):

    geometry helpers -> checkpoint generation -> ETA -> weather lookup
    -> risk classification -> route summary -> recommendation
"""
import bisect
import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import recommendation, risk_calculator, routing_service, weather_service
from .errors import ServiceError

METERS_PER_MILE = 1609.344
EARTH_RADIUS_MILES = 3958.8
MAX_CHECKPOINTS_PER_ROUTE = 150   # keeps API calls and response size reasonable
MAX_GEOMETRY_POINTS = 4000        # long routes are thinned for the browser
HEATMAP_HOURS = 48
PAST_DEPARTURE_GRACE = timedelta(hours=1)

ASSUMPTIONS = [
    "Travel speed is constant along each route (ETA = departure + duration x distance fraction).",
    "Each checkpoint's weather is the Open-Meteo forecast for the hour nearest its ETA.",
    "Open-Meteo hourly rain, showers and snowfall are sums over the preceding hour, so they are used directly as inches per hour.",
    "Rain intensity = rain + showers. Total precipitation is not used because it includes snow.",
    "Each checkpoint represents the stretch of road halfway to its neighbours; segments never overlap.",
    "Where no forecast exists the segment is 'unknown' - it is never counted as Low risk.",
]


# ------------------------------ geometry ------------------------------
def haversine_miles(lat1, lon1, lat2, lon2):
    """Great-circle distance between two coordinates in miles."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dlmb = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def decimate(coords, max_points=MAX_GEOMETRY_POINTS):
    """Keep every n-th vertex (and always the last) so huge routes stay small."""
    if len(coords) <= max_points:
        return list(coords)
    step = math.ceil(len(coords) / max_points)
    thinned = list(coords[::step])
    if thinned[-1] != coords[-1]:
        thinned.append(coords[-1])
    return thinned


def cumulative_miles(coords, total_miles):
    """
    Distance from the route start at every vertex, scaled so the last value
    equals the routing service's official distance.
    """
    cum = [0.0]
    for (la1, lo1), (la2, lo2) in zip(coords, coords[1:]):
        cum.append(cum[-1] + haversine_miles(la1, lo1, la2, lo2))
    scale = total_miles / cum[-1] if cum[-1] > 0 else 1.0
    return [value * scale for value in cum]


def index_at(cum, distance):
    """Index of the last vertex at or before `distance`."""
    return min(max(bisect.bisect_right(cum, distance) - 1, 0), len(cum) - 1)


def point_at(coords, cum, distance):
    """Latitude/longitude `distance` miles along the route (linear interpolation)."""
    i = index_at(cum, distance)
    if i >= len(coords) - 1:
        return coords[-1]
    span = cum[i + 1] - cum[i]
    fraction = 0.0 if span <= 0 else (distance - cum[i]) / span
    return (
        coords[i][0] + fraction * (coords[i + 1][0] - coords[i][0]),
        coords[i][1] + fraction * (coords[i + 1][1] - coords[i][1]),
    )


# --------------------------- checkpoints & ETA ---------------------------
def checkpoint_distances(total_miles, interval_miles):
    """
    Distances (miles from origin) where weather is sampled:
    the origin, every `interval_miles`, and always the destination.
    """
    distances = [0.0]
    k = 1
    while k * interval_miles < total_miles - 1e-6:
        distances.append(float(k * interval_miles))
        k += 1
    if total_miles - distances[-1] > 1e-6:
        distances.append(float(total_miles))
    return distances


def eta_at(departure_utc, duration_seconds, distance_miles, total_miles):
    """Estimated arrival at a checkpoint: departure + share of the total trip time."""
    fraction = 0.0 if total_miles <= 0 else distance_miles / total_miles
    return departure_utc + timedelta(seconds=duration_seconds * fraction)


def build_checkpoints(coords, total_miles, duration_seconds, interval_miles, departure_utc):
    """Create the raw checkpoints (position, distance, ETA, owned road segment)."""
    cum = cumulative_miles(coords, total_miles)
    distances = checkpoint_distances(total_miles, interval_miles)
    segments = risk_calculator.segment_lengths(distances, total_miles)

    checkpoints = []
    for number, (d, (seg_start, seg_end)) in enumerate(zip(distances, segments), start=1):
        lat, lon = point_at(coords, cum, d)
        checkpoints.append({
            "number": number,
            "latitude": lat,
            "longitude": lon,
            "distance_miles": d,
            "eta_dt": eta_at(departure_utc, duration_seconds, d, total_miles),
            "segment": (seg_start, seg_end),
            # vertex range of the route geometry covered by this checkpoint (for the heatmap)
            "geometry_start": index_at(cum, seg_start),
            "geometry_end": min(index_at(cum, seg_end) + 1, len(coords) - 1),
        })
    return checkpoints


# ------------------------------- helpers -------------------------------
def iso_utc(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_departure(naive_or_aware, origin, now=None):
    """
    The user types a departure time in the ORIGIN's local time. Convert it to UTC
    using the origin's time zone (looked up via Open-Meteo). Returns (utc, tz_name).
    """
    tz_name = weather_service.get_timezone_name(origin["latitude"], origin["longitude"])
    departure = naive_or_aware
    if departure.tzinfo is None:
        departure = departure.replace(tzinfo=ZoneInfo(tz_name))
    departure_utc = departure.astimezone(timezone.utc)
    now = now or datetime.now(timezone.utc)
    if departure_utc < now - PAST_DEPARTURE_GRACE:
        raise ServiceError("The departure time is in the past. Choose a current or future time.", 400, "departure_in_past")
    return departure_utc, tz_name


def _hourly_block(hourly, start_utc, load_lb):
    """48-hour forecast + risk levels for one checkpoint (drives the heatmap slider)."""
    wind, rain, snow = weather_service.hourly_series(hourly, start_utc, HEATMAP_HOURS)
    block = {"wind_mph": wind, "rain_in_hr": rain, "snow_in_hr": snow,
             "level": [], "wind_level": [], "rain_level": [], "snow_level": []}
    for w, r, s in zip(wind, rain, snow):
        c = risk_calculator.classify_checkpoint(w, r, s, load_lb)
        block["level"].append(c["level"])
        # single-layer levels need only their own variable
        block["wind_level"].append(None if w is None else int(risk_calculator.classify_wind(w)))
        block["rain_level"].append(None if r is None else int(risk_calculator.classify_rain(r)))
        block["snow_level"].append(None if s is None else int(risk_calculator.classify_snow(s)))
    return block


# ------------------------------ main entry ------------------------------
def analyze_trip(data, now=None):
    """
    data = validated request: origin, destination, departure_datetime,
           load_weight_lb, checkpoint_interval_miles.
    Returns the full JSON-serialisable analysis.
    """
    origin, destination = data["origin"], data["destination"]
    load_lb = data["load_weight_lb"]
    interval = data["checkpoint_interval_miles"]

    departure_utc, tz_name = resolve_departure(data["departure_datetime"], origin, now)
    raw_routes, routing_note = routing_service.get_routes(origin, destination)

    # 1) routes -> checkpoints with ETAs
    built = []
    for index, raw in enumerate(raw_routes):
        total_miles = raw["distance_m"] / METERS_PER_MILE
        if total_miles < 0.05:
            raise ServiceError("Origin and destination are too close together.", 422, "too_close")
        coords = decimate(raw["coordinates"])
        checkpoints = build_checkpoints(coords, total_miles, raw["duration_s"], interval, departure_utc)
        if len(checkpoints) > MAX_CHECKPOINTS_PER_ROUTE:
            raise ServiceError(
                f"This route needs {len(checkpoints)} weather checkpoints (limit {MAX_CHECKPOINTS_PER_ROUTE}). "
                "Choose a larger checkpoint interval.", 422, "too_many_checkpoints")
        built.append({"index": index, "coords": coords, "total_miles": total_miles,
                      "duration_s": raw["duration_s"], "checkpoints": checkpoints})

    # 2) one batched forecast download for every checkpoint of every route
    heat_start = departure_utc.replace(minute=0, second=0, microsecond=0)
    last_needed = max([heat_start + timedelta(hours=HEATMAP_HOURS)] +
                      [c["eta_dt"] for r in built for c in r["checkpoints"]])
    days = weather_service.forecast_days_needed(last_needed, now)
    points = [(c["latitude"], c["longitude"]) for r in built for c in r["checkpoints"]]
    forecasts = weather_service.fetch_forecasts(points, days)

    # 3) classify every checkpoint and summarise every route
    routes_out, rec_input = [], []
    total_cp = available_cp = 0
    for r in built:
        cp_out, levels = [], []
        for c in r["checkpoints"]:
            hourly = weather_service.lookup(forecasts, c["latitude"], c["longitude"])
            fc = weather_service.forecast_at(hourly, c["eta_dt"])
            risk = risk_calculator.classify_checkpoint(fc["wind_mph"], fc["rain_in_hr"], fc["snow_in_hr"], load_lb)
            levels.append(risk["level"])
            total_cp += 1
            available_cp += 1 if fc["available"] else 0
            cp_out.append({
                "number": c["number"],
                "latitude": round(c["latitude"], 5),
                "longitude": round(c["longitude"], 5),
                "distance_miles": round(c["distance_miles"], 1),
                "segment_miles": round(c["segment"][1] - c["segment"][0], 2),
                "eta": iso_utc(c["eta_dt"]),
                "forecast_time": fc["forecast_time"],
                "forecast_available": fc["available"],
                "wind_mph": fc["wind_mph"],
                "rain_in_hr": fc["rain_in_hr"],
                "snow_in_hr": fc["snow_in_hr"],
                "risk_level": risk["level"],
                "risk_label": risk["label"],
                "wind_level": risk["wind_level"],
                "rain_level": risk["rain_level"],
                "snow_level": risk["snow_level"],
                "load_rule_applied": risk["load_rule_applied"],
                "explanation": risk["explanation"],
                "geometry_start": c["geometry_start"],
                "geometry_end": c["geometry_end"],
                "hourly": _hourly_block(hourly, heat_start, load_lb),
            })

        segments = [c["segment"] for c in r["checkpoints"]]
        summary = risk_calculator.summarize_route(levels, segments, r["total_miles"])
        route_id = f"route-{r['index'] + 1}"
        name = f"Route {chr(65 + r['index'])}"
        rec_input.append({"id": route_id, "name": name, "duration_seconds": r["duration_s"], "summary": summary})
        routes_out.append({
            "id": route_id,
            "name": name,
            "distance_miles": round(r["total_miles"], 1),
            "duration_seconds": round(r["duration_s"]),
            "eta": iso_utc(departure_utc + timedelta(seconds=r["duration_s"])),
            "geometry": [[round(la, 5), round(lo, 5)] for la, lo in r["coords"]],
            "checkpoint_count": len(cp_out),
            "checkpoints": cp_out,
            "summary": summary,
        })

    # 4) recommendation
    rec = recommendation.recommend(rec_input)
    for route in routes_out:
        if route["id"] == rec["recommended_route_id"]:
            route["status"] = "recommended"
        elif route["summary"]["has_no_travel"]:
            route["status"] = "not_recommended"
        else:
            route["status"] = "alternative"
        route["notes"] = rec["route_notes"].get(route["id"], [])

    warnings = []
    if routing_note:
        warnings.append(routing_note)
    unavailable_cp = total_cp - available_cp
    if unavailable_cp:
        warnings.append(
            f"Forecast data was unavailable for {unavailable_cp} of {total_cp} checkpoints "
            "(for example when the ETA is beyond the 16-day forecast). Those stretches are shown as unknown."
        )

    return {
        "inputs": {
            "origin": origin,
            "destination": destination,
            "departure_utc": iso_utc(departure_utc),
            "timezone": tz_name,
            "load_weight_lb": load_lb,
            "checkpoint_interval_miles": interval,
        },
        "routes_requested": 3,
        "routes_returned": len(routes_out),
        "routes": routes_out,
        "recommendation": {k: v for k, v in rec.items() if k != "route_notes"},
        "forecast": {
            "source": "Open-Meteo",
            "heatmap_start": iso_utc(heat_start),
            "heatmap_hours": HEATMAP_HOURS,
            "checkpoints_total": total_cp,
            "checkpoints_with_forecast": available_cp,
            "unavailable_pct": round(100 * unavailable_cp / total_cp, 1) if total_cp else 0.0,
            "assumptions": ASSUMPTIONS,
        },
        "warnings": warnings,
    }
