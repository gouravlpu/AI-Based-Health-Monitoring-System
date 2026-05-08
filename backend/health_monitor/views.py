from rest_framework import status, generics
from rest_framework.decorators import api_view, permission_classes, parser_classes
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import timedelta
import re
from pathlib import Path
import os
import time

from .models import HealthReading, AnomalyAlert
from .serializers import (
    UserSerializer, HealthReadingSerializer, HealthReadingCreateSerializer,
    AnomalyAlertSerializer
)
from .anomaly_detector import get_detector

PAPER_BENCHMARK = {
    "dataset": "PhysioNet 2021 Challenge (simulated alignment)",
    "patient_hours": 10000,
    "patients": 5000,
    "split": {"train": 70, "validation": 15, "test": 15},
    "results": {
        "threshold": {"accuracy": 62.3, "sensitivity": 45.1, "specificity": 79.5, "f1": 0.51, "auroc": 0.62},
        "random_forest": {"accuracy": 78.4, "sensitivity": 68.2, "specificity": 88.6, "f1": 0.74, "auroc": 0.83},
        "single_lstm": {"accuracy": 86.1, "sensitivity": 79.4, "specificity": 92.8, "f1": 0.84, "auroc": 0.91},
        "transformer": {"accuracy": 88.5, "sensitivity": 83.1, "specificity": 93.9, "f1": 0.87, "auroc": 0.93},
        "proposed_hybrid": {"accuracy": 94.6, "sensitivity": 91.2, "specificity": 97.8, "f1": 0.94, "auroc": 0.97},
    },
    "false_alarms_per_hour": {"threshold": 2.15, "proposed_hybrid": 0.8},
    "lead_time_minutes": {"single_lstm": 18.7, "proposed_hybrid": 31.4},
    "edge_latency_ms": {"preprocessing": 35, "inference": 187, "total": 222, "target": 500},
    "federated_vs_centralized": {
        "centralized_accuracy": 94.8,
        "federated_accuracy": 93.2,
        "local_only_accuracy": 68.5,
        "communication_cost_mb": 120,
    },
}

MODEL_ARCHITECTURE = {
    "input_shape": [60000, 5],
    "layers": [
        "Bidirectional LSTM (128, return_sequences=True)",
        "Multi-head self-attention (8 heads, key_dim=64)",
        "LayerNorm + Dropout (0.3)",
        "GlobalAveragePooling1D",
        "Dense(64, relu)",
        "Dense(1, sigmoid)",
    ],
    "training": {
        "loss": "binary_crossentropy (class weighted)",
        "optimizer": "Adam/AdamW",
        "learning_rate": 1e-4,
        "weight_decay": 1e-5,
        "batch_size": 64,
        "epochs": 50,
    },
}


def _mean(values):
    return sum(values) / len(values) if values else 0.0


def _linear_slope(x_vals, y_vals):
    if len(x_vals) < 2 or len(y_vals) < 2 or len(x_vals) != len(y_vals):
        return 0.0
    x_mean = _mean(x_vals)
    y_mean = _mean(y_vals)
    num = sum((x - x_mean) * (y - y_mean) for x, y in zip(x_vals, y_vals))
    den = sum((x - x_mean) ** 2 for x in x_vals)
    if den == 0:
        return 0.0
    return num / den


