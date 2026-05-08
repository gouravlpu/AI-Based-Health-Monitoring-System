from rest_framework import serializers
from django.contrib.auth.models import User
from .models import HealthReading, AnomalyAlert


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'email']


class HealthReadingSerializer(serializers.ModelSerializer):
    class Meta:
        model = HealthReading
        fields = [
            'id', 'timestamp', 'heart_rate', 'blood_pressure_systolic',
            'blood_pressure_diastolic', 'oxygen_saturation', 'body_temperature',
            'respiratory_rate', 'is_anomaly', 'anomaly_score', 'anomaly_details'
        ]
        read_only_fields = ['is_anomaly', 'anomaly_score', 'anomaly_details']


class HealthReadingCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = HealthReading
        fields = [
            'heart_rate', 'blood_pressure_systolic', 'blood_pressure_diastolic',
            'oxygen_saturation', 'body_temperature', 'respiratory_rate'
        ]


class AnomalyAlertSerializer(serializers.ModelSerializer):
    class Meta:
        model = AnomalyAlert
        fields = [
            'id', 'timestamp', 'severity', 'message', 'vitals_affected',
            'acknowledged'
        ]
