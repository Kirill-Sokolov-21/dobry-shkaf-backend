from django.conf import settings
from django.db import models


class ModerationDecision(models.Model):
    """Журнал решений администратора по объявлениям."""

    class Decision(models.TextChoices):
        APPROVE = "approve", "одобрить"
        REJECT = "reject", "отклонить"
        BLOCK = "block", "заблокировать"

    listing = models.ForeignKey(
        "listings.Listing", on_delete=models.CASCADE, related_name="decisions", verbose_name="объявление"
    )
    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="moderation_decisions", verbose_name="кто"
    )
    decision = models.CharField("решение", max_length=10, choices=Decision.choices)
    reason = models.TextField("причина", blank=True)
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "решение модератора"
        verbose_name_plural = "решения модераторов"

    def __str__(self):
        return f"{self.get_decision_display()}: {self.listing}"