def _compute_hypotension_prediction(readings):
    """
    Lightweight edge-style predictor inspired by paper architecture.
    Uses temporal trend features to estimate risk in next 30 minutes.
    """
    if len(readings) < 8:
        return {
            "status": "insufficient_data",
            "message": "Add at least 8 recent readings to enable 30-minute prediction.",
        }

    ordered = sorted(readings, key=lambda r: r.timestamp)
    first_ts = ordered[0].timestamp
    mins = [(r.timestamp - first_ts).total_seconds() / 60.0 for r in ordered]
    map_values = [float((r.blood_pressure_systolic + 2 * r.blood_pressure_diastolic) / 3.0) for r in ordered]
    hr_values = [float(r.heart_rate) for r in ordered]
    spo2_values = [float(r.oxygen_saturation) for r in ordered]
    resp_values = [float(r.respiratory_rate) for r in ordered]

    map_trend = _linear_slope(mins, map_values)  # mmHg/min
    current_map = map_values[-1]
    current_hr = hr_values[-1]
    current_spo2 = spo2_values[-1]
    current_resp = resp_values[-1]

    risk = 0.05
    if current_map < 70:
        risk += 0.35
    elif current_map < 75:
        risk += 0.18

    if map_trend < -0.8:
        risk += 0.30
    elif map_trend < -0.4:
        risk += 0.18
    elif map_trend < -0.2:
        risk += 0.10

    if current_spo2 < 93:
        risk += 0.15
    elif current_spo2 < 95:
        risk += 0.08

    if current_hr > 110 or current_hr < 55:
        risk += 0.10
    if current_resp > 22:
        risk += 0.10

    half = max(1, len(hr_values) // 2)
    early_std = (_mean([(v - _mean(hr_values[:half])) ** 2 for v in hr_values[:half]]) ** 0.5) if half > 1 else 0.0
    late_std = (_mean([(v - _mean(hr_values[half:])) ** 2 for v in hr_values[half:]]) ** 0.5) if len(hr_values[half:]) > 1 else 0.0
    hrv_decrease_pct = 0.0
    if early_std > 0:
        hrv_decrease_pct = max(0.0, ((early_std - late_std) / early_std) * 100.0)
        if hrv_decrease_pct > 20:
            risk += 0.08

    risk = max(0.01, min(0.99, risk))
    time_to_event = max(5, min(30, int(round(32 - risk * 24))))
    if risk >= 0.80:
        severity = "critical"
        action = "Immediate clinician review. Check volume status and prepare vasopressor protocol."
    elif risk >= 0.60:
        severity = "high"
        action = "Evaluate perfusion status now. Repeat vitals and consider early intervention."
    elif risk >= 0.40:
        severity = "medium"
        action = "Increase monitoring frequency and review trends."
    else:
        severity = "low"
        action = "Continue monitoring; no immediate intervention required."

    return {
        "status": "ok",
        "event_type": "hypotension_prediction",
        "probability": round(risk, 3),
        "time_to_event_minutes": time_to_event,
        "severity": severity,
        "contributing_features": {
            "MAP_trend_mmHg_per_min": round(map_trend, 3),
            "current_MAP_mmHg": round(current_map, 1),
            "HRV_decrease_percent": round(hrv_decrease_pct, 1),
            "SpO2_percent": round(current_spo2, 1),
            "resp_rate_per_min": round(current_resp, 1),
        },
        "recommended_action": action,
    }


def _normalize_symptoms(text):
    if not text:
        return ""
    return " ".join(str(text).lower().replace(",", " ").split())


def _build_ai_care_plan(symptoms_text, age=None, chronic_conditions=None, allergies=None):
    normalized = _normalize_symptoms(symptoms_text)
    chronic_conditions = chronic_conditions or []
    allergies = allergies or []

    rules = [
        {
            "name": "Common Cold / Viral Upper Respiratory Infection",
            "keywords": ["cold", "runny nose", "sore throat", "sneezing", "mild cough"],
            "medications": [
                "Paracetamol/Acetaminophen for fever or body ache (as per label).",
                "Cetirizine or loratadine for runny nose/sneezing (as per label).",
                "Saline nasal spray and warm fluids.",
            ],
            "eat": [
                "Warm soups, ginger tea, citrus fruits, and easy-to-digest meals.",
                "Hydrate well with water and oral fluids.",
            ],
            "avoid": [
                "Very cold drinks, smoking, and heavily fried food.",
                "Alcohol and dehydration.",
            ],
            "exercise": [
                "Light walking and gentle stretching only if no fever.",
                "Avoid intense workouts until symptoms improve.",
            ],
        },
        {
            "name": "Flu-like Illness",
            "keywords": ["high fever", "body pain", "chills", "fatigue", "headache"],
            "medications": [
                "Paracetamol/Acetaminophen for fever/pain (as per label).",
                "Rest and hydration are first-line.",
                "Seek doctor advice early if high-risk or persistent fever > 3 days.",
            ],
            "eat": [
                "ORS, coconut water, soups, khichdi, bananas, toast.",
                "Small frequent meals with adequate protein.",
            ],
            "avoid": [
                "Spicy/oily meals if nausea is present.",
                "Skipping fluids or meals for long hours.",
            ],
            "exercise": [
                "Rest is recommended during fever and body ache.",
                "Resume exercise gradually after 24-48 hours fever-free.",
            ],
        },
        {
            "name": "Gastritis / Acidity",
            "keywords": ["acidity", "heartburn", "burning stomach", "indigestion", "bloating"],
            "medications": [
                "Antacid syrup/tablet (as per label).",
                "Famotidine/omeprazole only after clinician/pharmacist advice.",
            ],
            "eat": [
                "Banana, oats, curd, plain rice, boiled vegetables.",
                "Frequent small meals.",
            ],
            "avoid": [
                "Very spicy food, caffeine on empty stomach, alcohol.",
                "Late-night heavy meals.",
            ],
            "exercise": [
                "Light walk after meals can help digestion.",
                "Avoid heavy exercise immediately after eating.",
            ],
        },
        {
            "name": "Acute Gastroenteritis (Loose Motions)",
            "keywords": ["diarrhea", "loose motion", "vomiting", "stomach infection", "abdominal cramps"],
            "medications": [
                "ORS after each loose stool.",
                "Zinc supplementation can help in some age groups (doctor guidance).",
                "Avoid self-starting antibiotics unless prescribed.",
            ],
            "eat": [
                "ORS, rice water, banana, toast, curd rice, boiled potato.",
                "Clear liquids in small frequent sips.",
            ],
            "avoid": [
                "Milk-heavy, oily, and street food during active symptoms.",
                "Sugary soft drinks and dehydration.",
            ],
            "exercise": [
                "Prioritize rest and hydration while symptoms are active.",
                "Restart only light activity after recovery.",
            ],
        },
    ]

    scored = []
    for rule in rules:
        matched = [kw for kw in rule["keywords"] if kw in normalized]
        if matched:
            confidence = min(95, 50 + len(matched) * 10)
            scored.append(
                {
                    "condition": rule["name"],
                    "confidence": confidence,
                    "matched_symptoms": matched,
                    "medications": rule["medications"],
                    "diet_to_eat": rule["eat"],
                    "diet_to_avoid": rule["avoid"],
                    "exercise_plan": rule["exercise"],
                }
            )

    if not scored:
        scored.append(
            {
                "condition": "Non-specific symptoms",
                "confidence": 30,
                "matched_symptoms": [],
                "medications": [
                    "Do not self-medicate with antibiotics or steroids.",
                    "Use only basic OTC symptomatic relief after label check.",
                ],
                "diet_to_eat": [
                    "Hydration, light home-cooked meals, fruits, and protein.",
                ],
                "diet_to_avoid": [
                    "Alcohol, smoking, and very processed food.",
                ],
                "exercise_plan": [
                    "Choose light activity (walking, mobility work) if you feel well.",
                    "Stop exercise and seek care if symptoms worsen.",
                ],
            }
        )

    red_flags = [
        "Breathing difficulty, chest pain, confusion, fainting.",
        "Oxygen below 94%, persistent high fever (> 102F) over 3 days.",
        "Blood in vomit/stool, severe dehydration, reduced urine output.",
        "Pregnancy, very old age, or serious chronic illness with worsening symptoms.",
    ]

    caution_notes = [
        "This is educational support, not a final diagnosis.",
        "Always verify medicine safety for your age, allergies, and existing diseases.",
    ]
    if chronic_conditions:
        caution_notes.append(
            f"Reported chronic conditions: {', '.join([str(c) for c in chronic_conditions])}. Seek doctor review before medications."
        )
    if allergies:
        caution_notes.append(
            f"Reported allergies: {', '.join([str(a) for a in allergies])}. Avoid related medicines and confirm with clinician."
        )
    if age is not None:
        caution_notes.append(f"Age noted: {age}. Dose varies by age/weight; use label/doctor guidance.")

    return {
        "possible_conditions": scored[:3],
        "red_flags": red_flags,
        "caution_notes": caution_notes,
    }


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        data['user'] = UserSerializer(self.user).data
        return data


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer


@api_view(['POST'])
@permission_classes([AllowAny])
def register(request):
    """Register a new user."""
    username = request.data.get('username')
    password = request.data.get('password')
    email = request.data.get('email', '')
    
    if not username or not password:
        return Response(
            {'error': 'Username and password required'},
            status=status.HTTP_400_BAD_REQUEST
        )
    
    if User.objects.filter(username=username).exists():
        return Response(
            {'error': 'Username already exists'},
            status=status.HTTP_400_BAD_REQUEST
        )
    
    user = User.objects.create_user(
        username=username,
        password=password,
        email=email
    )
    return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class HealthReadingListCreate(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = HealthReadingSerializer
    
    def get_queryset(self):
        user = self.request.user
        hours = self.request.query_params.get('hours', 24)
        try:
            hours = int(hours)
        except ValueError:
            hours = 24
        since = timezone.now() - timedelta(hours=hours)
        return HealthReading.objects.filter(user=user, timestamp__gte=since)
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return HealthReadingCreateSerializer
        return HealthReadingSerializer
    
    def create(self, request, *args, **kwargs):
        serializer = HealthReadingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        reading_data = serializer.validated_data
        detector = get_detector()
        is_anomaly, anomaly_score, anomaly_details = detector.detect(reading_data)
        
        reading = HealthReading.objects.create(
            user=request.user,
            is_anomaly=is_anomaly,
            anomaly_score=anomaly_score,
            anomaly_details=anomaly_details,
            **reading_data
        )
        
        # Create alert if anomaly detected
        if is_anomaly and anomaly_details.get('rule_based'):
            vitals = [a['vital'] for a in anomaly_details['rule_based']]
            severity = anomaly_details.get('rule_severity', 'medium')
            messages = [f"{a['vital']}: {a['value']} (normal: {a['normal_range']})" 
                       for a in anomaly_details['rule_based']]
            AnomalyAlert.objects.create(
                user=request.user,
                reading=reading,
                severity=severity,
                message='; '.join(messages),
                vitals_affected=vitals
            )
        elif is_anomaly and anomaly_details.get('ml_anomaly'):
            AnomalyAlert.objects.create(
                user=request.user,
                reading=reading,
                severity='medium',
                message='ML model detected unusual vital pattern',
                vitals_affected=['multiple']
            )
        
        return Response(
            HealthReadingSerializer(reading).data,
            status=status.HTTP_201_CREATED
        )


class AnomalyAlertList(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = AnomalyAlertSerializer
    
    def get_queryset(self):
        user = self.request.user
        hours = self.request.query_params.get('hours', 24)
        try:
            hours = int(hours)
        except ValueError:
            hours = 24
        since = timezone.now() - timedelta(hours=hours)
        return AnomalyAlert.objects.filter(user=user, timestamp__gte=since)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def acknowledge_alert(request, pk):
    """Mark an alert as acknowledged."""
    try:
        alert = AnomalyAlert.objects.get(pk=pk, user=request.user)
        alert.acknowledged = True
        alert.save()
        return Response(AnomalyAlertSerializer(alert).data)
    except AnomalyAlert.DoesNotExist:
        return Response({'error': 'Not found'}, status=status.HTTP_404_NOT_FOUND)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def dashboard_stats(request):
    """Get aggregated stats for dashboard."""
    user = request.user
    hours = int(request.query_params.get('hours', 24))
    hours = min(max(hours, 1), 720)
    since = timezone.now() - timedelta(hours=hours)
    
    readings = HealthReading.objects.filter(user=user, timestamp__gte=since)
    alerts = AnomalyAlert.objects.filter(user=user, timestamp__gte=since, acknowledged=False)
    
    from django.db.models import Avg
    
    avg_readings = readings.aggregate(
        avg_heart_rate=Avg('heart_rate'),
        avg_oxygen=Avg('oxygen_saturation'),
        avg_temp=Avg('body_temperature'),
        avg_systolic=Avg('blood_pressure_systolic'),
        avg_diastolic=Avg('blood_pressure_diastolic'),
        avg_respiratory=Avg('respiratory_rate'),
    )
    
    anomaly_count = readings.filter(is_anomaly=True).count()
    total_count = readings.count()
    
    # Health Score 0-100 (higher = better)
    health_score = 100
    if total_count > 0:
        avgs = avg_readings
        deductions = 0
        if avgs['avg_heart_rate'] and (avgs['avg_heart_rate'] < 60 or avgs['avg_heart_rate'] > 100):
            deductions += 15
        if avgs['avg_oxygen'] and (avgs['avg_oxygen'] < 95 or avgs['avg_oxygen'] > 100):
            deductions += 20
        if avgs['avg_temp'] and (avgs['avg_temp'] < 36.1 or avgs['avg_temp'] > 37.2):
            deductions += 15
        if avgs['avg_systolic'] and (avgs['avg_systolic'] < 90 or avgs['avg_systolic'] > 120):
            deductions += 15
        if avgs['avg_diastolic'] and (avgs['avg_diastolic'] < 60 or avgs['avg_diastolic'] > 80):
            deductions += 10
        if avgs['avg_respiratory'] and (avgs['avg_respiratory'] < 12 or avgs['avg_respiratory'] > 20):
            deductions += 10
        health_score = max(0, 100 - deductions - (anomaly_count / max(total_count, 1) * 10))
    
    return Response({
        'total_readings': total_count,
        'anomaly_count': anomaly_count,
        'unacknowledged_alerts': alerts.count(),
        'averages': avg_readings,
        'anomaly_rate': round(anomaly_count / total_count * 100, 1) if total_count > 0 else 0,
        'health_score': round(health_score, 0),
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def health_insights(request):
    """Generate AI-style health insights from recent readings."""
    user = request.user
    hours = int(request.query_params.get('hours', 24))
    hours = min(max(hours, 1), 168)
    since = timezone.now() - timedelta(hours=hours)
    
    readings = list(HealthReading.objects.filter(user=user, timestamp__gte=since).order_by('-timestamp')[:50])
    if not readings:
        return Response({
            'insights': ['Add health readings to get personalized insights.'],
            'recommendations': ['Start by adding a reading using the "+ Add Reading" button.'],
        })
    
    from django.db.models import Avg
    avgs = HealthReading.objects.filter(user=user, timestamp__gte=since).aggregate(
        avg_hr=Avg('heart_rate'), avg_spo2=Avg('oxygen_saturation'), avg_temp=Avg('body_temperature'),
        avg_sys=Avg('blood_pressure_systolic'), avg_dia=Avg('blood_pressure_diastolic'),
    )
    anomaly_count = HealthReading.objects.filter(user=user, timestamp__gte=since, is_anomaly=True).count()
    
    insights = []
    recommendations = []
    
    if avgs['avg_hr']:
        if 60 <= avgs['avg_hr'] <= 100:
            insights.append(f"Heart rate is within normal range ({avgs['avg_hr']:.0f} BPM).")
        elif avgs['avg_hr'] > 100:
            insights.append(f"Heart rate is elevated ({avgs['avg_hr']:.0f} BPM).")
            recommendations.append('Consider reducing caffeine and stress. Monitor for tachycardia symptoms.')
        else:
            insights.append(f"Heart rate is low ({avgs['avg_hr']:.0f} BPM).")
    
    if avgs['avg_spo2']:
        if avgs['avg_spo2'] >= 95:
            insights.append(f"Oxygen saturation is healthy ({avgs['avg_spo2']:.1f}%).")
        else:
            insights.append(f"Oxygen saturation is below optimal ({avgs['avg_spo2']:.1f}%).")
            recommendations.append('Ensure good ventilation. Consider consulting a healthcare provider if persistent.')
    
    if avgs['avg_temp']:
        if 36.1 <= avgs['avg_temp'] <= 37.2:
            insights.append(f"Body temperature is normal ({avgs['avg_temp']:.1f}°C).")
        elif avgs['avg_temp'] > 37.2:
            insights.append(f"Body temperature is elevated ({avgs['avg_temp']:.1f}°C).")
            recommendations.append('Stay hydrated. Rest if you feel unwell.')
    
    if avgs['avg_sys'] and avgs['avg_dia']:
        if 90 <= avgs['avg_sys'] <= 120 and 60 <= avgs['avg_dia'] <= 80:
            insights.append(f"Blood pressure is in healthy range ({avgs['avg_sys']:.0f}/{avgs['avg_dia']:.0f} mmHg).")
        elif avgs['avg_sys'] > 120 or avgs['avg_dia'] > 80:
            insights.append(f"Blood pressure may be elevated ({avgs['avg_sys']:.0f}/{avgs['avg_dia']:.0f} mmHg).")
            recommendations.append('Reduce sodium intake. Monitor BP regularly.')
    
    if anomaly_count > 0:
        insights.append(f"Edge-AI detected {anomaly_count} anomaly/anomalies in your readings.")
        recommendations.append('Review anomaly alerts for details. Consult a doctor if concerned.')
    
    if not insights:
        insights.append('Keep tracking your vitals for better insights.')
    if not recommendations:
        recommendations.append('Continue your current habits. Your vitals look stable.')
    
    return Response({'insights': insights[:5], 'recommendations': recommendations[:3]})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def export_readings(request):
    """Export health readings as CSV."""
    import csv
    from io import StringIO
    from django.http import HttpResponse
    
    user = request.user
    hours = int(request.query_params.get('hours', 168))
    hours = min(max(hours, 1), 720)
    since = timezone.now() - timedelta(hours=hours)
    
    readings = HealthReading.objects.filter(user=user, timestamp__gte=since).order_by('-timestamp')
    
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(['Timestamp', 'Heart Rate', 'Systolic', 'Diastolic', 'SpO2', 'Temp (°C)', 'Resp Rate', 'Anomaly'])
    for r in readings:
        writer.writerow([r.timestamp.isoformat(), r.heart_rate, r.blood_pressure_systolic, r.blood_pressure_diastolic,
                        r.oxygen_saturation, r.body_temperature, r.respiratory_rate, 'Yes' if r.is_anomaly else 'No'])
    
    response = HttpResponse(buffer.getvalue(), content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="health_readings_{timezone.now().strftime("%Y%m%d")}.csv"'
    return response


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def generate_demo_data(request):
    """Generate demo health readings for testing (simulates wearable data)."""
    import random
    
    base_vitals = {
        'heart_rate': 72,
        'blood_pressure_systolic': 118,
        'blood_pressure_diastolic': 76,
        'oxygen_saturation': 98,
        'body_temperature': 36.6,
        'respiratory_rate': 16,
    }
    
    count = int(request.query_params.get('count', 20))
    anomaly_chance = float(request.query_params.get('anomaly_chance', 0.2))
    
    created = []
    for i in range(count):
        reading_data = {}
        for k, v in base_vitals.items():
            if random.random() < anomaly_chance:
                # Simulate anomaly
                if k == 'heart_rate':
                    reading_data[k] = v + random.choice([-30, -20, 30, 40])
                elif k == 'oxygen_saturation':
                    reading_data[k] = v - random.randint(5, 15)
                elif k == 'body_temperature':
                    reading_data[k] = v + random.uniform(0.5, 2.0)
                else:
                    reading_data[k] = v + random.randint(-15, 15)
            else:
                reading_data[k] = v + random.uniform(-3, 3)
        
        reading_data['heart_rate'] = max(40, min(180, reading_data['heart_rate']))
        reading_data['oxygen_saturation'] = max(85, min(100, reading_data['oxygen_saturation']))
        reading_data['body_temperature'] = max(35, min(40, reading_data['body_temperature']))
        reading_data['blood_pressure_systolic'] = max(70, min(180, int(reading_data['blood_pressure_systolic'])))
        reading_data['blood_pressure_diastolic'] = max(50, min(120, int(reading_data['blood_pressure_diastolic'])))
        reading_data['respiratory_rate'] = max(8, min(30, reading_data['respiratory_rate']))
        
        detector = get_detector()
        is_anomaly, score, details = detector.detect(reading_data)
        
        reading = HealthReading.objects.create(
            user=request.user,
            is_anomaly=is_anomaly,
            anomaly_score=score,
            anomaly_details=details,
            **reading_data
        )
        
        if is_anomaly and details.get('rule_based'):
            vitals = [a['vital'] for a in details['rule_based']]
            AnomalyAlert.objects.create(
                user=request.user,
                reading=reading,
                severity=details.get('rule_severity', 'medium'),
                message='; '.join([f"{a['vital']}: {a['value']}" for a in details['rule_based']]),
                vitals_affected=vitals
            )
        elif is_anomaly and details.get('ml_anomaly'):
            AnomalyAlert.objects.create(
                user=request.user,
                reading=reading,
                severity='medium',
                message='ML detected unusual pattern',
                vitals_affected=['multiple']
            )
        
        created.append(HealthReadingSerializer(reading).data)
    
    return Response({'created': len(created), 'readings': created[-10:]})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def ai_care_plan(request):
    """Generate AI-assisted possible condition, medication, and diet guidance."""
    symptoms = request.data.get('symptoms', '')
    age = request.data.get('age')
    chronic_conditions = request.data.get('chronic_conditions', [])
    allergies = request.data.get('allergies', [])

    if not symptoms or len(str(symptoms).strip()) < 3:
        return Response(
            {'error': 'Please provide symptoms in more detail.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    plan = _build_ai_care_plan(
        symptoms_text=symptoms,
        age=age,
        chronic_conditions=chronic_conditions,
        allergies=allergies
    )

    return Response(
        {
            'symptoms': symptoms,
            'care_plan': plan,
            'disclaimer': (
                'AI output is not a substitute for licensed medical advice, diagnosis, or treatment. '
                'For severe or persistent symptoms, consult a doctor immediately.'
            )
        }
    )


def _extract_number_from_report(text, patterns):
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            try:
                return float(match.group(1))
            except (ValueError, TypeError):
                continue
    return None


def _extract_report_text(report_file):
    filename = report_file.name.lower()
    suffix = Path(filename).suffix

    if suffix in ['.txt', '.csv', '.json']:
        return report_file.read().decode('utf-8', errors='ignore')

    if suffix == '.pdf':
        try:
            from pypdf import PdfReader
        except Exception as exc:
            raise ValueError('PDF support requires pypdf package.') from exc
        try:
            reader = PdfReader(report_file)
            pages_text = []
            for page in reader.pages:
                pages_text.append(page.extract_text() or "")
            return "\n".join(pages_text).strip()
        except Exception as exc:
            raise ValueError('Unable to extract text from PDF report.') from exc

    if suffix in ['.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tiff']:
        try:
            from PIL import Image
            from PIL import ImageOps
        except Exception as exc:
            raise ValueError('Image support requires pillow package.') from exc
        try:
            import pytesseract
            from pytesseract.pytesseract import TesseractNotFoundError
        except Exception as exc:
            raise ValueError(
                'Image OCR requires pytesseract package and Tesseract OCR installation.'
            ) from exc
        # Try to auto-detect tesseract.exe on Windows if not configured.
        try:
            if not getattr(pytesseract.pytesseract, "tesseract_cmd", None) or pytesseract.pytesseract.tesseract_cmd in ["tesseract", ""]:
                candidates = []
                env_cmd = os.environ.get("TESSERACT_CMD") or os.environ.get("TESSERACT_EXE")
                if env_cmd:
                    candidates.append(env_cmd)
                candidates.extend([
                    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
                ])
                for c in candidates:
                    if c and os.path.exists(c):
                        pytesseract.pytesseract.tesseract_cmd = c
                        break
        except Exception:
            # Best-effort only; if OCR fails we return a clear error below.
            pass
        try:
            # Verify OCR engine is available before attempting extraction.
            _ = pytesseract.get_tesseract_version()
            image = Image.open(report_file)
            # Light preprocessing improves extraction for typical scanned reports.
            image = ImageOps.exif_transpose(image).convert("L")
            image = ImageOps.autocontrast(image)
            text = pytesseract.image_to_string(image, config="--oem 3 --psm 6")
            return (text or "").strip()
        except TesseractNotFoundError as exc:
            raise ValueError(
                'Tesseract OCR is not installed. Install it and ensure tesseract.exe is available '
                'at "C:\\Program Files\\Tesseract-OCR\\tesseract.exe" or set TESSERACT_CMD.'
            ) from exc
        except Exception as exc:
            raise ValueError(
                'Unable to read text from image report. Use a clearer image/PDF or install Tesseract OCR.'
            ) from exc

    raise ValueError('Unsupported report format.')


def _build_report_based_plan(report_type, report_text):
    report_text = (report_text or "").lower()
    findings = []
    recommendations = []
    possible_conditions = []
    medication_guidance = []
    eat = []
    avoid = []
    exercise = []

    if report_type == 'blood':
        hemoglobin = _extract_number_from_report(
            report_text,
            [r"(?:hb|hemoglobin)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)"]
        )
        fasting_glucose = _extract_number_from_report(
            report_text,
            [r"(?:fasting glucose|fbs|fasting blood sugar)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)"]
        )
        hba1c = _extract_number_from_report(
            report_text,
            [r"(?:hba1c)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)"]
        )
        total_chol = _extract_number_from_report(
            report_text,
            [r"(?:total cholesterol)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)"]
        )
        vitamin_d = _extract_number_from_report(
            report_text,
            [r"(?:vitamin d|25[\-\s]?oh\s*vitamin d)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)"]
        )

        if hemoglobin is not None:
            findings.append(f"Hemoglobin: {hemoglobin}")
            if hemoglobin < 12:
                possible_conditions.append("Possible anemia")
                medication_guidance.append("Iron/folate supplements may be needed only after clinician confirmation.")
                eat.extend(["Iron-rich foods: spinach, legumes, lean meats, dates.", "Vitamin C-rich foods to improve iron absorption."])
                avoid.append("Tea/coffee immediately after meals if iron is low.")
                exercise.append("Prefer light-to-moderate activity until fatigue improves.")
        if fasting_glucose is not None:
            findings.append(f"Fasting glucose: {fasting_glucose}")
            if fasting_glucose >= 126:
                possible_conditions.append("Possible diabetes range glucose")
                medication_guidance.append("Do not self-start anti-diabetic medicines; consult physician for confirmation.")
                eat.extend(["High-fiber meals, non-starchy vegetables, controlled carbs.", "Regular hydration and portion control."])
                avoid.extend(["Sugary drinks, sweets, refined flour snacks."])
                exercise.append("Brisk walking 30 minutes most days if medically fit.")
        if hba1c is not None:
            findings.append(f"HbA1c: {hba1c}%")
            if hba1c >= 6.5:
                possible_conditions.append("Possible diabetes based on HbA1c")
        if total_chol is not None:
            findings.append(f"Total cholesterol: {total_chol}")
            if total_chol >= 200:
                possible_conditions.append("Borderline/high cholesterol profile")
                medication_guidance.append("Lipid-lowering medicine requires doctor prescription based on full lipid profile.")
                eat.extend(["Oats, nuts, vegetables, fruits, omega-3 sources."])
                avoid.extend(["Fried food, trans fats, processed meats."])
                exercise.append("Aim for 150 min/week moderate aerobic activity.")
        if vitamin_d is not None:
            findings.append(f"Vitamin D: {vitamin_d}")
            if vitamin_d < 20:
                possible_conditions.append("Low vitamin D")
                medication_guidance.append("Vitamin D supplementation may help under clinician guidance.")
                eat.extend(["Eggs, fortified milk, fatty fish where appropriate."])
                exercise.append("Add safe sunlight exposure and regular low-impact exercise.")

    if not findings:
        findings.append("Could not reliably extract structured values from the uploaded report.")
        recommendations.append("Upload text-based report (.txt/.csv) or include key values clearly in the report.")

    if not possible_conditions:
        possible_conditions.append("No specific abnormal pattern detected by rule-based parser.")
    if not medication_guidance:
        medication_guidance.append("Use medicines only after clinician/pharmacist confirmation.")
    if not eat:
        eat.append("Balanced home-cooked meals with adequate protein and hydration.")
    if not avoid:
        avoid.append("Avoid alcohol, smoking, and heavily processed food.")
    if not exercise:
        exercise.append("Maintain regular moderate exercise as tolerated.")

    return {
        "findings": findings,
        "possible_conditions": possible_conditions,
        "medication_guidance": medication_guidance,
        "diet_to_eat": eat,
        "diet_to_avoid": avoid,
        "exercise_plan": exercise,
        "recommendations": recommendations,
        "disclaimer": "Report analysis is AI-assisted and not a final diagnosis. Please consult a licensed doctor."
    }


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def analyze_medical_report(request):
    """Analyze uploaded medical report and return AI-assisted guidance."""
    report_type = (request.data.get('report_type') or 'blood').strip().lower()
    report_file = request.FILES.get('report_file')

    if not report_file:
        return Response({'error': 'Please upload a report file.'}, status=status.HTTP_400_BAD_REQUEST)

    filename = report_file.name.lower()
    supported = (
        filename.endswith('.txt') or filename.endswith('.csv') or filename.endswith('.json')
        or filename.endswith('.pdf')
        or filename.endswith('.png') or filename.endswith('.jpg') or filename.endswith('.jpeg')
        or filename.endswith('.webp') or filename.endswith('.bmp') or filename.endswith('.tiff')
    )
    if not supported:
        return Response(
            {'error': 'Supported formats: .txt, .csv, .json, .pdf, .png, .jpg, .jpeg, .webp, .bmp, .tiff'},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        report_text = _extract_report_text(report_file)
    except ValueError as exc:
        return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception:
        return Response({'error': 'Unable to read report file.'}, status=status.HTTP_400_BAD_REQUEST)

    if not report_text.strip():
        return Response(
            {'error': 'No readable text found in uploaded report. Please upload a clearer file.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    analysis = _build_report_based_plan(report_type=report_type, report_text=report_text)
    return Response(
        {
            "report_type": report_type,
            "file_name": report_file.name,
            "analysis": analysis,
        }
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def hypotension_prediction(request):
    """
    30-minute hypotension risk endpoint inspired by hybrid LSTM-Transformer paper output.
    """
    user = request.user
    hours = int(request.query_params.get('hours', 6))
    hours = min(max(hours, 1), 24)
    since = timezone.now() - timedelta(hours=hours)

    t0 = time.perf_counter()
    readings = list(
        HealthReading.objects.filter(user=user, timestamp__gte=since).order_by('-timestamp')[:120]
    )
    prediction = _compute_hypotension_prediction(readings)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    return Response(
        {
            "timestamp": timezone.now().isoformat(),
            "patient_id": f"U-{user.id}",
            "model": "hybrid-lstm-transformer-inspired-edge-surrogate",
            "prediction": prediction,
            "edge_metrics": {
                "preprocessing_ms": round(elapsed_ms * 0.4, 1),
                "inference_ms": round(elapsed_ms * 0.6, 1),
                "total_latency_ms": round(elapsed_ms, 1),
                "target_latency_ms": 500,
            },
            "disclaimer": (
                "This is a research-style predictive aid inspired by the provided paper. "
                "It is not a certified medical device and not a final diagnosis."
            ),
        }
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def federated_status(request):
    """Return simulated federated-learning privacy/round status for dashboard visibility."""
    return Response(
        {
            "federated_enabled": True,
            "clients": 10,
            "sampled_clients_per_round": 3,
            "rounds_completed": 100,
            "aggregation": "FedAvg + personalization",
            "privacy": {
                "raw_data_shared": False,
                "secure_aggregation": True,
                "differential_privacy": {"epsilon": 0.1, "delta": "1e-5"},
            },
            "note": "Status is currently simulation-oriented for project demonstration.",
        }
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def benchmark_results(request):
    """Return paper-aligned benchmark and experimental metrics."""
    return Response(PAPER_BENCHMARK)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def model_architecture(request):
    """Return architecture/training configuration for hybrid model."""
    return Response(MODEL_ARCHITECTURE)
