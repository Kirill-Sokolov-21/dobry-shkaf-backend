import pytest
import pytest_asyncio
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.test import override_settings

from apps.chat.models import Chat, Message

from .conftest import client_for
from .contract import assert_contract

CHATS = "/chats"
MESSAGES = "/chats/{chatId}/messages"


@pytest.mark.django_db
class TestChatApi:
    def test_start_chat_then_get_existing(self, anna, boris, make_listing):
        listing = make_listing(anna)
        client = client_for(boris)

        created = client.post("/api/v1/chats", {"listing_id": listing.pk}, format="json")
        assert created.status_code == 201
        body = assert_contract(created, CHATS, "post")
        assert body["listing_id"] == listing.pk
        assert body["partner_name"] == "Анна"

        again = client.post("/api/v1/chats", {"listing_id": listing.pk}, format="json")
        assert again.status_code == 200
        assert_contract(again, CHATS, "post")
        assert again.json()["id"] == body["id"]
        assert Chat.objects.count() == 1

    def test_owner_cannot_chat_with_self(self, anna, make_listing):
        response = client_for(anna).post("/api/v1/chats", {"listing_id": make_listing(anna).pk}, format="json")
        assert response.status_code == 400
        assert_contract(response, CHATS, "post")

    @pytest.mark.parametrize("status", ["draft", "pending", "blocked"])
    def test_cannot_chat_about_unpublished(self, anna, boris, make_listing, status):
        listing = make_listing(anna, status=status)
        response = client_for(boris).post("/api/v1/chats", {"listing_id": listing.pk}, format="json")
        assert response.status_code == 404

    def test_guest_cannot_chat(self, guest, anna, make_listing):
        response = guest.post("/api/v1/chats", {"listing_id": make_listing(anna).pk}, format="json")
        assert response.status_code == 401

    def test_messages_flow(self, anna, boris, make_listing):
        listing = make_listing(anna)
        chat_id = client_for(boris).post("/api/v1/chats", {"listing_id": listing.pk}, format="json").json()["id"]
        url = f"/api/v1/chats/{chat_id}/messages"

        sent = client_for(boris).post(url, {"text": "Здравствуйте! Куртка ещё есть?"}, format="json")
        assert sent.status_code == 201
        body = assert_contract(sent, MESSAGES, "post")
        assert body["sender_id"] == boris.pk

        client_for(anna).post(url, {"text": "Да, есть"}, format="json")

        history = client_for(anna).get(url)
        body = assert_contract(history, MESSAGES, "get")
        assert [m["text"] for m in body] == ["Да, есть", "Здравствуйте! Куртка ещё есть?"]
        assert history["X-Total-Count"] == "2"

        anna_chats = assert_contract(client_for(anna).get("/api/v1/chats"), CHATS, "get")
        assert anna_chats == [{"id": chat_id, "listing_id": listing.pk, "partner_name": "Борис", "last_message": "Да, есть"}]
        boris_chats = client_for(boris).get("/api/v1/chats").json()
        assert boris_chats[0]["partner_name"] == "Анна"

    def test_chats_sorted_by_last_message(self, anna, boris, make_listing):
        first = make_listing(anna, title="Первое")
        second = make_listing(anna, title="Второе")
        client = client_for(boris)
        chat1 = client.post("/api/v1/chats", {"listing_id": first.pk}, format="json").json()["id"]
        chat2 = client.post("/api/v1/chats", {"listing_id": second.pk}, format="json").json()["id"]
        client.post(f"/api/v1/chats/{chat2}/messages", {"text": "раз"}, format="json")
        client.post(f"/api/v1/chats/{chat1}/messages", {"text": "два"}, format="json")

        assert [c["id"] for c in client.get("/api/v1/chats").json()] == [chat1, chat2]

    def test_stranger_has_no_access(self, anna, boris, make_user, make_listing):
        chat_id = client_for(boris).post(
            "/api/v1/chats", {"listing_id": make_listing(anna).pk}, format="json"
        ).json()["id"]
        stranger = client_for(make_user("Вера"))
        url = f"/api/v1/chats/{chat_id}/messages"

        response = stranger.get(url)
        assert response.status_code == 404
        assert_contract(response, MESSAGES, "get")
        assert stranger.post(url, {"text": "Привет"}, format="json").status_code == 404
        assert stranger.get("/api/v1/chats").json() == []
        assert not Message.objects.exists()

    @pytest.mark.parametrize("text", ["", "   ", "x" * 4001])
    def test_message_validation(self, anna, boris, make_listing, text):
        chat_id = client_for(boris).post(
            "/api/v1/chats", {"listing_id": make_listing(anna).pk}, format="json"
        ).json()["id"]
        response = client_for(boris).post(f"/api/v1/chats/{chat_id}/messages", {"text": text}, format="json")
        assert response.status_code == 400
        assert_contract(response, MESSAGES, "post")


# --- WebSocket /ws/chat/?token=... -----------------------------------------

IN_MEMORY = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}


@sync_to_async
def _setup_chat():
    from rest_framework.authtoken.models import Token

    from apps.accounts.models import User
    from apps.listings.models import Listing

    anna = User.objects.create_user(phone="+79990000101", password="Strong-pass-123", first_name="Анна")
    boris = User.objects.create_user(phone="+79990000102", password="Strong-pass-123", first_name="Борис")
    listing = Listing.objects.create(owner=anna, title="Куртка", deal_type="free", status="active")
    chat = Chat.objects.create(listing=listing, initiator=boris)
    return chat, Token.objects.create(user=anna).key, boris


def _application():
    from config.asgi import application

    return application


@pytest_asyncio.fixture
async def _close_thread_connections():
    """sync_to_async выполняет запросы в отдельном потоке — его соединение с БД закрываем сами,
    иначе pytest-django не сможет удалить тестовую базу."""
    yield
    from django.db import connections

    await sync_to_async(connections.close_all)()


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("_close_thread_connections")
@override_settings(CHANNEL_LAYERS=IN_MEMORY)
async def test_websocket_delivers_new_message():
    chat, anna_token, boris = await _setup_chat()
    socket = WebsocketCommunicator(_application(), f"/ws/chat/?token={anna_token}")
    connected, _ = await socket.connect()
    assert connected

    response = await sync_to_async(
        lambda: client_for(boris).post(f"/api/v1/chats/{chat.pk}/messages", {"text": "Привет!"}, format="json")
    )()
    assert response.status_code == 201

    event = await socket.receive_json_from(timeout=3)
    assert event["type"] == "message.new"
    assert event["chat_id"] == chat.pk
    assert event["message"]["text"] == "Привет!"
    assert event["message"]["sender_id"] == boris.pk
    assert event["message"]["id"] == response.json()["id"]

    await socket.send_json_to({"type": "ping"})
    assert await socket.receive_json_from(timeout=3) == {"type": "pong"}
    await socket.disconnect()


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("_close_thread_connections")
@pytest.mark.parametrize("query", ["", "?token=wrong"])
async def test_websocket_rejects_without_valid_token(query):
    socket = WebsocketCommunicator(_application(), f"/ws/chat/{query}")
    connected, code = await socket.connect()
    assert not connected
    assert code == 4401
