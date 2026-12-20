from django.conf import settings
from django.db import models


class EcoEvent(models.Model):
    """Экоэффект одного события (обмен завершён / вещи приняты в пункте).

    event_key уникален — расчёт делается ровно один раз на событие. В общей
    статистике платформы событие учитывается один раз, а в экотрекере —
    у каждого участника из EcoShare (при обмене это обе стороны).
    """

    class Kind(models.TextChoices):
        EXCHANGE = "exchange", "обмен"
        INTAKE = "intake", "приём в пункте"

    event_key = models.CharField("событие", max_length=100, unique=True)
    kind = models.CharField("тип", max_length=10, choices=Kind.choices)
    mass_kg = models.DecimalField("масса всего, кг", max_digits=12, decimal_places=3)
    reuse_mass_kg = models.DecimalField("масса на вторую жизнь, кг", max_digits=12, decimal_places=3)
    co2_kg = models.DecimalField("CO₂, кг", max_digits=12, decimal_places=3)
    water_l = models.DecimalField("вода, л", max_digits=14, decimal_places=3)
    money_rub = models.DecimalField("деньги, ₽", max_digits=14, decimal_places=3)
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "экоэффект события"
        verbose_name_plural = "журнал экоэффекта"

    def __str__(self):
        return f"{self.event_key}: {self.mass_kg} кг"


class EcoShare(models.Model):
    """Кому засчитан экоэффект события."""

    event = models.ForeignKey(EcoEvent, on_delete=models.CASCADE, related_name="shares")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="eco_shares")

    class Meta:
        verbose_name = "экоэффект участника"
        verbose_name_plural = "экоэффект участников"
        constraints = [models.UniqueConstraint(fields=["event", "user"], name="eco_share_once_per_user")]


class UserAchievement(models.Model):
    """Полученное достижение. Список достижений и условия — в achievements.py."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="achievements")
    code = models.CharField("достижение", max_length=30)
    earned_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        verbose_name = "достижение участника"
        verbose_name_plural = "достижения участников"
        constraints = [models.UniqueConstraint(fields=["user", "code"], name="achievement_once_per_user")]

    def __str__(self):
        return f"{self.user}: {self.code}"
