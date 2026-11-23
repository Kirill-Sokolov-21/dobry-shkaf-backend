from django.conf import settings
from django.db import models
from django.db.models import Q


class Category(models.Model):
    """Категория вещей.

    typical_weight_kg — типовой вес вещи для расчёта экоэффекта при обмене
    (таблица 2 в docs/Algoritm_ekoeffekta.docx). points_per_kg — сколько баллов
    получает участник за 1 кг вещей этой категории при сдаче в пункт.
    """

    name = models.CharField("название", max_length=100, unique=True)
    typical_weight_kg = models.DecimalField(
        "типовой вес, кг", max_digits=6, decimal_places=3, null=True, blank=True
    )
    points_per_kg = models.PositiveIntegerField("баллов за 1 кг при приёме", default=10)

    class Meta:
        ordering = ["id"]
        verbose_name = "категория"
        verbose_name_plural = "категории"

    def __str__(self):
        return self.name


class Listing(models.Model):
    class Condition(models.TextChoices):
        NEW = "new", "новое"
        GOOD = "good", "хорошее"
        USED = "used", "б/у"

    class DealType(models.TextChoices):
        FREE = "free", "бесплатно"
        POINTS = "points", "за баллы"
        BARTER = "barter", "обмен"

    class Status(models.TextChoices):
        DRAFT = "draft", "черновик"
        PENDING = "pending", "на проверке"
        ACTIVE = "active", "активно"
        RESERVED = "reserved", "зарезервировано"
        COMPLETED = "completed", "завершено"
        REJECTED = "rejected", "отклонено"
        BLOCKED = "blocked", "заблокировано"
        ARCHIVED = "archived", "в архиве"

    # Эти объявления видны всем; остальные — только владельцу и администратору
    PUBLIC_STATUSES = (Status.ACTIVE, Status.RESERVED, Status.COMPLETED)
    # В этих статусах владелец больше не может менять объявление
    LOCKED_STATUSES = (Status.RESERVED, Status.COMPLETED, Status.BLOCKED, Status.ARCHIVED)

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listings", verbose_name="владелец"
    )
    title = models.CharField("название", max_length=200)
    description = models.TextField("описание", blank=True)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, null=True, blank=True, related_name="listings", verbose_name="категория"
    )
    size = models.CharField("размер", max_length=50, blank=True)
    condition = models.CharField("состояние", max_length=10, choices=Condition.choices, blank=True)
    deal_type = models.CharField("тип сделки", max_length=10, choices=DealType.choices)
    price_points = models.PositiveIntegerField("цена в баллах", null=True, blank=True)
    status = models.CharField(
        "статус", max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    rejection_reason = models.TextField("причина отказа или блокировки", blank=True)
    created_at = models.DateTimeField("создано", auto_now_add=True)
    updated_at = models.DateTimeField("изменено", auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "объявление"
        verbose_name_plural = "объявления"
        constraints = [
            # Цена в баллах есть только у сделок «за баллы». isnull=False обязателен:
            # без него NULL > 0 даёт NULL, а CHECK с результатом NULL считается пройденным
            models.CheckConstraint(
                condition=Q(deal_type="points", price_points__isnull=False, price_points__gt=0)
                | (~Q(deal_type="points") & Q(price_points__isnull=True)),
                name="listing_price_matches_deal_type",
            ),
        ]

    def __str__(self):
        return self.title


class ListingPhoto(models.Model):
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="photos")
    url = models.URLField("ссылка на фото", max_length=500)
    position = models.PositiveSmallIntegerField("порядок", default=0)

    class Meta:
        ordering = ["position", "id"]
        verbose_name = "фото"
        verbose_name_plural = "фото"

    def __str__(self):
        return self.url
