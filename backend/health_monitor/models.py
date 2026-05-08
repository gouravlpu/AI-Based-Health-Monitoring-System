from django.db import models
from django.contrib.auth.models import User
class HealthReading(models.Model):
    """Stores real-time health vital readings from patients."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='health_readings')
    timestamp = models.DateTimeField(auto_now_add=True)
    # Vital signs with typical ranges
    heart_rate = models.FloatField(help_text='BPM, normal: 60-100')
    blood_pressure_systolic = models.IntegerField(help_text='mmHg, normal: 90-120')
    blood_pressure_diastolic = models.IntegerField(help_text='mmHg, normal: 60-80')
    oxygen_saturation = models.FloatField(help_text='SpO2 %, normal: 95-100')
    body_temperature = models.FloatField(help_text='°C, normal: 36.1-37.2')
    respiratory_rate = models.FloatField(help_text='Breaths/min, normal: 12-20')
    is_anomaly = models.BooleanField(default=False)
    anomaly_score = models.FloatField(null=True, blank=True)
    anomaly_details = models.JSONField(null=True, blank=True)
    class Meta:
        ordering = ['-timestamp']
    def __str__(self):
        return f"{self.user.username} @ {self.timestamp}"
class AnomalyAlert(models.Model):
    """Logs detected health anomalies for alerting."""
    SEVERITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('critical', 'Critical'),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='anomaly_alerts')
    reading = models.ForeignKey(HealthReading, on_delete=models.CASCADE, null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)
    severity = models.CharField(max_length=20, choices=SEVERITY_CHOICES, default='medium')
    message = models.TextField()
    vitals_affected = models.JSONField(default=list)  # e.g., ['heart_rate', 'oxygen_saturation']
    acknowledged = models.BooleanField(default=False)
    
    class Meta:
        ordering = ['-timestamp']
    
    def __str__(self):
        return f"{self.user.username} - {self.severity}: {self.message[:50]}"
