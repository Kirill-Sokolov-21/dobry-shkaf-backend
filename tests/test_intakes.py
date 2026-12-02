from decimal import Decimal

import pytest

from apps.bonus.services import get_balance
from apps.eco.models import EcoEvent
from apps.listings.models import Category
from apps.roles.models import PointMembership
from apps.warehouse.models import Intake

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db

PATH = "/points/{pointId}/intakes"


@pytest.fixture
def point(make_point):
    return make_point("Пункт на Тверской")


@pytest.fixture
def volunteer(make_user, point, make_member):
    user = make_user("Виктор")
    make_member(user, point, PointMembership.Role.VOLUNTEER)
    return user


@pytest.fixture
def jacket():
    return Category.objects.get(parent__slug="adult-clothes", name="Верхняя одежда")


@pytest.fixture
def jeans():
    return Category.objects.get(parent__slug="adult-clothes", name="Штаны, брюки")


def intake(user, point, payload):
    return client_for(user).post(f"/api/v1/points/{point.pk}/intakes", payload, format="json")


def test_volunteer_accepts_items(volunteer, point, anna, jacket, jeans):
    """Пример 2 из алгоритма: куртка 1,2 кг + джинсы 2,3 кг."""
    response = intake(
        volunteer,
        point,
        {
            "user_id": anna.pk,
            "items": [{"category_id": jacket.pk, "weight_kg": 1.2}, {"category_id": jeans.pk, "weight_kg": 2.3}],
        },
    )
    assert response.status_code == 201
    body = assert_contract(response, PATH, "post")
    # 3,5 кг × 10 баллов за кг
    assert body["points_added"] == 35
    assert get_balance(anna) == 35
    assert get_balance(volunteer) == 0

    saved = Intake.objects.get(pk=body["id"])
    assert (saved.point, saved.user, saved.accepted_by) == (point, anna, volunteer)
    assert saved.items.count() == 2

    event = EcoEvent.objects.get(event_key=f"intake:{body['id']}")
    assert event.mass_kg == Decimal("3.5")
    assert event.co2_kg == Decimal("17.5")
    assert event.water_l == Decimal("5600")
    assert list(event.shares.values_list("user_id", flat=True)) == [anna.pk]

    history = client_for(anna).get("/api/v1/me/points").json()["history"]
    assert history == [{**history[0], "amount": 35, "reason": "intake"}]


def test_points_depend_on_category(volunteer, point, anna, jacket):
    jacket.points_per_kg = 25
    jacket.save()
    body = intake(volunteer, point, {"user_id": anna.pk, "items": [{"category_id": jacket.pk, "weight_kg": 2}]})
    assert body.json()["points_added"] == 50


def test_recycling_items_give_mass_only(volunteer, point, anna, jacket, jeans):
    response = intake(
        volunteer,
        point,
        {
            "user_id": anna.pk,
            "items": [
                {"category_id": jacket.pk, "weight_kg": 1.2, "for_recycling": True},
                {"category_id": jeans.pk, "weight_kg": 2.3},
            ],
        },
    )
    event = EcoEvent.objects.get(event_key=f"intake:{response.json()['id']}")
    assert event.mass_kg == Decimal("3.5")
    assert event.co2_kg == Decimal("11.5")
    assert event.water_l == Decimal("3680")
    assert event.money_rub == Decimal("1150")


def test_organizer_can_accept(make_user, point, make_member, anna, jacket):
    organizer = make_user("Ольга")
    make_member(organizer, point, PointMembership.Role.ORGANIZER)
    response = intake(organizer, point, {"user_id": anna.pk, "items": [{"category_id": jacket.pk, "weight_kg": 1}]})
    assert response.status_code == 201


def test_volunteer_of_other_point_is_forbidden(volunteer, make_point, anna, jacket):
    """Права волонтёра действуют только в его пункте."""
    other = make_point("Чужой пункт")
    response = intake(volunteer, other, {"user_id": anna.pk, "items": [{"category_id": jacket.pk, "weight_kg": 1}]})
    assert response.status_code == 403
    assert_contract(response, PATH, "post")
    assert get_balance(anna) == 0


def test_participant_is_forbidden(boris, point, anna, jacket):
    response = intake(boris, point, {"user_id": anna.pk, "items": [{"category_id": jacket.pk, "weight_kg": 1}]})
    assert response.status_code == 403


def test_guest_is_unauthorized(guest, point):
    assert guest.post(f"/api/v1/points/{point.pk}/intakes", {}, format="json").status_code == 401


def test_removed_volunteer_loses_access(volunteer, point, anna, jacket):
    PointMembership.objects.filter(user=volunteer).delete()
    response = intake(volunteer, point, {"user_id": anna.pk, "items": [{"category_id": jacket.pk, "weight_kg": 1}]})
    assert response.status_code == 403


def test_moved_volunteer_gets_rights_only_in_new_point(volunteer, point, make_point, anna, jacket):
    new_point = make_point("Новый пункт")
    membership = PointMembership.objects.get(user=volunteer)
    membership.point = new_point
    membership.save()
    payload = {"user_id": anna.pk, "items": [{"category_id": jacket.pk, "weight_kg": 1}]}

    assert intake(volunteer, point, payload).status_code == 403
    assert intake(volunteer, new_point, payload).status_code == 201


def test_unknown_point(volunteer, anna, jacket):
    response = client_for(volunteer).post(
        "/api/v1/points/999999/intakes",
        {"user_id": anna.pk, "items": [{"category_id": jacket.pk, "weight_kg": 1}]},
        format="json",
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"user_id": 999999, "items": [{"category_id": "JACKET", "weight_kg": 1}]},
        {"user_id": "ANNA", "items": []},
        {"user_id": "ANNA", "items": [{"category_id": "JACKET", "weight_kg": 0}]},
        {"user_id": "ANNA", "items": [{"category_id": "JACKET", "weight_kg": -1}]},
        {"user_id": "ANNA", "items": [{"category_id": 999999, "weight_kg": 1}]},
        {"user_id": "ANNA", "items": [{"weight_kg": 1}]},
        {"items": [{"category_id": "JACKET", "weight_kg": 1}]},
        {"user_id": "SELF", "items": [{"category_id": "JACKET", "weight_kg": 1}]},
    ],
)
def test_validation(volunteer, point, anna, jacket, payload):
    def resolve(value):
        return {"ANNA": anna.pk, "JACKET": jacket.pk, "SELF": volunteer.pk}.get(value, value)

    payload = {
        key: [{k: resolve(v) for k, v in item.items()} for item in value] if key == "items" else resolve(value)
        for key, value in payload.items()
    }
    response = intake(volunteer, point, payload)
    assert response.status_code == 400
    assert_contract(response, PATH, "post")
    assert not Intake.objects.exists()


def test_point_accepts_only_its_categories(volunteer, point, anna, jacket, jeans):
    point.accepted_categories.set([Category.objects.get(slug="shoes")])
    response = intake(volunteer, point, {"user_id": anna.pk, "items": [{"category_id": jacket.pk, "weight_kg": 1}]})
    assert response.status_code == 400
    assert "Верхняя одежда" in response.json()["message"]
