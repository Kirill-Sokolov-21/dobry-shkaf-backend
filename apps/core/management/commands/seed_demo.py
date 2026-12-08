"""Демо-данные для разработки и показа: пользователи всех ролей, пункты и объявления.

Пункты и объявления взяты из моковых данных фронтенда (db.json). Команду можно
запускать повторно — существующие записи не дублируются. Пароль у всех
демо-пользователей одинаковый, поэтому на публичном сервере после показа
смените пароли или удалите этих пользователей.
"""
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point as GeoPoint
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.listings.models import Category, Listing
from apps.points.models import Point, PointSchedule
from apps.roles.models import PointMembership, RoleRequest
from apps.shifts.models import Shift, ShiftSignup

DEMO_PASSWORD = "dobry-shkaf-demo"

USERS = [
    # phone, first_name, city, is_staff
    ("+79000000001", "Администратор", "Екатеринбург", True),
    ("+79000000002", "Ольга", "Екатеринбург", False),
    ("+79000000003", "Виктор", "Екатеринбург", False),
    ("+79000000004", "Анна", "Екатеринбург", False),
    ("+79000000005", "Борис", "Москва", False),
]

# name, address, description, lng, lat, categories, formats, work_hours, phone, (weekdays, opens, closes)
POINTS = [
    (
        "Добрый пункт", "ул. Ленина, 10", "Принимаем взрослую одежду и обувь", 60.6057, 56.8389,
        ["adult-clothes", "shoes"], ["free", "points"], "Пн–Пт: 09:00–18:00", "+7 900 000-00-01",
        (range(5), time(9), time(18)),
    ),
    (
        "Вторая жизнь", "ул. Малышева, 25", "Принимаем детскую одежду и игрушки", 60.6120, 56.8395,
        ["children-clothes", "toys"], ["free", "barter"], "Ежедневно: 10:00–20:00", "+7 900 000-00-02",
        (range(7), time(10), time(20)),
    ),
    (
        "Экодом", "ул. Восточная, 15", "Принимаем взрослую одежду", 60.6250, 56.8320,
        ["adult-clothes"], ["free", "points", "barter"], "Пн–Сб: 09:00–19:00", "+7 900 000-00-03",
        (range(6), time(9), time(19)),
    ),
]

# owner phone, title, description, category slug, subcategory, size, condition, city, deal, price
LISTINGS = [
    ("+79000000004", "Комбинезон для мальчика",
     "Отдам комбинезон на мальчика 3–4 лет, в комплекте бирка и чек о покупке.",
     "children-clothes", "Детская одежда (2-6 лет)", "98", "new-with-tag", "Екатеринбург", "free", None),
    ("+79000000004", "Розовое платье", "Отдам свободное розовое платье с длинной юбкой.",
     "adult-clothes", "Платья", "44", "good", "Екатеринбург", "free", None),
    ("+79000000005", "Костюм единорога для девочки",
     "Обменяю фиолетовый костюм единорога с хвостом для девочки 6–7 лет на костюм медведя для мальчика 5 лет.",
     "children-clothes", "Детская одежда (6-12 лет)", "116", "used", "Москва", "barter", None),
    ("+79000000005", "Брюки", "Мужские классические брюки чёрного цвета для официальных мероприятий.",
     "adult-clothes", "Штаны, брюки", "M (48–50)", "good", "Москва", "points", 100),
    ("+79000000004", "Бутсы", "Отдам шипованные бутсы для игры в большой футбол.",
     "shoes", "Спортивная обувь", "41", "excellent", "Екатеринбург", "free", None),
    ("+79000000005", "Плюшевый медведь", "Отдам плюшевого мишку коричневого цвета с бантиком.",
     "toys", "Крупногабаритные товары", "", "good", "Москва", "free", None),
    ("+79000000004", "Капитанская дочка",
     "Обменяю книгу А. С. Пушкина «Капитанская дочка» на «Мастера и Маргариту» М. А. Булгакова.",
     "books", None, "", "excellent", "Екатеринбург", "barter", None),
    ("+79000000005", "Конструктор LEGO", "Большой конструктор, все детали на месте, есть инструкция.",
     "toys", "Конструкторы, куклы и машинки", "", "excellent", "Москва", "points", 50),
]


