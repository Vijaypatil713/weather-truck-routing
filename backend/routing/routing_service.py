
"""
OpenRouteService (routes) and Nominatim (place search) integration.

The ORS API key is read from the environment and never sent to the browser.
"""

import requests
from django.conf import settings
from django.core.cache import cache

from .errors import ServiceError


ORS_BASE = "https://api.heigit.org/openrouteservice/v2/directions"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

GEOCODE_CACHE_SECONDS = 24 * 3600
METERS_PER_MILE = 1609.344

ORS_ALTERNATIVE_LIMIT_CODES = {2004}


# ----------------------------- GEOCODING -----------------------------


def geocode(query, limit=5):
    """Search places by name/address using Nominatim."""

    query = (query or "").strip()

    if len(query) < 3:
        raise ServiceError(
            "Type at least 3 characters to search.",
            400,
            "query_too_short",
        )

    if len(query) > 200:
        raise ServiceError(
            "Search text is too long.",
            400,
            "query_too_long",
        )

    key = f"geo:{query.lower()}"
    cached = cache.get(key)

    if cached is not None:
        return cached

    try:
        response = requests.get(
            NOMINATIM_URL,
            params={
                "q": query,
                "format": "jsonv2",
                "limit": limit,
            },
            headers={
                "User-Agent": settings.NOMINATIM_USER_AGENT,
            },
            timeout=settings.API_TIMEOUT_SECONDS,
        )

    except requests.Timeout:
        raise ServiceError(
            "Location search timed out. Please retry.",
            504,
            "geocode_timeout",
        )

    except requests.RequestException as exc:
        raise ServiceError(
            f"Location search is unreachable: {str(exc)[:200]}",
            502,
            "geocode_unreachable",
        )

    if response.status_code == 429:
        raise ServiceError(
            "Location search rate limit reached. Please wait.",
            429,
            "geocode_rate_limited",
        )

    if response.status_code != 200:
        raise ServiceError(
            f"Location search failed with HTTP {response.status_code}.",
            502,
            "geocode_error",
        )

    try:
        results = [
            {
                "name": item["display_name"],
                "latitude": float(item["lat"]),
                "longitude": float(item["lon"]),
            }
            for item in response.json()
        ]

    except (ValueError, KeyError, TypeError):
        raise ServiceError(
            "Location search returned invalid data.",
            502,
            "geocode_invalid",
        )

    cache.set(key, results, GEOCODE_CACHE_SECONDS)

    return results


# ------------------------------ ROUTING ------------------------------


def _ors_error(response):
    """Extract error code and message from ORS response."""

    try:
        data = response.json()
        error = data.get("error", {})

        if isinstance(error, dict):
            return error.get("code"), error.get("message", "")

        return None, str(error)

    except (ValueError, AttributeError):
        return None, response.text[:500]


def _call_ors(origin, destination, with_alternatives=True):
    """Send a route request to OpenRouteService."""

    api_key = settings.ORS_API_KEY
    profile = settings.ORS_PROFILE

    body = {
        "coordinates": [
            [
                origin["longitude"],
                origin["latitude"],
            ],
            [
                destination["longitude"],
                destination["latitude"],
            ],
        ],
        "instructions": False,
    }

    if with_alternatives:
        body["alternative_routes"] = {
            "target_count": 3,
            "share_factor": 0.6,
            "weight_factor": 1.4,
        }

    try:
        response = requests.post(
            f"{ORS_BASE}/{profile}/geojson",
            json=body,
            headers={
                "Authorization": api_key,
                "Content-Type": "application/json",
            },
            timeout=settings.API_TIMEOUT_SECONDS,
        )

        return response

    except requests.Timeout:
        raise ServiceError(
            "OpenRouteService request timed out. Please retry.",
            504,
            "routing_timeout",
        )

    except requests.RequestException as exc:
        raise ServiceError(
            f"Cannot connect to OpenRouteService: {str(exc)[:200]}",
            502,
            "routing_unreachable",
        )


