import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from PIL import Image

from apps.exchanges.models import Exchange
from apps.listings.models import Listing, ListingPhoto

from .conftest import category, client_for, subcategory
from .contract import assert_contract

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def image_file(name="photo.png", fmt="PNG", size=(20, 20)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "green").save(buffer, fmt)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=f"image/{fmt.lower()}")


def upload(user, *files):
    return client_for(user).post("/api/v1/uploads", {"files": list(files)}, format="multipart")


# --- Категории -------------------------------------------------------------


def test_categories_tree(guest):
    response = guest.get("/api/v1/categories")
    body = assert_contract(response, "/categories", "get")
    assert [c["slug"] for c in body] == [
        "children-clothes",
        "adult-clothes",
        "shoes",
        "toys",
        "books",
        "furniture",
    ]
    adult = body[1]
    assert adult["name"] == "Взрослая одежда"
    assert [s["name"] for s in adult["subcategories"]] == [
        "Верхняя одежда",
        "Платья",
        "Штаны, брюки",
        "Футболки",
        "Шапки и шарфы",
    ]
    assert body[4]["subcategories"] == []


# --- Создание --------------------------------------------------------------


def test_create_listing_goes_to_moderation(anna):
    dresses = subcategory("adult-clothes", "Платья")
    response = client_for(anna).post(
        "/api/v1/listings",
        {
            "title": "Розовое платье",
            "description": "Свободное, длинная юбка",
            "category_id": dresses.parent_id,
            "subcategory_id": dresses.pk,
            "size": "44",
            "condition": "new-with-tag",
            "city": "Екатеринбург",
            "deal_type": "free",
        },
        format="json",
    )
    assert response.status_code == 201
    body = assert_contract(response, "/listings", "post")
    assert body["status"] == "pending"
    assert (body["category"], body["subcategory"], body["city"]) == ("adult-clothes", "Платья", "Екатеринбург")
    assert (body["owner_id"], body["owner_name"]) == (anna.pk, "Анна")
    assert body["price_points"] is None
    assert body["photos"] == []


def test_subcategory_alone_sets_category(anna):
    shoes = subcategory("shoes", "Спортивная обувь")
    body = client_for(anna).post(
        "/api/v1/listings", {"title": "Бутсы", "deal_type": "free", "subcategory_id": shoes.pk}, format="json"
    ).json()
    assert (body["category"], body["subcategory"]) == ("shoes", "Спортивная обувь")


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
        {"title": "Подкатегория вместо категории", "deal_type": "free", "category_id": "SUB"},
        {"title": "Чужая подкатегория", "deal_type": "free", "category_id": "SHOES", "subcategory_id": "SUB"},
        {"title": "Старое состояние", "deal_type": "free", "condition": "new"},
        {"title": "Чужое фото", "deal_type": "free", "photos": ["https://example.com/a.jpg"]},
        {"deal_type": "free"},
        {"title": "Тип сделки", "deal_type": "sell"},
    ],
)
def test_create_listing_validation(anna, payload):
    ids = {"SUB": subcategory("adult-clothes", "Платья").pk, "SHOES": category("shoes").pk}
    payload = {key: ids.get(value, value) if isinstance(value, str) else value for key, value in payload.items()}
    response = client_for(anna).post("/api/v1/listings", payload, format="json")
    assert response.status_code == 400
    assert_contract(response, "/listings", "post")


def test_price_is_dropped_for_free_listing(anna):
    response = client_for(anna).post(
        "/api/v1/listings", {"title": "Бесплатно", "deal_type": "free", "price_points": 50}, format="json"
    )
    assert response.status_code == 201
    assert response.json()["price_points"] is None


# --- Фото ------------------------------------------------------------------


