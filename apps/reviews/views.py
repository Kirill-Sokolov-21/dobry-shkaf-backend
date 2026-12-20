"""Отзывы и рейтинг участников. Оценить можно только того, с кем завершён обмен."""
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.core.exceptions import Conflict
from apps.core.schema import with_errors
from apps.eco.achievements import check_achievements
from apps.exchanges.models import Exchange
from apps.notifications.models import Notification
from apps.notifications.services import notify

from .models import Review

TAG = "Обмены"
SHOWN = 50


class ReviewSerializer(serializers.ModelSerializer):
    exchange_id = serializers.IntegerField(read_only=True)
    author_id = serializers.IntegerField(read_only=True)
    author_name = serializers.CharField(source="author.first_name", read_only=True)
    target_id = serializers.IntegerField(read_only=True)
    target_name = serializers.CharField(source="target.first_name", read_only=True)
    listing_title = serializers.CharField(source="exchange.listing.title", read_only=True)

    class Meta:
        model = Review
        fields = [
            "id", "exchange_id", "listing_title", "author_id", "author_name", "target_id", "target_name",
            "rating", "text", "is_hidden", "created_at",
        ]
        read_only_fields = fields


class ReviewCreateSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    text = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


class ReviewVisibilitySerializer(serializers.Serializer):
    is_hidden = serializers.BooleanField(help_text="true — скрыть отзыв, он перестанет влиять на рейтинг")


class UserReviewsSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    first_name = serializers.CharField()
    avatar_url = serializers.CharField(allow_blank=True)
    rating = serializers.FloatField(allow_null=True, help_text="Средняя оценка; null — отзывов ещё нет")
    reviews_count = serializers.IntegerField()
    exchanges_completed = serializers.IntegerField()
    items = ReviewSerializer(many=True)


def _reviews():
    return Review.objects.select_related("author", "target", "exchange__listing")


class ReviewCreateView(APIView):
    @extend_schema(
        operation_id="postExchangesExchangeidReview",
        tags=[TAG],
        summary="Оставить отзыв о второй стороне обмена",
        description="Только участник завершённого обмена и только один раз (иначе 409).",
        request=ReviewCreateSerializer,
        responses=with_errors({201: ReviewSerializer}, 400, 401, 404, 409),
    )
    def post(self, request, exchangeId):
        serializer = ReviewCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        exchange = (
            Exchange.objects.select_related("listing", "giver", "receiver")
            .filter(Q(giver=user) | Q(receiver=user), pk=exchangeId)
            .first()
        )
        if exchange is None:
            raise NotFound("Обмен не найден")
        if exchange.status != Exchange.Status.COMPLETED:
            raise Conflict("Отзыв можно оставить после завершения обмена")
        target = exchange.receiver if exchange.giver_id == user.pk else exchange.giver
        try:
            with transaction.atomic():
                review = Review.objects.create(
                    exchange=exchange,
                    author=user,
                    target=target,
                    rating=serializer.validated_data["rating"],
                    text=serializer.validated_data["text"].strip(),
                )
        except IntegrityError:
            raise Conflict("Вы уже оставили отзыв по этому обмену") from None
        notify(
            target,
            Notification.Kind.REVIEW,
            f"{user.first_name} оставил(а) вам отзыв: {review.rating} из 5",
            f"/users/{target.pk}",
        )
        check_achievements(user)
        return Response(ReviewSerializer(review).data, status=status.HTTP_201_CREATED)


class UserReviewsView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="getUsersUseridReviews",
        tags=[TAG],
        summary="Рейтинг и отзывы об участнике",
        description=f"Открыто для всех. Из личных данных — только имя и аватар. Последние {SHOWN} отзывов.",
        responses=with_errors({200: UserReviewsSerializer}, 404),
        auth=[],
    )
    def get(self, request, userId):
        user = User.objects.filter(pk=userId, is_active=True).first()
        if user is None:
            raise NotFound("Участник не найден")
        visible = _reviews().filter(target=user, is_hidden=False)
        totals = visible.aggregate(rating=Avg("rating"), count=Count("id"))
        done = Exchange.objects.filter(Q(giver=user) | Q(receiver=user), status=Exchange.Status.COMPLETED).count()
        data = {
            "user_id": user.pk,
            "first_name": user.first_name,
            "avatar_url": user.avatar_url,
            "rating": round(totals["rating"], 1) if totals["count"] else None,
            "reviews_count": totals["count"],
            "exchanges_completed": done,
            "items": visible[:SHOWN],
        }
        return Response(UserReviewsSerializer(data).data)


class MyReviewsView(APIView):
    @extend_schema(
        operation_id="getMeReviews",
        tags=[TAG],
        summary="Отзывы, которые я написал",
        responses=with_errors({200: ReviewSerializer(many=True)}, 401),
    )
    def get(self, request):
        return Response(ReviewSerializer(_reviews().filter(author=request.user), many=True).data)


class AdminReviewListView(GenericAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = ReviewSerializer

    @extend_schema(
        operation_id="getAdminReviews",
        tags=["Администратор"],
        summary="Все отзывы",
        parameters=[
            OpenApiParameter("page", int, description="Номер страницы"),
            OpenApiParameter("page_size", int, description="Записей на странице (до 100)"),
        ],
        responses=with_errors({200: ReviewSerializer(many=True)}, 401, 403),
    )
    def get(self, request):
        page = self.paginate_queryset(_reviews())
        return self.get_paginated_response(ReviewSerializer(page, many=True).data)


class AdminReviewDetailView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        operation_id="patchAdminReviewsReviewid",
        tags=["Администратор"],
        summary="Скрыть или вернуть отзыв",
        request=ReviewVisibilitySerializer,
        responses=with_errors({200: ReviewSerializer}, 400, 401, 403, 404),
    )
    def patch(self, request, reviewId):
        serializer = ReviewVisibilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = _reviews().filter(pk=reviewId).first()
        if review is None:
            raise NotFound("Отзыв не найден")
        review.is_hidden = serializer.validated_data["is_hidden"]
        review.save(update_fields=["is_hidden"])
        return Response(ReviewSerializer(review).data)