class Command(BaseCommand):
    help = "Создаёт демо-данные: пользователей, пункты и объявления"

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        users = {}
        for phone, name, city, is_staff in USERS:
            user, created = User.objects.get_or_create(
                phone=phone,
                defaults={"first_name": name, "city": city, "is_staff": is_staff, "is_superuser": is_staff},
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            users[phone] = user

        tops = {c.slug: c for c in Category.objects.filter(parent__isnull=True)}
        subs = {(c.parent.slug, c.name): c for c in Category.objects.filter(parent__isnull=False).select_related("parent")}

        points = []
        for name, address, description, lng, lat, cats, formats, hours, phone, schedule in POINTS:
            point, created = Point.objects.get_or_create(
                name=name,
                defaults={
                    "city": "Екатеринбург",
                    "address": address,
                    "description": description,
                    "phone": phone,
                    "location": GeoPoint(lng, lat, srid=4326),
                    "exchange_formats": formats,
                    "work_hours": hours,
                    "has_ramp": True,
                },
            )
            if created:
                point.accepted_categories.set([tops[slug] for slug in cats])
                days, opens, closes = schedule
                PointSchedule.objects.bulk_create(
                    PointSchedule(point=point, weekday=day, opens=opens, closes=closes) for day in days
                )
            points.append(point)

        PointMembership.objects.get_or_create(
            user=users["+79000000002"], point=points[0], defaults={"role": PointMembership.Role.ORGANIZER}
        )
        PointMembership.objects.get_or_create(
            user=users["+79000000003"], point=points[0], defaults={"role": PointMembership.Role.VOLUNTEER}
        )
        # Пример заявки на роль: Анна хочет стать волонтёром во втором пункте
        if len(points) > 1:
            RoleRequest.objects.get_or_create(
                user=users["+79000000004"],
                point=points[1],
                status=RoleRequest.Status.PENDING,
                defaults={"role": PointMembership.Role.VOLUNTEER, "message": "Свободна по выходным, хочу помогать"},
            )

        # Смены в «Добром пункте» на неделю вперёд: утро и вечер по будням
        today = timezone.localdate()
        tz = timezone.get_current_timezone()
        if not Shift.objects.filter(point=points[0], starts_at__date__gte=today).exists():
            for offset in range(1, 8):
                day = today + timedelta(days=offset)
                if day.weekday() >= 5:
                    continue
                for start, end in ((time(10), time(14)), (time(14), time(18))):
                    shift = Shift.objects.create(
                        point=points[0],
                        starts_at=datetime.combine(day, start, tz),
                        ends_at=datetime.combine(day, end, tz),
                        capacity=2,
                        note="Приём и сортировка вещей",
                        created_by=users["+79000000002"],
                    )
                    if start == time(10):
                        ShiftSignup.objects.create(shift=shift, user=users["+79000000003"])

        for owner, title, description, slug, sub, size, condition, city, deal, price in LISTINGS:
            Listing.objects.get_or_create(
                owner=users[owner],
                title=title,
                defaults={
                    "description": description,
                    "category": tops[slug],
                    "subcategory": subs.get((slug, sub)),
                    "size": size,
                    "condition": condition,
                    "city": city,
                    "deal_type": deal,
                    "price_points": price,
                    "status": Listing.Status.ACTIVE,
                },
            )

        self.stdout.write(self.style.SUCCESS("Демо-данные готовы. Пароль у всех: " + DEMO_PASSWORD))
        for phone, name, _, _ in USERS:
            self.stdout.write(f"  {phone}  {name}  (ID {users[phone].pk})")
