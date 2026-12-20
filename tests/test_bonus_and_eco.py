from decimal import Decimal

import pytest

from apps.bonus.models import PointsEntry
from apps.bonus.services import add_entry, get_balance
from apps.eco.services import EcoItem, calculate, level_for, record_event

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db


# --- Журнал баллов ---------------------------------------------------------


def test_balance_is_sum_of_journal(anna, give_points):
    assert get_balance(anna) == 0
    give_points(anna, 40)
    give_points(anna, 15)
    add_entry(anna, -25, PointsEntry.Reason.EXCHANGE, "exchange:1")
    assert get_balance(anna) == 30


def test_same_event_is_counted_once(anna):
    add_entry(anna, 40, PointsEntry.Reason.INTAKE, "intake:1")
    add_entry(anna, 40, PointsEntry.Reason.INTAKE, "intake:1")
    assert get_balance(anna) == 40
    assert PointsEntry.objects.count() == 1


def test_me_points(anna, boris, give_points):
    give_points(anna, 40)
    add_entry(anna, -10, PointsEntry.Reason.EXCHANGE, "exchange:7")
    give_points(boris, 1000)  # чужие баллы не видны

    response = client_for(anna).get("/api/v1/me/points")
    body = assert_contract(response, "/me/points", "get")
    assert body["balance"] == 30
    assert [(op["amount"], op["reason"]) for op in body["history"]] == [(-10, "exchange"), (40, "intake")]
    assert client_for(anna).get("/api/v1/me").json()["points_balance"] == 30


def test_me_points_requires_auth(guest):
    response = guest.get("/api/v1/me/points")
    assert response.status_code == 401


# --- Экоэффект (примеры из docs/Algoritm_ekoeffekta.docx) -------------------


def test_example_1_exchange():
    result = calculate([EcoItem(Decimal("0.6"))])
    assert result == {
        "mass_kg": Decimal("0.600"),
        "reuse_mass_kg": Decimal("0.600"),
        "co2_kg": Decimal("3.000"),
        "water_l": Decimal("960.000"),
        "money_rub": Decimal("300.000"),
    }


def test_example_2_intake():
    result = calculate([EcoItem(Decimal("1.2")), EcoItem(Decimal("2.3"))])
    assert result["mass_kg"] == Decimal("3.5")
    assert result["co2_kg"] == Decimal("17.5")
    assert result["water_l"] == Decimal("5600")
    assert result["money_rub"] == Decimal("1750")


def test_example_2_with_recycling_counts_only_mass():
    result = calculate([EcoItem(Decimal("1.2"), reuse=False), EcoItem(Decimal("2.3"))])
    assert result["mass_kg"] == Decimal("3.5")
    assert result["reuse_mass_kg"] == Decimal("2.3")
    assert result["co2_kg"] == Decimal("11.5")
    assert result["water_l"] == Decimal("3680")
    assert result["money_rub"] == Decimal("1150")


def test_rounding_to_three_places():
    result = calculate([EcoItem(Decimal("0.0005")), EcoItem(Decimal("0.0001"))])
    assert result["mass_kg"] == Decimal("0.001")


@pytest.mark.parametrize(
    ("mass", "level"),
    [(0, 1), ("4.4", 1), ("4.999", 1), (5, 2), ("19.9", 2), (20, 3), (50, 4), (120, 4)],
)
def test_levels(mass, level):
    assert level_for(mass) == level


def test_anna_moves_to_second_level(anna, boris):
    """Пример 1: у Анны было 4,4 кг, после обмена курткой 0,6 кг — 5,0 кг и уровень «Эко-помощник»."""
    record_event("intake:1", "intake", [EcoItem(Decimal("4.4"))], [anna])
    assert client_for(anna).get("/api/v1/me/eco").json()["level"] == 1

    record_event("exchange:1", "exchange", [EcoItem(Decimal("0.6"))], [anna, boris])
    body = assert_contract(client_for(anna).get("/api/v1/me/eco"), "/me/eco", "get")
    history = body.pop("history")
    assert [event["mass_kg"] for event in history] == [0.6, 4.4]
    assert body == {
        "textile_kg": 5.0, "co2_kg": 25.0, "water_l": 8000.0, "level": 2,
        "reuse_kg": 5.0, "level_from_kg": 5.0, "next_level_kg": 20.0,
    }


def test_recycled_mass_does_not_raise_level(anna):
    record_event("intake:1", "intake", [EcoItem(Decimal("10"), reuse=False)], [anna])
    body = client_for(anna).get("/api/v1/me/eco").json()
    assert body["textile_kg"] == 10.0
    assert body["co2_kg"] == 0
    assert body["level"] == 1


def test_eco_event_is_recorded_once(anna):
    record_event("exchange:5", "exchange", [EcoItem(Decimal("1"))], [anna])
    record_event("exchange:5", "exchange", [EcoItem(Decimal("1"))], [anna])
    assert client_for(anna).get("/api/v1/me/eco").json()["textile_kg"] == 1.0


def test_empty_eco(anna):
    body = assert_contract(client_for(anna).get("/api/v1/me/eco"), "/me/eco", "get")
    assert body == {
        "textile_kg": 0, "co2_kg": 0, "water_l": 0, "level": 1,
        "reuse_kg": 0, "level_from_kg": 0, "next_level_kg": 5, "history": [],
    }
