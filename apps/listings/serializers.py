from urllib.parse import urlparse

from django.conf import settings
from django.core.files.storage import default_storage
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.points.models import Point

from .models import Category, Listing

PHOTOS_DIR = "listings/"


class SubcategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name"]


class CategorySerializer(serializers.ModelSerializer):
    subcategories = SubcategorySerializer(many=True, read_only=True)

    class Meta:
        model = Category
        fields = ["id", "slug", "name", "subcategories"]


class ListingSerializer(serializers.ModelSerializer):
    category_id = serializers.IntegerField(read_only=True, allow_null=True)
    category = serializers.SlugRelatedField(slug_field="slug", read_only=True, allow_null=True)
    subcategory_id = serializers.IntegerField(read_only=True, allow_null=True)
    subcategory = serializers.SlugRelatedField(slug_field="name", read_only=True, allow_null=True)
    owner_id = serializers.IntegerField(read_only=True)
    collection_point_id = serializers.IntegerField(read_only=True, allow_null=True)
    owner_name = serializers.CharField(source="owner.first_name", read_only=True)
    owner_rating = serializers.SerializerMethodField()
    owner_reviews_count = serializers.SerializerMethodField()
    photos = serializers.SerializerMethodField()
    rejection_reason = serializers.CharField(
        read_only=True, help_text="Причина отказа или блокировки (только если есть)"
    )

    class Meta:
        model = Listing
        fields = [
            "id",
            "title",
            "description",
            "category_id",
            "category",
            "subcategory_id",
            "subcategory",
            "size",
            "condition",
            "city",
            "deal_type",
            "price_points",
            "photos",
            "status",
            "owner_id",
            "owner_name",
            "owner_rating",
            "owner_reviews_count",
            "collection_point_id",
            "created_at",
            "updated_at",
            "rejection_reason",
        ]
        read_only_fields = fields

    def get_owner_rating(self, listing) -> float | None:
        """Средняя оценка владельца; считается в запросе каталога (views._listings)."""
        value = getattr(listing, "owner_rating_avg", None)
        return round(value, 1) if value is not None else None

    def get_owner_reviews_count(self, listing) -> int:
        return getattr(listing, "owner_reviews_total", None) or 0

    @extend_schema_field(serializers.ListField(child=serializers.URLField()))
    def get_photos(self, listing):
        return [photo.url for photo in listing.photos.all()]

    def to_representation(self, listing):
        data = super().to_representation(listing)
        if not data["condition"]:  # в контракте condition — enum без пустой строки
            del data["condition"]
        if not data["rejection_reason"]:
            del data["rejection_reason"]
        return data


def _is_own_upload(url: str) -> bool:
    path = urlparse(url).path
    prefix = f"{settings.MEDIA_URL}{PHOTOS_DIR}"
    if not path.startswith(prefix) or ".." in path:
        return False
    return default_storage.exists(path.removeprefix(settings.MEDIA_URL))


class ListingCreateSerializer(serializers.ModelSerializer):
    """ListingCreate из контракта: и для POST /listings, и для PATCH /listings/{id}."""

    category_id = serializers.PrimaryKeyRelatedField(
        source="category", queryset=Category.objects.filter(parent__isnull=True), required=False, allow_null=True
    )
    subcategory_id = serializers.PrimaryKeyRelatedField(
        source="subcategory",
        queryset=Category.objects.filter(parent__isnull=False),
        required=False,
        allow_null=True,
    )
    price_points = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    # Строка, а не URLField: ссылку проверяет _is_own_upload (наш файл в MEDIA_ROOT),
    # а стандартный валидатор URL отвергает внутренние имена хостов без домена
    photos = serializers.ListField(
        child=serializers.CharField(max_length=500),
        required=False,
        max_length=Listing.MAX_PHOTOS,
        help_text="Ссылки из ответа POST /uploads",
    )
    status = serializers.ChoiceField(
        choices=[Listing.Status.DRAFT, Listing.Status.PENDING, Listing.Status.COMPLETED],
        required=False,
        help_text=(
            "draft — черновик (или скрыть опубликованное), pending — отправить на проверку, "
            "completed — вещь отдана (только для опубликованного)"
        ),
    )
    collection_point_id = serializers.PrimaryKeyRelatedField(
        source="collection_point",
        queryset=Point.objects.filter(is_active=True),
        required=False,
        allow_null=True,
        help_text="Пункт, где удобно передать вещь",
    )

    class Meta:
        model = Listing
        fields = [
            "title",
            "description",
            "category_id",
            "subcategory_id",
            "size",
            "condition",
            "city",
            "deal_type",
            "price_points",
            "photos",
            "status",
            "collection_point_id",
        ]

    def validate_photos(self, urls):
        if any(not _is_own_upload(url) for url in urls):
            raise serializers.ValidationError("Загрузите фото через POST /uploads и передайте ссылки из ответа")
        return urls

    def validate(self, attrs):
        instance = self.instance

        def current(field):
            return attrs[field] if field in attrs else getattr(instance, field, None)

        # Черновик можно сохранить недописанным; на проверку — только с названием
        final_status = attrs.get("status") or (
            Listing.Status.DRAFT if instance is None or instance.status == Listing.Status.DRAFT else Listing.Status.PENDING
        )
        if "status" not in attrs and instance is None:
            final_status = Listing.Status.PENDING
        if final_status == Listing.Status.PENDING and not (current("title") or "").strip():
            raise serializers.ValidationError({"title": ["Укажите название"]})

        category, subcategory = current("category"), current("subcategory")
        if "category" in attrs and "subcategory" not in attrs and subcategory and subcategory.parent_id != (
            category.pk if category else None
        ):
            attrs["subcategory"] = subcategory = None  # сменили категорию — старая подкатегория не подходит
        if subcategory is not None:
            if category is None:
                attrs["category"] = category = subcategory.parent
            elif subcategory.parent_id != category.pk:
                raise serializers.ValidationError({"subcategory_id": ["Подкатегория не относится к выбранной категории"]})

        if current("deal_type") == Listing.DealType.POINTS:
            price = current("price_points")
            if not price:
                raise serializers.ValidationError({"price_points": ["Укажите цену в баллах"]})
            attrs["price_points"] = price
        else:
            attrs["price_points"] = None  # цена бывает только у сделок «за баллы»
        return attrs

    def _save_photos(self, listing, urls):
        if urls is None:
            return
        listing.photos.all().delete()
        listing.photos.bulk_create(
            [listing.photos.model(listing=listing, url=url, position=i) for i, url in enumerate(urls)]
        )

    def create(self, validated_data):
        photos = validated_data.pop("photos", None)
        listing = super().create(validated_data)
        self._save_photos(listing, photos)
        return listing

    def update(self, instance, validated_data):
        photos = validated_data.pop("photos", None)
        listing = super().update(instance, validated_data)
        self._save_photos(listing, photos)
        return listing


class ListingQuerySerializer(serializers.Serializer):
    category_id = serializers.IntegerField(required=False, min_value=1)
    deal_type = serializers.ChoiceField(choices=Listing.DealType.choices, required=False)
    size = serializers.CharField(required=False, max_length=50)
    city = serializers.CharField(required=False, max_length=100)


class UploadSerializer(serializers.Serializer):
    files = serializers.ListField(
        child=serializers.FileField(), min_length=1, max_length=settings.UPLOAD_MAX_FILES
    )


class UploadResultSerializer(serializers.Serializer):
    urls = serializers.ListField(child=serializers.URLField())
