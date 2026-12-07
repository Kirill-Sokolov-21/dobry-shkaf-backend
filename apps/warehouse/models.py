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


class Issue(models.Model):
    """Выдача вещей участнику со склада пункта (бесплатно или за эко-баллы)."""

    point = models.ForeignKey("points.Point", on_delete=models.PROTECT, related_name="issues", verbose_name="пункт")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="issues", verbose_name="участник"
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="issued", verbose_name="выдал"
    )
    points_spent = models.PositiveIntegerField("списано баллов", default=0)
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "выдача вещей"
        verbose_name_plural = "выдачи вещей"

    def __str__(self):
        return f"Выдача #{self.pk} в «{self.point}»"


class IssueItem(models.Model):
    issue = models.ForeignKey(Issue, on_delete=models.CASCADE, related_name="items")
    category = models.ForeignKey("listings.Category", on_delete=models.PROTECT, verbose_name="категория")
    weight_kg = models.DecimalField("вес, кг", max_digits=8, decimal_places=3, null=True, blank=True)

    class Meta:
        verbose_name = "выданная вещь"
        verbose_name_plural = "выданные вещи"


class WriteOff(models.Model):
    """Списание вещей со склада (брак, утилизация, передача в благотворительность)."""

    point = models.ForeignKey("points.Point", on_delete=models.PROTECT, related_name="writeoffs", verbose_name="пункт")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="writeoffs", verbose_name="списал"
    )
    reason = models.CharField("причина", max_length=300)
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "списание"
        verbose_name_plural = "списания"

    def __str__(self):
        return f"Списание #{self.pk} в «{self.point}»"


class WriteOffItem(models.Model):
    writeoff = models.ForeignKey(WriteOff, on_delete=models.CASCADE, related_name="items")
    category = models.ForeignKey("listings.Category", on_delete=models.PROTECT, verbose_name="категория")
    weight_kg = models.DecimalField("вес, кг", max_digits=8, decimal_places=3, null=True, blank=True)

    class Meta:
        verbose_name = "списанная вещь"
        verbose_name_plural = "списанные вещи"
