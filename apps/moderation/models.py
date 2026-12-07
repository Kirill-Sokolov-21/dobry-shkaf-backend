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


class Complaint(models.Model):
    """Жалоба участника на объявление. Разбирает администратор."""

    class Status(models.TextChoices):
        OPEN = "open", "на рассмотрении"
        RESOLVED = "resolved", "приняты меры"
        REJECTED = "rejected", "отклонена"

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="complaints", verbose_name="автор"
    )
    listing = models.ForeignKey(
        "listings.Listing", on_delete=models.CASCADE, related_name="complaints", verbose_name="объявление"
    )
    text = models.TextField("суть жалобы")
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.OPEN, db_index=True)
    resolution = models.TextField("ответ администратора", blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_complaints",
        verbose_name="разобрал",
    )
    created_at = models.DateTimeField("подана", auto_now_add=True)
    resolved_at = models.DateTimeField("разобрана", null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "жалоба"
        verbose_name_plural = "жалобы"
        constraints = [
            models.UniqueConstraint(
                fields=["author", "listing"], condition=models.Q(status="open"), name="one_open_complaint_per_listing"
            )
        ]

    def __str__(self):
        return f"Жалоба #{self.pk} на «{self.listing}»"
