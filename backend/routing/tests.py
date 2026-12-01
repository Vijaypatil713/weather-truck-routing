"""
Unit tests for the routing logic. External APIs (OpenRouteService, Open-Meteo,
Nominatim) are always mocked, so no API keys or internet are needed:

    python manage.py test
"""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.core.cache import cache

from . import recommendation, risk_calculator as rc, routing_service, services, weather_service
from .errors import ServiceError
from .risk_calculator import Risk

UTC = timezone.utc


# ---------------------------------------------------------------- helpers
def make_open_meteo_item(start="2026-11-29T00:00", hours=192, wind=10.0, rain=0.0, snow=0.0, overrides=None):
    """Fake Open-Meteo location payload. overrides = {'2026-12-01T05:00': (wind, rain, snow)}"""
    overrides = overrides or {}
    t0 = datetime.fromisoformat(start)
    times, winds, rains, showers, snows = [], [], [], [], []
    for h in range(hours):
        key = (t0 + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00")
        w, r, s = overrides.get(key, (wind, rain, snow))
        times.append(key)
        winds.append(w)
        rains.append(r)
        showers.append(0.0 if r is not None else None)
        snows.append(s)
    return {"hourly": {"time": times, "wind_speed_10m": winds, "rain": rains, "showers": showers, "snowfall": snows}}


def straight_route(miles=100.0, duration_s=7200.0):
    """A straight west-to-east route near the equator with an exact length."""
    degrees = miles / 69.17
    coords = [(0.0, degrees * i / 10) for i in range(11)]
    return {"coordinates": coords, "distance_m": miles * services.METERS_PER_MILE, "duration_s": duration_s}


def route_entry(rid, severe=0.0, high=0.0, avg=1.5, duration=3600, no_travel=0.0, known=100.0, unknown_pct=0.0):
    return {
        "id": rid, "name": f"Route {rid}", "duration_seconds": duration,
        "summary": {
            "severe_miles": severe, "high_miles": high, "no_travel_miles": no_travel,
            "average_risk_score": avg, "known_miles": known, "unknown_pct": unknown_pct,
            "has_no_travel": no_travel > 0,
        },
    }


# ---------------------------------------------------------- risk classification
class WindRainSnowClassificationTests(unittest.TestCase):
    def test_wind_thresholds(self):
        cases = {0: Risk.LOW, 24: Risk.LOW, 24.9: Risk.LOW, 25: Risk.MODERATE, 34.9: Risk.MODERATE,
                 35: Risk.HIGH, 44.9: Risk.HIGH, 45: Risk.SEVERE, 54.9: Risk.SEVERE, 55: Risk.NO_TRAVEL, 80: Risk.NO_TRAVEL}
        for mph, expected in cases.items():
            self.assertEqual(rc.classify_wind(mph), expected, f"wind {mph}")

    def test_rain_thresholds(self):
        cases = {0.05: Risk.LOW, 0.10: Risk.MODERATE, 0.25: Risk.MODERATE, 0.26: Risk.HIGH, 0.30: Risk.HIGH,
                 0.50: Risk.HIGH, 0.51: Risk.SEVERE, 0.60: Risk.SEVERE, 1.00: Risk.SEVERE, 1.01: Risk.NO_TRAVEL}
        for rain, expected in cases.items():
            self.assertEqual(rc.classify_rain(rain), expected, f"rain {rain}")

    def test_snow_thresholds(self):
        cases = {0.3: Risk.LOW, 0.5: Risk.MODERATE, 1.0: Risk.MODERATE, 1.01: Risk.HIGH, 1.5: Risk.HIGH,
                 2.0: Risk.HIGH, 2.5: Risk.SEVERE, 3.0: Risk.SEVERE, 3.1: Risk.NO_TRAVEL}
        for snow, expected in cases.items():
            self.assertEqual(rc.classify_snow(snow), expected, f"snow {snow}")

    def test_highest_of_the_three_wins(self):
        result = rc.classify_checkpoint(wind_mph=10, rain_in_hr=0.3, snow_in_hr=2.5, load_lb=10000)
        self.assertEqual(result["level"], Risk.SEVERE)  # snow 2.5 is Severe, rain is only High


class LoadRuleTests(unittest.TestCase):
    def test_50mph_light_load_is_severe_only(self):
        self.assertEqual(rc.classify_checkpoint(50, 0, 0, 25000)["level"], Risk.SEVERE)

    def test_50mph_heavy_load_is_no_travel(self):
        result = rc.classify_checkpoint(50, 0, 0, 35000)
        self.assertEqual(result["level"], Risk.NO_TRAVEL)
        self.assertTrue(result["load_rule_applied"])

    def test_40mph_over_40000_is_severe(self):
        self.assertEqual(rc.classify_checkpoint(40, 0, 0, 45000)["level"], Risk.SEVERE)

    def test_40mph_at_or_below_40000_stays_high(self):
        self.assertEqual(rc.classify_checkpoint(40, 0, 0, 40000)["level"], Risk.HIGH)

    def test_55mph_is_no_travel_for_any_load(self):
        for load in (1, 5000, 80000):
            self.assertEqual(rc.classify_checkpoint(55, 0, 0, load)["level"], Risk.NO_TRAVEL)

    def test_load_rule_never_lowers_risk(self):
        # heavy rain already makes this No Travel; the wind rule must not reduce it
        self.assertEqual(rc.classify_checkpoint(36, 1.5, 0, 45000)["level"], Risk.NO_TRAVEL)

    def test_load_weight_changes_the_result(self):
        light = rc.classify_checkpoint(46, 0, 0, 20000)["level"]
        heavy = rc.classify_checkpoint(46, 0, 0, 31000)["level"]
        self.assertEqual((light, heavy), (Risk.SEVERE, Risk.NO_TRAVEL))

    def test_missing_forecast_is_unknown_not_low(self):
        result = rc.classify_checkpoint(None, 0, 0, 10000)
        self.assertIsNone(result["level"])
        self.assertEqual(result["label"], "Unknown")


# ---------------------------------------------------------- checkpoints & ETA
class CheckpointTests(unittest.TestCase):
    def test_distances_include_origin_interval_steps_and_destination(self):
        self.assertEqual(services.checkpoint_distances(100, 25), [0, 25, 50, 75, 100])
        self.assertEqual(services.checkpoint_distances(60, 25), [0, 25, 50, 60])
        self.assertEqual(services.checkpoint_distances(5, 25), [0, 5])

    def test_distances_for_each_allowed_interval(self):
        self.assertEqual(len(services.checkpoint_distances(100, 10)), 11)
        self.assertEqual(len(services.checkpoint_distances(100, 50)), 3)

    def test_eta_is_proportional_to_distance(self):
        dep = datetime(2026, 12, 1, 2, 30, tzinfo=UTC)
        self.assertEqual(services.eta_at(dep, 7200, 0, 100), dep)
        self.assertEqual(services.eta_at(dep, 7200, 25, 100), dep + timedelta(minutes=30))
        self.assertEqual(services.eta_at(dep, 7200, 100, 100), dep + timedelta(hours=2))

    def test_build_checkpoints_positions_and_etas(self):
        route = straight_route()
        dep = datetime(2026, 12, 1, 2, 30, tzinfo=UTC)
        cps = services.build_checkpoints(route["coordinates"], 100, 7200, 25, dep)
        self.assertEqual([c["distance_miles"] for c in cps], [0, 25, 50, 75, 100])
        self.assertAlmostEqual(cps[2]["longitude"], route["coordinates"][-1][1] / 2, places=3)  # halfway
        self.assertEqual(cps[4]["eta_dt"], dep + timedelta(hours=2))

    def test_segments_cover_route_without_overlap(self):
        distances = services.checkpoint_distances(60, 25)
        segments = rc.segment_lengths(distances, 60)
        self.assertEqual(segments[0][0], 0)
        self.assertEqual(segments[-1][1], 60)
        for (_, end), (start, _) in zip(segments, segments[1:]):
            self.assertAlmostEqual(end, start)  # no gap and no overlap
        self.assertAlmostEqual(sum(e - s for s, e in segments), 60)


# ---------------------------------------------------------- weather matching
class WeatherMatchingTests(unittest.TestCase):
    def setUp(self):
        self.hourly = weather_service._normalise(make_open_meteo_item(
            overrides={"2026-12-01T05:00": (47.0, 0.12, 0.6), "2026-12-01T06:00": (None, None, None)}))

    def test_nearest_hour_rounding(self):
        self.assertEqual(weather_service.nearest_hour(datetime(2026, 12, 1, 4, 29, tzinfo=UTC)).hour, 4)
        self.assertEqual(weather_service.nearest_hour(datetime(2026, 12, 1, 4, 30, tzinfo=UTC)).hour, 5)

    def test_matches_forecast_for_arrival_time(self):
        fc = weather_service.forecast_at(self.hourly, datetime(2026, 12, 1, 4, 40, tzinfo=UTC))
        self.assertTrue(fc["available"])
        self.assertEqual((fc["wind_mph"], fc["rain_in_hr"], fc["snow_in_hr"]), (47.0, 0.12, 0.6))
        self.assertEqual(fc["forecast_time"], "2026-12-01T05:00:00Z")

    def test_rain_is_rain_plus_showers(self):
        item = make_open_meteo_item(hours=2)
        item["hourly"]["rain"] = [0.1, 0.1]
        item["hourly"]["showers"] = [0.05, 0.05]
        hourly = weather_service._normalise(item)
        self.assertAlmostEqual(hourly["rain_in_hr"][0], 0.15)

    def test_time_outside_forecast_range_is_unavailable(self):
        fc = weather_service.forecast_at(self.hourly, datetime(2027, 3, 1, 0, 0, tzinfo=UTC))
        self.assertFalse(fc["available"])
        self.assertIsNone(fc["wind_mph"])

    def test_null_values_are_unavailable_not_zero(self):
        fc = weather_service.forecast_at(self.hourly, datetime(2026, 12, 1, 6, 0, tzinfo=UTC))
        self.assertFalse(fc["available"])
        self.assertIsNone(fc["rain_in_hr"])

    def test_no_forecast_at_all(self):
        self.assertFalse(weather_service.forecast_at(None, datetime(2026, 12, 1, tzinfo=UTC))["available"])

    def test_hourly_series_has_49_entries(self):
        wind, rain, snow = weather_service.hourly_series(self.hourly, datetime(2026, 12, 1, 2, tzinfo=UTC), 48)
        self.assertEqual((len(wind), len(rain), len(snow)), (49, 49, 49))
        self.assertEqual(wind[3], 47.0)  # 02:00 + 3 h = 05:00

    def test_forecast_days_bucketing(self):
        now = datetime(2026, 11, 29, 12, tzinfo=UTC)
        self.assertEqual(weather_service.forecast_days_needed(datetime(2026, 11, 30, tzinfo=UTC), now), 2)
        self.assertEqual(weather_service.forecast_days_needed(datetime(2026, 12, 3, tzinfo=UTC), now), 8)
        self.assertEqual(weather_service.forecast_days_needed(datetime(2027, 6, 1, tzinfo=UTC), now), 16)


class FetchForecastsTests(unittest.TestCase):
    def setUp(self):
        cache.clear()

    def _response(self, n):
        body = [make_open_meteo_item(hours=4) for _ in range(n)] if n > 1 else make_open_meteo_item(hours=4)
        return mock.Mock(status_code=200, json=mock.Mock(return_value=body))

    def test_requests_use_mph_and_inch_units_and_utc(self):
        with mock.patch.object(weather_service.requests, "get", return_value=self._response(2)) as get:
            weather_service.fetch_forecasts([(12.97, 77.59), (13.5, 77.1)], days=4)
        params = get.call_args.kwargs["params"]
        self.assertEqual((params["wind_speed_unit"], params["precipitation_unit"], params["timezone"]), ("mph", "inch", "GMT"))
        self.assertEqual(params["latitude"], "12.97,13.5")

    def test_second_call_uses_the_cache(self):
        with mock.patch.object(weather_service.requests, "get", return_value=self._response(1)) as get:
            weather_service.fetch_forecasts([(12.97, 77.59)], days=2)
            weather_service.fetch_forecasts([(12.97, 77.59)], days=2)
        self.assertEqual(get.call_count, 1)

    def test_many_points_are_batched(self):
        points = [(10 + i * 0.1, 20.0) for i in range(85)]
        with mock.patch.object(weather_service.requests, "get", side_effect=lambda *a, **k: self._response(
                len(k["params"]["latitude"].split(",")))) as get:
            result = weather_service.fetch_forecasts(points, days=2)
        self.assertEqual(get.call_count, 3)  # 40 + 40 + 5
        self.assertEqual(len(result), 85)

    def test_rate_limit_becomes_service_error(self):
        with mock.patch.object(weather_service.requests, "get", return_value=mock.Mock(status_code=429)):
            with self.assertRaises(ServiceError) as ctx:
                weather_service.fetch_forecasts([(1.0, 1.0)], days=2)
        self.assertEqual(ctx.exception.status, 429)

    def test_timeout_becomes_service_error(self):
        with mock.patch.object(weather_service.requests, "get", side_effect=weather_service.requests.Timeout):
            with self.assertRaises(ServiceError) as ctx:
                weather_service.fetch_forecasts([(1.0, 1.0)], days=2)
        self.assertEqual(ctx.exception.code, "weather_timeout")


# ---------------------------------------------------------- route risk summary
class RouteRiskTests(unittest.TestCase):
    def test_distance_weighted_mileage_and_average(self):
        distances = [0, 25, 50, 75, 100]
        segments = rc.segment_lengths(distances, 100)  # 12.5, 25, 25, 25, 12.5
        levels = [1, 1, 4, 5, 2]
        s = rc.summarize_route(levels, segments, 100)
        self.assertEqual((s["low_miles"], s["moderate_miles"], s["high_miles"]), (37.5, 12.5, 0))
        self.assertEqual((s["severe_miles"], s["no_travel_miles"]), (25, 25))
        # (1*12.5 + 1*25 + 4*25 + 5*25 + 2*12.5) / 100 = 2.875
        self.assertAlmostEqual(s["average_risk_score"], 2.875, places=3)
        self.assertEqual(s["overall_risk"], "No Travel")
        self.assertTrue(s["has_no_travel"])

    def test_miles_add_up_to_route_distance(self):
        segments = rc.segment_lengths(services.checkpoint_distances(133.7, 25), 133.7)
        s = rc.summarize_route([1, 2, 3, 4, 5, 1, 2], segments, 133.7)
        total = sum(s[k] for k in ("low_miles", "moderate_miles", "high_miles", "severe_miles", "no_travel_miles"))
        self.assertAlmostEqual(total, 133.7, delta=0.05)

    def test_missing_forecast_is_unknown_and_excluded_from_average(self):
        segments = rc.segment_lengths([0, 50, 100], 100)  # 25, 50, 25
        s = rc.summarize_route([1, None, 3], segments, 100)
        self.assertEqual(s["unknown_miles"], 50)
        self.assertEqual(s["unknown_pct"], 50.0)
        self.assertEqual(s["low_miles"], 25)  # the unknown stretch is NOT counted as low
        self.assertAlmostEqual(s["average_risk_score"], 2.0)  # (1*25 + 3*25) / 50

    def test_all_unknown(self):
        s = rc.summarize_route([None, None], rc.segment_lengths([0, 10], 10), 10)
        self.assertIsNone(s["average_risk_score"])
        self.assertEqual(s["unknown_pct"], 100.0)
        self.assertEqual(s["overall_risk"], "Unknown")


# ---------------------------------------------------------- recommendation
class RecommendationTests(unittest.TestCase):
    def test_priority_1_fewest_severe_miles(self):
        result = recommendation.recommend([
            route_entry("A", severe=10, high=0, avg=1.2, duration=3000),
            route_entry("B", severe=5, high=50, avg=3.0, duration=9000),
        ])
        self.assertEqual(result["recommended_route_id"], "B")

    def test_priority_2_fewest_high_miles_when_severe_tied(self):
        result = recommendation.recommend([
            route_entry("A", severe=5, high=30, avg=1.0, duration=3000),
            route_entry("B", severe=5, high=10, avg=3.0, duration=9000),
        ])
        self.assertEqual(result["recommended_route_id"], "B")

    def test_priority_3_lowest_average_score(self):
        result = recommendation.recommend([
            route_entry("A", severe=5, high=10, avg=2.4, duration=3000),
            route_entry("B", severe=5, high=10, avg=1.9, duration=9000),
        ])
        self.assertEqual(result["recommended_route_id"], "B")

    def test_priority_4_shortest_time(self):
        result = recommendation.recommend([
            route_entry("A", severe=5, high=10, avg=2.0, duration=5000),
            route_entry("B", severe=5, high=10, avg=2.0, duration=4000),
        ])
        self.assertEqual(result["recommended_route_id"], "B")

    def test_full_tie_is_deterministic(self):
        routes = [route_entry("A"), route_entry("B")]
        for _ in range(5):
            self.assertEqual(recommendation.recommend(routes)["recommended_route_id"], "A")

    def test_no_travel_route_is_excluded_even_if_best_on_every_other_criterion(self):
        result = recommendation.recommend([
            route_entry("A", severe=0, high=0, avg=1.0, duration=1000, no_travel=5),
            route_entry("B", severe=40, high=40, avg=3.5, duration=9000),
        ])
        self.assertEqual(result["recommended_route_id"], "B")
        self.assertEqual(result["excluded_route_ids"], ["A"])
        self.assertEqual(result["ranking"], ["B", "A"])

    def test_all_routes_unsafe_gives_warning_and_no_recommendation(self):
        result = recommendation.recommend([
            route_entry("A", no_travel=5), route_entry("B", no_travel=12),
        ])
        self.assertIsNone(result["recommended_route_id"])
        self.assertTrue(result["no_safe_route"])
        self.assertIn("No safe route", result["explanation"])

    def test_route_without_forecast_is_not_recommended(self):
        result = recommendation.recommend([route_entry("A", avg=None, known=0, unknown_pct=100)])
        self.assertIsNone(result["recommended_route_id"])
        self.assertTrue(result["forecast_unavailable"])

    def test_explanation_and_disadvantages(self):
        result = recommendation.recommend([
            route_entry("A", severe=10, avg=2.0, duration=3000),
            route_entry("B", severe=0, avg=1.5, duration=5000),
        ])
        self.assertIn("Route B", result["explanation"])
        self.assertIn("lowest assessed weather risk", result["explanation"])
        self.assertNotIn("safe route", result["explanation"].lower().replace("not a guarantee of safety", ""))
        notes = result["route_notes"]["A"]
        self.assertTrue(any("severe-risk miles" in n for n in notes))

    def test_single_route(self):
        result = recommendation.recommend([route_entry("A")])
        self.assertEqual(result["recommended_route_id"], "A")
        self.assertIn("only route", result["explanation"])


# ---------------------------------------------------------- routing service
class RoutingServiceTests(unittest.TestCase):
    origin = {"latitude": 12.97, "longitude": 77.59}
    destination = {"latitude": 13.08, "longitude": 77.60}

    def setUp(self):
        # tests must not depend on a real key being present in .env
        patcher = mock.patch.object(routing_service.settings, "ORS_API_KEY", "test-key")
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def _feature(distance, duration, n=3, longitude_offset=0.0):
        coords = [[77.59 + longitude_offset + i * 0.01, 12.97 + i * 0.01] for i in range(n)]
        return {"geometry": {"coordinates": coords}, "properties": {"summary": {"distance": distance, "duration": duration}}}

    def _ok(self, *features):
        return mock.Mock(status_code=200, json=mock.Mock(return_value={"features": list(features)}))

    def test_returns_three_distinct_routes_and_converts_lonlat(self):
        resp = self._ok(
            self._feature(1000, 100),
            self._feature(1200, 120, longitude_offset=0.1),
            self._feature(1500, 150, longitude_offset=0.2),
        )
        with mock.patch.object(routing_service.requests, "post", return_value=resp) as post:
            routes, note = routing_service.get_routes(self.origin, self.destination)
        self.assertEqual(len(routes), 3)
        self.assertIsNone(note)
        self.assertEqual(routes[0]["coordinates"][0], (12.97, 77.59))  # (lat, lon)
        self.assertEqual(post.call_args.kwargs["json"]["alternative_routes"]["target_count"], 3)

    def test_duplicate_routes_are_not_repeated(self):
        resp = self._ok(self._feature(1000, 100), self._feature(1000, 100))
        with mock.patch.object(routing_service.requests, "post", return_value=resp):
            routes, note = routing_service.get_routes(self.origin, self.destination)
        self.assertEqual(len(routes), 1)
        self.assertIn("1 distinct", note)

    def test_long_trip_falls_back_to_single_route_with_explanation(self):
        too_long = mock.Mock(status_code=400, json=mock.Mock(return_value={"error": {"code": 2004, "message": "limit"}}))
        with mock.patch.object(routing_service.requests, "post", side_effect=[too_long, self._ok(self._feature(5000, 500))]) as post:
            routes, note = routing_service.get_routes(self.origin, self.destination)
        self.assertEqual(len(routes), 1)
        self.assertIn("alternative routes", note.lower())
        self.assertNotIn("alternative_routes", post.call_args.kwargs["json"])

    def test_missing_api_key(self):
        with mock.patch.object(routing_service.settings, "ORS_API_KEY", ""):
            with self.assertRaises(ServiceError) as ctx:
                routing_service.get_routes(self.origin, self.destination)
        self.assertEqual(ctx.exception.code, "ors_not_configured")

    def test_rate_limit(self):
        with mock.patch.object(routing_service.requests, "post", return_value=mock.Mock(status_code=429)):
            with self.assertRaises(ServiceError) as ctx:
                routing_service.get_routes(self.origin, self.destination)
        self.assertEqual(ctx.exception.status, 429)

    def test_geocode_validates_and_caches(self):
        cache.clear()
        with self.assertRaises(ServiceError):
            routing_service.geocode("ab")
        payload = [{"display_name": "Denver, Colorado, USA", "lat": "39.74", "lon": "-104.99"}]
        resp = mock.Mock(status_code=200, json=mock.Mock(return_value=payload))
        with mock.patch.object(routing_service.requests, "get", return_value=resp) as get:
            first = routing_service.geocode("Denver")
            routing_service.geocode("denver")
        self.assertEqual(first[0], {"name": "Denver, Colorado, USA", "latitude": 39.74, "longitude": -104.99})
        self.assertEqual(get.call_count, 1)


# ---------------------------------------------------------- end-to-end (mocked APIs)
class AnalyzeTripTests(unittest.TestCase):
    NOW = datetime(2026, 11, 29, 6, 0, tzinfo=UTC)

    def setUp(self):
        cache.clear()
        self.data = {
            "origin": {"name": "A", "latitude": 0.0, "longitude": 0.0},
            "destination": {"name": "B", "latitude": 0.0, "longitude": 1.4},
            "departure_datetime": datetime(2026, 12, 1, 8, 0),  # naive = origin local time
            "load_weight_lb": 35000.0,
            "checkpoint_interval_miles": 25,
        }

    def run_analysis(self, routes, item, data=None):
        def fake_fetch(points, days):
            return {(round(la, 2), round(lo, 2)): weather_service._normalise(item) for la, lo in points}

        with mock.patch.object(services.weather_service, "get_timezone_name", return_value="Asia/Kolkata"), \
                mock.patch.object(services.routing_service, "get_routes", return_value=(routes, None)), \
                mock.patch.object(services.weather_service, "fetch_forecasts", side_effect=fake_fetch):
            return services.analyze_trip(data or self.data, now=self.NOW)

    def test_each_checkpoint_uses_weather_at_its_own_arrival_time(self):
        # 08:00 IST = 02:30 UTC. ETAs: 02:30, 03:00, 03:30, 04:00, 04:30 UTC.
        # A storm exists ONLY at 05:00 UTC, which is what the last checkpoint (04:30 -> 05:00) must see.
        item = make_open_meteo_item(overrides={"2026-12-01T05:00": (60.0, 0.0, 0.0)})
        result = self.run_analysis([straight_route()], item)
        cps = result["routes"][0]["checkpoints"]
        self.assertEqual([c["risk_level"] for c in cps], [1, 1, 1, 1, 5])
        self.assertEqual(result["inputs"]["departure_utc"], "2026-12-01T02:30:00Z")
        self.assertEqual(cps[4]["eta"], "2026-12-01T04:30:00Z")
        self.assertEqual(cps[4]["forecast_time"], "2026-12-01T05:00:00Z")

    def test_load_weight_changes_route_risk(self):
        item = make_open_meteo_item(wind=46.0)
        heavy = self.run_analysis([straight_route()], item)["routes"][0]["summary"]
        light = self.run_analysis([straight_route()], item, {**self.data, "load_weight_lb": 20000.0})["routes"][0]["summary"]
        self.assertEqual(heavy["no_travel_miles"], 100.0)
        self.assertEqual(light["severe_miles"], 100.0)

    def test_three_routes_are_ranked_and_no_travel_route_excluded(self):
        calm = make_open_meteo_item()
        routes = [straight_route(100, 7200), straight_route(110, 8000), straight_route(120, 9000)]
        result = self.run_analysis(routes, calm)
        self.assertEqual(result["routes_returned"], 3)
        self.assertEqual(result["recommendation"]["recommended_route_id"], "route-1")  # equal risk -> fastest
        self.assertEqual([r["status"] for r in result["routes"]], ["recommended", "alternative", "alternative"])

    def test_missing_forecast_is_reported_honestly(self):
        far = {**self.data, "departure_datetime": datetime(2026, 12, 20, 8, 0)}  # beyond the fake 8-day forecast
        result = self.run_analysis([straight_route()], make_open_meteo_item(), far)
        summary = result["routes"][0]["summary"]
        self.assertEqual(summary["unknown_pct"], 100.0)
        self.assertIsNone(summary["average_risk_score"])
        self.assertEqual(summary["low_miles"], 0)
        self.assertIsNone(result["recommendation"]["recommended_route_id"])
        self.assertTrue(result["recommendation"]["forecast_unavailable"])
        self.assertEqual(result["forecast"]["unavailable_pct"], 100.0)
        self.assertTrue(result["warnings"])

    def test_past_departure_is_rejected(self):
        past = {**self.data, "departure_datetime": datetime(2026, 11, 20, 8, 0)}
        with self.assertRaises(ServiceError) as ctx:
            self.run_analysis([straight_route()], make_open_meteo_item(), past)
        self.assertEqual(ctx.exception.code, "departure_in_past")

    def test_too_many_checkpoints_is_rejected(self):
        long_route = straight_route(miles=2000)
        with self.assertRaises(ServiceError) as ctx:
            self.run_analysis([long_route], make_open_meteo_item(), {**self.data, "checkpoint_interval_miles": 10})
        self.assertEqual(ctx.exception.code, "too_many_checkpoints")

    def test_response_contains_heatmap_hours_and_geometry(self):
        result = self.run_analysis([straight_route()], make_open_meteo_item())
        cp = result["routes"][0]["checkpoints"][0]
        self.assertEqual(len(cp["hourly"]["wind_mph"]), 49)
        self.assertEqual(len(cp["hourly"]["level"]), 49)
        self.assertEqual(len(result["routes"][0]["geometry"]), 11)
        self.assertLessEqual(cp["geometry_start"], cp["geometry_end"])


if __name__ == "__main__":
    unittest.main()