def test_upload_photos_and_attach_to_listing(anna, settings):
    response = upload(anna, image_file("a.png"), image_file("b.jpg", "JPEG"))
    assert response.status_code == 201
    urls = assert_contract(response, "/uploads", "post")["urls"]
    assert len(urls) == 2
    assert all(url.startswith("http://testserver/media/listings/") for url in urls)
    assert urls[0].endswith(".png") and urls[1].endswith(".jpg")

    body = client_for(anna).post(
        "/api/v1/listings", {"title": "С фото", "deal_type": "free", "photos": urls}, format="json"
    ).json()
    assert body["photos"] == urls

    # При правке список фото заменяется целиком
    listing_id = body["id"]
    body = client_for(anna).patch(f"/api/v1/listings/{listing_id}", {"photos": urls[1:]}, format="json").json()
    assert body["photos"] == urls[1:]
    assert ListingPhoto.objects.filter(listing_id=listing_id).count() == 1


@pytest.mark.parametrize(
    "files",
    [
        [SimpleUploadedFile("x.png", b"not an image", content_type="image/png")],
        [image_file("x.gif", "GIF")],
        [image_file(f"{i}.png") for i in range(6)],
        [],
    ],
)
def test_upload_validation(anna, files):
    response = upload(anna, *files)
    assert response.status_code == 400
    assert_contract(response, "/uploads", "post")


def test_upload_too_big(anna, settings):
    settings.UPLOAD_MAX_FILE_SIZE = 100
    response = upload(anna, image_file(size=(200, 200)))
    assert response.status_code == 400
    assert "5 МБ" in response.json()["message"]


def test_guest_cannot_upload(guest):
    assert guest.post("/api/v1/uploads", {"files": [image_file()]}, format="multipart").status_code == 401


def test_more_than_five_photos_rejected(anna):
    urls = upload(anna, *[image_file(f"{i}.png") for i in range(5)]).json()["urls"]
    urls += upload(anna, image_file("6.png")).json()["urls"]
    response = client_for(anna).post("/api/v1/listings", {"title": "x", "deal_type": "free", "photos": urls}, format="json")
    assert response.status_code == 400


# --- Каталог и карточка ----------------------------------------------------


def test_catalog_shows_only_active(guest, anna, make_listing):
    active = make_listing(anna, title="Активное")
    for status in ["draft", "pending", "completed", "rejected", "blocked", "archived"]:
        make_listing(anna, title=status, status=status)

    response = guest.get("/api/v1/listings")
    body = assert_contract(response, "/listings", "get")
    assert [item["id"] for item in body] == [active.pk]
    assert response["X-Total-Count"] == "1"


def test_catalog_filters_and_pagination(guest, anna, make_listing, kids_clothes):
    adult = category("adult-clothes")
    make_listing(anna, title="Куртка 98", size="98")
    make_listing(anna, title="Куртка 104", size="104", city="Москва")
    make_listing(anna, title="Джинсы", category=adult, deal_type="points", price_points=20, size="44")

    def titles(**params):
        return sorted(item["title"] for item in guest.get("/api/v1/listings", params).json())

    assert titles(category_id=kids_clothes.pk) == ["Куртка 104", "Куртка 98"]
    assert titles(deal_type="points") == ["Джинсы"]
    assert titles(size="98") == ["Куртка 98"]
    assert titles(city="моск") == ["Куртка 104"]

    page = guest.get("/api/v1/listings", {"page": 2, "page_size": 2})
    assert len(page.json()) == 1
    assert page["X-Total-Count"] == "3"


def test_catalog_bad_page(guest):
    assert guest.get("/api/v1/listings", {"page": 99}).status_code == 404


def test_listing_detail(guest, anna, make_listing):
    listing = make_listing(anna)
    ListingPhoto.objects.create(listing=listing, url="https://cdn.example.com/1.jpg")
    response = guest.get(f"/api/v1/listings/{listing.pk}")
    body = assert_contract(response, "/listings/{listingId}", "get")
    assert body["photos"] == ["https://cdn.example.com/1.jpg"]
    assert body["category"] == "children-clothes"
    assert body["subcategory"] is None


@pytest.mark.parametrize("status", ["draft", "pending", "rejected", "blocked"])
def test_unpublished_listing_visible_only_to_owner_and_admin(guest, anna, boris, admin_user, make_listing, status):
    listing = make_listing(anna, status=status)
    url = f"/api/v1/listings/{listing.pk}"

    assert guest.get(url).status_code == 404
    assert client_for(boris).get(url).status_code == 404
    assert client_for(anna).get(url).status_code == 200
    assert client_for(admin_user).get(url).status_code == 200


