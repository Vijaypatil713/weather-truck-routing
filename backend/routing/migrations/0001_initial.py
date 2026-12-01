import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Trip",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("origin_name", models.CharField(max_length=255)),
                ("origin_latitude", models.FloatField()),
                ("origin_longitude", models.FloatField()),
                ("destination_name", models.CharField(max_length=255)),
                ("destination_latitude", models.FloatField()),
                ("destination_longitude", models.FloatField()),
                ("departure_utc", models.DateTimeField()),
                ("load_weight_lb", models.FloatField()),
                ("checkpoint_interval_miles", models.PositiveSmallIntegerField()),
                ("recommended_route_id", models.CharField(blank=True, max_length=20, null=True)),
                ("no_safe_route", models.BooleanField(default=False)),
                ("recommendation_text", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="RouteAnalysis",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("route_id", models.CharField(max_length=20)),
                ("name", models.CharField(max_length=40)),
                ("distance_miles", models.FloatField()),
                ("duration_seconds", models.IntegerField()),
                ("low_miles", models.FloatField(default=0)),
                ("moderate_miles", models.FloatField(default=0)),
                ("high_miles", models.FloatField(default=0)),
                ("severe_miles", models.FloatField(default=0)),
                ("no_travel_miles", models.FloatField(default=0)),
                ("unknown_miles", models.FloatField(default=0)),
                ("average_risk_score", models.FloatField(blank=True, null=True)),
                ("overall_risk", models.CharField(max_length=20)),
                ("is_recommended", models.BooleanField(default=False)),
                ("trip", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="routes", to="routing.trip")),
            ],
            options={"ordering": ["id"]},
        ),
        migrations.CreateModel(
            name="Checkpoint",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("number", models.PositiveSmallIntegerField()),
                ("latitude", models.FloatField()),
                ("longitude", models.FloatField()),
                ("distance_miles", models.FloatField()),
                ("eta", models.DateTimeField()),
                ("wind_mph", models.FloatField(blank=True, null=True)),
                ("rain_in_hr", models.FloatField(blank=True, null=True)),
                ("snow_in_hr", models.FloatField(blank=True, null=True)),
                ("risk_level", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("forecast_available", models.BooleanField(default=True)),
                ("route", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="checkpoints", to="routing.routeanalysis")),
            ],
            options={"ordering": ["number"]},
        ),
    ]
