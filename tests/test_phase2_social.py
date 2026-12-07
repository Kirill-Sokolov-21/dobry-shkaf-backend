import pytest
import pytest_asyncio
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.test import override_settings

from apps.listings.models import Listing
from apps.moderation.models import Complaint
from apps.notifications.models import Notification
from apps.roles.models import PointMembership

from .conftest import client_for
from .contract import assert_contract


# --- Чат команды пункта -------------------------------------------------------


@pytest.mark.django_db
def test_team_chat_for_members_only(make_point, make_member, anna, boris):
    point = make_point()
    make_member(anna, point, PointMembership.Role.VOLUNTEER)
    path = f"/api/v1/points/{point.pk}/team-chat"

    response = client_for(anna).post(path, {"text": "Кто завтра на смене?"}, format="json")
    assert response.status_code == 201
    assert_contract(response, "/points/{pointId}/team-chat", "post")

    response = client_for(anna).get(path)
    assert response.status_code == 200
    messages = assert_contract(response, "/points/{pointId}/team-chat", "get")
    assert [m["text"] for m in messages] == ["Кто завтра на смене?"]
    assert messages[0]["sender_name"]

    assert client_for(boris).get(path).status_code == 403
    assert client_for(boris).post(path, {"text": "Привет"}, format="json").status_code == 403


@pytest_asyncio.fixture
async def _close_thread_connections():
    yield
    from django.db import connections

    await sync_to_async(connections.close_all)()


@sync_to_async
def _setup_team():
    from django.contrib.gis.geos import Point as GeoPoint
    from rest_framework.authtoken.models import Token

    from apps.accounts.models import User
    from apps.points.models import Point

    point = Point.objects.create(name="Пункт", address="Екатеринбург", location=GeoPoint(60.6, 56.8, srid=4326))
    anna = User.objects.create_user(phone="+79990000201", password="Strong-pass-123", first_name="Анна")
    boris = User.objects.create_user(phone="+79990000202", password="Strong-pass-123", first_name="Борис")
    for user in (anna, boris):
        PointMembership.objects.create(user=user, point=point, role=PointMembership.Role.VOLUNTEER)
    return point, Token.objects.create(user=anna).key, boris


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("_close_thread_connections")
@override_settings(CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}})
async def test_team_message_arrives_by_websocket():
    from config.asgi import application

    point, anna_token, boris = await _setup_team()
    socket = WebsocketCommunicator(application, f"/ws/chat/?token={anna_token}")
    connected, _ = await socket.connect()
    assert connected

    response = await sync_to_async(
        lambda: client_for(boris).post(f"/api/v1/points/{point.pk}/team-chat", {"text": "Открываю пункт"}, format="json")
    )()
    assert response.status_code == 201
    event = await socket.receive_json_from(timeout=3)
    assert event["type"] == "team.message"
    assert event["point_id"] == point.pk
    assert event["message"]["text"] == "Открываю пункт"
    await socket.disconnect()


# --- Уведомления --------------------------------------------------------------


@pytest.mark.django_db
def test_notifications_and_read(anna, boris):
    Notification.objects.create(user=anna, kind=Notification.Kind.EXCHANGE, text="Новый отклик")
    Notification.objects.create(user=anna, kind=Notification.Kind.MODERATION, text="Объявление опубликовано")
    Notification.objects.create(user=boris, kind=Notification.Kind.EXCHANGE, text="Чужое")

    response = client_for(anna).get("/api/v1/me/notifications")
    body = assert_contract(response, "/me/notifications", "get")
    assert body["unread"] == 2
    assert {n["text"] for n in body["items"]} == {"Новый отклик", "Объявление опубликовано"}

    response = client_for(anna).post("/api/v1/me/notifications/read")
    body = assert_contract(response, "/me/notifications/read", "post")
    assert body["unread"] == 0
    assert client_for(boris).get("/api/v1/me/notifications").json()["unread"] == 1


@pytest.mark.django_db
def test_notifications_need_login(guest):
    assert guest.get("/api/v1/me/notifications").status_code == 401


# --- Жалобы -------------------------------------------------------------------


@pytest.mark.django_db
def test_complaint_flow_with_block(make_listing, anna, boris, admin_user):
    listing = make_listing(anna)
    path = f"/api/v1/listings/{listing.pk}/complaints"

    assert client_for(anna).post(path, {"text": "Моё"}, format="json").status_code == 403

    response = client_for(boris).post(path, {"text": "Это мошенники"}, format="json")
    assert response.status_code == 201
    complaint = assert_contract(response, "/listings/{listingId}/complaints", "post")
    again = client_for(boris).post(path, {"text": "Ещё раз"}, format="json")
    assert again.status_code == 200
    assert again.json()["id"] == complaint["id"]

    assert client_for(boris).get("/api/v1/admin/complaints").status_code == 403
    response = client_for(admin_user).get("/api/v1/admin/complaints")
    items = assert_contract(response, "/admin/complaints", "get")
    assert [c["id"] for c in items] == [complaint["id"]]

    decision_path = f"/api/v1/admin/complaints/{complaint['id']}/decision"
    response = client_for(admin_user).post(
        decision_path, {"decision": "resolve", "comment": "Заблокировано", "block_listing": True}, format="json"
    )
    assert response.status_code == 200
    body = assert_contract(response, "/admin/complaints/{complaintId}/decision", "post")
    assert body["status"] == "resolved"
    listing.refresh_from_db()
    assert listing.status == Listing.Status.BLOCKED
    assert Notification.objects.filter(user=boris, kind=Notification.Kind.COMPLAINT).exists()

    again = client_for(admin_user).post(decision_path, {"decision": "reject"}, format="json")
    assert again.status_code == 409


@pytest.mark.django_db
def test_complaint_reject_keeps_listing(make_listing, anna, boris, admin_user):
    listing = make_listing(anna)
    client_for(boris).post(f"/api/v1/listings/{listing.pk}/complaints", {"text": "Не нравится"}, format="json")
    complaint = Complaint.objects.get()
    response = client_for(admin_user).post(
        f"/api/v1/admin/complaints/{complaint.pk}/decision", {"decision": "reject"}, format="json"
    )
    assert response.json()["status"] == "rejected"
    listing.refresh_from_db()
    assert listing.status == Listing.Status.ACTIVE
    assert client_for(admin_user).get("/api/v1/admin/complaints").json() == []
    assert len(client_for(admin_user).get("/api/v1/admin/complaints", {"status": "rejected"}).json()) == 1


# --- Аналитика и интеграции ---------------------------------------------------


@pytest.mark.django_db
def test_analytics(make_listing, make_point, anna, admin_user):
    make_listing(anna)
    make_point()
    assert client_for(anna).get("/api/v1/admin/analytics").status_code == 403
    response = client_for(admin_user).get("/api/v1/admin/analytics")
    body = assert_contract(response, "/admin/analytics", "get")
    assert body["points"] == 1
    assert body["listings_by_status"]["active"] == 1
    assert body["users"] >= 2


@pytest.mark.django_db
def test_integrations(admin_user, anna, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    assert client_for(anna).get("/api/v1/admin/integrations").status_code == 403
    response = client_for(admin_user).get("/api/v1/admin/integrations")
    items = assert_contract(response, "/admin/integrations", "get")
    statuses = {item["key"]: item["status"] for item in items}
    assert statuses["database"] == "ok"
    assert statuses["redis"] == "ok"
    assert statuses["media"] == "ok"
