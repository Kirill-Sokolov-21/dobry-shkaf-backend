import re

import pytest
from django.core import mail

from apps.accounts.models import User
from apps.points.models import Point
from apps.roles.models import PointMembership

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db

REGISTER = {
    "phone": "+79001234567",
    "password": "Strong-pass-123",
    "first_name": "Анна",
    "agree_personal_data": True,
}


def test_register_creates_participant_and_logs_in(guest):
    response = guest.post("/api/v1/auth/register", REGISTER, format="json")

    assert response.status_code == 201
    body = assert_contract(response, "/auth/register", "post")
    assert body["user"]["role"] == "user"
    assert body["user"]["points_balance"] == 0
    user = User.objects.get(phone=REGISTER["phone"])
    assert user.personal_data_agreed_at is not None
    # Токен из ответа сразу работает
    me = client_for().get("/api/v1/me", HTTP_AUTHORIZATION=f"Bearer {body['token']}")
    assert me.status_code == 200


def test_register_duplicate_phone_is_conflict(guest, make_user):
    make_user(phone=REGISTER["phone"])
    response = guest.post("/api/v1/auth/register", REGISTER, format="json")
    assert response.status_code == 409
    assert_contract(response, "/auth/register", "post")


@pytest.mark.parametrize(
    "change",
    [
        {"agree_personal_data": False},
        {"phone": "89001234567"},
        {"phone": "+7900123456"},
        {"password": "12345678"},  # только цифры — не пропускает валидатор паролей
        {"password": "short"},
        {"first_name": ""},
    ],
)
def test_register_validation(guest, change):
    response = guest.post("/api/v1/auth/register", {**REGISTER, **change}, format="json")
    assert response.status_code == 400
    assert_contract(response, "/auth/register", "post")
    assert not User.objects.exists()


def test_login(guest, make_user):
    make_user(phone="+79001112233")
    response = guest.post("/api/v1/auth/login", {"phone": "+79001112233", "password": "Strong-pass-123"}, format="json")
    assert response.status_code == 200
    assert_contract(response, "/auth/login", "post")


@pytest.mark.parametrize("password", ["wrong-password", ""])
def test_login_wrong_password(guest, make_user, password):
    make_user(phone="+79001112233")
    response = guest.post("/api/v1/auth/login", {"phone": "+79001112233", "password": password}, format="json")
    assert response.status_code in (400, 401)
    assert_contract(response, "/auth/login", "post")


def test_login_inactive_user_is_rejected(guest, make_user):
    make_user(phone="+79001112233", is_active=False)
    response = guest.post("/api/v1/auth/login", {"phone": "+79001112233", "password": "Strong-pass-123"}, format="json")
    assert response.status_code == 401


def test_me_requires_token(guest):
    response = guest.get("/api/v1/me")
    assert response.status_code == 401
    assert_contract(response, "/me", "get")
    assert response.json()["message"]


def test_me_with_wrong_token(guest):
    response = guest.get("/api/v1/me", HTTP_AUTHORIZATION="Bearer nope")
    assert response.status_code == 401


def test_me(anna):
    response = client_for(anna).get("/api/v1/me")
    assert response.status_code == 200
    body = assert_contract(response, "/me", "get")
    assert body["id"] == anna.pk
    assert body["email"] is None
    assert body["email_confirmed"] is False


@pytest.mark.parametrize(
    ("memberships", "is_staff", "expected"),
    [
        ([], False, "user"),
        (["volunteer"], False, "volunteer"),
        (["volunteer", "organizer"], False, "organizer"),
        (["volunteer"], True, "admin"),
    ],
)
def test_me_role(make_user, make_point, memberships, is_staff, expected):
    user = make_user(is_staff=is_staff)
    for i, role in enumerate(memberships):
        PointMembership.objects.create(user=user, point=make_point(name=f"Пункт {i}"), role=role)
    assert client_for(user).get("/api/v1/me").json()["role"] == expected


def test_put_email_sends_link_and_link_confirms(anna):
    client = client_for(anna)
    response = client.put("/api/v1/me/email", {"email": "Anna@Example.com"}, format="json")

    assert response.status_code == 200
    body = assert_contract(response, "/me/email", "put")
    assert body["email"] == "anna@example.com"
    assert body["email_confirmed"] is False
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["anna@example.com"]

    link = re.search(r"http://testserver(\S+)", mail.outbox[0].body).group(1)
    confirmed = client_for().get(link)
    assert confirmed.status_code == 200
    assert client.get("/api/v1/me").json()["email_confirmed"] is True


def test_email_link_stops_working_after_email_change(anna):
    client = client_for(anna)
    client.put("/api/v1/me/email", {"email": "old@example.com"}, format="json")
    old_link = re.search(r"http://testserver(\S+)", mail.outbox[0].body).group(1)
    client.put("/api/v1/me/email", {"email": "new@example.com"}, format="json")

    assert client_for().get(old_link).status_code == 400
    anna.refresh_from_db()
    assert anna.email == "new@example.com" and not anna.email_confirmed


def test_email_confirm_with_garbage_token():
    response = client_for().get("/api/v1/auth/email/confirm", {"token": "garbage"})
    assert response.status_code == 400
    assert response.json()["message"]


def test_put_email_taken_by_other_user(anna, make_user):
    make_user(email="taken@example.com")
    response = client_for(anna).put("/api/v1/me/email", {"email": "TAKEN@example.com"}, format="json")
    assert response.status_code == 409
    assert_contract(response, "/me/email", "put")


def test_put_email_invalid(anna):
    response = client_for(anna).put("/api/v1/me/email", {"email": "not-an-email"}, format="json")
    assert response.status_code == 400


def test_point_model_has_object_permissions():
    codenames = {codename for codename, _ in Point._meta.permissions}
    assert codenames == {"accept_intake", "manage_team"}
