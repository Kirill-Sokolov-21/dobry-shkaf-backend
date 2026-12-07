from django.conf import settings
from django.db import models
from django.utils import timezone


class Chat(models.Model):
    """Диалог = пара «объявление — пользователь, который пишет владельцу»."""

    listing = models.ForeignKey(
        "listings.Listing", on_delete=models.CASCADE, related_name="chats", verbose_name="объявление"
    )
    initiator = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="started_chats", verbose_name="кто написал"
    )
    created_at = models.DateTimeField("создан", auto_now_add=True)
    last_message_at = models.DateTimeField("последнее сообщение", null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "диалог"
        verbose_name_plural = "диалоги"
        constraints = [models.UniqueConstraint(fields=["listing", "initiator"], name="one_chat_per_listing_user")]

    def __str__(self):
        return f"Диалог #{self.pk} по «{self.listing}»"

    @property
    def participant_ids(self):
        return {self.initiator_id, self.listing.owner_id}


class Message(models.Model):
    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_messages", verbose_name="отправитель"
    )
    text = models.TextField("текст")
    created_at = models.DateTimeField("отправлено", default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "сообщение"
        verbose_name_plural = "сообщения"

    def __str__(self):
        return self.text[:50]


class TeamMessage(models.Model):
    """Сообщение в чате команды пункта (волонтёры, организаторы, администраторы)."""

    point = models.ForeignKey(
        "points.Point", on_delete=models.CASCADE, related_name="team_messages", verbose_name="пункт"
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="team_messages", verbose_name="отправитель"
    )
    text = models.TextField("текст")
    created_at = models.DateTimeField("отправлено", default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "сообщение команды"
        verbose_name_plural = "чат команд пунктов"

    def __str__(self):
        return self.text[:50]
