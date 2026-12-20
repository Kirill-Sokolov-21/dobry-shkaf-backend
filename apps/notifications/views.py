from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import Conflict
from apps.core.schema import with_errors
from apps.listings.models import Category, Listing

from .models import ListingSubscription, Notification

LIMIT = 30
MAX_SUBSCRIPTIONS = 20


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "kind", "text", "url", "is_read", "created_at"]
        read_only_fields = fields


class NotificationsInfoSerializer(serializers.Serializer):
    unread = serializers.IntegerField(help_text="Сколько непрочитанных")
    items = NotificationSerializer(many=True)


def _info(user):
    items = Notification.objects.filter(user=user)[:LIMIT]
    unread = Notification.objects.filter(user=user, is_read=False).count()
    return {"unread": unread, "items": NotificationSerializer(items, many=True).data}


class MyNotificationsView(APIView):
    @extend_schema(
        operation_id="getMeNotifications",
        tags=["Профиль"],
        summary="Мои уведомления",
        description="Последние 30 уведомлений и число непрочитанных.",
        responses=with_errors({200: NotificationsInfoSerializer}, 401),
    )
    def get(self, request):
        return Response(_info(request.user))


class ReadNotificationsView(APIView):
    @extend_schema(
        operation_id="postMeNotificationsRead",
        tags=["Профиль"],
        summary="Отметить все уведомления прочитанными",
        request=None,
        responses=with_errors({200: NotificationsInfoSerializer}, 401),
    )
    def post(self, request):
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response(_info(request.user))


# --- Подписки на новые объявления ------------------------------------------------


class SubscriptionSerializer(serializers.ModelSerializer):
    category_id = serializers.PrimaryKeyRelatedField(
        source="category",
        queryset=Category.objects.filter(parent__isnull=True),
        required=False,
        allow_null=True,
        help_text="null — любая категория",
    )
    category_name = serializers.SerializerMethodField()
    deal_type = serializers.ChoiceField(
        choices=Listing.DealType.choices, required=False, allow_blank=True, default="", help_text="Пусто — любой формат"
    )

    class Meta:
        model = ListingSubscription
        fields = ["id", "category_id", "category_name", "deal_type", "size", "city", "created_at"]
        read_only_fields = ["id", "created_at"]

    def get_category_name(self, subscription) -> str:
        return subscription.category.name if subscription.category else ""


class SubscriptionListView(APIView):
    @extend_schema(
        operation_id="getMeSubscriptions",
        tags=["Профиль"],
        summary="Мои подписки на объявления",
        responses=with_errors({200: SubscriptionSerializer(many=True)}, 401),
    )
    def get(self, request):
        items = ListingSubscription.objects.filter(user=request.user).select_related("category")
        return Response(SubscriptionSerializer(items, many=True).data)

    @extend_schema(
        operation_id="postMeSubscriptions",
        tags=["Профиль"],
        summary="Подписаться на новые объявления",
        description=(
            "Когда модератор одобрит подходящее объявление, придёт уведомление. "
            f"Пустые поля — «любое». Не больше {MAX_SUBSCRIPTIONS} подписок, одинаковые нельзя (409)."
        ),
        request=SubscriptionSerializer,
        responses=with_errors({201: SubscriptionSerializer}, 400, 401, 409),
    )
    def post(self, request):
        serializer = SubscriptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        mine = ListingSubscription.objects.filter(user=request.user)
        if mine.count() >= MAX_SUBSCRIPTIONS:
            raise Conflict(f"Можно завести не больше {MAX_SUBSCRIPTIONS} подписок")
        if mine.filter(
            category=data.get("category"),
            deal_type=data["deal_type"],
            size__iexact=data.get("size", ""),
            city__iexact=data.get("city", ""),
        ).exists():
            raise Conflict("Такая подписка уже есть")
        subscription = serializer.save(user=request.user)
        return Response(SubscriptionSerializer(subscription).data, status=status.HTTP_201_CREATED)


class SubscriptionDetailView(APIView):
    @extend_schema(
        operation_id="deleteMeSubscriptionsSubscriptionid",
        tags=["Профиль"],
        summary="Отписаться",
        responses=with_errors({204: None}, 401, 404),
    )
    def delete(self, request, subscriptionId):
        deleted, _ = ListingSubscription.objects.filter(user=request.user, pk=subscriptionId).delete()
        if not deleted:
            raise NotFound("Подписка не найдена")
        return Response(status=status.HTTP_204_NO_CONTENT)
