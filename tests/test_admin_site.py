"""Админка на сайте: пользователи и права, управление пунктами."""
import pytest

from apps.points.models import Point
from apps.roles.models import PointMembership

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db

NEW_POINT = {
    "name": "Новый пункт",
    "city": "Екатеринбург",
    "address": "ул. Мира, 1",
    "latitude": 56.84,
    "longitude": 60.65,
    "work_hours": "Пн–Пт 10:00–18:00",
    "exchange_formats": ["free", "points"],
    "categories": ["shoes", "books"],
}


# --- Пользователи ---------------------------------------------------------


def test_admin_lists_and_searches_users(admin_user, anna, boris, make_point, make_member):
    make_member(anna, make_point("Пункт"), PointMembership.Role.VOLUNTEER)
    client = client_for(admin_user)

    response = client.get("/api/v1/admin/users")
    body = assert_contract(response, "/admin/users", "get")
    assert {u["id"] for u in body} == {admin_user.pk, anna.pk, boris.pk}

    found = client.get("/api/v1/admin/users", {"q": "анн"}).json()
    assert [u["first_name"] for u in found] == ["Анна"]
    assert found[0]["role"] == "volunteer"
    assert found[0]["memberships"][0]["point_name"] == "Пункт"
    assert [u["id"] for u in client.get("/api/v1/admin/users", {"q": str(boris.pk)}).json()] == [boris.pk]


def test_only_admin_sees_users(anna, guest):
    assert client_for(anna).get("/api/v1/admin/users").status_code == 403
    assert guest.get("/api/v1/admin/users").status_code == 401


def test_grant_and_revoke_admin(admin_user, anna):
    client = client_for(admin_user)
    response = client.patch(f"/api/v1/admin/users/{anna.pk}", {"is_admin": True}, format="json")
    body = assert_contract(response, "/admin/users/{userId}", "patch")
    assert body["is_admin"] is True and body["role"] == "admin"
    assert client_for(anna).get("/api/v1/me").json()["role"] == "admin"

    response = client.patch(f"/api/v1/admin/users/{anna.pk}", {"is_admin": False}, format="json")
    assert response.json()["is_admin"] is False


def test_admin_cannot_revoke_self(admin_user):
    response = client_for(admin_user).patch(
        f"/api/v1/admin/users/{admin_user.pk}", {"is_admin": False}, format="json"
    )
    assert response.status_code == 400


def test_non_admin_cannot_grant(anna, boris):
    response = client_for(anna).patch(f"/api/v1/admin/users/{boris.pk}", {"is_admin": True}, format="json")
    assert response.status_code == 403


# --- Пункты ---------------------------------------------------------------


def test_admin_creates_point(admin_user, guest):
    response = client_for(admin_user).post("/api/v1/points", NEW_POINT, format="json")
    assert response.status_code == 201
    body = assert_contract(response, "/points", "post")
    assert body["name"] == "Новый пункт"
    assert body["latitude"] == pytest.approx(56.84)
    assert sorted(body["categories"]) == ["books", "shoes"]
    assert body["exchange_formats"] == ["free", "points"]
    assert [p["id"] for p in guest.get("/api/v1/points").json()] == [body["id"]]


@pytest.mark.parametrize(
    "change",
    [{"latitude": None}, {"latitude": 100}, {"categories": ["nope"]}, {"exchange_formats": ["sell"]}, {"name": ""}],
)
def test_create_point_validation(admin_user, change):
    payload = {key: value for key, value in {**NEW_POINT, **change}.items() if value is not None}
    response = client_for(admin_user).post("/api/v1/points", payload, format="json")
    assert response.status_code == 400


def test_only_admin_creates_points(anna):
    response = client_for(anna).post("/api/v1/points", NEW_POINT, format="json")
    assert response.status_code == 403
    assert_contract(response, "/points", "post")


def test_organizer_edits_own_point_only(make_user, make_point, make_member):
    own, other = make_point("Свой"), make_point("Чужой")
    organizer = make_user("Ольга")
    make_member(organizer, own, PointMembership.Role.ORGANIZER)
    client = client_for(organizer)

    response = client.patch(f"/api/v1/points/{own.pk}", {"phone": "+7 900 000-00-00", "has_ramp": True}, format="json")
    body = assert_contract(response, "/points/{pointId}", "patch")
    assert (body["phone"], body["has_ramp"]) == ("+7 900 000-00-00", True)
    assert client.patch(f"/api/v1/points/{other.pk}", {"phone": "1"}, format="json").status_code == 403


def test_volunteer_cannot_edit_point(make_user, make_point, make_member):
    point = make_point("Пункт")
    volunteer = make_user("Виктор")
    make_member(volunteer, point)
    assert client_for(volunteer).patch(f"/api/v1/points/{point.pk}", {"phone": "1"}, format="json").status_code == 403


def test_move_point_requires_both_coordinates(admin_user, make_point):
    point = make_point("Пункт")
    client = client_for(admin_user)
    assert client.patch(f"/api/v1/points/{point.pk}", {"latitude": 56.9}, format="json").status_code == 400
    body = client.patch(f"/api/v1/points/{point.pk}", {"latitude": 56.9, "longitude": 60.7}, format="json").json()
    assert (body["latitude"], body["longitude"]) == (pytest.approx(56.9), pytest.approx(60.7))


def test_admin_removes_point(admin_user, anna, make_point, guest):
    point = make_point("Пункт")
    assert client_for(anna).delete(f"/api/v1/points/{point.pk}").status_code == 403
    assert client_for(admin_user).delete(f"/api/v1/points/{point.pk}").status_code == 204
    assert not Point.objects.get(pk=point.pk).is_active
    assert guest.get("/api/v1/points").json() == []
    assert client_for(admin_user).delete(f"/api/v1/points/{point.pk}").status_code == 404
