from django.urls import path

from . import views

urlpatterns = [
    path("health/", views.HealthView.as_view(), name="health"),
    path("geocode/", views.GeocodeView.as_view(), name="geocode"),
    path("trips/analyze/", views.TripAnalyzeView.as_view(), name="trip-analyze"),
    path("trips/", views.TripListView.as_view(), name="trip-list"),
    path("weather/forecast/", views.ForecastView.as_view(), name="weather-forecast"),
]
