"""
WebSocket routing configuration.
"""

from django.urls import path
from customer_analyze.consumers import RealTimeAnalyticsConsumer

websocket_urlpatterns = [
    path("ws/analytics/", RealTimeAnalyticsConsumer.as_asgi()),
]
