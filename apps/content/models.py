from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Article(models.Model):
    """Статья информационного модуля.

    Текст — простая разметка: абзацы через пустую строку, «## » — подзаголовок,
    «- » — пункт списка. HTML не поддерживается, сайт выводит текст как есть.
    """

    class Category(models.TextChoices):
        GUIDE = "guide", "Как пользоваться сайтом"
        PREPARE = "prepare", "Подготовка вещей"
        CARE = "care", "Уход и ремонт"
        ECO = "eco", "Осознанное потребление"

    title = models.CharField("заголовок", max_length=200, unique=True)
    category = models.CharField("рубрика", max_length=10, choices=Category.choices)
    summary = models.CharField("кратко", max_length=400)
    body = models.TextField("текст")
    is_published = models.BooleanField("опубликована", default=False)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="автор"
    )
    created_at = models.DateTimeField("создана", auto_now_add=True)
    updated_at = models.DateTimeField("изменена", auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "статья"
        verbose_name_plural = "статьи"

    def __str__(self):
        return self.title


class Promotion(models.Model):
    """Акция: сбор вещей, мастер-класс, праздник обмена."""

    title = models.CharField("название", max_length=200)
    description = models.TextField("описание")
    point = models.ForeignKey(
        "points.Point", on_delete=models.SET_NULL, null=True, blank=True, related_name="promotions", verbose_name="пункт"
    )
    place = models.CharField("место, если не в пункте", max_length=255, blank=True)
    starts_at = models.DateTimeField("начало")
    ends_at = models.DateTimeField("конец")
    is_published = models.BooleanField("опубликована", default=True)
    created_at = models.DateTimeField("создана", auto_now_add=True)

    class Meta:
        ordering = ["starts_at", "id"]
        verbose_name = "акция"
        verbose_name_plural = "акции"
        constraints = [models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="promotion_ends_after_start")]

    def __str__(self):
        return self.title
