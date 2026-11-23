from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Category, Listing


class ListingSerializer(serializers.ModelSerializer):
    category_id = serializers.IntegerField(read_only=True)
    owner_id = serializers.IntegerField(read_only=True)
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
            "size",
            "condition",
            "deal_type",
            "price_points",
            "photos",
            "status",
            "owner_id",
            "rejection_reason",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.ListField(child=serializers.URLField()))
    def get_photos(self, listing):
        return [photo.url for photo in listing.photos.all()]

    def to_representation(self, listing):
        data = super().to_representation(listing)
        # В контракте category_id и condition не nullable — пустые значения не отдаём
        if data["category_id"] is None:
            del data["category_id"]
        if not data["condition"]:
            del data["condition"]
        if not data["rejection_reason"]:
            del data["rejection_reason"]
        return data


class ListingCreateSerializer(serializers.ModelSerializer):
    """ListingCreate из контракта: и для POST /listings, и для PATCH /listings/{id}."""

    category_id = serializers.PrimaryKeyRelatedField(
        source="category", queryset=Category.objects.all(), required=False
    )
    price_points = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    status = serializers.ChoiceField(
        choices=[Listing.Status.DRAFT, Listing.Status.PENDING],
        required=False,
        help_text="draft — черновик, pending — отправить на проверку",
    )

    class Meta:
        model = Listing
        fields = ["title", "description", "category_id", "size", "condition", "deal_type", "price_points", "status"]

    def validate(self, attrs):
        instance = self.instance
        deal_type = attrs.get("deal_type", instance.deal_type if instance else None)
        price = attrs["price_points"] if "price_points" in attrs else (instance.price_points if instance else None)

        if deal_type == Listing.DealType.POINTS:
            if not price:
                raise serializers.ValidationError({"price_points": ["Укажите цену в баллах"]})
            attrs["price_points"] = price
        else:
            attrs["price_points"] = None  # цена бывает только у сделок «за баллы»
        return attrs


class ListingQuerySerializer(serializers.Serializer):
    category_id = serializers.IntegerField(required=False, min_value=1)
    deal_type = serializers.ChoiceField(choices=Listing.DealType.choices, required=False)
    size = serializers.CharField(required=False, max_length=50)
