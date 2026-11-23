from django.urls import path

from .consumers import ChatConsumer

# WebSocket: /ws/chat/?token=<token>, событие message.new (см. описание в openapi.yaml)
websocket_urlpatterns = [
    path("ws/chat/", ChatConsumer.as_asgi()),
]
