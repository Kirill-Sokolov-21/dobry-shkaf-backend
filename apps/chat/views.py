from django.db import IntegrityError, transaction
from django.db.models import F, OuterRef, Q, Subquery
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors
from apps.listings.models import Listing

from .models import Chat, Message
from .realtime import broadcast_message
from .serializers import ChatCreateSerializer, ChatSerializer, MessageCreateSerializer, MessageSerializer

TAG = "Чат"


def _my_chats(user):
    return Chat.objects.filter(Q(initiator=user) | Q(listing__owner=user)).select_related(
        "listing__owner", "initiator"
    )


class ChatListCreateView(APIView):
    @extend_schema(
        operation_id="getChats",
        tags=[TAG],
        summary="Мои диалоги",
        responses=with_errors({200: ChatSerializer(many=True)}, 401),
    )
    def get(self, request):
        last_text = Message.objects.filter(chat=OuterRef("pk")).order_by("-created_at", "-id").values("text")[:1]
        chats = (
            _my_chats(request.user)
            .annotate(last_text=Subquery(last_text))
            .order_by(F("last_message_at").desc(nulls_last=True), "-created_at", "-id")
        )
        return Response(ChatSerializer(chats, many=True, context={"request": request}).data)

    @extend_schema(
        operation_id="postChats",
        tags=[TAG],
        summary="Начать диалог по объявлению",
        request=ChatCreateSerializer,
        responses=with_errors({200: ChatSerializer, 201: ChatSerializer}, 400, 401, 404),
    )
    def post(self, request):
        serializer = ChatCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        listing = Listing.objects.filter(
            pk=serializer.validated_data["listing_id"], status__in=Listing.PUBLIC_STATUSES
        ).first()
        if listing is None:
            raise NotFound("Объявление не найдено")
        if listing.owner_id == request.user.pk:
            raise ValidationError({"listing_id": ["Нельзя начать диалог по своему объявлению"]})

        try:
            with transaction.atomic():
                chat, created = Chat.objects.get_or_create(listing=listing, initiator=request.user)
        except IntegrityError:  # диалог только что создан параллельным запросом
            chat, created = Chat.objects.get(listing=listing, initiator=request.user), False
        data = ChatSerializer(chat, context={"request": request}).data
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class ChatMessagesView(GenericAPIView):
    serializer_class = MessageSerializer

    def _get_chat(self, chat_id):
        chat = _my_chats(self.request.user).filter(pk=chat_id).first()
        if chat is None:
            raise NotFound("Диалог не найден")
        return chat

    @extend_schema(
        operation_id="getChatsChatidMessages",
        tags=[TAG],
        summary="Сообщения диалога",
        description="Сначала новые: страница 1 — последние сообщения.",
        parameters=[
            OpenApiParameter("page", int, description="Номер страницы"),
            OpenApiParameter("page_size", int, description="Записей на странице"),
        ],
        responses=with_errors({200: MessageSerializer(many=True)}, 401, 404),
    )
    def get(self, request, chatId):
        chat = self._get_chat(chatId)
        page = self.paginate_queryset(chat.messages.order_by("-created_at", "-id"))
        return self.get_paginated_response(MessageSerializer(page, many=True).data)

    @extend_schema(
        operation_id="postChatsChatidMessages",
        tags=[TAG],
        summary="Отправить сообщение",
        request=MessageCreateSerializer,
        responses=with_errors({201: MessageSerializer}, 400, 401, 404),
    )
    def post(self, request, chatId):
        chat = self._get_chat(chatId)
        serializer = MessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            message = Message.objects.create(chat=chat, sender=request.user, text=serializer.validated_data["text"])
            Chat.objects.filter(pk=chat.pk).update(last_message_at=message.created_at)
            recipients = chat.participant_ids
            transaction.on_commit(lambda: broadcast_message(message, recipients))
        return Response(MessageSerializer(message).data, status=status.HTTP_201_CREATED)
