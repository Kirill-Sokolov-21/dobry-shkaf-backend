from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Shift(models.Model):
    """Смена в пункте. Создаёт организатор пункта или администратор,
    записываются волонтёры и организаторы этого пункта."""

    point = models.ForeignKey("points.Point", on_delete=models.CASCADE, related_name="shifts", verbose_name="пункт")
    starts_at = models.DateTimeField("начало")
    ends_at = models.DateTimeField("конец")
    capacity = models.PositiveSmallIntegerField("сколько нужно человек", default=2)
    note = models.CharField("комментарий", max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_shifts",
        verbose_name="создал",
    )
    created_at = models.DateTimeField("создана", auto_now_add=True)

    class Meta:
        ordering = ["starts_at", "id"]
        verbose_name = "смена"
        verbose_name_plural = "смены"
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="shift_ends_after_start"),
            models.CheckConstraint(condition=Q(capacity__gte=1), name="shift_capacity_positive"),
        ]

    def __str__(self):
        return f"{self.point}: {self.starts_at:%d.%m %H:%M}–{self.ends_at:%H:%M}"


class ShiftSignup(models.Model):
    """Запись на смену и отметки прихода и ухода."""

    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="signups", verbose_name="смена")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shift_signups", verbose_name="участник"
    )
    created_at = models.DateTimeField("записался", auto_now_add=True)
    checked_in_at = models.DateTimeField("пришёл", null=True, blank=True)
    checked_out_at = models.DateTimeField("ушёл", null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "запись на смену"
        verbose_name_plural = "записи на смены"
        constraints = [models.UniqueConstraint(fields=["shift", "user"], name="one_signup_per_shift")]

    def __str__(self):
        return f"{self.user} → {self.shift}"
