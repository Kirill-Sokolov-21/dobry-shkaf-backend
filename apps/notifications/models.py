from django.conf import settings
from django.db import models


class Notification(models.Model):
    """Уведомление на сайте (колокольчик в шапке): GET /me/notifications."""

    class Kind(models.TextChoices):
        MODERATION = "moderation", "модерация"
        EXCHANGE = "exchange", "обмен"
        COMPLAINT = "complaint", "жалоба"
        POINT = "point", "работа пункта"
        POINTS = "points", "эко-баллы"
        ROLE = "role", "заявка на роль"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications", verbose_name="кому"
    )
    kind = models.CharField("тип", max_length=20, choices=Kind.choices)
    text = models.CharField("текст", max_length=500)
    is_read = models.BooleanField("прочитано", default=False)
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "уведомление"
        verbose_name_plural = "уведомления"

    def __str__(self):
        return self.text
