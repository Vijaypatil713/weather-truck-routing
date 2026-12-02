
"""
Open-Meteo integration (https://open-meteo.com, free, no API key).

Key decisions:
- Wind is requested in mph and precipitation in inches.
- Rain intensity = rain + showers.
- Snowfall is kept separate from rain.
- Forecast times are requested in UTC.
- Missing forecast data remains None.
"""
import logging
from datetime import datetime, timedelta, timezone

import requests
from django.conf import settings
from django.core.cache import cache

from .errors import ServiceError

logger = logging.getLogger(__name__)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARIABLES = "wind_speed_10m,rain,showers,snowfall"

FORECAST_CACHE_SECONDS = 30 * 60
TIMEZONE_CACHE_SECONDS = 24 * 3600
LOCATIONS_PER_REQUEST = 40
MAX_FORECAST_DAYS = 16

FORECAST_DAY_BUCKETS = (2, 4, 8, 16)


def _time_key(moment):
    """Return an hourly timestamp in Open-Meteo format."""
    return moment.strftime("%Y-%m-%dT%H:00")


def nearest_hour(moment):
    """Round an aware datetime to the nearest full UTC hour."""
    moment = moment.astimezone(timezone.utc)
    return (
        moment + timedelta(minutes=30)
    ).replace(minute=0, second=0, microsecond=0)


def forecast_days_needed(last_needed_utc, now_utc=None):
    """Calculate the forecast days required, using cache-friendly buckets."""
    now_utc = now_utc or datetime.now(timezone.utc)

    days = (last_needed_utc.date() - now_utc.date()).days + 1
    days = max(1, min(MAX_FORECAST_DAYS, days))

    return next(
        bucket for bucket in FORECAST_DAY_BUCKETS
        if days <= bucket
    )


def _get_json(params):
    """Make an Open-Meteo request with timeout and friendly errors."""
    try:
        response = requests.get(
            OPEN_METEO_URL,
            params=params,
            timeout=settings.API_TIMEOUT_SECONDS,
        )

    except requests.Timeout:
        logger.exception("Open-Meteo request timed out")
        raise ServiceError(
            "The weather service timed out. Please retry.",
            504,
            "weather_timeout",
        )

    except requests.RequestException:
        logger.exception("Open-Meteo request failed")
        raise ServiceError(
            "The weather service is unreachable. Please retry.",
            502,
            "weather_unreachable",
        )

    if response.status_code == 429:
        logger.warning("Open-Meteo rate limit reached")
        raise ServiceError(
            "Weather API rate limit reached. Wait a minute and retry.",
            429,
            "weather_rate_limited",
        )

    if response.status_code != 200:
        try:
            reason = response.json().get("reason", "")
        except ValueError:
            reason = ""

        logger.warning(
            "Open-Meteo returned HTTP %s: %s",
            response.status_code,
            reason or response.text[:300],
        )

        raise ServiceError(
            f"The weather service returned an error. {reason}".strip(),
            502,
            "weather_error",
        )

    try:
        return response.json()

    except ValueError:
        logger.exception("Open-Meteo returned invalid JSON")
        raise ServiceError(
            "The weather service returned an invalid response.",
            502,
            "weather_invalid",
        )


def _normalise(item):
    """Convert one location result into compact hourly weather data."""
    hourly = item.get("hourly") or {}

    times = hourly.get("time") or []

    winds = hourly.get("wind_speed_10m") or [None] * len(times)
    rains = hourly.get("rain") or [None] * len(times)
    showers = hourly.get("showers") or [None] * len(times)
    snows = hourly.get("snowfall") or [None] * len(times)

    rain_total = []

    for rain, shower in zip(rains, showers):
        if rain is None and shower is None:
            rain_total.append(None)
        else:
            rain_total.append((rain or 0) + (shower or 0))

    return {
        "times": times,
        "wind_mph": winds,
        "rain_in_hr": rain_total,
        "snow_in_hr": snows,
        "index": {
            timestamp: index
            for index, timestamp in enumerate(times)
        },
    }


