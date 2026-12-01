"""Request validation. The backend re-validates everything the frontend checks."""
from datetime import datetime

from rest_framework import serializers

ALLOWED_INTERVALS = (10, 25, 50)
MAX_LOAD_LB = 200_000


class LocationSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)


class TripAnalyzeSerializer(serializers.Serializer):
    origin = LocationSerializer()
    destination = LocationSerializer()
    # Kept as text so a time WITHOUT an offset is interpreted in the origin's
    # local time zone (DRF would silently assume UTC).
    departure_datetime = serializers.CharField(max_length=40)
    load_weight_lb = serializers.FloatField(min_value=1, max_value=MAX_LOAD_LB)
    checkpoint_interval_miles = serializers.ChoiceField(choices=ALLOWED_INTERVALS, default=25)

    def validate_departure_datetime(self, value):
        try:
            return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            raise serializers.ValidationError("Use an ISO date-time such as 2026-12-01T08:00:00.")

    def validate_load_weight_lb(self, value):
        if value <= 0:
            raise serializers.ValidationError("Load weight must be a positive number.")
        return value

    def validate(self, attrs):
        from .services import haversine_miles  # local import avoids a circular import

        o, d = attrs["origin"], attrs["destination"]
        if haversine_miles(o["latitude"], o["longitude"], d["latitude"], d["longitude"]) < 0.5:
            raise serializers.ValidationError("Origin and destination must be different places.")
        return attrs


class ForecastQuerySerializer(serializers.Serializer):
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)
    hours = serializers.IntegerField(min_value=1, max_value=120, default=48)
    start = serializers.CharField(required=False, max_length=40)

    def validate_start(self, value):
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            raise serializers.ValidationError("Use an ISO date-time such as 2026-12-01T08:00:00Z.")
        return parsed
