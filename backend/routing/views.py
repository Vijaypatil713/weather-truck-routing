"""
Thin HTTP layer: validate input, call the service functions, return JSON.
All business logic lives in services.py / risk_calculator.py / recommendation.py.
"""
import logging
from datetime import datetime, timedelta, timezone

from django.conf import settings
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView, exception_handler as drf_exception_handler

from . import persistence, routing_service, services, weather_service
from .errors import ServiceError
from .models import Trip
from .serializers import ForecastQuerySerializer, TripAnalyzeSerializer

logger = logging.getLogger(__name__)


def error_body(code, message, details=None):
    body = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return body


def api_exception_handler(exc, context):
    """Every error leaves the API as {"error": {"code", "message"}} JSON."""
    if isinstance(exc, ServiceError):
        return Response(error_body(exc.code, exc.message), status=exc.status)

    response = drf_exception_handler(exc, context)
    if response is None:  # unexpected bug: log it, do not leak internals
        logger.exception("Unhandled error in API view", exc_info=exc)
        return Response(error_body("server_error", "An unexpected server error occurred."), status=500)

    if isinstance(exc, ValidationError):
        response.data = error_body("validation_error", "Some inputs are invalid.", details=response.data)
    elif isinstance(exc, Throttled):
        response.data = error_body("rate_limited", "Too many requests. Please wait a moment and retry.")
    else:
        detail = response.data.get("detail", "Request failed.") if isinstance(response.data, dict) else "Request failed."
        response.data = error_body("request_error", str(detail))
    return response


class HealthView(APIView):
    """GET /api/health/ - used by the dashboard's status indicator."""

    throttle_classes = []

    def get(self, request):
        return Response({
            "status": "ok",
            "time": datetime.now(timezone.utc).isoformat(),
            "services": {
                "routing": "configured" if settings.ORS_API_KEY else "missing_api_key",
                "weather": weather_service.ping(),
            },
        })


class GeocodeView(APIView):
    """GET /api/geocode/?q=Denver - place suggestions for the form."""

    throttle_scope = "geocode"

    def get(self, request):
        return Response({"results": routing_service.geocode(request.query_params.get("q", ""))})


class TripAnalyzeView(APIView):
    """POST /api/trips/analyze/ - the main endpoint."""

    throttle_scope = "analyze"

    def post(self, request):
        serializer = TripAnalyzeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = services.analyze_trip(serializer.validated_data)
        result["trip_id"] = persistence.save_analysis(result)
        return Response(result)


class TripListView(APIView):
    """GET /api/trips/ - the 20 most recent analyses (history)."""

    throttle_scope = "forecast"

    def get(self, request):
        trips = Trip.objects.all()[:20]
        return Response({"results": [
            {
                "id": t.id,
                "origin": t.origin_name,
                "destination": t.destination_name,
                "departure_utc": t.departure_utc.isoformat(),
                "load_weight_lb": t.load_weight_lb,
                "checkpoint_interval_miles": t.checkpoint_interval_miles,
                "recommended_route_id": t.recommended_route_id,
                "no_safe_route": t.no_safe_route,
                "created_at": t.created_at.isoformat(),
            }
            for t in trips
        ]})


class ForecastView(APIView):
    """GET /api/weather/forecast/?latitude=..&longitude=..&hours=48&start=ISO"""

    throttle_scope = "forecast"

    def get(self, request):
        query = ForecastQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        lat, lon = query.validated_data["latitude"], query.validated_data["longitude"]
        hours = query.validated_data["hours"]
        start = query.validated_data.get("start") or datetime.now(timezone.utc)
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        start = start.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)

        days = weather_service.forecast_days_needed(start + timedelta(hours=hours))
        forecasts = weather_service.fetch_forecasts([(lat, lon)], days)
        hourly = weather_service.lookup(forecasts, lat, lon)
        wind, rain, snow = weather_service.hourly_series(hourly, start, hours)
        return Response({
            "latitude": lat,
            "longitude": lon,
            "source": "Open-Meteo",
            "units": {"wind": "mph", "rain": "in/h", "snow": "in/h"},
            "times": [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in range(hours + 1)],
            "wind_mph": wind,
            "rain_in_hr": rain,
            "snow_in_hr": snow,  # null = forecast unavailable for that hour
        })
