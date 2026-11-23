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
