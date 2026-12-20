from django.conf import settings
from django.db import models


class Notification(models.Model):
    """Уведомление на сайте (колокольчик в шапке): GET /me/notifications."""

    class Kind(models.TextChoices):
        MODERATION = "moderation", "модерация"
        EXCHANGE = "exchange", "обмен"
        COMPLAINT = "complaint", "жалоба"
        POINT = "point", "работа пункта"
        POINTS = "points", "эко-баллы"
        ROLE = "role", "заявка на роль"
        LISTING = "listing", "новое объявление по подписке"
        PROMOTION = "promotion", "напоминание об акции"
        REVIEW = "review", "отзыв"
        ACHIEVEMENT = "achievement", "достижение"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications", verbose_name="кому"
    )
    kind = models.CharField("тип", max_length=20, choices=Kind.choices)
    text = models.CharField("текст", max_length=500)
    url = models.CharField("куда ведёт на сайте", max_length=200, blank=True)
    is_read = models.BooleanField("прочитано", default=False)
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "уведомление"
        verbose_name_plural = "уведомления"

    def __str__(self):
        return self.text


class ListingSubscription(models.Model):
    """Подписка на новые объявления. Пустое поле — «любое»."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listing_subscriptions", verbose_name="кто"
    )
    category = models.ForeignKey(
        "listings.Category", on_delete=models.CASCADE, null=True, blank=True, related_name="+", verbose_name="категория"
    )
    deal_type = models.CharField("формат", max_length=10, blank=True)
    size = models.CharField("размер", max_length=50, blank=True)
    city = models.CharField("город", max_length=100, blank=True)
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "подписка на объявления"
        verbose_name_plural = "подписки на объявления"


class ListingAlert(models.Model):
    """Отметка «об этом объявлении участнику уже сообщили»."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listing_alerts")
    listing = models.ForeignKey("listings.Listing", on_delete=models.CASCADE, related_name="alerts")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "listing"], name="one_alert_per_listing")]


class PromotionReminder(models.Model):
    """Отметка «об этой акции участнику уже напомнили»."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="promotion_reminders")
    promotion = models.ForeignKey("content.Promotion", on_delete=models.CASCADE, related_name="reminders")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "promotion"], name="one_reminder_per_promotion")]
