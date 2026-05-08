from django.contrib import admin
from django.urls import path, include

from . import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('health_monitor.urls')),
    path('', views.index),
    path('login/', views.login_view),
    path('register/', views.register_view),
    path('dashboard/', views.dashboard_view),
    path('profile/', views.profile_view),
    path('logout/', views.logout_view),
]
