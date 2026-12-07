from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .realtime import user_group

UNAUTHORIZED = 4401  # свой код закрытия: нет токена или токен неверный


class ChatConsumer(AsyncJsonWebsocketConsumer):
    """WebSocket /ws/chat/?token=<token>. Сервер присылает события message.new.

    Отправлять сообщения нужно через POST /chats/{chatId}/messages; по сокету
    клиент может только проверить связь: {"type": "ping"} → {"type": "pong"}.
    """

    group = None

    async def connect(self):
        user = self.scope.get("user")
        if user is None or not user.is_authenticated:
            await self.close(code=UNAUTHORIZED)
            return
        self.group = user_group(user.pk)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if self.group:
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive_json(self, content, **kwargs):
        if isinstance(content, dict) and content.get("type") == "ping":
            await self.send_json({"type": "pong"})

    async def message_new(self, event):
        await self.send_json(event["payload"])

    async def team_message(self, event):
        await self.send_json(event["payload"])
