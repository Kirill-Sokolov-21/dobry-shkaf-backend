"""Демо-данные для локальной разработки: пользователи всех ролей, пункты в Москве, объявления.

Команду можно запускать повторно — существующие записи не дублируются.
Только для локальной разработки: пароль у всех демо-пользователей одинаковый.
"""
from datetime import time

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point as GeoPoint
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.listings.models import Category, Listing
from apps.points.models import Point, PointSchedule
from apps.roles.models import PointMembership

DEMO_PASSWORD = "dobry-shkaf-demo"

USERS = [
    # phone, first_name, is_staff
    ("+79000000001", "Администратор", True),
    ("+79000000002", "Ольга (организатор)", False),
    ("+79000000003", "Виктор (волонтёр)", False),
    ("+79000000004", "Анна", False),
    ("+79000000005", "Борис", False),
]

POINTS = [
    ("Добрый Шкаф на Тверской", "Москва, Тверская ул., 12", 37.6086, 55.7616, "free", True, False),
    ("Добрый Шкаф у Курской", "Москва, ул. Земляной Вал, 33", 37.6590, 55.7568, "points", True, True),
    ("Контейнер в Сокольниках", "Москва, Сокольническая пл., 1", 37.6773, 55.7894, "container", False, True),
]


class Command(BaseCommand):
    help = "Создаёт демо-данные для локальной разработки"

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        users = {}
        for phone, name, is_staff in USERS:
            user, created = User.objects.get_or_create(
                phone=phone, defaults={"first_name": name, "is_staff": is_staff, "is_superuser": is_staff}
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            users[phone] = user

        categories = list(Category.objects.all())
        points = []
        for name, address, lng, lat, fmt, ramp, parking in POINTS:
            point, created = Point.objects.get_or_create(
                name=name,
                defaults={
                    "address": address,
                    "location": GeoPoint(lng, lat, srid=4326),
                    "exchange_format": fmt,
                    "has_ramp": ramp,
                    "has_parking": parking,
                    "work_hours": "Пн–Пт 10:00–19:00, Сб 11:00–16:00",
                },
            )
            if created:
                point.accepted_categories.set(categories)
                PointSchedule.objects.bulk_create(
                    [PointSchedule(point=point, weekday=d, opens=time(10), closes=time(19)) for d in range(5)]
                    + [PointSchedule(point=point, weekday=5, opens=time(11), closes=time(16))]
                )
            points.append(point)

        PointMembership.objects.get_or_create(
            user=users["+79000000002"], point=points[0], defaults={"role": PointMembership.Role.ORGANIZER}
        )
        PointMembership.objects.get_or_create(
            user=users["+79000000003"], point=points[0], defaults={"role": PointMembership.Role.VOLUNTEER}
        )

        anna = users["+79000000004"]
        kids_outerwear = Category.objects.get(name="Детская верхняя одежда")
        Listing.objects.get_or_create(
            owner=anna,
            title="Детская куртка, 98 см",
            defaults={
                "description": "Тёплая, на рост 98 см, носили один сезон",
                "category": kids_outerwear,
                "size": "98",
                "condition": Listing.Condition.GOOD,
                "deal_type": Listing.DealType.FREE,
                "status": Listing.Status.ACTIVE,
            },
        )
        Listing.objects.get_or_create(
            owner=anna,
            title="Джинсы, размер 44",
            defaults={
                "category": Category.objects.get(name="Джинсы, брюки"),
                "size": "44",
                "condition": Listing.Condition.USED,
                "deal_type": Listing.DealType.POINTS,
                "price_points": 30,
                "status": Listing.Status.PENDING,
            },
        )

        self.stdout.write(self.style.SUCCESS("Демо-данные готовы. Пароль у всех: " + DEMO_PASSWORD))
        for phone, name, _ in USERS:
            self.stdout.write(f"  {phone}  {name}  (ID {users[phone].pk})")
