import pytest

from apps.exchanges.models import Exchange
from apps.listings.models import Listing
from apps.moderation.models import ModerationDecision
from apps.notifications.models import Notification

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db

LIST = "/admin/listings"
DECISION = "/admin/listings/{listingId}/decision"


def decide(user, listing, payload):
    return client_for(user).post(f"/api/v1/admin/listings/{listing.pk}/decision", payload, format="json")


def test_queue_shows_pending_oldest_first(admin_user, anna, make_listing):
    first = make_listing(anna, title="Первое", status="pending")
    second = make_listing(anna, title="Второе", status="pending")
    make_listing(anna, title="Активное")

    response = client_for(admin_user).get("/api/v1/admin/listings")
    body = assert_contract(response, LIST, "get")
    assert [item["id"] for item in body] == [first.pk, second.pk]


def test_queue_status_filter(admin_user, anna, make_listing):
    blocked = make_listing(anna, status="blocked", rejection_reason="Спам")
    body = client_for(admin_user).get("/api/v1/admin/listings", {"status": "blocked"}).json()
    assert [item["id"] for item in body] == [blocked.pk]
    assert body[0]["rejection_reason"] == "Спам"
    assert client_for(admin_user).get("/api/v1/admin/listings", {"status": "nope"}).status_code == 400


def test_only_admin(anna, guest, make_listing):
    listing = make_listing(anna, status="pending")
    response = client_for(anna).get("/api/v1/admin/listings")
    assert response.status_code == 403
    assert_contract(response, LIST, "get")
    assert guest.get("/api/v1/admin/listings").status_code == 401
    assert decide(anna, listing, {"decision": "approve"}).status_code == 403


def test_approve(admin_user, anna, make_listing):
    listing = make_listing(anna, status="pending")
    response = decide(admin_user, listing, {"decision": "approve"})
    assert response.status_code == 200
    body = assert_contract(response, DECISION, "post")
    assert body["status"] == "active"
    assert client_for().get("/api/v1/listings").json()[0]["id"] == listing.pk
    assert ModerationDecision.objects.get().admin == admin_user
    assert Notification.objects.filter(user=anna, kind="moderation").count() == 1


def test_reject_requires_reason_and_owner_sees_it(admin_user, anna, make_listing):
    listing = make_listing(anna, status="pending")
    assert decide(admin_user, listing, {"decision": "reject"}).status_code == 400
    assert decide(admin_user, listing, {"decision": "reject", "reason": "  "}).status_code == 400

    response = decide(admin_user, listing, {"decision": "reject", "reason": "Нет фото"})
    assert response.json()["status"] == "rejected"
    own = client_for(anna).get(f"/api/v1/listings/{listing.pk}").json()
    assert own["rejection_reason"] == "Нет фото"


def test_approve_only_pending(admin_user, anna, make_listing):
    response = decide(admin_user, make_listing(anna), {"decision": "approve"})
    assert response.status_code == 409
    assert_contract(response, DECISION, "post")


def test_block_listing_cancels_open_exchanges(admin_user, anna, boris, make_listing):
    listing = make_listing(anna)
    exchange_id = client_for(boris).post(f"/api/v1/listings/{listing.pk}/exchanges").json()["id"]

    response = decide(admin_user, listing, {"decision": "block", "reason": "Спам"})
    assert response.json()["status"] == "blocked"
    assert Exchange.objects.get(pk=exchange_id).status == Exchange.Status.CANCELLED
    listing.refresh_from_db()
    assert listing.status == Listing.Status.BLOCKED
    assert client_for(boris).post(f"/api/v1/exchanges/{exchange_id}/confirm").status_code == 409


def test_block_requires_reason(admin_user, anna, make_listing):
    assert decide(admin_user, make_listing(anna), {"decision": "block"}).status_code == 400


def test_unknown_listing_and_decision(admin_user, anna, make_listing):
    response = client_for(admin_user).post(
        "/api/v1/admin/listings/999999/decision", {"decision": "approve"}, format="json"
    )
    assert response.status_code == 404
    assert decide(admin_user, make_listing(anna, status="pending"), {"decision": "delete"}).status_code == 400