def test_my_listings(anna, boris, make_listing):
    for status in ["draft", "pending", "active", "rejected", "archived"]:
        make_listing(anna, title=status, status=status)
    make_listing(boris, title="чужое")

    response = client_for(anna).get("/api/v1/me/listings")
    body = assert_contract(response, "/me/listings", "get")
    assert sorted(item["title"] for item in body) == ["active", "draft", "pending", "rejected"]


# --- Изменение ------------------------------------------------------------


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


def test_editing_active_listing_sends_it_back_to_moderation(anna, boris, make_listing):
    listing = make_listing(anna)
    exchange_id = client_for(boris).post(f"/api/v1/listings/{listing.pk}/exchanges").json()["id"]
    response = client_for(anna).patch(f"/api/v1/listings/{listing.pk}", {"title": "Другое"}, format="json")
    assert response.json()["status"] == "pending"
    assert Exchange.objects.get(pk=exchange_id).status == Exchange.Status.CANCELLED


def test_changing_category_drops_foreign_subcategory(anna, make_listing):
    dresses = subcategory("adult-clothes", "Платья")
    listing = make_listing(anna, status="draft", category=dresses.parent, subcategory=dresses)
    body = client_for(anna).patch(
        f"/api/v1/listings/{listing.pk}", {"category_id": category("books").pk}, format="json"
    ).json()
    assert (body["category"], body["subcategory"]) == ("books", None)


def test_patch_switch_to_points_requires_price(anna, make_listing):
    listing = make_listing(anna, status="draft")
    client = client_for(anna)
    url = f"/api/v1/listings/{listing.pk}"

    assert client.patch(url, {"deal_type": "points"}, format="json").status_code == 400
    response = client.patch(url, {"deal_type": "points", "price_points": 25}, format="json")
    assert response.json()["price_points"] == 25
    response = client.patch(url, {"deal_type": "free"}, format="json")
    assert response.json()["price_points"] is None


@pytest.mark.parametrize("status", ["completed", "blocked"])
def test_locked_listing_cannot_be_edited(anna, make_listing, status):
    listing = make_listing(anna, status=status)
    response = client_for(anna).patch(f"/api/v1/listings/{listing.pk}", {"title": "Нельзя"}, format="json")
    assert response.status_code == 409
    assert_contract(response, "/listings/{listingId}", "patch")
    listing.refresh_from_db()
    assert listing.title != "Нельзя"


# --- Удаление ------------------------------------------------------------


def test_delete_listing(anna, boris, make_listing):
    listing = make_listing(anna)
    exchange_id = client_for(boris).post(f"/api/v1/listings/{listing.pk}/exchanges").json()["id"]

    response = client_for(anna).delete(f"/api/v1/listings/{listing.pk}")
    assert response.status_code == 204
    listing.refresh_from_db()
    assert listing.status == Listing.Status.ARCHIVED
    assert Exchange.objects.get(pk=exchange_id).status == Exchange.Status.CANCELLED
    # Удалённое не видно никому, даже владельцу
    assert client_for(anna).get(f"/api/v1/listings/{listing.pk}").status_code == 404
    assert client_for().get("/api/v1/listings").json() == []


def test_delete_by_non_owner(anna, boris, make_listing):
    response = client_for(boris).delete(f"/api/v1/listings/{make_listing(anna).pk}")
    assert response.status_code == 403
    assert_contract(response, "/listings/{listingId}", "delete")


def test_cannot_delete_given_away(anna, make_listing):
    response = client_for(anna).delete(f"/api/v1/listings/{make_listing(anna, status='completed').pk}")
    assert response.status_code == 409


def test_guest_cannot_delete(guest, anna, make_listing):
    assert guest.delete(f"/api/v1/listings/{make_listing(anna).pk}").status_code == 401


def test_listing_db_constraint_price_matches_deal_type(anna):
    with pytest.raises(IntegrityError), transaction.atomic():
        Listing.objects.create(owner=anna, title="x", deal_type="points", price_points=None)
    with pytest.raises(IntegrityError), transaction.atomic():
        Listing.objects.create(owner=anna, title="x", deal_type="free", price_points=10)
