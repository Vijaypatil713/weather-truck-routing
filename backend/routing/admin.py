from django.contrib import admin

from .models import Checkpoint, RouteAnalysis, Trip

admin.site.register(Trip)
admin.site.register(RouteAnalysis)
admin.site.register(Checkpoint)
