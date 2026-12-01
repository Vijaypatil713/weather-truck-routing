"""
Open-Meteo integration (https://open-meteo.com, free, no API key).

Key decisions (also documented in the README):
- Units are requested directly from the API: wind in mph, precipitation in inches.
- Open-Meteo's hourly `rain`, `showers` and `snowfall` are the SUM over the
  preceding hour, so their numeric value is already "inches per hour".
  We never divide a daily or forecast-total value to fake a rate.
- Rain intensity = `rain` + `showers` (liquid precipitation). We deliberately
  do not use `precipitation`, because it also contains the water content of snow
  and would double count snow as rain.
- All forecast times are requested in UTC (timezone=GMT), so a checkpoint's
  ETA (also UTC) is matched against the correct hour even when the route
  crosses time zones. The nearest hour is used.
- Missing data is returned as None - it is never replaced by current weather.
"""
from datetime import datetime, timedelta, timezone

import requests
from django.conf import settings
from django.core.cache import cache

from .errors import ServiceError

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARIABLES = "wind_speed_10m,rain,showers,snowfall"
FORECAST_CACHE_SECONDS = 30 * 60
TIMEZONE_CACHE_SECONDS = 24 * 3600
LOCATIONS_PER_REQUEST = 40  # keeps the request URL short
MAX_FORECAST_DAYS = 16  # Open-Meteo limit
FORECAST_DAY_BUCKETS = (2, 4, 8, 16)  # bucketed so cached forecasts get reused


def _time_key(moment):
    """'2026-12-01T08:00' - the hourly timestamp format Open-Meteo returns."""
    return moment.strftime("%Y-%m-%dT%H:00")


def nearest_hour(moment):
    """Round an aware datetime to the nearest full hour (UTC)."""
    moment = moment.astimezone(timezone.utc)
    return (moment + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)


def forecast_days_needed(last_needed_utc, now_utc=None):
    """How many forecast days (counting today) cover `last_needed_utc`."""
    now_utc = now_utc or datetime.now(timezone.utc)
    days = (last_needed_utc.date() - now_utc.date()).days + 1
    days = max(1, min(MAX_FORECAST_DAYS, days))
    return next(bucket for bucket in FORECAST_DAY_BUCKETS if days <= bucket)


def _get_json(params):
    """One HTTP call to Open-Meteo with timeout + friendly errors."""
    try:
        response = requests.get(OPEN_METEO_URL, params=params, timeout=settings.API_TIMEOUT_SECONDS)
    except requests.Timeout:
        raise ServiceError("The weather service timed out. Please retry.", 504, "weather_timeout")
    except requests.RequestException:
        raise ServiceError("The weather service is unreachable. Please retry.", 502, "weather_unreachable")

    if response.status_code == 429:
        raise ServiceError("Weather API rate limit reached. Wait a minute and retry.", 429, "weather_rate_limited")
    if response.status_code != 200:
        try:
            reason = response.json().get("reason", "")
        except ValueError:
            reason = ""
        raise ServiceError(f"The weather service returned an error. {reason}".strip(), 502, "weather_error")
    try:
        return response.json()
    except ValueError:
        raise ServiceError("The weather service returned an invalid response.", 502, "weather_invalid")


def _normalise(item):
    """Convert one Open-Meteo location result into our compact hourly structure."""
    hourly = item.get("hourly") or {}
    times = hourly.get("time") or []
    winds = hourly.get("wind_speed_10m") or [None] * len(times)
    rains = hourly.get("rain") or [None] * len(times)
    showers = hourly.get("showers") or [None] * len(times)
    snows = hourly.get("snowfall") or [None] * len(times)

    rain_total = []
    for rain, shower in zip(rains, showers):
        # rain intensity = rain + showers; both missing -> unknown
        rain_total.append(None if rain is None and shower is None else (rain or 0) + (shower or 0))

    return {
        "times": times,
        "wind_mph": winds,
        "rain_in_hr": rain_total,
        "snow_in_hr": snows,
        "index": {t: i for i, t in enumerate(times)},
    }


