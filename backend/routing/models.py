"""
Persistence for analysed trips. We store the inputs and the results
(route summaries + checkpoints) but NOT raw API responses or route geometry.
"""
from django.db import models


class Trip(models.Model):
    origin_name = models.CharField(max_length=255)
    origin_latitude = models.FloatField()
    origin_longitude = models.FloatField()
    destination_name = models.CharField(max_length=255)
    destination_latitude = models.FloatField()
    destination_longitude = models.FloatField()
    departure_utc = models.DateTimeField()
    load_weight_lb = models.FloatField()
    checkpoint_interval_miles = models.PositiveSmallIntegerField()
    recommended_route_id = models.CharField(max_length=20, null=True, blank=True)
    no_safe_route = models.BooleanField(default=False)
    recommendation_text = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.origin_name} -> {self.destination_name} ({self.created_at:%Y-%m-%d %H:%M})"


class RouteAnalysis(models.Model):
    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name="routes")
    route_id = models.CharField(max_length=20)
    name = models.CharField(max_length=40)
    distance_miles = models.FloatField()
    duration_seconds = models.IntegerField()
    low_miles = models.FloatField(default=0)
    moderate_miles = models.FloatField(default=0)
    high_miles = models.FloatField(default=0)
    severe_miles = models.FloatField(default=0)
    no_travel_miles = models.FloatField(default=0)
    unknown_miles = models.FloatField(default=0)
    average_risk_score = models.FloatField(null=True, blank=True)
    overall_risk = models.CharField(max_length=20)
    is_recommended = models.BooleanField(default=False)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.name} of trip {self.trip_id}"


class Checkpoint(models.Model):
    route = models.ForeignKey(RouteAnalysis, on_delete=models.CASCADE, related_name="checkpoints")
    number = models.PositiveSmallIntegerField()
    latitude = models.FloatField()
    longitude = models.FloatField()
    distance_miles = models.FloatField()
    eta = models.DateTimeField()
    wind_mph = models.FloatField(null=True, blank=True)
    rain_in_hr = models.FloatField(null=True, blank=True)
    snow_in_hr = models.FloatField(null=True, blank=True)
    risk_level = models.PositiveSmallIntegerField(null=True, blank=True)  # 1-5, None = unknown
    forecast_available = models.BooleanField(default=True)

    class Meta:
        ordering = ["number"]
