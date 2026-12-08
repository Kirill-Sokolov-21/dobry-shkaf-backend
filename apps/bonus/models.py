from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class PointsEntry(models.Model):
    """Запись журнала эко-баллов. Баланс = сумма amount по пользователю.

    event_key — идентификатор события («exchange:15», «intake:7»). Пара
    (user, event_key) уникальна, поэтому повторная обработка события не
    начислит баллы второй раз.
    """

    class Reason(models.TextChoices):
        INTAKE = "intake", "приём вещей в пункте"
        ISSUE = "issue", "выдача в пункте"
        EXCHANGE = "exchange", "обмен"
        ADMIN = "admin", "начисление администратором"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="points_entries", verbose_name="участник"
    )
    amount = models.IntegerField("баллы", help_text="«+» начислили, «−» списали")
    reason = models.CharField("причина", max_length=10, choices=Reason.choices)
    event_key = models.CharField("событие", max_length=100)
    created_at = models.DateTimeField("когда", default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "операция с баллами"
        verbose_name_plural = "журнал баллов"
        constraints = [
            models.UniqueConstraint(fields=["user", "event_key"], name="points_entry_once_per_event"),
            models.CheckConstraint(condition=~Q(amount=0), name="points_entry_amount_not_zero"),
        ]

    def __str__(self):
        return f"{self.user_id}: {self.amount:+d} ({self.reason})"
