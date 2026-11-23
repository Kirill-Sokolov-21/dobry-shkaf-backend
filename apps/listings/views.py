from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.core.exceptions import Conflict
from apps.core.schema import with_errors

from .models import Listing
from .serializers import ListingQuerySerializer, ListingSerializer, ListingCreateSerializer

TAG = "Объявления"


def _public_or_own(user):
    """Объявления, которые видит пользователь: опубликованные, свои, а админ — все."""
    listings = Listing.objects.prefetch_related("photos")
    if user.is_authenticated and user.is_staff:
        return listings
    if user.is_authenticated:
        return listings.filter(Q(status__in=Listing.PUBLIC_STATUSES) | Q(owner=user))
    return listings.filter(status__in=Listing.PUBLIC_STATUSES)


def get_visible_listing(user, listing_id) -> Listing:
    listing = _public_or_own(user).filter(pk=listing_id).first()
    if listing is None:
        raise NotFound("Объявление не найдено")
    return listing


class _ReadPublicWriteAuthenticated(GenericAPIView):
    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]


class ListingListCreateView(_ReadPublicWriteAuthenticated):
    serializer_class = ListingSerializer

    @extend_schema(
        operation_id="getListings",
        tags=[TAG],
        summary="Каталог объявлений",
        parameters=[
            OpenApiParameter("page", int, description="Номер страницы"),
            OpenApiParameter("page_size", int, description="Записей на странице"),
            OpenApiParameter("category_id", int, description="Категория"),
            OpenApiParameter("deal_type", str, description="Бесплатно / за баллы / обмен"),
            OpenApiParameter("size", str, description="Размер"),
        ],
        responses=with_errors({200: ListingSerializer(many=True)}, 400),
        auth=[],
    )
    def get(self, request):
        query = ListingQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data

        # В каталоге — только одобренные и свободные вещи
        listings = Listing.objects.filter(status=Listing.Status.ACTIVE).prefetch_related("photos")
        if "category_id" in params:
            listings = listings.filter(category_id=params["category_id"])
        if "deal_type" in params:
            listings = listings.filter(deal_type=params["deal_type"])
        if "size" in params:
            listings = listings.filter(size__iexact=params["size"])

        page = self.paginate_queryset(listings)
        return self.get_paginated_response(ListingSerializer(page, many=True).data)

    @extend_schema(
        operation_id="postListings",
        tags=[TAG],
        summary="Создать объявление",
        request=ListingCreateSerializer,
        responses=with_errors({201: ListingSerializer}, 400, 401),
    )
    def post(self, request):
        serializer = ListingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        listing = serializer.save(
            owner=request.user,
            # Новое объявление по умолчанию сразу уходит на проверку
            status=serializer.validated_data.get("status", Listing.Status.PENDING),
        )
        return Response(ListingSerializer(listing).data, status=status.HTTP_201_CREATED)


class ListingDetailView(_ReadPublicWriteAuthenticated):
    serializer_class = ListingSerializer

    @extend_schema(
        operation_id="getListingsListingid",
        tags=[TAG],
        summary="Карточка объявления",
        responses=with_errors({200: ListingSerializer}, 404),
        auth=[],
    )
    def get(self, request, listingId):
        return Response(ListingSerializer(get_visible_listing(request.user, listingId)).data)

    @extend_schema(
        operation_id="patchListingsListingid",
        tags=[TAG],
        summary="Изменить объявление",
        description=(
            "Только владелец. Чтобы отправить черновик на проверку, передайте status = pending. "
            "Если status не передан, изменённое объявление (кроме черновика) снова уходит на проверку."
        ),
        request=ListingCreateSerializer,
        responses=with_errors({200: ListingSerializer}, 400, 401, 403, 404, 409),
    )
    def patch(self, request, listingId):
        listing = get_visible_listing(request.user, listingId)
        if listing.owner_id != request.user.pk:
            raise PermissionDenied("Изменять объявление может только владелец")
        if listing.status in Listing.LOCKED_STATUSES:
            raise Conflict(f"Объявление в статусе «{listing.get_status_display()}» изменить нельзя")

        serializer = ListingCreateSerializer(listing, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        new_status = serializer.validated_data.pop("status", None)
        if new_status is None:
            new_status = Listing.Status.DRAFT if listing.status == Listing.Status.DRAFT else Listing.Status.PENDING
        extra = {"status": new_status}
        if new_status == Listing.Status.PENDING:
            extra["rejection_reason"] = ""
        listing = serializer.save(**extra)
        return Response(ListingSerializer(listing).data)
