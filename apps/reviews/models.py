from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class Review(models.Model):
    """Отзыв об участнике после завершённого обмена: один от каждой стороны."""

    exchange = models.ForeignKey(
        "exchanges.Exchange", on_delete=models.CASCADE, related_name="reviews", verbose_name="обмен"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="written_reviews", verbose_name="автор"
    )
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="received_reviews", verbose_name="о ком"
    )
    rating = models.PositiveSmallIntegerField("оценка", validators=[MinValueValidator(1), MaxValueValidator(5)])
    text = models.CharField("текст", max_length=1000, blank=True)
    is_hidden = models.BooleanField("скрыт администратором", default=False)
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "отзыв"
        verbose_name_plural = "отзывы"
        constraints = [
            models.UniqueConstraint(fields=["exchange", "author"], name="one_review_per_exchange_author"),
            models.CheckConstraint(condition=Q(rating__gte=1, rating__lte=5), name="review_rating_1_to_5"),
        ]

    def __str__(self):
        return f"{self.author} → {self.target}: {self.rating}"