def _handle_ors_failure(response):
    """Convert ORS HTTP errors into useful application errors."""

    code, message = _ors_error(response)

    if response.status_code in (401, 403):
        raise ServiceError(
            "OpenRouteService rejected the API key. Check your ORS_API_KEY.",
            503,
            "ors_key_rejected",
        )

    if response.status_code == 429:
        raise ServiceError(
            "OpenRouteService API quota or rate limit reached.",
            429,
            "routing_rate_limited",
        )

    if code == 2010:
        raise ServiceError(
            "No road was found near the origin or destination. "
            "Try nearby locations.",
            422,
            "no_road_found",
        )

    if code == 2004:
        raise ServiceError(
            "The routing service rejected the alternative-route request. "
            "Please try again with a different trip.",
            422,
            "route_request_limit",
        )

    detail = (
        message
        or response.text[:500]
        or "No additional details provided."
    )

    raise ServiceError(
        f"OpenRouteService error "
        f"(HTTP {response.status_code}, code {code}): {detail}",
        502,
        "routing_error",
    )


def _route_fingerprint(coordinates):
    """
    Create a geometry-based fingerprint.

    This avoids incorrectly treating different routes as duplicates
    merely because they have similar distances or durations.
    """

    return tuple(
        (round(lat, 5), round(lon, 5))
        for lat, lon in coordinates
    )


def _parse_routes(data):
    """Convert ORS GeoJSON features into application route objects."""

    try:
        features = data["features"]

    except (KeyError, TypeError):
        raise ServiceError(
            "OpenRouteService returned an invalid response.",
            502,
            "routing_invalid",
        )

    routes = []
    seen = set()

    for feature in features:

        try:
            summary = feature["properties"]["summary"]
            raw_coordinates = feature["geometry"]["coordinates"]

            coordinates = [
                (float(coordinate[1]), float(coordinate[0]))
                for coordinate in raw_coordinates
            ]

            distance = float(summary["distance"])
            duration = float(summary["duration"])

            if not coordinates or distance <= 0 or duration <= 0:
                continue

        except (KeyError, TypeError, ValueError, IndexError):
            continue

        fingerprint = _route_fingerprint(coordinates)

        if fingerprint in seen:
            continue

        seen.add(fingerprint)

        routes.append({
            "coordinates": coordinates,
            "distance_m": distance,
            "duration_s": duration,
        })

    return routes


def get_routes(origin, destination):
    """
    Request up to three alternative truck routes.

    Returns:
        (routes, note)

    Each route contains:
        coordinates
        distance_m
        duration_s

    The routing service may return fewer than three alternatives.
    The application never creates fake or duplicated routes.
    """

    if not settings.ORS_API_KEY:
        raise ServiceError(
            "OpenRouteService API key is missing. "
            "Configure ORS_API_KEY in backend/.env.",
            503,
            "ors_not_configured",
        )

    if not isinstance(origin, dict) or not isinstance(destination, dict):
        raise ServiceError(
            "Invalid origin or destination.",
            400,
            "invalid_locations",
        )

    try:
        for location in (origin, destination):
            latitude = float(location["latitude"])
            longitude = float(location["longitude"])

            if not (-90 <= latitude <= 90):
                raise ValueError("Invalid latitude.")

            if not (-180 <= longitude <= 180):
                raise ValueError("Invalid longitude.")

    except (KeyError, TypeError, ValueError):
        raise ServiceError(
            "Please select valid origin and destination locations.",
            400,
            "invalid_coordinates",
        )

    note = None

    # First request: ask ORS for up to three alternatives.
    response = _call_ors(
        origin,
        destination,
        with_alternatives=True,
    )

    # If the alternative-route parameter is rejected,
    # retry with a normal single-route request.
    if response.status_code == 400:
        code, _ = _ors_error(response)

        if code in ORS_ALTERNATIVE_LIMIT_CODES:
            note = (
                "Alternative routes are unavailable for this trip. "
                "Showing the best available route instead."
            )

            response = _call_ors(
                origin,
                destination,
                with_alternatives=False,
            )

    # Check final response.
    if response.status_code != 200:
        _handle_ors_failure(response)

    # Parse response.
    try:
        data = response.json()

    except ValueError:
        raise ServiceError(
            "OpenRouteService returned invalid JSON.",
            502,
            "routing_invalid_json",
        )

    routes = _parse_routes(data)

    if not routes:
        raise ServiceError(
            "No valid routes were returned by OpenRouteService.",
            422,
            "no_route",
        )

    # Sort routes by travel duration.
    routes.sort(key=lambda route: route["duration_s"])

    if len(routes) < 3 and note is None:
        note = (
            f"OpenRouteService returned {len(routes)} distinct route(s). "
            "No duplicate routes were added."
        )

    return routes, note