def fetch_forecasts(points, days):
    """
    Fetch hourly forecasts for many (lat, lon) points in as few requests as possible.

    Returns {(lat_2dp, lon_2dp): hourly_structure}. Coordinates are rounded to
    2 decimals (~1 km, finer than the weather model grid) so nearby checkpoints
    share one cached forecast.
    """
    unique = sorted({(round(lat, 2), round(lon, 2)) for lat, lon in points})
    result, missing = {}, []

    for point in unique:
        cached = cache.get(f"om:{point[0]}:{point[1]}:{days}")
        if cached is not None:
            result[point] = cached
        else:
            missing.append(point)

    for start in range(0, len(missing), LOCATIONS_PER_REQUEST):
        chunk = missing[start:start + LOCATIONS_PER_REQUEST]
        data = _get_json({
            "latitude": ",".join(str(p[0]) for p in chunk),
            "longitude": ",".join(str(p[1]) for p in chunk),
            "hourly": HOURLY_VARIABLES,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",  # also switches snowfall from cm to inches
            "timezone": "GMT",
            "forecast_days": days,
        })
        items = data if isinstance(data, list) else [data]  # many locations -> list
        if len(items) != len(chunk):
            raise ServiceError("The weather service returned incomplete data.", 502, "weather_invalid")
        for point, item in zip(chunk, items):
            normalised = _normalise(item)
            cache.set(f"om:{point[0]}:{point[1]}:{days}", normalised, FORECAST_CACHE_SECONDS)
            result[point] = normalised

    return result


def lookup(forecasts, lat, lon):
    return forecasts.get((round(lat, 2), round(lon, 2)))


def forecast_at(hourly, when_utc):
    """
    Forecast for the nearest hour to `when_utc`.
    Always returns a dict; `available` is False (values None) when the hour is
    outside the forecast range or the API had no value - never a made-up value.
    """
    unavailable = {"available": False, "wind_mph": None, "rain_in_hr": None, "snow_in_hr": None, "forecast_time": None}
    if not hourly:
        return unavailable
    key = _time_key(nearest_hour(when_utc))
    i = hourly["index"].get(key)
    if i is None:
        return unavailable
    wind, rain, snow = hourly["wind_mph"][i], hourly["rain_in_hr"][i], hourly["snow_in_hr"][i]
    if wind is None or rain is None or snow is None:
        return {**unavailable, "forecast_time": key + ":00Z"}
    return {
        "available": True,
        "wind_mph": round(wind, 1),
        "rain_in_hr": round(rain, 3),
        "snow_in_hr": round(snow, 3),
        "forecast_time": key + ":00Z",
    }


def hourly_series(hourly, start_utc, hours=48):
    """
    Values for start, start+1h ... start+`hours` h (hours+1 entries) used by the
    heatmap slider. Missing hours are None.
    """
    start = start_utc.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    wind, rain, snow = [], [], []
    for h in range(hours + 1):
        value = forecast_at(hourly, start + timedelta(hours=h))
        wind.append(value["wind_mph"])
        rain.append(value["rain_in_hr"])
        snow.append(value["snow_in_hr"])
    return wind, rain, snow


def get_timezone_name(lat, lon):
    """IANA time zone of a coordinate (e.g. 'Asia/Kolkata'), via Open-Meteo."""
    key = f"tz:{round(lat, 1)}:{round(lon, 1)}"
    cached = cache.get(key)
    if cached:
        return cached
    data = _get_json({
        "latitude": round(lat, 4), "longitude": round(lon, 4),
        "hourly": "temperature_2m", "forecast_days": 1, "timezone": "auto",
    })
    name = data.get("timezone")
    if not name:
        raise ServiceError("Could not determine the origin's time zone.", 502, "timezone_unavailable")
    cache.set(key, name, TIMEZONE_CACHE_SECONDS)
    return name


def ping():
    """Cheap availability check for the header status light (cached for 5 minutes)."""
    cached = cache.get("om:ping")
    if cached:
        return cached
    try:
        response = requests.get(
            OPEN_METEO_URL,
            params={"latitude": 0, "longitude": 0, "hourly": "temperature_2m", "forecast_days": 1},
            timeout=5,
        )
        status = "ok" if response.status_code == 200 else "degraded"
    except requests.RequestException:
        status = "unavailable"
    cache.set("om:ping", status, 300)
    return status
