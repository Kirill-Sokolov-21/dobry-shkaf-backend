from unittest import mock

import pytest

from apps.accounts.models import User
from apps.bonus.services import get_balance
from apps.notifications.models import Notification
from apps.roles.models import PointMembership, RoleRequest

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db


# --- Избранное ----------------------------------------------------------------


def test_like_is_saved_and_listed(make_listing, anna, boris):
    listing = make_listing(anna)
    path = f"/api/v1/listings/{listing.pk}/favorite"

    response = client_for(boris).put(path)
    body = assert_contract(response, "/listings/{listingId}/favorite", "put")
    assert body == {"listing_id": listing.pk, "is_favorite": True, "likes": 1}
    assert client_for(boris).put(path).json()["likes"] == 1  # повторный лайк ничего не меняет

    favorites = client_for(boris).get("/api/v1/me/favorites")
    assert [item["id"] for item in assert_contract(favorites, "/me/favorites", "get")] == [listing.pk]
    assert client_for(anna).get("/api/v1/me/favorites").json() == []

    response = client_for(boris).delete(path)
    assert assert_contract(response, "/listings/{listingId}/favorite", "delete")["is_favorite"] is False
    assert client_for(boris).get("/api/v1/me/favorites").json() == []


def test_like_needs_login_and_visible_listing(make_listing, anna, boris, guest):
    listing = make_listing(anna, status="pending")
    assert guest.put(f"/api/v1/listings/{listing.pk}/favorite").status_code == 401
    assert client_for(boris).put(f"/api/v1/listings/{listing.pk}/favorite").status_code == 404


# --- Баллы от администратора -------------------------------------------------


def test_admin_grants_and_takes_points(admin_user, anna):
    path = f"/api/v1/admin/users/{anna.pk}/points"
    response = client_for(admin_user).post(path, {"amount": 150, "comment": "За помощь на акции"}, format="json")
    body = assert_contract(response, "/admin/users/{userId}/points", "post")
    assert body["balance"] == 150
    assert body["history"][0]["reason"] == "admin"
    assert Notification.objects.get(user=anna, kind="points").text.endswith("За помощь на акции")

    assert client_for(admin_user).post(path, {"amount": -200}, format="json").status_code == 409
    assert client_for(admin_user).post(path, {"amount": -50}, format="json").json()["balance"] == 100
    assert get_balance(anna) == 100

    me = client_for(anna).get("/api/v1/me/points")
    assert_contract(me, "/me/points", "get")


def test_only_admin_grants_points(anna, boris):
    assert client_for(anna).post(f"/api/v1/admin/users/{boris.pk}/points", {"amount": 10}, format="json").status_code == 403


def test_admin_users_show_balance(admin_user, anna, give_points):
    give_points(anna, 30)
    response = client_for(admin_user).get("/api/v1/admin/users", {"q": "Анна"})
    users = assert_contract(response, "/admin/users", "get")
    assert users[0]["points_balance"] == 30


# --- Заявки на роль -----------------------------------------------------------


def test_role_request_approved(make_point, anna, admin_user):
    point = make_point("Пункт на Ленина")
    response = client_for(anna).post(
        "/api/v1/me/role-requests", {"point_id": point.pk, "role": "volunteer", "message": "Свободна по выходным"}, format="json"
    )
    assert response.status_code == 201
    created = assert_contract(response, "/me/role-requests", "post")
    assert created["status"] == "pending"

    again = client_for(anna).post("/api/v1/me/role-requests", {"point_id": point.pk, "role": "volunteer"}, format="json")
    assert again.status_code == 409

    assert client_for(anna).get("/api/v1/admin/role-requests").status_code == 403
    queue = client_for(admin_user).get("/api/v1/admin/role-requests")
    assert [r["id"] for r in assert_contract(queue, "/admin/role-requests", "get")] == [created["id"]]

    decision = client_for(admin_user).post(
        f"/api/v1/admin/role-requests/{created['id']}/decision", {"decision": "approve"}, format="json"
    )
    body = assert_contract(decision, "/admin/role-requests/{requestId}/decision", "post")
    assert body["status"] == "approved"
    assert PointMembership.objects.get(user=anna, point=point).role == "volunteer"
    assert anna.has_perm("points.accept_intake", point)
    assert Notification.objects.filter(user=anna, kind="role").exists()

    mine = client_for(anna).get("/api/v1/me/role-requests")
    assert assert_contract(mine, "/me/role-requests", "get")[0]["status"] == "approved"

    repeat = client_for(admin_user).post(
        f"/api/v1/admin/role-requests/{created['id']}/decision", {"decision": "reject"}, format="json"
    )
    assert repeat.status_code == 409


