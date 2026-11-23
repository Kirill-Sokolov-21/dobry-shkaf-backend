from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.bonus.services import get_balance
from apps.eco.models import EcoEvent
from apps.exchanges.models import Exchange
from apps.exchanges.services import expire_reservations
from apps.listings.models import Listing
from apps.notifications.models import Notification

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db

RESERVE = "/listings/{listingId}/reserve"
CONFIRM = "/exchanges/{exchangeId}/confirm"


def reserve(user, listing):
    return client_for(user).post(f"/api/v1/listings/{listing.pk}/reserve")


def confirm(user, exchange_id):
    return client_for(user).post(f"/api/v1/exchanges/{exchange_id}/confirm")


def test_reserve_creates_exchange_and_reserves_listing(anna, boris, make_listing):
    listing = make_listing(anna)
    response = reserve(boris, listing)

    assert response.status_code == 201
    body = assert_contract(response, RESERVE, "post")
    assert body["status"] == "reserved"
    assert (body["giver_id"], body["receiver_id"]) == (anna.pk, boris.pk)
    assert body["confirmed_by_giver"] is False and body["confirmed_by_receiver"] is False
    listing.refresh_from_db()
    assert listing.status == Listing.Status.RESERVED
    # Зарезервированная вещь пропадает из каталога
    assert client_for().get("/api/v1/listings").json() == []


def test_reserve_ttl(anna, boris, make_listing, settings):
    settings.RESERVATION_TTL_HOURS = 72
    before = timezone.now()
    reserve(boris, make_listing(anna))
    exchange = Exchange.objects.get()
    assert timedelta(hours=71, minutes=59) < exchange.reserved_until - before <= timedelta(hours=72, seconds=5)


def test_second_reservation_is_conflict(anna, boris, make_user, make_listing):
    listing = make_listing(anna)
    reserve(boris, listing)
    response = reserve(make_user("Вера"), listing)
    assert response.status_code == 409
    assert response.json()["message"] == "Вещь уже зарезервирована"
    assert_contract(response, RESERVE, "post")


def test_cannot_reserve_own_listing(anna, make_listing):
    response = reserve(anna, make_listing(anna))
    assert response.status_code == 403
    assert_contract(response, RESERVE, "post")


@pytest.mark.parametrize("status", ["draft", "pending", "rejected", "blocked"])
def test_cannot_reserve_unpublished(anna, boris, make_listing, status):
    response = reserve(boris, make_listing(anna, status=status))
    assert response.status_code == 404


def test_cannot_reserve_completed(anna, boris, make_listing):
    response = reserve(boris, make_listing(anna, status="completed"))
    assert response.status_code == 409


def test_guest_cannot_reserve(guest, anna, make_listing):
    listing = make_listing(anna)
    assert guest.post(f"/api/v1/listings/{listing.pk}/reserve").status_code == 401


def test_exchange_completes_only_after_both_confirm(anna, boris, make_listing):
    """Двойное подтверждение: после одной стороны обмен не завершён, после второй — завершён."""
    listing = make_listing(anna)
    exchange_id = reserve(boris, listing).json()["id"]

    first = confirm(anna, exchange_id)
    assert first.status_code == 200
    body = assert_contract(first, CONFIRM, "post")
    assert body["status"] == "reserved"
    assert body["confirmed_by_giver"] is True and body["confirmed_by_receiver"] is False
    assert not EcoEvent.objects.exists()

    # Повторное подтверждение той же стороной ничего не завершает
    again = confirm(anna, exchange_id)
    assert again.json()["status"] == "reserved"

    second = confirm(boris, exchange_id)
    body = assert_contract(second, CONFIRM, "post")
    assert body["status"] == "completed"
    listing.refresh_from_db()
    assert listing.status == Listing.Status.COMPLETED
    assert Notification.objects.filter(kind="exchange").count() == 2


def test_order_of_confirmations_does_not_matter(anna, boris, make_listing):
    exchange_id = reserve(boris, make_listing(anna)).json()["id"]
    confirm(boris, exchange_id)
    assert confirm(anna, exchange_id).json()["status"] == "completed"


def test_completed_exchange_counts_eco_for_both_once(anna, boris, make_listing):
    exchange_id = reserve(boris, make_listing(anna)).json()["id"]
    confirm(anna, exchange_id)
    confirm(boris, exchange_id)

    event = EcoEvent.objects.get()
    assert event.event_key == f"exchange:{exchange_id}"
    # Детская верхняя одежда — типовой вес 0,6 кг (пример 1 из алгоритма экоэффекта)
    assert event.mass_kg == Decimal("0.600")
    assert event.co2_kg == Decimal("3.000")
    assert event.water_l == Decimal("960.000")
    assert event.money_rub == Decimal("300.000")
    assert set(event.shares.values_list("user_id", flat=True)) == {anna.pk, boris.pk}

    for user in (anna, boris):
        eco = client_for(user).get("/api/v1/me/eco").json()
        assert eco["textile_kg"] == 0.6


