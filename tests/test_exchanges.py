"""Обмен без брони: «Хочу забрать» → подтверждение обеими сторонами → баллы и экоэффект."""
from decimal import Decimal

import pytest

from apps.bonus.services import get_balance
from apps.eco.models import EcoEvent
from apps.exchanges.models import Exchange
from apps.listings.models import Listing
from apps.notifications.models import Notification

from .conftest import client_for, subcategory
from .contract import assert_contract

pytestmark = pytest.mark.django_db

START = "/listings/{listingId}/exchanges"
CONFIRM = "/exchanges/{exchangeId}/confirm"
CANCEL = "/exchanges/{exchangeId}/cancel"
MINE = "/me/exchanges"


def start(user, listing):
    return client_for(user).post(f"/api/v1/listings/{listing.pk}/exchanges")


def confirm(user, exchange_id):
    return client_for(user).post(f"/api/v1/exchanges/{exchange_id}/confirm")


def cancel(user, exchange_id):
    return client_for(user).post(f"/api/v1/exchanges/{exchange_id}/cancel")


def test_start_creates_exchange_without_reservation(anna, boris, make_listing):
    listing = make_listing(anna)
    response = start(boris, listing)

    assert response.status_code == 201
    body = assert_contract(response, START, "post")
    assert body["status"] == "in_progress"
    assert (body["giver_id"], body["receiver_id"]) == (anna.pk, boris.pk)
    assert (body["giver_name"], body["receiver_name"], body["listing_title"]) == ("Анна", "Борис", listing.title)
    assert body["confirmed_by_giver"] is False and body["confirmed_by_receiver"] is False
    # Брони нет: вещь остаётся в каталоге
    listing.refresh_from_db()
    assert listing.status == Listing.Status.ACTIVE
    assert [item["id"] for item in client_for().get("/api/v1/listings").json()] == [listing.pk]
    assert Notification.objects.get(user=anna).kind == "exchange"


def test_repeated_start_returns_same_exchange(anna, boris, make_listing):
    listing = make_listing(anna)
    first = start(boris, listing).json()["id"]
    again = start(boris, listing)
    assert again.status_code == 200
    assert_contract(again, START, "post")
    assert again.json()["id"] == first
    assert Exchange.objects.count() == 1


def test_several_people_can_ask_for_one_item(anna, boris, make_user, make_listing):
    listing = make_listing(anna)
    assert start(boris, listing).status_code == 201
    assert start(make_user("Вера"), listing).status_code == 201
    assert Exchange.objects.filter(listing=listing, status="in_progress").count() == 2


def test_cannot_take_own_listing(anna, make_listing):
    response = start(anna, make_listing(anna))
    assert response.status_code == 403
    assert_contract(response, START, "post")


@pytest.mark.parametrize("status", ["draft", "pending", "rejected", "blocked", "archived"])
def test_cannot_take_unpublished(anna, boris, make_listing, status):
    assert start(boris, make_listing(anna, status=status)).status_code == 404


def test_cannot_take_given_away(anna, boris, make_listing):
    response = start(boris, make_listing(anna, status="completed"))
    assert response.status_code == 409
    assert_contract(response, START, "post")


def test_guest_cannot_start(guest, anna, make_listing):
    listing = make_listing(anna)
    assert guest.post(f"/api/v1/listings/{listing.pk}/exchanges").status_code == 401


def test_exchange_completes_only_after_both_confirm(anna, boris, make_listing):
    """Двойное подтверждение: после одной стороны обмен не завершён, после второй — завершён."""
    listing = make_listing(anna)
    exchange_id = start(boris, listing).json()["id"]

    first = confirm(anna, exchange_id)
    assert first.status_code == 200
    body = assert_contract(first, CONFIRM, "post")
    assert body["status"] == "in_progress"
    assert body["confirmed_by_giver"] is True and body["confirmed_by_receiver"] is False
    assert not EcoEvent.objects.exists()

    # Повторное подтверждение той же стороной ничего не завершает
    assert confirm(anna, exchange_id).json()["status"] == "in_progress"

    second = confirm(boris, exchange_id)
    body = assert_contract(second, CONFIRM, "post")
    assert body["status"] == "completed"
    listing.refresh_from_db()
    assert listing.status == Listing.Status.COMPLETED
    assert Notification.objects.filter(kind="exchange", text__contains="завершён").count() == 2


def test_order_of_confirmations_does_not_matter(anna, boris, make_listing):
    exchange_id = start(boris, make_listing(anna)).json()["id"]
    confirm(boris, exchange_id)
    assert confirm(anna, exchange_id).json()["status"] == "completed"


def test_completion_cancels_other_open_exchanges(anna, boris, make_user, make_listing):
    listing = make_listing(anna)
    vera = make_user("Вера")
    winner = start(boris, listing).json()["id"]
    loser = start(vera, listing).json()["id"]

    confirm(anna, winner)
    confirm(boris, winner)

    assert Exchange.objects.get(pk=loser).status == Exchange.Status.CANCELLED
    assert confirm(vera, loser).status_code == 409
    assert start(make_user("Глеб"), listing).status_code == 409


