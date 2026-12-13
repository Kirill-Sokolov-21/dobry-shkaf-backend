"""Возможности, которые понадобились новому интерфейсу личного кабинета и карты."""
import pytest

from apps.listings.models import Listing

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db


# --- Мои данные ----------------------------------------------------------------


def test_patch_me_updates_profile(anna):
    response = client_for(anna).patch(
        "/api/v1/me",
        {"first_name": "Анна", "last_name": "Смирнова", "birth_date": "1999-05-12", "gender": "female"},
        format="json",
    )
    body = assert_contract(response, "/me", "patch")
    assert (body["last_name"], body["birth_date"], body["gender"]) == ("Смирнова", "1999-05-12", "female")
    anna.refresh_from_db()
    assert anna.last_name == "Смирнова"


def test_patch_me_phone_rules(anna, boris):
    taken = client_for(anna).patch("/api/v1/me", {"phone": boris.phone}, format="json")
    assert taken.status_code == 409
    removed = client_for(anna).patch("/api/v1/me", {"phone": ""}, format="json")
    assert removed.status_code == 400  # телефон нужен для входа по паролю
    bad = client_for(anna).patch("/api/v1/me", {"birth_date": "2999-01-01"}, format="json")
    assert bad.status_code == 400


# --- Избранные пункты ----------------------------------------------------------


def test_point_favorites(make_point, anna):
    point = make_point()
    client = client_for(anna)
    assert client.put(f"/api/v1/points/{point.pk}/favorite").status_code == 204
    assert client.put(f"/api/v1/points/{point.pk}/favorite").status_code == 204
    response = client.get("/api/v1/me/favorite-points")
    assert assert_contract(response, "/me/favorite-points", "get") == [point.pk]
    assert client.delete(f"/api/v1/points/{point.pk}/favorite").status_code == 204
    assert client.get("/api/v1/me/favorite-points").json() == []
    assert client.put("/api/v1/points/99999/favorite").status_code == 404


def test_point_email_in_api(make_point):
    point = make_point(email="punkt@example.ru")
    body = client_for().get(f"/api/v1/points/{point.pk}").json()
    assert body["email"] == "punkt@example.ru"


# --- Объявления: пункт передачи, черновики, «Завершить» --------------------------


def test_listing_with_pickup_point(make_point, anna):
    point = make_point()
    response = client_for(anna).post(
        "/api/v1/listings",
        {"title": "Куртка", "deal_type": "free", "collection_point_id": point.pk},
        format="json",
    )
    assert response.status_code == 201
    body = assert_contract(response, "/listings", "post")
    assert body["collection_point_id"] == point.pk


def test_draft_may_be_untitled_but_not_publication(anna):
    draft = client_for(anna).post("/api/v1/listings", {"deal_type": "free", "status": "draft"}, format="json")
    assert draft.status_code == 201
    publish = client_for(anna).patch(f"/api/v1/listings/{draft.json()['id']}", {"status": "pending"}, format="json")
    assert publish.status_code == 400
    assert client_for(anna).post("/api/v1/listings", {"deal_type": "free"}, format="json").status_code == 400


def test_owner_completes_and_republishes(make_listing, anna, boris):
    listing = make_listing(anna)
    path = f"/api/v1/listings/{listing.pk}"
    assert client_for(boris).patch(path, {"status": "completed"}, format="json").status_code == 403

    done = client_for(anna).patch(path, {"status": "completed"}, format="json")
    assert assert_contract(done, "/listings/{listingId}", "patch")["status"] == "completed"
    assert client_for(anna).patch(path, {"status": "completed"}, format="json").status_code == 409

    again = client_for(anna).patch(path, {"status": "pending"}, format="json")
    assert again.json()["status"] == "pending"
    listing.refresh_from_db()
    assert listing.status == Listing.Status.PENDING


def test_hide_published_listing(make_listing, anna):
    listing = make_listing(anna)
    hidden = client_for(anna).patch(f"/api/v1/listings/{listing.pk}", {"status": "draft"}, format="json")
    assert hidden.json()["status"] == "draft"
