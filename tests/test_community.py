"""Информационный модуль, подписки и напоминания, отзывы с рейтингом, достижения."""
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.content.models import Article, Promotion
from apps.exchanges.models import Exchange
from apps.notifications.models import Notification
from apps.notifications.subscriptions import send_promotion_reminders
from apps.points.models import Point

from .conftest import client_for
from .contract import assert_contract

pytestmark = pytest.mark.django_db


def texts(user, kind):
    return list(Notification.objects.filter(user=user, kind=kind).values_list("text", flat=True))


@pytest.fixture
def completed(make_listing, anna, boris):
    return Exchange.objects.create(
        listing=make_listing(anna, status="completed"), giver=anna, receiver=boris, status="completed"
    )


# --- Статьи и акции ---------------------------------------------------------------


def test_admin_publishes_article(guest, admin_user, anna):
    payload = {"title": "Как сдать вещи", "category": "guide", "summary": "Коротко", "body": "## Шаг 1\n\nТекст"}
    assert client_for(anna).post("/api/v1/admin/articles", payload, format="json").status_code == 403
    created = client_for(admin_user).post("/api/v1/admin/articles", payload, format="json")
    assert created.status_code == 201
    article = assert_contract(created, "/admin/articles", "post")

    assert guest.get("/api/v1/articles").json() == []  # черновик виден только администратору
    assert guest.get(f"/api/v1/articles/{article['id']}").status_code == 404
    drafts = client_for(admin_user).get("/api/v1/admin/articles")
    assert len(assert_contract(drafts, "/admin/articles", "get")) == 1

    path = f"/api/v1/admin/articles/{article['id']}"
    changed = client_for(admin_user).patch(path, {"is_published": True}, format="json")
    assert_contract(changed, "/admin/articles/{articleId}", "patch")
    assert len(assert_contract(guest.get("/api/v1/articles?category=guide&q=сдать"), "/articles", "get")) == 1
    assert guest.get("/api/v1/articles?category=eco").json() == []
    full = guest.get(f"/api/v1/articles/{article['id']}")
    assert assert_contract(full, "/articles/{articleId}", "get")["body"].startswith("## Шаг 1")
    assert client_for(admin_user).delete(path).status_code == 204
    assert Article.objects.count() == 0


def test_promotions_show_only_upcoming(guest, admin_user, make_point):
    now = timezone.now()
    point = make_point()
    admin = client_for(admin_user)
    payload = {
        "title": "Сбор", "description": "Приходите", "point_id": point.pk,
        "starts_at": (now + timedelta(days=3)).isoformat(), "ends_at": (now + timedelta(days=3, hours=2)).isoformat(),
    }
    created = admin.post("/api/v1/admin/promotions", payload, format="json")
    promotion = assert_contract(created, "/admin/promotions", "post")
    Promotion.objects.create(
        title="Прошла", description="—", starts_at=now - timedelta(days=2), ends_at=now - timedelta(days=1)
    )
    shown = assert_contract(guest.get("/api/v1/promotions"), "/promotions", "get")
    assert [item["title"] for item in shown] == ["Сбор"]
    assert len(assert_contract(admin.get("/api/v1/admin/promotions"), "/admin/promotions", "get")) == 2

    path = f"/api/v1/admin/promotions/{promotion['id']}"
    assert admin.patch(path, {"ends_at": now.isoformat()}, format="json").status_code == 400
    assert_contract(admin.patch(path, {"title": "Большой сбор"}, format="json"), "/admin/promotions/{promotionId}", "patch")
    assert admin.delete(path).status_code == 204


# --- Подписки и напоминания ----------------------------------------------------------


def test_subscriber_learns_about_matching_listing_once(make_listing, kids_clothes, anna, boris, make_user, admin_user):
    vera = make_user("Вера")
    subscribed = client_for(boris).post(
        "/api/v1/me/subscriptions", {"category_id": kids_clothes.pk, "city": "екатеринбург"}, format="json"
    )
    assert subscribed.status_code == 201
    assert_contract(subscribed, "/me/subscriptions", "post")
    client_for(boris).post("/api/v1/me/subscriptions", {}, format="json")  # второй подходящий фильтр
    client_for(vera).post("/api/v1/me/subscriptions", {"deal_type": "barter"}, format="json")
    client_for(anna).post("/api/v1/me/subscriptions", {}, format="json")  # о своих вещах не пишем

    listing = make_listing(anna, status="pending")
    decide = f"/api/v1/admin/listings/{listing.pk}/decision"
    assert client_for(admin_user).post(decide, {"decision": "approve"}, format="json").status_code == 200
    assert len(texts(boris, "listing")) == 1
    assert Notification.objects.get(user=boris, kind="listing").url == f"/listings/{listing.pk}"
    assert texts(vera, "listing") == texts(anna, "listing") == []

    listing.status = "pending"  # автор поправил объявление, его одобрили снова
    listing.save()
    client_for(admin_user).post(decide, {"decision": "approve"}, format="json")
    assert len(texts(boris, "listing")) == 1


def test_subscription_rules(boris, anna):
    client = client_for(boris)
    first = client.post("/api/v1/me/subscriptions", {"size": "98"}, format="json").json()
    assert client.post("/api/v1/me/subscriptions", {"size": "98"}, format="json").status_code == 409
    assert client.post("/api/v1/me/subscriptions", {"deal_type": "sale"}, format="json").status_code == 400
    path = f"/api/v1/me/subscriptions/{first['id']}"
    assert client_for(anna).delete(path).status_code == 404
    assert len(assert_contract(client.get("/api/v1/me/subscriptions"), "/me/subscriptions", "get")) == 1
    assert client.delete(path).status_code == 204


