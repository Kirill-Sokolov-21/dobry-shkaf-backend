from django.conf import settings
from django.db import models


class PointMembership(models.Model):
    """Членство участника в команде пункта.

    Волонтёр и организатор — не поля пользователя, а роль в конкретном пункте.
    При сохранении членства выдаются объектные права django-guardian на пункт
    (см. apps/roles/signals.py), и все проверки идут через user.has_perm(perm, point).
    """

    class Role(models.TextChoices):
        VOLUNTEER = "volunteer", "волонтёр"
        ORGANIZER = "organizer", "организатор"

    # Какие права на пункт даёт каждая роль
    PERMISSIONS = {
        Role.VOLUNTEER: ["points.accept_intake"],
        Role.ORGANIZER: ["points.accept_intake", "points.manage_team"],
    }

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships", verbose_name="участник"
    )
    point = models.ForeignKey("points.Point", on_delete=models.CASCADE, related_name="team", verbose_name="пункт")
    role = models.CharField("роль", max_length=10, choices=Role.choices)
    created_at = models.DateTimeField("добавлен", auto_now_add=True)

    class Meta:
        verbose_name = "член команды пункта"
        verbose_name_plural = "команды пунктов"
        constraints = [models.UniqueConstraint(fields=["user", "point"], name="one_membership_per_point")]

    def __str__(self):
        return f"{self.user} — {self.get_role_display()} в «{self.point}»"


class RoleRequest(models.Model):
    """Заявка участника стать волонтёром или организатором пункта. Решает администратор."""

    class Status(models.TextChoices):
        PENDING = "pending", "на рассмотрении"
        APPROVED = "approved", "одобрена"
        REJECTED = "rejected", "отклонена"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="role_requests", verbose_name="участник"
    )
    point = models.ForeignKey(
        "points.Point", on_delete=models.CASCADE, related_name="role_requests", verbose_name="пункт"
    )
    role = models.CharField("роль", max_length=10, choices=PointMembership.Role.choices)
    message = models.TextField("о себе", max_length=1000, blank=True)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.PENDING)
    comment = models.CharField("ответ администратора", max_length=1000, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="кто решил",
    )
    created_at = models.DateTimeField("подана", auto_now_add=True)
    decided_at = models.DateTimeField("решена", null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "заявка на роль"
        verbose_name_plural = "заявки на роль"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "point"], condition=models.Q(status="pending"), name="one_pending_role_request"
            )
        ]

    def __str__(self):
        return f"{self.user} → {self.get_role_display()} в «{self.point}»"
