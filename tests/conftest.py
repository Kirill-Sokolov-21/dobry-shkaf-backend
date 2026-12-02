import itertools

import pytest
from django.contrib.gis.geos import Point as GeoPoint
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.bonus.models import PointsEntry
from apps.listings.models import Category, Listing
from apps.points.models import Point
from apps.roles.models import PointMembership

_phones = itertools.count(1)

# Центр Москвы (Красная площадь)
MOSCOW = (37.6173, 55.7558)


@pytest.fixture(autouse=True)
def _isolated_infrastructure(settings):
    """Тесты не зависят от Redis: кэш и слой каналов — в памяти процесса."""
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    from django.core.cache import cache

    cache.clear()


def client_for(user=None) -> APIClient:
    client = APIClient()
    if user is not None:
        token, _ = Token.objects.get_or_create(user=user)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.key}")
    return client


@pytest.fixture
def guest():
    return APIClient()


@pytest.fixture
def make_user(db):
    def factory(first_name="Участник", **extra):
        phone = extra.pop("phone", f"+7999{next(_phones):07d}")
        return User.objects.create_user(phone=phone, password="Strong-pass-123", first_name=first_name, **extra)

    return factory


@pytest.fixture
def anna(make_user):
    return make_user("Анна")


@pytest.fixture
def boris(make_user):
    return make_user("Борис")


@pytest.fixture
def admin_user(make_user):
    return make_user("Админ", is_staff=True)


def category(slug):
    return Category.objects.get(slug=slug, parent__isnull=True)


def subcategory(slug, name):
    return Category.objects.get(parent__slug=slug, name=name)


@pytest.fixture
def kids_clothes(db):
    """Категория «Детская одежда» из миграции: типовой вес 0,3 кг."""
    return category("children-clothes")


@pytest.fixture
def make_listing(kids_clothes):
    def factory(owner, **extra):
        extra.setdefault("title", "Детская куртка, 98 см")
        extra.setdefault("category", kids_clothes)
        extra.setdefault("city", "Екатеринбург")
        extra.setdefault("deal_type", Listing.DealType.FREE)
        extra.setdefault("status", Listing.Status.ACTIVE)
        return Listing.objects.create(owner=owner, **extra)

    return factory


@pytest.fixture
def make_point(db):
    def factory(name="Пункт", lng=MOSCOW[0], lat=MOSCOW[1], **extra):
        extra.setdefault("address", "Москва")
        return Point.objects.create(name=name, location=GeoPoint(lng, lat, srid=4326), **extra)

    return factory


@pytest.fixture
def make_member():
    def factory(user, point, role=PointMembership.Role.VOLUNTEER):
        return PointMembership.objects.create(user=user, point=point, role=role)

    return factory


@pytest.fixture
def give_points():
    counter = itertools.count(1)

    def factory(user, amount):
        return PointsEntry.objects.create(
            user=user, amount=amount, reason=PointsEntry.Reason.INTAKE, event_key=f"test:{next(counter)}"
        )

    return factory