def test_completed_exchange_counts_eco_for_both_once(anna, boris, make_listing):
    exchange_id = start(boris, make_listing(anna)).json()["id"]
    confirm(anna, exchange_id)
    confirm(boris, exchange_id)

    event = EcoEvent.objects.get()
    assert event.event_key == f"exchange:{exchange_id}"
    # «Детская одежда» — типовой вес 0,3 кг
    assert event.mass_kg == Decimal("0.300")
    assert event.co2_kg == Decimal("1.500")
    assert event.water_l == Decimal("480.000")
    assert event.money_rub == Decimal("150.000")
    assert set(event.shares.values_list("user_id", flat=True)) == {anna.pk, boris.pk}
    for user in (anna, boris):
        assert client_for(user).get("/api/v1/me/eco").json()["textile_kg"] == 0.3


def test_eco_weight_comes_from_subcategory(anna, boris, make_listing):
    """Пример 1 из алгоритма по весу: верхняя одежда — 1,0 кг (у подкатегории свой вес)."""
    outerwear = subcategory("adult-clothes", "Верхняя одежда")
    listing = make_listing(anna, category=outerwear.parent, subcategory=outerwear)
    exchange_id = start(boris, listing).json()["id"]
    confirm(anna, exchange_id)
    confirm(boris, exchange_id)
    assert EcoEvent.objects.get().mass_kg == Decimal("1.000")


@pytest.mark.parametrize("slug", ["shoes", "toys", "books", "furniture"])
def test_no_eco_for_non_clothes(anna, boris, make_listing, slug):
    from .conftest import category

    exchange_id = start(boris, make_listing(anna, category=category(slug))).json()["id"]
    confirm(anna, exchange_id)
    assert confirm(boris, exchange_id).json()["status"] == "completed"
    assert not EcoEvent.objects.exists()


def test_confirm_after_completion_is_conflict(anna, boris, make_listing):
    exchange_id = start(boris, make_listing(anna)).json()["id"]
    confirm(anna, exchange_id)
    confirm(boris, exchange_id)
    response = confirm(anna, exchange_id)
    assert response.status_code == 409
    assert_contract(response, CONFIRM, "post")
    assert EcoEvent.objects.count() == 1


def test_stranger_cannot_confirm_or_cancel(anna, boris, make_user, make_listing):
    exchange_id = start(boris, make_listing(anna)).json()["id"]
    vera = make_user("Вера")
    response = confirm(vera, exchange_id)
    assert response.status_code == 404
    assert_contract(response, CONFIRM, "post")
    assert cancel(vera, exchange_id).status_code == 404


@pytest.mark.parametrize("who", ["giver", "receiver"])
def test_either_side_can_cancel(anna, boris, make_listing, who):
    listing = make_listing(anna)
    exchange_id = start(boris, listing).json()["id"]
    response = cancel(anna if who == "giver" else boris, exchange_id)
    assert response.status_code == 200
    body = assert_contract(response, CANCEL, "post")
    assert body["status"] == "cancelled"
    assert confirm(anna, exchange_id).status_code == 409
    assert cancel(boris, exchange_id).status_code == 409
    # Вещь по-прежнему доступна, можно откликнуться снова
    assert start(boris, listing).status_code == 201


def test_my_exchanges(anna, boris, make_user, make_listing):
    mine = start(boris, make_listing(anna, title="Моя вещь")).json()["id"]
    theirs = start(boris, make_listing(make_user("Вера"), title="Чужая вещь")).json()["id"]

    anna_view = assert_contract(client_for(anna).get("/api/v1/me/exchanges"), MINE, "get")
    assert [e["id"] for e in anna_view] == [mine]
    boris_view = client_for(boris).get("/api/v1/me/exchanges").json()
    assert [e["id"] for e in boris_view] == [theirs, mine]


def test_points_listing_transfers_points_on_completion(anna, boris, make_listing, give_points):
    give_points(boris, 50)
    listing = make_listing(anna, deal_type="points", price_points=30)
    exchange_id = start(boris, listing).json()["id"]

    confirm(anna, exchange_id)
    assert get_balance(boris) == 50  # до завершения баллы не двигаются
    confirm(boris, exchange_id)

    assert get_balance(anna) == 30
    assert get_balance(boris) == 20
    history = client_for(boris).get("/api/v1/me/points").json()["history"]
    assert history[0] == {**history[0], "amount": -30, "reason": "exchange"}


def test_cannot_start_without_enough_points(anna, boris, make_listing, give_points):
    give_points(boris, 10)
    response = start(boris, make_listing(anna, deal_type="points", price_points=30))
    assert response.status_code == 409
    assert not Exchange.objects.exists()


def test_completion_fails_if_points_were_spent_meanwhile(anna, boris, make_user, make_listing, give_points):
    give_points(boris, 30)
    first = make_listing(anna, title="Первая", deal_type="points", price_points=30)
    second = make_listing(make_user("Вера"), title="Вторая", deal_type="points", price_points=30)
    first_id = start(boris, first).json()["id"]
    second_id = start(boris, second).json()["id"]  # в момент отклика баллов хватает на любую

    confirm(anna, first_id)
    confirm(boris, first_id)
    second_exchange = Exchange.objects.get(pk=second_id)
    confirm(second_exchange.giver, second_id)
    response = confirm(boris, second_id)

    assert response.status_code == 409
    assert get_balance(boris) == 0  # баланс не ушёл в минус
    second_exchange.refresh_from_db()
    assert second_exchange.status == Exchange.Status.IN_PROGRESS


def test_listing_without_category_completes_without_eco(anna, boris, make_listing):
    exchange_id = start(boris, make_listing(anna, category=None)).json()["id"]
    confirm(anna, exchange_id)
    assert confirm(boris, exchange_id).json()["status"] == "completed"
    assert not EcoEvent.objects.exists()
