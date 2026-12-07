import datetime

import pytest

from apps.bonus.services import get_balance
from apps.listings.models import Category
from apps.roles.models import PointMembership
from apps.warehouse.models import Issue, WriteOff

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db


@pytest.fixture
def point(make_point):
    return make_point("Склад на Ленина")


@pytest.fixture
def volunteer(make_user, point, make_member):
    user = make_user("Виктор")
    make_member(user, point, PointMembership.Role.VOLUNTEER)
    return user


@pytest.fixture
def organizer(make_user, point, make_member):
    user = make_user("Ольга")
    make_member(user, point, PointMembership.Role.ORGANIZER)
    return user


@pytest.fixture
def jacket():
    return Category.objects.get(parent__slug="adult-clothes", name="Верхняя одежда")


def url(point, tail):
    return f"/api/v1/points/{point.pk}/{tail}"


def accept(volunteer, point, user, items):
    response = client_for(volunteer).post(url(point, "intakes"), {"user_id": user.pk, "items": items}, format="json")
    assert response.status_code == 201
    return response.json()


def stock_of(user, point):
    response = client_for(user).get(url(point, "stock"))
    assert response.status_code == 200
    return {row["category"]: row for row in assert_contract(response, "/points/{pointId}/stock", "get")}


def test_stock_grows_after_intake(volunteer, point, anna, jacket):
    accept(volunteer, point, anna, [{"category_id": jacket.pk, "weight_kg": 1.5}, {"category_id": jacket.pk, "weight_kg": 1}])
    row = stock_of(volunteer, point)["adult-clothes"]
    assert row["items_in"] == 2
    assert row["items_left"] == 2
    assert row["weight_left_kg"] == pytest.approx(2.5)


def test_issue_takes_items_and_points(volunteer, point, anna, jacket):
    accept(volunteer, point, anna, [{"category_id": jacket.pk, "weight_kg": 2}, {"category_id": jacket.pk, "weight_kg": 1}])
    balance = get_balance(anna)
    response = client_for(volunteer).post(
        url(point, "issues"),
        {"user_id": anna.pk, "items": [{"category_id": jacket.pk, "weight_kg": 1}], "points_cost": 5},
        format="json",
    )
    assert response.status_code == 201
    body = assert_contract(response, "/points/{pointId}/issues", "post")
    assert body["points_spent"] == 5
    assert get_balance(anna) == balance - 5
    assert Issue.objects.get(pk=body["id"]).issued_by == volunteer

    row = stock_of(volunteer, point)["adult-clothes"]
    assert (row["items_issued"], row["items_left"]) == (1, 1)

    ops = client_for(volunteer).get(url(point, "operations"))
    kinds = [op["kind"] for op in assert_contract(ops, "/points/{pointId}/operations", "get")]
    assert kinds == ["issue", "intake"]


def test_issue_fails_without_stock(volunteer, point, anna, jacket):
    response = client_for(volunteer).post(
        url(point, "issues"), {"user_id": anna.pk, "items": [{"category_id": jacket.pk}]}, format="json"
    )
    assert response.status_code == 409
    assert Issue.objects.count() == 0


def test_issue_fails_without_points(volunteer, point, anna, boris, jacket):
    accept(volunteer, point, anna, [{"category_id": jacket.pk, "weight_kg": 1}])
    response = client_for(volunteer).post(
        url(point, "issues"),
        {"user_id": boris.pk, "items": [{"category_id": jacket.pk}], "points_cost": 100},
        format="json",
    )
    assert response.status_code == 409
    assert "баллов" in str(response.json())
    assert get_balance(boris) == 0


def test_only_organizer_writes_off(volunteer, organizer, point, anna, jacket):
    accept(volunteer, point, anna, [{"category_id": jacket.pk, "weight_kg": 1}])
    payload = {"items": [{"category_id": jacket.pk, "weight_kg": 1}], "reason": "Испорчено"}
    assert client_for(volunteer).post(url(point, "writeoffs"), payload, format="json").status_code == 403

    response = client_for(organizer).post(url(point, "writeoffs"), payload, format="json")
    assert response.status_code == 201
    body = assert_contract(response, "/points/{pointId}/writeoffs", "post")
    assert WriteOff.objects.get(pk=body["id"]).reason == "Испорчено"
    assert stock_of(organizer, point)["adult-clothes"]["items_left"] == 0


def test_report_for_organizer(volunteer, organizer, point, anna, jacket):
    accept(volunteer, point, anna, [{"category_id": jacket.pk, "weight_kg": 2}])
    assert client_for(volunteer).get(url(point, "report")).status_code == 403

    today = datetime.date.today().isoformat()
    response = client_for(organizer).get(url(point, "report"), {"date_from": today, "date_to": today})
    assert response.status_code == 200
    body = assert_contract(response, "/points/{pointId}/report", "get")
    assert body["intakes"] == 1
    assert body["intake_kg"] == pytest.approx(2)
    assert body["points_awarded"] == 20


def test_outsider_has_no_access(point, anna):
    assert client_for(anna).get(url(point, "stock")).status_code == 403
    assert client_for(anna).get(url(point, "operations")).status_code == 403


def test_admin_sees_any_point(point, admin_user):
    assert client_for(admin_user).get(url(point, "report")).status_code == 200


def test_unweighed_issue_reduces_weight_by_average(volunteer, point, anna, jacket):
    accept(volunteer, point, anna, [{"category_id": jacket.pk, "weight_kg": 2}, {"category_id": jacket.pk, "weight_kg": 1}])
    client_for(volunteer).post(url(point, "issues"), {"user_id": anna.pk, "items": [{"category_id": jacket.pk}]}, format="json")
    row = stock_of(volunteer, point)["adult-clothes"]
    assert row["items_left"] == 1
    assert row["weight_left_kg"] == pytest.approx(1.5)

    client_for(volunteer).post(url(point, "issues"), {"user_id": anna.pk, "items": [{"category_id": jacket.pk}]}, format="json")
    assert stock_of(volunteer, point)["adult-clothes"]["weight_left_kg"] == 0