def fetch_forecasts(points, days):
    """
    Fetch hourly forecasts for multiple latitude/longitude points.

    Returns a dictionary keyed by rounded coordinates.
    """
    unique = sorted({
        (round(lat, 2), round(lon, 2))
        for lat, lon in points
    })

    result = {}
    missing = []

    for point in unique:
        cache_key = f"om:{point[0]}:{point[1]}:{days}"
        cached = cache.get(cache_key)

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
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "forecast_days": days,
        })

        items = data if isinstance(data, list) else [data]

        if len(items) != len(chunk):
            logger.warning(
                "Open-Meteo returned %s results for %s requested locations",
                len(items),
                len(chunk),
            )

            raise ServiceError(
                "The weather service returned incomplete data.",
                502,
                "weather_invalid",
            )

        for point, item in zip(chunk, items):
            normalised = _normalise(item)

            cache_key = f"om:{point[0]}:{point[1]}:{days}"

            cache.set(
                cache_key,
                normalised,
                FORECAST_CACHE_SECONDS,
            )

            result[point] = normalised

    return result


def lookup(forecasts, lat, lon):
    """Find forecast data for a coordinate."""
    return forecasts.get((round(lat, 2), round(lon, 2)))


def forecast_at(hourly, when_utc):
    """
    Return weather for the nearest hour.

    Missing data is never replaced with invented values.
    """
    unavailable = {
        "available": False,
        "wind_mph": None,
        "rain_in_hr": None,
        "snow_in_hr": None,
        "forecast_time": None,
    }

    if not hourly:
        return unavailable

    key = _time_key(nearest_hour(when_utc))
    index = hourly["index"].get(key)

    if index is None:
        return unavailable

    wind = hourly["wind_mph"][index]
    rain = hourly["rain_in_hr"][index]
    snow = hourly["snow_in_hr"][index]

    if wind is None or rain is None or snow is None:
        return {
            **unavailable,
            "forecast_time": key + ":00Z",
        }

    return {
        "available": True,
        "wind_mph": round(wind, 1),
        "rain_in_hr": round(rain, 3),
        "snow_in_hr": round(snow, 3),
        "forecast_time": key + ":00Z",
    }


def hourly_series(hourly, start_utc, hours=48):
    """Return hourly weather arrays for the heatmap."""
    start = (
        start_utc.astimezone(timezone.utc)
        .replace(minute=0, second=0, microsecond=0)
    )

    wind = []
    rain = []
    snow = []

    for hour in range(hours + 1):
        value = forecast_at(
            hourly,
            start + timedelta(hours=hour),
        )

        wind.append(value["wind_mph"])
        rain.append(value["rain_in_hr"])
        snow.append(value["snow_in_hr"])

    return wind, rain, snow


def get_timezone_name(lat, lon):
    """Get the IANA timezone for a coordinate."""
    key = f"tz:{round(lat, 1)}:{round(lon, 1)}"

    cached = cache.get(key)

    if cached:
        return cached

    data = _get_json({
        "latitude": round(lat, 4),
        "longitude": round(lon, 4),
        "hourly": "temperature_2m",
        "forecast_days": 1,
        "timezone": "auto",
    })

    name = data.get("timezone")

    if not name:
        raise ServiceError(
            "Could not determine the origin's time zone.",
            502,
            "timezone_unavailable",
        )

    cache.set(key, name, TIMEZONE_CACHE_SECONDS)

    return name


def ping():
    """
    Check Open-Meteo availability for the dashboard status indicator.

    Cache duration is 60 seconds so new diagnostics appear quickly.
    """
    cached = cache.get("om:ping")

    if cached:
        return cached

    try:
        response = requests.get(
            OPEN_METEO_URL,
            params={
                "latitude": 0,
                "longitude": 0,
                "hourly": "temperature_2m",
                "forecast_days": 1,
            },
            timeout=10,
        )

        if response.status_code == 200:
            status = "ok"

        else:
            logger.warning(
                "Open-Meteo health check returned HTTP %s: %s",
                response.status_code,
                response.text[:300],
            )

            status = "degraded"

    except requests.RequestException:
        logger.exception("Open-Meteo health check failed")
        status = "unavailable"

    cache.set("om:ping", status, 21600)

    return status
