from django.urls import path  # noqa: F401

# WebSocket: /ws/chat/?token=<token>, событие message.new (см. описание в openapi.yaml)
websocket_urlpatterns = []