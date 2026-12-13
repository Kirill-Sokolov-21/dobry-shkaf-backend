from django.contrib.gis.db import models as gis_models
from django.contrib.postgres.fields import ArrayField
from django.db import models


class Point(models.Model):
    """Пункт приёма и обмена вещей. Координаты хранятся в PostGIS (geography, WGS 84)."""

    class ExchangeFormat(models.TextChoices):
        FREE = "free", "бесплатно"
        POINTS = "points", "за баллы"
        BARTER = "barter", "обмен"
        CONTAINER = "container", "контейнер"
        CHARITY = "charity", "благотворительность"

    name = models.CharField("название", max_length=200)
    city = models.CharField("город", max_length=100, blank=True)
    address = models.CharField("адрес", max_length=300)
    description = models.TextField("описание", blank=True)
    phone = models.CharField("телефон", max_length=30, blank=True)
    email = models.EmailField("почта", blank=True)
    location = gis_models.PointField("координаты", geography=True, srid=4326)
    work_hours = models.CharField("часы работы (текстом)", max_length=200, blank=True)
    has_ramp = models.BooleanField("есть пандус", default=False)
    has_parking = models.BooleanField("есть парковка", default=False)
    exchange_formats = ArrayField(
        models.CharField(max_length=10, choices=ExchangeFormat.choices),
        verbose_name="форматы обмена",
        default=list,
        blank=True,
    )
    accepted_categories = models.ManyToManyField(
        "listings.Category",
        blank=True,
        related_name="points",
        limit_choices_to={"parent__isnull": True},
        verbose_name="принимаемые категории",
    )
    is_active = models.BooleanField("показывать на карте", default=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "пункт"
        verbose_name_plural = "пункты"
        # Права в пределах пункта (django-guardian), выдаются через roles.PointMembership
        permissions = [
            ("accept_intake", "Принимать вещи в пункте"),
            ("manage_team", "Управлять командой пункта"),
        ]

    def __str__(self):
        return self.name

    @property
    def latitude(self):
        return self.location.y

    @property
    def longitude(self):
        return self.location.x


class PointSchedule(models.Model):
    """Интервал работы пункта в день недели. Интервалов в день может быть несколько
    (например, перерыв на обед). Если closes < opens — пункт работает через полночь."""

    class Weekday(models.IntegerChoices):
        MON = 0, "Пн"
        TUE = 1, "Вт"
        WED = 2, "Ср"
        THU = 3, "Чт"
        FRI = 4, "Пт"
        SAT = 5, "Сб"
        SUN = 6, "Вс"

    point = models.ForeignKey(Point, on_delete=models.CASCADE, related_name="schedule")
    weekday = models.PositiveSmallIntegerField("день недели", choices=Weekday.choices)
    opens = models.TimeField("открывается")
    closes = models.TimeField("закрывается")

    class Meta:
        ordering = ["weekday", "opens"]
        verbose_name = "часы работы"
        verbose_name_plural = "часы работы"

    def __str__(self):
        return f"{self.get_weekday_display()} {self.opens:%H:%M}–{self.closes:%H:%M}"


class PointFavorite(models.Model):
    """Пункт в избранном у участника."""

    user = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="favorite_points", verbose_name="участник"
    )
    point = models.ForeignKey(Point, on_delete=models.CASCADE, related_name="favorites", verbose_name="пункт")
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "избранный пункт"
        verbose_name_plural = "избранные пункты"
        constraints = [models.UniqueConstraint(fields=["user", "point"], name="one_favorite_per_point")]

    def __str__(self):
        return f"{self.user} → {self.point}"