def test_role_request_rejected(make_point, anna, admin_user):
    point = make_point()
    created = client_for(anna).post(
        "/api/v1/me/role-requests", {"point_id": point.pk, "role": "organizer"}, format="json"
    ).json()
    client_for(admin_user).post(
        f"/api/v1/admin/role-requests/{created['id']}/decision",
        {"decision": "reject", "comment": "Нужен опыт волонтёром"},
        format="json",
    )
    assert RoleRequest.objects.get().status == "rejected"
    assert not PointMembership.objects.filter(user=anna).exists()
    # после отказа можно подать новую заявку
    again = client_for(anna).post("/api/v1/me/role-requests", {"point_id": point.pk, "role": "volunteer"}, format="json")
    assert again.status_code == 201


def test_member_cannot_request_same_role(make_point, make_member, anna):
    point = make_point()
    make_member(anna, point, PointMembership.Role.VOLUNTEER)
    response = client_for(anna).post("/api/v1/me/role-requests", {"point_id": point.pk, "role": "volunteer"}, format="json")
    assert response.status_code == 409


# --- Вход через VK ID ---------------------------------------------------------

VK_USER = {"user_id": "123456", "first_name": "Ольга", "last_name": "Иванова", "avatar": "https://vk.com/a.jpg", "email": "olga@vk.com"}


@pytest.fixture
def vk_configured(settings):
    settings.VK_APP_ID = "54000000"


def test_vk_login_creates_and_reuses_user(guest, vk_configured):
    with mock.patch("apps.accounts.vk.fetch_vk_user", return_value=VK_USER) as fetch:
        response = guest.post("/api/v1/auth/vk", {"access_token": "vk-token"}, format="json")
        assert response.status_code == 200
        body = assert_contract(response, "/auth/vk", "post")
        fetch.assert_called_once_with("vk-token")
    assert body["user"]["vk_id"] == "123456"
    assert body["user"]["phone"] is None
    assert body["user"]["first_name"] == "Ольга"
    user = User.objects.get(vk_id="123456")
    assert not user.has_usable_password()

    with mock.patch("apps.accounts.vk.fetch_vk_user", return_value=VK_USER):
        again = guest.post("/api/v1/auth/vk", {"access_token": "other"}, format="json").json()
    assert again["user"]["id"] == user.pk
    assert User.objects.filter(vk_id="123456").count() == 1

    me = client_for(user).get("/api/v1/me")
    assert_contract(me, "/me", "get")


def test_vk_login_rejects_bad_token(guest, vk_configured):
    error = mock.MagicMock()
    error.__enter__.return_value.read.return_value = b'{"error": "invalid_token"}'
    with mock.patch("urllib.request.urlopen", return_value=error):
        response = guest.post("/api/v1/auth/vk", {"access_token": "bad"}, format="json")
    assert response.status_code == 401
    assert not User.objects.filter(vk_id__isnull=False).exists()


def test_vk_login_not_configured(guest, settings):
    settings.VK_APP_ID = ""
    assert guest.post("/api/v1/auth/vk", {"access_token": "x"}, format="json").status_code == 503
