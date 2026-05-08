from django.apps import AppConfig


class HealthMonitorConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'health_monitor'
    verbose_name = 'Health Monitor'
