from django.contrib import admin
from .models import HealthReading, AnomalyAlert


@admin.register(HealthReading)
class HealthReadingAdmin(admin.ModelAdmin):
    list_display = ['user', 'timestamp', 'heart_rate', 'oxygen_saturation', 'is_anomaly']
    list_filter = ['is_anomaly', 'user']
    search_fields = ['user__username']


@admin.register(AnomalyAlert)
class AnomalyAlertAdmin(admin.ModelAdmin):
    list_display = ['user', 'timestamp', 'severity', 'message', 'acknowledged']
    list_filter = ['severity', 'acknowledged']
