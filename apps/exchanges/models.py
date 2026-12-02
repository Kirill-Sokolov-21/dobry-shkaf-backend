from django.conf import settings
from django.db import models
from django.db.models import Q


class Exchange(models.Model):
    """Обмен по объявлению. Брони нет: объявление остаётся в каталоге, пока обмен не завершён.

    Создаётся через POST /listings/{id}/exchanges («Хочу забрать»). Завершается,
    когда передачу подтвердили обе стороны; тогда объявление закрывается, а
    остальные открытые обмены по нему отменяются.
    """

    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "в процессе"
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
    status = models.CharField("статус", max_length=11, choices=Status.choices, default=Status.IN_PROGRESS)
    confirmed_by_giver = models.BooleanField("подтвердил отдающий", default=False)
    confirmed_by_receiver = models.BooleanField("подтвердил получающий", default=False)
    price_points = models.PositiveIntegerField("цена в баллах на момент обмена", null=True, blank=True)
    completed_at = models.DateTimeField("завершён", null=True, blank=True)
    cancelled_at = models.DateTimeField("отменён", null=True, blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "обмен"
        verbose_name_plural = "обмены"
        constraints = [
            # У одного получателя — не больше одного открытого обмена по объявлению
            models.UniqueConstraint(
                fields=["listing", "receiver"],
                condition=Q(status="in_progress"),
                name="one_open_exchange_per_listing_receiver",
            ),
        ]

    def __str__(self):
        return f"Обмен #{self.pk} ({self.get_status_display()})"
