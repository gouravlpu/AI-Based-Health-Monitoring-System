from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

urlpatterns = [
    path('auth/register/', views.register),
    path('auth/login/', views.CustomTokenObtainPairView.as_view()),
    path('auth/refresh/', TokenRefreshView.as_view()),
    
    path('readings/', views.HealthReadingListCreate.as_view()),
    path('readings/demo/', views.generate_demo_data),
    
    path('alerts/', views.AnomalyAlertList.as_view()),
    path('alerts/<int:pk>/acknowledge/', views.acknowledge_alert),
    
    path('dashboard/stats/', views.dashboard_stats),
    path('insights/', views.health_insights),
    path('predict/hypotension/', views.hypotension_prediction),
    path('federated/status/', views.federated_status),
    path('benchmarks/results/', views.benchmark_results),
    path('model/architecture/', views.model_architecture),
    path('care-plan/', views.ai_care_plan),
    path('reports/analyze/', views.analyze_medical_report),
    path('readings/export/', views.export_readings),
]
