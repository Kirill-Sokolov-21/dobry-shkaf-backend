from django.conf import settings
from django.db import transaction
from django.db.models import Avg, Count, OuterRef, Q, Subquery
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import Conflict
from apps.core.schema import with_errors
from apps.eco.achievements import check_achievements
from apps.exchanges.services import cancel_open_exchanges
from apps.reviews.models import Review

from .models import Category, Favorite, Listing
from .serializers import (
    CategorySerializer,
    ListingCreateSerializer,
    ListingQuerySerializer,
    ListingSerializer,
    UploadResultSerializer,
    UploadSerializer,
)
from .uploads import save_photo

TAG = "Объявления"
RELATED = ("photos",)
SELECT = ("owner", "category", "subcategory")


def _listings():
    visible = Review.objects.filter(target=OuterRef("owner"), is_hidden=False).order_by().values("target")
    return (
        Listing.objects.select_related(*SELECT)
        .prefetch_related(*RELATED)
        .annotate(
            owner_rating_avg=Subquery(visible.annotate(value=Avg("rating")).values("value")),
            owner_reviews_total=Subquery(visible.annotate(value=Count("id")).values("value")),
        )
    )


def _public_or_own(user):
    """Объявления, которые видит пользователь: опубликованные, свои (кроме удалённых), а админ — все."""
    listings = _listings()
    if user.is_authenticated and user.is_staff:
        return listings
    if user.is_authenticated:
        return listings.filter(
            Q(status__in=Listing.PUBLIC_STATUSES) | (Q(owner=user) & ~Q(status=Listing.Status.ARCHIVED))
        )
    return listings.filter(status__in=Listing.PUBLIC_STATUSES)


def get_visible_listing(user, listing_id) -> Listing:
    listing = _public_or_own(user).filter(pk=listing_id).first()
    if listing is None:
        raise NotFound("Объявление не найдено")
    return listing


def _own_editable(user, listing_id) -> Listing:
    listing = get_visible_listing(user, listing_id)
    if listing.owner_id != user.pk:
        raise PermissionDenied("Изменять объявление может только владелец")
    if listing.status in Listing.LOCKED_STATUSES:
        raise Conflict(f"Объявление в статусе «{listing.get_status_display()}» изменить нельзя")
    return listing


class _ReadPublicWriteAuthenticated(GenericAPIView):
    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]


class CategoryListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="getCategories",
        tags=[TAG],
        summary="Категории и подкатегории",
        responses=with_errors({200: CategorySerializer(many=True)}, 400),
        auth=[],
    )
    def get(self, request):
        categories = Category.objects.filter(parent__isnull=True).prefetch_related("subcategories")
        return Response(CategorySerializer(categories, many=True).data)


