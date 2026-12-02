"""График смен: создание, запись, отметки прихода и ухода."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.roles.models import PointMembership
from apps.shifts.models import Shift, ShiftSignup

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db

LIST = "/points/{pointId}/shifts"


@pytest.fixture
def point(make_point):
    return make_point("Пункт")


@pytest.fixture
def organizer(make_user, point, make_member):
    user = make_user("Ольга")
    make_member(user, point, PointMembership.Role.ORGANIZER)
    return user


@pytest.fixture
def volunteer(make_user, point, make_member):
    user = make_user("Виктор")
    make_member(user, point)
    return user


def make_shift(point, start_in=timedelta(days=1), length=timedelta(hours=4), capacity=2):
    starts = timezone.now() + start_in
    return Shift.objects.create(point=point, starts_at=starts, ends_at=starts + length, capacity=capacity)


def test_organizer_creates_shift(organizer, point):
    starts = timezone.now() + timedelta(days=1)
    response = client_for(organizer).post(
        f"/api/v1/points/{point.pk}/shifts",
        {"starts_at": starts.isoformat(), "ends_at": (starts + timedelta(hours=4)).isoformat(), "capacity": 3, "note": "Сортировка"},
        format="json",
    )
    assert response.status_code == 201
    body = assert_contract(response, LIST, "post")
    assert (body["capacity"], body["note"], body["volunteers"], body["signed_up"]) == (3, "Сортировка", [], False)


@pytest.mark.parametrize(
    ("start", "length"),
    [(timedelta(days=1), timedelta(hours=-1)), (timedelta(days=1), timedelta(hours=30)), (timedelta(days=-2), timedelta(hours=2))],
)
def test_create_validation(organizer, point, start, length):
    starts = timezone.now() + start
    response = client_for(organizer).post(
        f"/api/v1/points/{point.pk}/shifts",
        {"starts_at": starts.isoformat(), "ends_at": (starts + length).isoformat()},
        format="json",
    )
    assert response.status_code == 400


def test_volunteer_cannot_create_or_delete(volunteer, point):
    starts = timezone.now() + timedelta(days=1)
    response = client_for(volunteer).post(
        f"/api/v1/points/{point.pk}/shifts",
        {"starts_at": starts.isoformat(), "ends_at": (starts + timedelta(hours=2)).isoformat()},
        format="json",
    )
    assert response.status_code == 403
    shift = make_shift(point)
    assert client_for(volunteer).delete(f"/api/v1/shifts/{shift.pk}").status_code == 403


def test_schedule_visible_only_to_team(volunteer, point, anna):
    make_shift(point)
    make_shift(point, start_in=timedelta(days=30))  # за пределами двух недель
    response = client_for(volunteer).get(f"/api/v1/points/{point.pk}/shifts")
    assert len(assert_contract(response, LIST, "get")) == 1
    assert client_for(anna).get(f"/api/v1/points/{point.pk}/shifts").status_code == 403


def test_signup_and_capacity(volunteer, organizer, point, make_user, make_member):
    shift = make_shift(point, capacity=2)
    url = f"/api/v1/shifts/{shift.pk}/signup"

    response = client_for(volunteer).post(url)
    assert response.status_code == 201
    body = assert_contract(response, "/shifts/{shiftId}/signup", "post")
    assert body["signed_up"] is True
    assert body["volunteers"][0]["first_name"] == "Виктор"
    assert client_for(volunteer).post(url).status_code == 200  # повторно — без дубля

    assert client_for(organizer).post(url).status_code == 201
    third = make_user("Глеб")
    make_member(third, point)
    response = client_for(third).post(url)
    assert response.status_code == 409
    assert ShiftSignup.objects.filter(shift=shift).count() == 2


def test_outsider_cannot_signup(anna, point):
    shift = make_shift(point)
    assert client_for(anna).post(f"/api/v1/shifts/{shift.pk}/signup").status_code == 404


def test_cancel_signup_only_before_start(volunteer, point):
    future = make_shift(point)
    client_for(volunteer).post(f"/api/v1/shifts/{future.pk}/signup")
    assert client_for(volunteer).delete(f"/api/v1/shifts/{future.pk}/signup").status_code == 204
    assert client_for(volunteer).delete(f"/api/v1/shifts/{future.pk}/signup").status_code == 404

    running = make_shift(point, start_in=timedelta(minutes=-30))
    client_for(volunteer).post(f"/api/v1/shifts/{running.pk}/signup")
    assert client_for(volunteer).delete(f"/api/v1/shifts/{running.pk}/signup").status_code == 409


def test_check_in_and_out(volunteer, point):
    shift = make_shift(point, start_in=timedelta(minutes=20))  # до начала меньше 30 минут
    client = client_for(volunteer)
    client.post(f"/api/v1/shifts/{shift.pk}/signup")

    assert client.post(f"/api/v1/shifts/{shift.pk}/check-out").status_code == 409  # сначала приход
    response = client.post(f"/api/v1/shifts/{shift.pk}/check-in")
    assert response.status_code == 200
    body = assert_contract(response, "/shifts/{shiftId}/check-in", "post")
    assert body["volunteers"][0]["checked_in_at"] is not None

    response = client.post(f"/api/v1/shifts/{shift.pk}/check-out")
    body = assert_contract(response, "/shifts/{shiftId}/check-out", "post")
    assert body["volunteers"][0]["checked_out_at"] is not None


def test_check_in_too_early(volunteer, point):
    shift = make_shift(point, start_in=timedelta(hours=3))
    client_for(volunteer).post(f"/api/v1/shifts/{shift.pk}/signup")
    assert client_for(volunteer).post(f"/api/v1/shifts/{shift.pk}/check-in").status_code == 409


def test_my_shifts(volunteer, point, make_point, make_member):
    mine = make_shift(point)
    make_shift(point)  # не записан
    client_for(volunteer).post(f"/api/v1/shifts/{mine.pk}/signup")
    response = client_for(volunteer).get("/api/v1/me/shifts")
    body = assert_contract(response, "/me/shifts", "get")
    assert [shift["id"] for shift in body] == [mine.pk]
    assert body[0]["point_name"] == "Пункт"


def test_organizer_deletes_shift(organizer, point):
    shift = make_shift(point)
    assert client_for(organizer).delete(f"/api/v1/shifts/{shift.pk}").status_code == 204
    assert not Shift.objects.exists()
