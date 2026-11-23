"""Доставка новых сообщений по WebSocket.

Каждый подключённый пользователь сидит в группе user.<id>. Новое сообщение
рассылается обоим участникам диалога событием:

    {"type": "message.new", "chat_id": 12, "message": {Message}}
"""
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from .serializers import MessageSerializer

logger = logging.getLogger(__name__)


def user_group(user_id: int) -> str:
    return f"user.{user_id}"


def broadcast_message(message, recipient_ids) -> None:
    layer = get_channel_layer()
    payload = {"type": "message.new", "chat_id": message.chat_id, "message": MessageSerializer(message).data}
    for user_id in recipient_ids:
        try:
            async_to_sync(layer.group_send)(user_group(user_id), {"type": "message.new", "payload": payload})
        except Exception:  # сообщение уже сохранено; клиент получит его через GET при переподключении
            logger.exception("Не удалось доставить сообщение %s пользователю %s", message.pk, user_id)
