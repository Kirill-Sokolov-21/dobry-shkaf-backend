from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest

from apps.listings.models import Category
from apps.points.models import Point, PointSchedule
from apps.points.services import is_open

from .contract import assert_contract

pytestmark = pytest.mark.django_db

MSK = ZoneInfo("Europe/Moscow")


@pytest.fixture
def three_points(make_point):
    near = make_point("Рядом", 37.6200, 55.7560)  # ~0,2 км от центра
    middle = make_point("Средне", 37.6500, 55.7700, exchange_format=Point.ExchangeFormat.POINTS)  # ~2,6 км
    far = make_point("Далеко", 37.9000, 55.9000)  # ~23 км
    return near, middle, far


def test_list_points(guest, three_points):
    response = guest.get("/api/v1/points")
    assert response.status_code == 200
    body = assert_contract(response, "/points", "get")
    assert [p["name"] for p in body] == ["Рядом", "Средне", "Далеко"]
    assert "distance_km" not in body[0]


def test_points_near_me_filters_by_radius_and_sorts_by_distance(guest, three_points):
    response = guest.get("/api/v1/points", {"lat": 55.7558, "lng": 37.6173, "radius_km": 5})
    body = assert_contract(response, "/points", "get")
    assert [p["name"] for p in body] == ["Рядом", "Средне"]
    assert body[0]["distance_km"] < 0.5
    assert 2 < body[1]["distance_km"] < 3.5


def test_points_sorted_by_distance_without_radius(guest, three_points):
    body = guest.get("/api/v1/points", {"lat": 55.9, "lng": 37.9}).json()
    assert [p["name"] for p in body] == ["Далеко", "Средне", "Рядом"]


def test_points_filter_exchange_format(guest, three_points):
    body = guest.get("/api/v1/points", {"exchange_format": "points"}).json()
    assert [p["name"] for p in body] == ["Средне"]


def test_points_filter_category(guest, three_points):
    near, middle, _ = three_points
    jeans = Category.objects.get(name="Джинсы, брюки")
    middle.accepted_categories.add(jeans)
    body = guest.get("/api/v1/points", {"category_id": jeans.pk}).json()
    assert [p["id"] for p in body] == [middle.pk]


@pytest.mark.parametrize(
    "params",
    [
        {"lat": 55.75},
        {"radius_km": 5},
        {"lat": 100, "lng": 37},
        {"exchange_format": "unknown"},
        {"lat": "abc", "lng": 37},
    ],
)
def test_points_bad_query(guest, params):
    response = guest.get("/api/v1/points", params)
    assert response.status_code == 400
    assert_contract(response, "/points", "get")


def test_points_open_now(guest, make_point):
    always = make_point("Круглосуточно")
    for day in range(7):
        PointSchedule.objects.create(point=always, weekday=day, opens=time(0), closes=time(0))
    make_point("Без расписания")

    body = guest.get("/api/v1/points", {"open_now": "true"}).json()
    assert [p["name"] for p in body] == ["Круглосуточно"]
    assert body[0]["is_open_now"] is True


def test_inactive_point_is_hidden(guest, make_point):
    hidden = make_point("Скрытый", is_active=False)
    assert guest.get("/api/v1/points").json() == []
    assert guest.get(f"/api/v1/points/{hidden.pk}").status_code == 404


def test_point_detail(guest, make_point):
    point = make_point("Пункт", has_ramp=True, work_hours="Пн–Пт 10:00–19:00")
    response = guest.get(f"/api/v1/points/{point.pk}")
    body = assert_contract(response, "/points/{pointId}", "get")
    assert body["has_ramp"] is True
    assert body["latitude"] == pytest.approx(55.7558)
    assert body["longitude"] == pytest.approx(37.6173)


def test_point_detail_not_found(guest):
    response = guest.get("/api/v1/points/999999")
    assert response.status_code == 404
    assert_contract(response, "/points/{pointId}", "get")


class _Interval:
    def __init__(self, weekday, opens, closes):
        self.weekday, self.opens, self.closes = weekday, opens, closes


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (datetime(2026, 11, 23, 9, 59, tzinfo=MSK), False),  # понедельник, ещё закрыто
        (datetime(2026, 11, 23, 10, 0, tzinfo=MSK), True),
        (datetime(2026, 11, 23, 18, 59, tzinfo=MSK), True),
        (datetime(2026, 11, 23, 19, 0, tzinfo=MSK), False),
        (datetime(2026, 11, 22, 12, 0, tzinfo=MSK), False),  # воскресенье
        (datetime(2026, 11, 27, 23, 0, tzinfo=MSK), True),  # пятница, ночная смена
        (datetime(2026, 11, 28, 1, 30, tzinfo=MSK), True),  # суббота, хвост пятничной смены
        (datetime(2026, 11, 28, 2, 0, tzinfo=MSK), False),
    ],
)
def test_is_open(moment, expected):
    schedule = [_Interval(0, time(10), time(19)), _Interval(4, time(20), time(2))]
    assert is_open(schedule, moment) is expected
