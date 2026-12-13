from django.conf import settings
from django.db import models
from django.db.models import Q


class Category(models.Model):
    """Категория вещей. Категории верхнего уровня имеют slug и могут содержать подкатегории.

    typical_weight_kg — типовой вес вещи для расчёта экоэффекта при обмене
    (docs/Algoritm_ekoeffekta.docx). Пусто — экоэффект для категории не считается
    (обувь, игрушки, книги, мебель: для них нет коэффициентов). У подкатегории без
    своего веса берётся вес родителя. points_per_kg — баллы за 1 кг при сдаче в пункт.
    """

    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="subcategories",
        verbose_name="родительская категория",
    )
    slug = models.SlugField("код", max_length=50, unique=True, null=True, blank=True)
    name = models.CharField("название", max_length=100)
    position = models.PositiveSmallIntegerField("порядок", default=0)
    typical_weight_kg = models.DecimalField(
        "типовой вес, кг", max_digits=6, decimal_places=3, null=True, blank=True
    )
    points_per_kg = models.PositiveIntegerField("баллов за 1 кг при приёме", default=10)

    class Meta:
        ordering = ["position", "id"]
        verbose_name = "категория"
        verbose_name_plural = "категории"
        constraints = [
            models.UniqueConstraint(fields=["parent", "name"], name="category_name_unique_in_parent"),
            # slug обязателен у категорий верхнего уровня
            models.CheckConstraint(
                condition=Q(parent__isnull=False) | Q(slug__isnull=False), name="top_category_has_slug"
            ),
        ]

    def __str__(self):
        return f"{self.parent.name} / {self.name}" if self.parent_id else self.name

    @property
    def effective_weight_kg(self):
        if self.typical_weight_kg is not None:
            return self.typical_weight_kg
        return self.parent.typical_weight_kg if self.parent_id else None


class Listing(models.Model):
    class Condition(models.TextChoices):
        NEW_WITH_TAG = "new-with-tag", "новое с биркой"
        EXCELLENT = "excellent", "отличное"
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
        COMPLETED = "completed", "завершено"
        REJECTED = "rejected", "отклонено"
        BLOCKED = "blocked", "заблокировано"
        ARCHIVED = "archived", "удалено владельцем"

    # Эти объявления видны всем; остальные — только владельцу и администратору
    PUBLIC_STATUSES = (Status.ACTIVE, Status.COMPLETED)
    # В этих статусах владелец больше не может менять объявление
    LOCKED_STATUSES = (Status.COMPLETED, Status.BLOCKED, Status.ARCHIVED)
    MAX_PHOTOS = 5

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listings", verbose_name="владелец"
    )
    title = models.CharField("название", max_length=200, blank=True)
    description = models.TextField("описание", blank=True)
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="listings",
        limit_choices_to={"parent__isnull": True},
        verbose_name="категория",
    )
    subcategory = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sub_listings",
        limit_choices_to={"parent__isnull": False},
        verbose_name="подкатегория",
    )
    size = models.CharField("размер", max_length=50, blank=True)
    condition = models.CharField("состояние", max_length=12, choices=Condition.choices, blank=True)
    city = models.CharField("город", max_length=100, blank=True)
    collection_point = models.ForeignKey(
        "points.Point",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="listings",
        verbose_name="пункт для передачи",
    )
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

    @property
    def eco_weight_kg(self):
        """Типовой вес вещи для экоэффекта: по подкатегории, иначе по категории."""
        for category in (self.subcategory, self.category):
            if category is not None and category.effective_weight_kg is not None:
                return category.effective_weight_kg
        return None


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


class Favorite(models.Model):
    """Лайк (избранное): участник отметил объявление сердечком."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favorites", verbose_name="участник"
    )
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="favorites", verbose_name="объявление")
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "избранное"
        verbose_name_plural = "избранное"
        constraints = [models.UniqueConstraint(fields=["user", "listing"], name="one_favorite_per_listing")]

    def __str__(self):
        return f"{self.user} → {self.listing}"