class UploadView(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(
        operation_id="postUploads",
        tags=[TAG],
        summary="Загрузить фото объявления",
        description=(
            "multipart/form-data, поле files (до 5 файлов, JPEG/PNG/WebP, до 5 МБ каждый). "
            "Полученные ссылки передайте в поле photos при создании или изменении объявления."
        ),
        request={"multipart/form-data": UploadSerializer},
        responses=with_errors({201: UploadResultSerializer}, 400, 401),
    )
    def post(self, request):
        serializer = UploadSerializer(data={"files": request.FILES.getlist("files")})
        serializer.is_valid(raise_exception=True)
        names = [save_photo(upload) for upload in serializer.validated_data["files"]]
        urls = [request.build_absolute_uri(f"{settings.MEDIA_URL}{name}") for name in names]
        return Response({"urls": urls}, status=status.HTTP_201_CREATED)


class ListingListCreateView(_ReadPublicWriteAuthenticated):
    serializer_class = ListingSerializer

    @extend_schema(
        operation_id="getListings",
        tags=[TAG],
        summary="Каталог объявлений",
        parameters=[
            OpenApiParameter("page", int, description="Номер страницы"),
            OpenApiParameter("page_size", int, description="Записей на странице (до 100)"),
            OpenApiParameter("category_id", int, description="Категория"),
            OpenApiParameter("deal_type", str, description="Бесплатно / за баллы / обмен"),
            OpenApiParameter("size", str, description="Размер"),
            OpenApiParameter("city", str, description="Город (часть названия)"),
        ],
        responses=with_errors({200: ListingSerializer(many=True)}, 400),
        auth=[],
    )
    def get(self, request):
        query = ListingQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data

        # В каталоге — только одобренные и ещё не отданные вещи
        listings = _listings().filter(status=Listing.Status.ACTIVE)
        if "category_id" in params:
            listings = listings.filter(category_id=params["category_id"])
        if "deal_type" in params:
            listings = listings.filter(deal_type=params["deal_type"])
        if "size" in params:
            listings = listings.filter(size__iexact=params["size"])
        if "city" in params:
            listings = listings.filter(city__icontains=params["city"])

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
        with transaction.atomic():
            listing = serializer.save(
                owner=request.user,
                # Новое объявление по умолчанию сразу уходит на проверку
                status=serializer.validated_data.get("status", Listing.Status.PENDING),
            )
        return Response(ListingSerializer(_listings().get(pk=listing.pk)).data, status=status.HTTP_201_CREATED)


class MyListingsView(GenericAPIView):
    serializer_class = ListingSerializer

    @extend_schema(
        operation_id="getMeListings",
        tags=[TAG],
        summary="Мои объявления",
        description="Все мои объявления в любом статусе, кроме удалённых.",
        parameters=[
            OpenApiParameter("page", int, description="Номер страницы"),
            OpenApiParameter("page_size", int, description="Записей на странице (до 100)"),
        ],
        responses=with_errors({200: ListingSerializer(many=True)}, 401),
    )
    def get(self, request):
        listings = _listings().filter(owner=request.user).exclude(status=Listing.Status.ARCHIVED)
        page = self.paginate_queryset(listings)
        return self.get_paginated_response(ListingSerializer(page, many=True).data)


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
        wanted = request.data.get("status") if isinstance(request.data, dict) else None
        listing = get_visible_listing(request.user, listingId)
        if listing.owner_id != request.user.pk:
            raise PermissionDenied("Изменять объявление может только владелец")

        # «Опубликовать снова» отданную вещь: объявление снова уходит на проверку
        if listing.status == Listing.Status.COMPLETED and wanted == Listing.Status.PENDING and len(request.data) == 1:
            listing.status = Listing.Status.PENDING
            listing.rejection_reason = ""
            listing.save(update_fields=["status", "rejection_reason", "updated_at"])
            return Response(ListingSerializer(_listings().get(pk=listing.pk)).data)

        # «Завершить»: владелец отдал вещь сам — объявление уходит из каталога
        if wanted == Listing.Status.COMPLETED:
            if listing.status != Listing.Status.ACTIVE or len(request.data) != 1:
                raise Conflict("Завершить можно только опубликованное объявление")
            with transaction.atomic():
                cancel_open_exchanges(listing)
                listing.status = Listing.Status.COMPLETED
                listing.save(update_fields=["status", "updated_at"])
            return Response(ListingSerializer(_listings().get(pk=listing.pk)).data)

        listing = _own_editable(request.user, listingId)
        serializer = ListingCreateSerializer(listing, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        new_status = serializer.validated_data.pop("status", None)
        if new_status is None:
            new_status = Listing.Status.DRAFT if listing.status == Listing.Status.DRAFT else Listing.Status.PENDING
        extra = {"status": new_status}
        if new_status == Listing.Status.PENDING:
            extra["rejection_reason"] = ""
        with transaction.atomic():
            serializer.save(**extra)
            # После правки объявление снова уходит на проверку (или в черновик) и пропадает из
            # каталога, поэтому открытые обмены по старой версии отменяем
            cancel_open_exchanges(listing)
        return Response(ListingSerializer(_listings().get(pk=listing.pk)).data)

    @extend_schema(
        operation_id="deleteListingsListingid",
        tags=[TAG],
        summary="Удалить объявление",
        description="Только владелец. Объявление скрывается отовсюду, открытые обмены по нему отменяются.",
        responses=with_errors({204: None}, 401, 403, 404, 409),
    )
    def delete(self, request, listingId):
        listing = get_visible_listing(request.user, listingId)
        if listing.owner_id != request.user.pk:
            raise PermissionDenied("Удалить объявление может только владелец")
        if listing.status == Listing.Status.COMPLETED:
            raise Conflict("Вещь уже отдана — такое объявление удалить нельзя")
        with transaction.atomic():
            cancel_open_exchanges(listing)
            listing.status = Listing.Status.ARCHIVED
            listing.save(update_fields=["status", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Избранное (лайки) -------------------------------------------------------


class FavoriteStateSerializer(serializers.Serializer):
    listing_id = serializers.IntegerField()
    is_favorite = serializers.BooleanField()
    likes = serializers.IntegerField(help_text="Сколько всего участников отметили объявление")


def _favorite_state(user, listing):
    return {
        "listing_id": listing.pk,
        "is_favorite": Favorite.objects.filter(user=user, listing=listing).exists(),
        "likes": Favorite.objects.filter(listing=listing).count(),
    }


class FavoriteView(APIView):
    @extend_schema(
        operation_id="putListingsListingidFavorite",
        tags=[TAG],
        summary="Добавить в избранное (лайк)",
        request=None,
        responses=with_errors({200: FavoriteStateSerializer}, 401, 404),
    )
    def put(self, request, listingId):
        listing = get_visible_listing(request.user, listingId)
        Favorite.objects.get_or_create(user=request.user, listing=listing)
        check_achievements(request.user)
        return Response(_favorite_state(request.user, listing))

    @extend_schema(
        operation_id="deleteListingsListingidFavorite",
        tags=[TAG],
        summary="Убрать из избранного",
        responses=with_errors({200: FavoriteStateSerializer}, 401, 404),
    )
    def delete(self, request, listingId):
        listing = get_visible_listing(request.user, listingId)
        Favorite.objects.filter(user=request.user, listing=listing).delete()
        return Response(_favorite_state(request.user, listing))


class MyFavoritesView(GenericAPIView):
    serializer_class = ListingSerializer

    @extend_schema(
        operation_id="getMeFavorites",
        tags=["Профиль"],
        summary="Избранные объявления",
        description="Объявления, которые я отметил сердечком (только опубликованные и отданные). Сначала новые лайки.",
        parameters=[
            OpenApiParameter("page", int, description="Номер страницы"),
            OpenApiParameter("page_size", int, description="Записей на странице (до 100)"),
        ],
        responses=with_errors({200: ListingSerializer(many=True)}, 401),
    )
    def get(self, request):
        listings = (
            _listings()
            .filter(favorites__user=request.user, status__in=Listing.PUBLIC_STATUSES)
            .order_by("-favorites__created_at")
        )
        page = self.paginate_queryset(listings)
        return self.get_paginated_response(ListingSerializer(page, many=True).data)