def test_promotion_reminder_once_and_only_to_subscribers(anna, boris):
    now = timezone.now()
    Promotion.objects.create(
        title="Завтра", description="—", starts_at=now + timedelta(hours=20), ends_at=now + timedelta(hours=22)
    )
    Promotion.objects.create(
        title="Нескоро", description="—", starts_at=now + timedelta(days=5), ends_at=now + timedelta(days=6)
    )
    # Включили напоминания — о завтрашней акции сообщаем сразу
    response = client_for(anna).patch("/api/v1/me", {"promo_reminders": True}, format="json")
    assert assert_contract(response, "/me", "patch")["promo_reminders"] is True
    assert len(texts(anna, "promotion")) == 1 and "Завтра" in texts(anna, "promotion")[0]
    call_command("send_promotion_reminders")
    assert send_promotion_reminders() == 0
    assert len(texts(anna, "promotion")) == 1
    assert texts(boris, "promotion") == []


# --- Отзывы и рейтинг -----------------------------------------------------------------


def test_review_changes_rating_everywhere(guest, completed, make_listing, anna, boris, admin_user):
    active = make_listing(anna)
    path = f"/api/v1/exchanges/{completed.pk}/review"
    response = client_for(boris).post(path, {"rating": 4, "text": "Всё отлично"}, format="json")
    assert response.status_code == 201
    review = assert_contract(response, "/exchanges/{exchangeId}/review", "post")
    assert (review["author_id"], review["target_id"]) == (boris.pk, anna.pk)
    assert client_for(boris).post(path, {"rating": 5}, format="json").status_code == 409
    assert client_for(anna).post(path, {"rating": 5}, format="json").status_code == 201  # вторая сторона — тоже
    assert Notification.objects.get(user=anna, kind="review").url == f"/users/{anna.pk}"

    profile = guest.get(f"/api/v1/users/{anna.pk}/reviews")
    body = assert_contract(profile, "/users/{userId}/reviews", "get")
    assert (body["rating"], body["reviews_count"], body["exchanges_completed"]) == (4.0, 1, 1)
    assert "phone" not in body
    card = assert_contract(guest.get(f"/api/v1/listings/{active.pk}"), "/listings/{listingId}", "get")
    assert (card["owner_rating"], card["owner_reviews_count"]) == (4.0, 1)
    assert len(assert_contract(client_for(boris).get("/api/v1/me/reviews"), "/me/reviews", "get")) == 1

    # Администратор скрыл отзыв — рейтинг пересчитан
    admin_path = f"/api/v1/admin/reviews/{review['id']}"
    assert client_for(anna).patch(admin_path, {"is_hidden": True}, format="json").status_code == 403
    assert len(assert_contract(client_for(admin_user).get("/api/v1/admin/reviews"), "/admin/reviews", "get")) == 2
    hidden = client_for(admin_user).patch(admin_path, {"is_hidden": True}, format="json")
    assert assert_contract(hidden, "/admin/reviews/{reviewId}", "patch")["is_hidden"] is True
    body = guest.get(f"/api/v1/users/{anna.pk}/reviews").json()
    assert (body["rating"], body["items"]) == (None, [])


def test_review_only_after_own_completed_exchange(completed, make_listing, anna, boris, make_user):
    opened = Exchange.objects.create(listing=make_listing(anna), giver=anna, receiver=boris)
    assert client_for(boris).post(f"/api/v1/exchanges/{opened.pk}/review", {"rating": 5}, format="json").status_code == 409
    stranger = client_for(make_user("Чужой"))
    assert stranger.post(f"/api/v1/exchanges/{completed.pk}/review", {"rating": 1}, format="json").status_code == 404
    bad = client_for(boris).post(f"/api/v1/exchanges/{completed.pk}/review", {"rating": 6}, format="json")
    assert bad.status_code == 400


# --- Достижения и экотрекер ---------------------------------------------------------------


def test_like_gives_easy_achievement_forever(make_listing, anna, boris):
    path = f"/api/v1/listings/{make_listing(anna).pk}/favorite"
    client = client_for(boris)
    before = assert_contract(client.get("/api/v1/me/achievements"), "/me/achievements", "get")
    assert all(item["earned_at"] is None for item in before)

    client.put(path)
    assert texts(boris, "achievement") == ["Новое достижение: «Присмотрел вещь»"]
    client.delete(path)
    client.put(path)
    earned = [item for item in client.get("/api/v1/me/achievements").json() if item["earned_at"]]
    assert [item["code"] for item in earned] == ["first_like"]
    assert len(texts(boris, "achievement")) == 1


def test_exchange_confirmed_by_both_gives_achievement(make_listing, anna, boris):
    exchange = client_for(boris).post(f"/api/v1/listings/{make_listing(anna).pk}/exchanges").json()
    for user in (anna, boris):
        assert client_for(user).post(f"/api/v1/exchanges/{exchange['id']}/confirm").status_code == 200
    for user in (anna, boris):
        assert "Новое достижение: «Вещь в добрых руках»" in texts(user, "achievement")

    eco = assert_contract(client_for(anna).get("/api/v1/me/eco"), "/me/eco", "get")
    assert (eco["level"], eco["level_from_kg"], eco["next_level_kg"]) == (1, 0, 5)
    assert [item["kind"] for item in eco["history"]] == ["exchange"]


# --- Наполнение ----------------------------------------------------------------------------


def test_seed_content_is_repeatable(guest):
    for _ in range(2):
        call_command("seed_content")
    assert Point.objects.count() == 10
    assert len(guest.get("/api/v1/points").json()) == 10
    assert Article.objects.count() == 7
    assert Promotion.objects.count() == 3
