"""Выдача ролей: команда пункта и поиск участника по ID."""
import pytest

from apps.roles.models import PointMembership

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db

TEAM = "/points/{pointId}/team"
MEMBER = "/points/{pointId}/team/{userId}"


@pytest.fixture
def point(make_point):
    return make_point("Пункт")


@pytest.fixture
def organizer(make_user, point, make_member):
    user = make_user("Ольга")
    make_member(user, point, PointMembership.Role.ORGANIZER)
    return user


def add(user, point, user_id, role="volunteer"):
    return client_for(user).post(f"/api/v1/points/{point.pk}/team", {"user_id": user_id, "role": role}, format="json")


def test_organizer_adds_volunteer_who_gets_intake_rights(organizer, point, anna, boris):
    response = add(organizer, point, anna.pk)
    assert response.status_code == 201
    body = assert_contract(response, TEAM, "post")
    assert body == {"user_id": anna.pk, "first_name": "Анна", "role": "volunteer"}
    assert anna.has_perm("points.accept_intake", point)

    me = client_for(anna).get("/api/v1/me").json()
    assert me["role"] == "volunteer"
    assert me["memberships"] == [{"point_id": point.pk, "point_name": "Пункт", "role": "volunteer"}]

    team = assert_contract(client_for(organizer).get(f"/api/v1/points/{point.pk}/team"), TEAM, "get")
    assert {member["user_id"] for member in team} == {organizer.pk, anna.pk}


def test_organizer_cannot_make_organizers(organizer, point, anna):
    response = add(organizer, point, anna.pk, "organizer")
    assert response.status_code == 403
    assert_contract(response, TEAM, "post")


def test_admin_appoints_organizer(admin_user, point, anna):
    response = add(admin_user, point, anna.pk, "organizer")
    assert response.status_code == 201
    assert anna.has_perm("points.manage_team", point)
    # Повторный запрос меняет роль, а не создаёт дубль
    response = add(admin_user, point, anna.pk, "volunteer")
    assert response.status_code == 200
    assert_contract(response, TEAM, "post")
    assert not PointMembership.objects.get(user=anna).role == "organizer"


def test_volunteer_and_stranger_cannot_manage(make_user, point, make_member, anna):
    volunteer = make_user("Виктор")
    make_member(volunteer, point)
    assert add(volunteer, point, anna.pk).status_code == 403
    assert add(anna, point, anna.pk).status_code == 403
    assert client_for(volunteer).get(f"/api/v1/points/{point.pk}/team").status_code == 403


def test_organizer_of_other_point_cannot_manage(organizer, make_point, anna):
    other = make_point("Чужой")
    assert add(organizer, other, anna.pk).status_code == 403


def test_unknown_user(organizer, point):
    response = add(organizer, point, 999999)
    assert response.status_code == 400


def test_remove_member_revokes_rights(organizer, point, anna):
    add(organizer, point, anna.pk)
    response = client_for(organizer).delete(f"/api/v1/points/{point.pk}/team/{anna.pk}")
    assert response.status_code == 204
    anna = type(anna).objects.get(pk=anna.pk)  # сбрасываем кеш прав
    assert not anna.has_perm("points.accept_intake", point)
    assert client_for(organizer).delete(f"/api/v1/points/{point.pk}/team/{anna.pk}").status_code == 404


def test_organizer_cannot_remove_organizer(organizer, point, make_user, make_member):
    other = make_user("Пётр")
    make_member(other, point, PointMembership.Role.ORGANIZER)
    response = client_for(organizer).delete(f"/api/v1/points/{point.pk}/team/{other.pk}")
    assert response.status_code == 403
    assert_contract(response, MEMBER, "delete")


def test_user_lookup(organizer, anna, boris):
    response = client_for(organizer).get(f"/api/v1/users/{anna.pk}")
    body = assert_contract(response, "/users/{userId}", "get")
    assert body == {"id": anna.pk, "first_name": "Анна"}
    assert client_for(organizer).get("/api/v1/users/999999").status_code == 404
    # Обычный участник искать других не может
    assert client_for(boris).get(f"/api/v1/users/{anna.pk}").status_code == 403


def test_admin_can_accept_items_anywhere(admin_user, point, anna):
    from apps.listings.models import Category

    response = client_for(admin_user).post(
        f"/api/v1/points/{point.pk}/intakes",
        {"user_id": anna.pk, "items": [{"category_id": Category.objects.get(slug="books").pk, "weight_kg": 2}]},
        format="json",
    )
    assert response.status_code == 201
