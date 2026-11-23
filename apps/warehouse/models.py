from django.conf import settings
from django.db import models


class Intake(models.Model):
    """Приём вещей в пункте: волонтёр оформляет сдачу вещей участником (по ID участника)."""

    point = models.ForeignKey("points.Point", on_delete=models.PROTECT, related_name="intakes", verbose_name="пункт")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="intakes", verbose_name="участник"
    )
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="accepted_intakes",
        verbose_name="принял",
    )
    points_added = models.PositiveIntegerField("начислено баллов", default=0)
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "приём вещей"
        verbose_name_plural = "приёмы вещей"

    def __str__(self):
        return f"Приём #{self.pk} в «{self.point}»"


class IntakeItem(models.Model):
    intake = models.ForeignKey(Intake, on_delete=models.CASCADE, related_name="items")
    category = models.ForeignKey("listings.Category", on_delete=models.PROTECT, verbose_name="категория")
    weight_kg = models.DecimalField("вес, кг", max_digits=8, decimal_places=3)
    for_recycling = models.BooleanField(
        "на переработку", default=False, help_text="Для экоэффекта засчитывается только масса"
    )

    class Meta:
        verbose_name = "вещь"
        verbose_name_plural = "вещи"

    def __str__(self):
        return f"{self.category}: {self.weight_kg} кг"
