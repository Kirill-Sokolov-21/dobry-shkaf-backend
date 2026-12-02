from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from apps.core.schema import with_errors
from apps.listings.models import Listing
from apps.listings.serializers import ListingSerializer

from .models import ModerationDecision
from .services import decide

TAG = "Администратор"


class AdminListingQuerySerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Listing.Status.choices, required=False, default=Listing.Status.PENDING)


class ListingDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=ModerationDecision.Decision.choices)
    reason = serializers.CharField(
        required=False, allow_blank=True, max_length=1000, help_text="Причина (для reject и block)"
    )

    def validate(self, attrs):
        reason = attrs.get("reason", "").strip()
        if attrs["decision"] != ModerationDecision.Decision.APPROVE and not reason:
            raise serializers.ValidationError({"reason": ["Укажите причину"]})
        attrs["reason"] = reason
        return attrs


class AdminListingListView(GenericAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = ListingSerializer

    @extend_schema(
        operation_id="getAdminListings",
        tags=[TAG],
        summary="Объявления на проверке",
        description="Сначала самые старые — в порядке очереди.",
        parameters=[
            OpenApiParameter("page", int, description="Номер страницы"),
            OpenApiParameter("page_size", int, description="Записей на странице"),
            OpenApiParameter("status", str, description="Статус объявлений", default="pending"),
        ],
        responses=with_errors({200: ListingSerializer(many=True)}, 400, 401, 403),
    )
    def get(self, request):
        query = AdminListingQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        listings = (
            Listing.objects.filter(status=query.validated_data["status"])
            .select_related("owner", "category", "subcategory")
            .prefetch_related("photos")
            .order_by("created_at", "id")
        )
        page = self.paginate_queryset(listings)
        return self.get_paginated_response(ListingSerializer(page, many=True).data)


class ListingDecisionView(GenericAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = ListingDecisionSerializer

    @extend_schema(
        operation_id="postAdminListingsListingidDecision",
        tags=[TAG],
        summary="Одобрить, отклонить или заблокировать",
        request=ListingDecisionSerializer,
        responses=with_errors({200: ListingSerializer}, 400, 401, 403, 404, 409),
    )
    def post(self, request, listingId):
        serializer = ListingDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        listing = decide(listingId, request.user, **serializer.validated_data)
        return Response(ListingSerializer(listing).data)
