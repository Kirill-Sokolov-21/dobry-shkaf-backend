import pytest

from apps.listings.models import Category, Listing, ListingPhoto

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db


def test_create_listing_goes_to_moderation(anna, kids_outerwear):
    response = client_for(anna).post(
        "/api/v1/listings",
        {
            "title": "Детская куртка",
            "category_id": kids_outerwear.pk,
            "size": "98",
            "condition": "good",
            "deal_type": "free",
        },
        format="json",
    )
    assert response.status_code == 201
    body = assert_contract(response, "/listings", "post")
    assert body["status"] == "pending"
    assert body["owner_id"] == anna.pk
    assert body["price_points"] is None


def test_create_draft(anna):
    response = client_for(anna).post(
        "/api/v1/listings", {"title": "Черновик", "deal_type": "barter", "status": "draft"}, format="json"
    )
    assert response.status_code == 201
    assert response.json()["status"] == "draft"


def test_guest_cannot_create_listing(guest):
    response = guest.post("/api/v1/listings", {"title": "x", "deal_type": "free"}, format="json")
    assert response.status_code == 401
    assert_contract(response, "/listings", "post")


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "За баллы без цены", "deal_type": "points"},
        {"title": "Отрицательная цена", "deal_type": "points", "price_points": -5},
        {"title": "Статус нельзя", "deal_type": "free", "status": "active"},
        {"title": "Нет категории", "deal_type": "free", "category_id": 999999},
        {"deal_type": "free"},
        {"title": "Тип сделки", "deal_type": "sell"},
    ],
)
def test_create_listing_validation(anna, payload):
    response = client_for(anna).post("/api/v1/listings", payload, format="json")
    assert response.status_code == 400
    assert_contract(response, "/listings", "post")


def test_price_is_dropped_for_free_listing(anna):
    response = client_for(anna).post(
        "/api/v1/listings", {"title": "Бесплатно", "deal_type": "free", "price_points": 50}, format="json"
    )
    assert response.status_code == 201
    assert response.json()["price_points"] is None


def test_catalog_shows_only_active(guest, anna, make_listing):
    active = make_listing(anna, title="Активное")
    for status in ["draft", "pending", "reserved", "completed", "rejected", "blocked"]:
        make_listing(anna, title=status, status=status)

    response = guest.get("/api/v1/listings")
    body = assert_contract(response, "/listings", "get")
    assert [item["id"] for item in body] == [active.pk]
    assert response["X-Total-Count"] == "1"


def test_catalog_filters_and_pagination(guest, anna, make_listing, kids_outerwear):
    jeans = Category.objects.get(name="Джинсы, брюки")
    make_listing(anna, title="Куртка 98", size="98")
    make_listing(anna, title="Куртка 104", size="104")
    make_listing(anna, title="Джинсы", category=jeans, deal_type="points", price_points=20, size="44")

    def titles(**params):
        return sorted(item["title"] for item in guest.get("/api/v1/listings", params).json())

    assert titles(category_id=kids_outerwear.pk) == ["Куртка 104", "Куртка 98"]
    assert titles(deal_type="points") == ["Джинсы"]
    assert titles(size="98") == ["Куртка 98"]

    page = guest.get("/api/v1/listings", {"page": 2, "page_size": 2})
    assert len(page.json()) == 1
    assert page["X-Total-Count"] == "3"


def test_catalog_bad_page(guest):
    assert guest.get("/api/v1/listings", {"page": 99}).status_code == 404


def test_listing_detail_with_photos(guest, anna, make_listing):
    listing = make_listing(anna)
    ListingPhoto.objects.create(listing=listing, url="https://cdn.example.com/1.jpg")
    response = guest.get(f"/api/v1/listings/{listing.pk}")
    body = assert_contract(response, "/listings/{listingId}", "get")
    assert body["photos"] == ["https://cdn.example.com/1.jpg"]


@pytest.mark.parametrize("status", ["draft", "pending", "rejected", "blocked"])
def test_unpublished_listing_visible_only_to_owner_and_admin(guest, anna, boris, admin_user, make_listing, status):
    listing = make_listing(anna, status=status)
    url = f"/api/v1/listings/{listing.pk}"

    assert guest.get(url).status_code == 404
    assert client_for(boris).get(url).status_code == 404
    assert client_for(anna).get(url).status_code == 200
    assert client_for(admin_user).get(url).status_code == 200


def test_patch_by_non_owner_is_forbidden(anna, boris, make_listing):
    listing = make_listing(anna)
    response = client_for(boris).patch(f"/api/v1/listings/{listing.pk}", {"title": "Моё"}, format="json")
    assert response.status_code == 403
    assert_contract(response, "/listings/{listingId}", "patch")


def test_patch_draft_to_pending(anna, make_listing):
    listing = make_listing(anna, status="draft")
    client = client_for(anna)

    response = client.patch(f"/api/v1/listings/{listing.pk}", {"title": "Новое название"}, format="json")
    assert response.json()["status"] == "draft"  # черновик без status остаётся черновиком

    response = client.patch(f"/api/v1/listings/{listing.pk}", {"status": "pending"}, format="json")
    assert response.status_code == 200
    body = assert_contract(response, "/listings/{listingId}", "patch")
    assert body["status"] == "pending"
    assert body["title"] == "Новое название"


def test_rejected_listing_can_be_fixed_and_resubmitted(anna, make_listing):
    listing = make_listing(anna, status="rejected", rejection_reason="Нет фото")
    response = client_for(anna).patch(
        f"/api/v1/listings/{listing.pk}", {"description": "Добавила описание"}, format="json"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "pending"
    assert "rejection_reason" not in body


def test_editing_active_listing_sends_it_back_to_moderation(anna, make_listing):
    listing = make_listing(anna)
    response = client_for(anna).patch(f"/api/v1/listings/{listing.pk}", {"title": "Другое"}, format="json")
    assert response.json()["status"] == "pending"


def test_patch_switch_to_points_requires_price(anna, make_listing):
    listing = make_listing(anna, status="draft")
    client = client_for(anna)
    url = f"/api/v1/listings/{listing.pk}"

    assert client.patch(url, {"deal_type": "points"}, format="json").status_code == 400
    response = client.patch(url, {"deal_type": "points", "price_points": 25}, format="json")
    assert response.json()["price_points"] == 25
    response = client.patch(url, {"deal_type": "free"}, format="json")
    assert response.json()["price_points"] is None


@pytest.mark.parametrize("status", ["reserved", "completed", "blocked"])
def test_locked_listing_cannot_be_edited(anna, make_listing, status):
    listing = make_listing(anna, status=status)
    response = client_for(anna).patch(f"/api/v1/listings/{listing.pk}", {"title": "Нельзя"}, format="json")
    assert response.status_code == 409
    assert_contract(response, "/listings/{listingId}", "patch")
    listing.refresh_from_db()
    assert listing.title != "Нельзя"


def test_listing_db_constraint_price_matches_deal_type(anna):
    from django.db import IntegrityError, transaction

    with pytest.raises(IntegrityError), transaction.atomic():
        Listing.objects.create(owner=anna, title="x", deal_type="points", price_points=None)
    with pytest.raises(IntegrityError), transaction.atomic():
        Listing.objects.create(owner=anna, title="x", deal_type="free", price_points=10)
