from django.conf import settings
from django.db import models
from django.db.models import Q


class Exchange(models.Model):
    """Обмен = бронь. Создаётся только через POST /listings/{id}/reserve.

    Завершается, когда передачу подтвердили обе стороны. Если до reserved_until
    никто не завершил обмен, бронь снимается (exchanges.services.expire_reservations).
    """

    class Status(models.TextChoices):
        RESERVED = "reserved", "забронировано"
        COMPLETED = "completed", "завершён"
        CANCELLED = "cancelled", "отменён"

    listing = models.ForeignKey(
        "listings.Listing", on_delete=models.PROTECT, related_name="exchanges", verbose_name="объявление"
    )
    giver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="given_exchanges", verbose_name="отдаёт"
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="received_exchanges",
        verbose_name="получает",
    )
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.RESERVED)
    confirmed_by_giver = models.BooleanField("подтвердил отдающий", default=False)
    confirmed_by_receiver = models.BooleanField("подтвердил получающий", default=False)
    price_points = models.PositiveIntegerField("цена в баллах на момент брони", null=True, blank=True)
    reserved_until = models.DateTimeField("бронь до")
    completed_at = models.DateTimeField("завершён", null=True, blank=True)
    cancelled_at = models.DateTimeField("отменён", null=True, blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "обмен"
        verbose_name_plural = "обмены"
        constraints = [
            # Одна вещь — не больше одной действующей брони
            models.UniqueConstraint(
                fields=["listing"], condition=Q(status="reserved"), name="one_open_exchange_per_listing"
            ),
        ]
        indexes = [models.Index(fields=["status", "reserved_until"])]

    def __str__(self):
        return f"Обмен #{self.pk} ({self.get_status_display()})"
