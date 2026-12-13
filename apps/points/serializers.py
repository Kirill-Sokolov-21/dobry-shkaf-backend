from django.contrib.gis.geos import Point as GeoPoint
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.listings.models import Category

from .models import Point
from .services import is_open


class PointSerializer(serializers.ModelSerializer):
    latitude = serializers.SerializerMethodField()
    longitude = serializers.SerializerMethodField()
    is_open_now = serializers.SerializerMethodField()
    distance_km = serializers.SerializerMethodField()
    exchange_formats = serializers.ListField(
        child=serializers.ChoiceField(choices=Point.ExchangeFormat.choices), read_only=True
    )
    categories = serializers.SlugRelatedField(
        source="accepted_categories", slug_field="slug", many=True, read_only=True
    )

    class Meta:
        model = Point
        fields = [
            "id",
            "name",
            "city",
            "address",
            "description",
            "phone",
            "email",
            "latitude",
            "longitude",
            "work_hours",
            "is_open_now",
            "has_ramp",
            "has_parking",
            "exchange_formats",
            "categories",
            "distance_km",
        ]

    @extend_schema_field(serializers.FloatField())
    def get_latitude(self, point):
        return point.latitude

    @extend_schema_field(serializers.FloatField())
    def get_longitude(self, point):
        return point.longitude

    @extend_schema_field(serializers.BooleanField())
    def get_is_open_now(self, point):
        moment = self.context.get("now") or timezone.localtime()
        return is_open(point.schedule.all(), moment)

    @extend_schema_field(serializers.FloatField(required=False))
    def get_distance_km(self, point):
        distance = getattr(point, "distance", None)
        return round(distance.km, 3) if distance is not None else None

    def to_representation(self, point):
        data = super().to_representation(point)
        if data["distance_km"] is None:  # расстояние есть, только если переданы lat и lng
            del data["distance_km"]
        return data


class PointWriteSerializer(serializers.ModelSerializer):
    """PointWrite: создание (администратор) и изменение (администратор или организатор пункта)."""

    latitude = serializers.FloatField(min_value=-90, max_value=90, write_only=True)
    longitude = serializers.FloatField(min_value=-180, max_value=180, write_only=True)
    exchange_formats = serializers.ListField(
        child=serializers.ChoiceField(choices=Point.ExchangeFormat.choices), required=False
    )
    categories = serializers.SlugRelatedField(
        source="accepted_categories",
        slug_field="slug",
        many=True,
        required=False,
        queryset=Category.objects.filter(parent__isnull=True),
        help_text="Коды (slug) принимаемых категорий",
    )

    class Meta:
        model = Point
        fields = [
            "name",
            "city",
            "address",
            "description",
            "phone",
            "email",
            "latitude",
            "longitude",
            "work_hours",
            "has_ramp",
            "has_parking",
            "exchange_formats",
            "categories",
        ]

    def validate(self, attrs):
        instance = self.instance
        has_lat, has_lng = "latitude" in attrs, "longitude" in attrs
        if instance is None and not (has_lat and has_lng):
            raise serializers.ValidationError("Укажите координаты пункта (latitude и longitude)")
        if has_lat != has_lng:
            raise serializers.ValidationError("Передайте latitude и longitude вместе")
        if has_lat:
            attrs["location"] = GeoPoint(attrs.pop("longitude"), attrs.pop("latitude"), srid=4326)
        return attrs


class PointQuerySerializer(serializers.Serializer):
    category_id = serializers.IntegerField(required=False, min_value=1)
    exchange_format = serializers.ChoiceField(choices=Point.ExchangeFormat.choices, required=False)
    open_now = serializers.BooleanField(required=False, default=False)
    lat = serializers.FloatField(required=False, min_value=-90, max_value=90)
    lng = serializers.FloatField(required=False, min_value=-180, max_value=180)
    radius_km = serializers.FloatField(required=False, min_value=0.01, max_value=500)

    def validate(self, attrs):
        has_lat, has_lng = "lat" in attrs, "lng" in attrs
        if has_lat != has_lng:
            raise serializers.ValidationError("Передайте lat и lng вместе")
        if "radius_km" in attrs and not has_lat:
            raise serializers.ValidationError("Для radius_km нужны lat и lng")
        return attrs
