"""Saves an analysis to the database (kept out of services.py so that module stays DB-free)."""
import logging
from datetime import datetime

from django.db import transaction

from .models import Checkpoint, RouteAnalysis, Trip

logger = logging.getLogger(__name__)


def _parse(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def save_analysis(result):
    """Store the trip, route summaries and checkpoints. Returns the trip id or None."""
    try:
        inputs, rec = result["inputs"], result["recommendation"]
        with transaction.atomic():
            trip = Trip.objects.create(
                origin_name=inputs["origin"]["name"][:255],
                origin_latitude=inputs["origin"]["latitude"],
                origin_longitude=inputs["origin"]["longitude"],
                destination_name=inputs["destination"]["name"][:255],
                destination_latitude=inputs["destination"]["latitude"],
                destination_longitude=inputs["destination"]["longitude"],
                departure_utc=_parse(inputs["departure_utc"]),
                load_weight_lb=inputs["load_weight_lb"],
                checkpoint_interval_miles=inputs["checkpoint_interval_miles"],
                recommended_route_id=rec["recommended_route_id"],
                no_safe_route=rec["no_safe_route"],
                recommendation_text=rec["explanation"],
            )
            for route in result["routes"]:
                s = route["summary"]
                saved = RouteAnalysis.objects.create(
                    trip=trip, route_id=route["id"], name=route["name"],
                    distance_miles=route["distance_miles"], duration_seconds=route["duration_seconds"],
                    low_miles=s["low_miles"], moderate_miles=s["moderate_miles"], high_miles=s["high_miles"],
                    severe_miles=s["severe_miles"], no_travel_miles=s["no_travel_miles"],
                    unknown_miles=s["unknown_miles"], average_risk_score=s["average_risk_score"],
                    overall_risk=s["overall_risk"], is_recommended=route["id"] == rec["recommended_route_id"],
                )
                Checkpoint.objects.bulk_create([
                    Checkpoint(
                        route=saved, number=c["number"], latitude=c["latitude"], longitude=c["longitude"],
                        distance_miles=c["distance_miles"], eta=_parse(c["eta"]), wind_mph=c["wind_mph"],
                        rain_in_hr=c["rain_in_hr"], snow_in_hr=c["snow_in_hr"], risk_level=c["risk_level"],
                        forecast_available=c["forecast_available"],
                    )
                    for c in route["checkpoints"]
                ])
        return trip.id
    except Exception:  # saving history must never break the analysis the user asked for
        logger.exception("Could not save trip analysis")
        return None
