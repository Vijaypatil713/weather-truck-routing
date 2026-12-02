
"""
WeatherAPI integration.

WeatherAPI provides hourly forecasts for up to 3 days on the free plan.
All timestamps are normalised to UTC.

Rain and snow are kept separate where possible:
- precip_in is used as rain when snow is absent.
- When snowfall is reported, rain is set to zero to avoid counting
  total precipitation as both rain and snow.
- Snowfall is converted from centimetres to inches.
- Missing values remain None.
"""

import logging
from datetime import datetime, timedelta, timezone

import requests
from django.conf import settings
from django.core.cache import cache

from .errors import ServiceError

logger = logging.getLogger(__name__)

WEATHERAPI_BASE_URL = "https://api.weatherapi.com/v1"

FORECAST_CACHE_SECONDS = 30 * 60
TIMEZONE_CACHE_SECONDS = 24 * 3600
MAX_FORECAST_DAYS = 3

CM_TO_INCHES = 0.3937007874


def _time_key(moment):
    """Return an hourly UTC timestamp."""
    return moment.strftime("%Y-%m-%dT%H:00")


def nearest_hour(moment):
    """Round an aware datetime to the nearest full UTC hour."""
    moment = moment.astimezone(timezone.utc)
    return (
        moment + timedelta(minutes=30)
    ).replace(minute=0, second=0, microsecond=0)


def forecast_days_needed(last_needed_utc, now_utc=None):
    """Calculate required days, limited to WeatherAPI's 3-day free forecast."""
    now_utc = now_utc or datetime.now(timezone.utc)

    days = (last_needed_utc.date() - now_utc.date()).days + 1

    return max(1, min(MAX_FORECAST_DAYS, days))


def _get_json(endpoint, params):
    """Make a WeatherAPI request with friendly error handling."""

    api_key = getattr(settings, "WEATHERAPI_KEY", "")

    if not api_key:
        raise ServiceError(
            "WeatherAPI key is not configured on the server.",
            503,
            "weather_not_configured",
        )

    request_params = {
        **params,
        "key": api_key,
    }

    try:
        response = requests.get(
            f"{WEATHERAPI_BASE_URL}/{endpoint}",
            params=request_params,
            timeout=settings.API_TIMEOUT_SECONDS,
        )

    except requests.Timeout:
        logger.exception("WeatherAPI request timed out")
        raise ServiceError(
            "The weather service timed out. Please retry.",
            504,
            "weather_timeout",
        )

    except requests.RequestException:
        logger.exception("WeatherAPI request failed")
        raise ServiceError(
            "The weather service is unreachable. Please retry.",
            502,
            "weather_unreachable",
        )

    try:
        data = response.json()
    except ValueError:
        logger.warning("WeatherAPI returned invalid JSON")
        raise ServiceError(
            "The weather service returned an invalid response.",
            502,
            "weather_invalid",
        )

    api_error = data.get("error") if isinstance(data, dict) else None

    if response.status_code == 429:
        logger.warning("WeatherAPI rate limit reached")
        raise ServiceError(
            "Weather API request limit reached. Please retry later.",
            429,
            "weather_rate_limited",
        )

    if response.status_code != 200 or api_error:
        message = (
            api_error.get("message", "")
            if isinstance(api_error, dict)
            else ""
        )

        error_code = (
            api_error.get("code")
            if isinstance(api_error, dict)
            else None
        )

        logger.warning(
            "WeatherAPI returned HTTP %s, code %s: %s",
            response.status_code,
            error_code,
            message,
        )

        if error_code in (2007, 2008):
            raise ServiceError(
                "WeatherAPI request limit reached or account access is restricted.",
                429,
                "weather_rate_limited",
            )

        raise ServiceError(
            f"The weather service returned an error. {message}".strip(),
            502,
            "weather_error",
        )

    return data


def _normalise(item):
    """Convert WeatherAPI forecast data into the existing app format."""

    forecast_days = (item.get("forecast") or {}).get("forecastday") or []

    times = []
    winds = []
    rains = []
    snows = []

    for day in forecast_days:
        for hour in day.get("hour", []):
            timestamp = hour.get("time_epoch")

            if timestamp is None:
                continue

            moment = datetime.fromtimestamp(
                timestamp,
                timezone.utc,
            )

            times.append(_time_key(moment))

            wind = hour.get("wind_mph")
            precipitation = hour.get("precip_in")
            snow_cm = hour.get("snow_cm")

            winds.append(
                float(wind) if wind is not None else None
            )

            if precipitation is None or snow_cm is None:
                rains.append(None)
                snows.append(None)
            else:
                snow_inches = float(snow_cm) * CM_TO_INCHES

                # WeatherAPI precip_in can include frozen precipitation.
                # Avoid counting snowfall again as rain.
                rain_inches = (
                    0.0 if float(snow_cm) > 0
                    else float(precipitation)
                )

                rains.append(rain_inches)
                snows.append(snow_inches)

    return {
        "times": times,
        "wind_mph": winds,
        "rain_in_hr": rains,
        "snow_in_hr": snows,
        "index": {
            timestamp: index
            for index, timestamp in enumerate(times)
        },
    }


def fetch_forecasts(points, days):
    """
    Fetch hourly forecasts for multiple coordinates.

    WeatherAPI accepts one coordinate per request.
    Results are cached by rounded coordinates.
    """

    unique = sorted({
        (round(lat, 2), round(lon, 2))
        for lat, lon in points
    })

    result = {}

    # Request all 3 available forecast days so the heatmap can
    # display its full 48-hour window where forecast data exists.
    request_days = MAX_FORECAST_DAYS

    for point in unique:
        cache_key = f"wa:{point[0]}:{point[1]}:{request_days}"

        cached = cache.get(cache_key)

        if cached is not None:
            result[point] = cached
            continue

        data = _get_json(
            "forecast.json",
            {
                "q": f"{point[0]},{point[1]}",
                "days": request_days,
                "aqi": "no",
                "alerts": "no",
            },
        )

        normalised = _normalise(data)

        if not normalised["times"]:
            logger.warning(
                "WeatherAPI returned no hourly forecast for %s",
                point,
            )
            raise ServiceError(
                "The weather service returned incomplete forecast data.",
                502,
                "weather_invalid",
            )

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
    Return weather for the nearest forecast hour.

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

    key = f"wa:tz:{round(lat, 1)}:{round(lon, 1)}"

    cached = cache.get(key)

    if cached:
        return cached

    data = _get_json(
        "current.json",
        {
            "q": f"{round(lat, 4)},{round(lon, 4)}",
        },
    )

    name = (data.get("location") or {}).get("tz_id")

    if not name:
        raise ServiceError(
            "Could not determine the origin's time zone.",
            502,
            "timezone_unavailable",
        )

    cache.set(key, name, TIMEZONE_CACHE_SECONDS)

    return name


def ping():
    """Check WeatherAPI availability for the dashboard status indicator."""

    cached = cache.get("wa:ping")

    if cached:
        return cached

    try:
        _get_json(
            "current.json",
            {"q": "London"},
        )
        status = "ok"

    except ServiceError as exc:
        logger.warning("WeatherAPI health check failed: %s", exc)
        status = "degraded"

    except Exception:
        logger.exception("Unexpected WeatherAPI health check failure")
        status = "unavailable"

    cache.set("wa:ping", status, 21600)

    return status
