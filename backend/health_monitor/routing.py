from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    re_path(r'ws/health/(?P<user_id>\d+)/$', consumers.HealthConsumer.as_asgi()),
]