def test_confirm_after_completion_is_conflict(anna, boris, make_listing):
    exchange_id = reserve(boris, make_listing(anna)).json()["id"]
    confirm(anna, exchange_id)
    confirm(boris, exchange_id)
    response = confirm(anna, exchange_id)
    assert response.status_code == 409
    assert_contract(response, CONFIRM, "post")
    assert EcoEvent.objects.count() == 1


def test_stranger_cannot_confirm(anna, boris, make_user, make_listing):
    exchange_id = reserve(boris, make_listing(anna)).json()["id"]
    response = confirm(make_user("Вера"), exchange_id)
    assert response.status_code == 404
    assert_contract(response, CONFIRM, "post")


def test_points_listing_transfers_points_on_completion(anna, boris, make_listing, give_points):
    give_points(boris, 50)
    listing = make_listing(anna, deal_type="points", price_points=30)
    exchange_id = reserve(boris, listing).json()["id"]

    confirm(anna, exchange_id)
    assert get_balance(boris) == 50  # до завершения баллы не двигаются
    confirm(boris, exchange_id)

    assert get_balance(anna) == 30
    assert get_balance(boris) == 20
    history = client_for(boris).get("/api/v1/me/points").json()["history"]
    assert history[0] == {**history[0], "amount": -30, "reason": "exchange"}


def test_cannot_reserve_without_enough_points(anna, boris, make_listing, give_points):
    give_points(boris, 10)
    response = reserve(boris, make_listing(anna, deal_type="points", price_points=30))
    assert response.status_code == 409
    assert not Exchange.objects.exists()


def test_completion_fails_if_points_were_spent_meanwhile(anna, boris, make_user, make_listing, give_points):
    give_points(boris, 30)
    first = make_listing(anna, title="Первая", deal_type="points", price_points=30)
    second = make_listing(make_user("Вера"), title="Вторая", deal_type="points", price_points=30)
    first_id = reserve(boris, first).json()["id"]
    second_id = reserve(boris, second).json()["id"]  # на момент брони баллов хватает на любую

    confirm(anna, first_id)
    confirm(boris, first_id)
    second_exchange = Exchange.objects.get(pk=second_id)
    confirm(second_exchange.giver, second_id)
    response = confirm(boris, second_id)

    assert response.status_code == 409
    assert get_balance(boris) == 0  # баланс не ушёл в минус
    second_exchange.refresh_from_db()
    assert second_exchange.status == Exchange.Status.RESERVED


def test_expired_reservation_is_released_on_next_reserve(anna, boris, make_user, make_listing):
    listing = make_listing(anna)
    exchange_id = reserve(boris, listing).json()["id"]
    Exchange.objects.filter(pk=exchange_id).update(reserved_until=timezone.now() - timedelta(minutes=1))

    response = reserve(make_user("Вера"), listing)
    assert response.status_code == 201
    assert Exchange.objects.get(pk=exchange_id).status == Exchange.Status.CANCELLED


def test_expired_reservation_cannot_be_confirmed(anna, boris, make_listing):
    listing = make_listing(anna)
    exchange_id = reserve(boris, listing).json()["id"]
    Exchange.objects.filter(pk=exchange_id).update(reserved_until=timezone.now() - timedelta(minutes=1))

    response = confirm(anna, exchange_id)
    assert response.status_code == 409
    listing.refresh_from_db()
    assert listing.status == Listing.Status.ACTIVE


def test_expire_reservations_command(anna, boris, make_listing):
    listing = make_listing(anna)
    exchange_id = reserve(boris, listing).json()["id"]
    assert expire_reservations() == 0

    Exchange.objects.filter(pk=exchange_id).update(reserved_until=timezone.now() - timedelta(seconds=1))
    call_command("expire_reservations")
    listing.refresh_from_db()
    assert listing.status == Listing.Status.ACTIVE
    assert Exchange.objects.get(pk=exchange_id).status == Exchange.Status.CANCELLED


def test_listing_without_category_completes_without_eco(anna, boris, make_listing):
    exchange_id = reserve(boris, make_listing(anna, category=None)).json()["id"]
    confirm(anna, exchange_id)
    assert confirm(boris, exchange_id).json()["status"] == "completed"
    assert not EcoEvent.objects.exists()
