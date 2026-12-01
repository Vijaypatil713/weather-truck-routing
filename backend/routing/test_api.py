"""
API-level tests (need Django + DRF installed; external services are mocked).
Run with:  python manage.py test
"""
from unittest import mock

from django.core.cache import cache
from rest_framework.test import APITestCase

from .errors import ServiceError
from .models import Trip

VALID_BODY = {
    "origin": {"name": "Denver, CO", "latitude": 39.7392, "longitude": -104.9903},
    "destination": {"name": "Salt Lake City, UT", "latitude": 40.7608, "longitude": -111.8910},
    "departure_datetime": "2026-12-01T08:00:00",
    "load_weight_lb": 35000,
    "checkpoint_interval_miles": 25,
}


def fake_result():
    summary = {"low_miles": 10, "moderate_miles": 0, "high_miles": 0, "severe_miles": 0, "no_travel_miles": 0,
               "unknown_miles": 0, "known_miles": 10, "unknown_pct": 0, "average_risk_score": 1.0,
               "overall_risk": "Low", "has_no_travel": False}
    return {
        "inputs": {"origin": VALID_BODY["origin"], "destination": VALID_BODY["destination"],
                   "departure_utc": "2026-12-01T15:00:00Z", "timezone": "America/Denver",
                   "load_weight_lb": 35000, "checkpoint_interval_miles": 25},
        "routes": [{
            "id": "route-1", "name": "Route A", "distance_miles": 10, "duration_seconds": 600,
            "summary": summary,
            "checkpoints": [{"number": 1, "latitude": 1, "longitude": 1, "distance_miles": 0,
                             "eta": "2026-12-01T15:00:00Z", "wind_mph": 5, "rain_in_hr": 0, "snow_in_hr": 0,
                             "risk_level": 1, "forecast_available": True}],
        }],
        "recommendation": {"recommended_route_id": "route-1", "no_safe_route": False, "explanation": "ok"},
    }


class ApiTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_health(self):
        with mock.patch("routing.views.weather_service.ping", return_value="ok"):
            response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.json()["services"]["weather"], "ok")

    def test_analyze_rejects_invalid_input_with_json_error(self):
        body = {**VALID_BODY, "load_weight_lb": -5, "checkpoint_interval_miles": 30}
        response = self.client.post("/api/trips/analyze/", body, format="json")
        self.assertEqual(response.status_code, 400)
        error = response.json()["error"]
        self.assertEqual(error["code"], "validation_error")
        self.assertIn("load_weight_lb", error["details"])
        self.assertIn("checkpoint_interval_miles", error["details"])

    def test_analyze_rejects_identical_origin_and_destination(self):
        body = {**VALID_BODY, "destination": VALID_BODY["origin"]}
        response = self.client.post("/api/trips/analyze/", body, format="json")
        self.assertEqual(response.status_code, 400)

    def test_analyze_success_saves_trip(self):
        with mock.patch("routing.views.services.analyze_trip", return_value=fake_result()):
            response = self.client.post("/api/trips/analyze/", VALID_BODY, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.json()["trip_id"])
        self.assertEqual(Trip.objects.count(), 1)
        self.assertEqual(Trip.objects.first().routes.first().checkpoints.count(), 1)

    def test_service_errors_become_json_with_their_status(self):
        error = ServiceError("Weather API rate limit reached.", 429, "weather_rate_limited")
        with mock.patch("routing.views.services.analyze_trip", side_effect=error):
            response = self.client.post("/api/trips/analyze/", VALID_BODY, format="json")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["error"]["code"], "weather_rate_limited")

    def test_geocode_requires_three_characters(self):
        response = self.client.get("/api/geocode/", {"q": "de"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "query_too_short")

    def test_forecast_endpoint(self):
        from .weather_service import _normalise
        from .tests import make_open_meteo_item

        hourly = _normalise(make_open_meteo_item(hours=200))
        with mock.patch("routing.views.weather_service.fetch_forecasts", return_value={(39.74, -104.99): hourly}):
            response = self.client.get(
                "/api/weather/forecast/",
                {"latitude": 39.7392, "longitude": -104.9903, "hours": 3, "start": "2026-12-01T05:00:00Z"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data["times"]), 4)
        self.assertEqual(data["wind_mph"][0], 10.0)

    def test_forecast_validates_coordinates(self):
        response = self.client.get("/api/weather/forecast/", {"latitude": 123, "longitude": 0})
        self.assertEqual(response.status_code, 400)
