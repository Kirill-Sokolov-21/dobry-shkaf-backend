"""Информационный модуль: статьи и акции. Читают все, пишет администратор."""
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors
from apps.notifications.subscriptions import send_promotion_reminders
from apps.points.models import Point

from .models import Article, Promotion

TAG = "Информация"
ADMIN_TAG = "Администратор"
PAGING = [
    OpenApiParameter("page", int, description="Номер страницы"),
    OpenApiParameter("page_size", int, description="Записей на странице (до 100)"),
]


class ArticleShortSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Article
        fields = ["id", "title", "category", "category_name", "summary", "is_published", "created_at"]
        read_only_fields = fields


class ArticleSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Article
        fields = [
            "id", "title", "category", "category_name", "summary", "body", "is_published", "created_at", "updated_at",
        ]
        read_only_fields = fields


class ArticleWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Article
        fields = ["title", "category", "summary", "body", "is_published"]


class PromotionSerializer(serializers.ModelSerializer):
    point_id = serializers.IntegerField(read_only=True, allow_null=True)
    point_name = serializers.SerializerMethodField()
    place = serializers.SerializerMethodField(help_text="Адрес пункта или место, указанное в акции")

    class Meta:
        model = Promotion
        fields = [
            "id", "title", "description", "point_id", "point_name", "place", "starts_at", "ends_at", "is_published",
        ]
        read_only_fields = fields

    def get_point_name(self, promotion) -> str:
        return promotion.point.name if promotion.point else ""

    def get_place(self, promotion) -> str:
        if promotion.place or promotion.point is None:
            return promotion.place
        return ", ".join(part for part in (promotion.point.city, promotion.point.address) if part)


class PromotionWriteSerializer(serializers.ModelSerializer):
    point_id = serializers.PrimaryKeyRelatedField(
        source="point", queryset=Point.objects.filter(is_active=True), required=False, allow_null=True
    )

    class Meta:
        model = Promotion
        fields = ["title", "description", "point_id", "place", "starts_at", "ends_at", "is_published"]

    def validate(self, attrs):
        starts = attrs.get("starts_at", getattr(self.instance, "starts_at", None))
        ends = attrs.get("ends_at", getattr(self.instance, "ends_at", None))
        if starts and ends and ends <= starts:
            raise serializers.ValidationError({"ends_at": ["Конец акции должен быть позже начала"]})
        return attrs


def _get(model, pk, message, **filters):
    item = model.objects.filter(pk=pk, **filters).first()
    if item is None:
        raise NotFound(message)
    return item


# --- Для всех ------------------------------------------------------------------


class ArticleListView(GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = ArticleShortSerializer

    @extend_schema(
        operation_id="getArticles",
        tags=[TAG],
        summary="Статьи",
        parameters=[
            OpenApiParameter("category", str, description="Рубрика: guide, prepare, care или eco"),
            OpenApiParameter("q", str, description="Поиск по заголовку и краткому описанию"),
            *PAGING,
        ],
        responses=with_errors({200: ArticleShortSerializer(many=True)}, 400),
        auth=[],
    )
    def get(self, request):
        articles = Article.objects.filter(is_published=True)
        if category := request.query_params.get("category"):
            articles = articles.filter(category=category)
        if q := request.query_params.get("q", "").strip():
            articles = articles.filter(Q(title__icontains=q) | Q(summary__icontains=q))
        page = self.paginate_queryset(articles)
        return self.get_paginated_response(ArticleShortSerializer(page, many=True).data)


class ArticleDetailView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="getArticlesArticleid",
        tags=[TAG],
        summary="Статья целиком",
        responses=with_errors({200: ArticleSerializer}, 404),
        auth=[],
    )
    def get(self, request, articleId):
        return Response(ArticleSerializer(_get(Article, articleId, "Статья не найдена", is_published=True)).data)


class PromotionListView(GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = PromotionSerializer

    @extend_schema(
        operation_id="getPromotions",
        tags=[TAG],
        summary="Ближайшие акции",
        description="Опубликованные акции, которые идут сейчас или ещё не начались. Сначала ближайшие.",
        parameters=PAGING,
        responses=with_errors({200: PromotionSerializer(many=True)}, 400),
        auth=[],
    )
    def get(self, request):
        promotions = Promotion.objects.select_related("point").filter(is_published=True, ends_at__gte=timezone.now())
        page = self.paginate_queryset(promotions)
        return self.get_paginated_response(PromotionSerializer(page, many=True).data)


# --- Администратор ---------------------------------------------------------------


class AdminArticleListView(GenericAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = ArticleSerializer

    @extend_schema(
        operation_id="getAdminArticles",
        tags=[ADMIN_TAG],
        summary="Все статьи, включая черновики",
        parameters=PAGING,
        responses=with_errors({200: ArticleSerializer(many=True)}, 401, 403),
    )
    def get(self, request):
        page = self.paginate_queryset(Article.objects.all())
        return self.get_paginated_response(ArticleSerializer(page, many=True).data)

    @extend_schema(
        operation_id="postAdminArticles",
        tags=[ADMIN_TAG],
        summary="Создать статью",
        request=ArticleWriteSerializer,
        responses=with_errors({201: ArticleSerializer}, 400, 401, 403),
    )
    def post(self, request):
        serializer = ArticleWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        article = serializer.save(author=request.user)
        return Response(ArticleSerializer(article).data, status=status.HTTP_201_CREATED)


class AdminArticleDetailView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        operation_id="patchAdminArticlesArticleid",
        tags=[ADMIN_TAG],
        summary="Изменить статью",
        request=ArticleWriteSerializer,
        responses=with_errors({200: ArticleSerializer}, 400, 401, 403, 404),
    )
    def patch(self, request, articleId):
        article = _get(Article, articleId, "Статья не найдена")
        serializer = ArticleWriteSerializer(article, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(ArticleSerializer(serializer.save()).data)

    @extend_schema(
        operation_id="deleteAdminArticlesArticleid",
        tags=[ADMIN_TAG],
        summary="Удалить статью",
        responses=with_errors({204: None}, 401, 403, 404),
    )
    def delete(self, request, articleId):
        _get(Article, articleId, "Статья не найдена").delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminPromotionListView(GenericAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = PromotionSerializer

    @extend_schema(
        operation_id="getAdminPromotions",
        tags=[ADMIN_TAG],
        summary="Все акции, включая прошедшие",
        parameters=PAGING,
        responses=with_errors({200: PromotionSerializer(many=True)}, 401, 403),
    )
    def get(self, request):
        page = self.paginate_queryset(Promotion.objects.select_related("point").order_by("-starts_at", "-id"))
        return self.get_paginated_response(PromotionSerializer(page, many=True).data)

    @extend_schema(
        operation_id="postAdminPromotions",
        tags=[ADMIN_TAG],
        summary="Создать акцию",
        description="Если акция начнётся в ближайшие сутки, подписчики сразу получат напоминание.",
        request=PromotionWriteSerializer,
        responses=with_errors({201: PromotionSerializer}, 400, 401, 403),
    )
    def post(self, request):
        serializer = PromotionWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        promotion = serializer.save()
        send_promotion_reminders()
        return Response(PromotionSerializer(promotion).data, status=status.HTTP_201_CREATED)


class AdminPromotionDetailView(APIView):
    permission_classes = [IsAdminUser]

    @extend_schema(
        operation_id="patchAdminPromotionsPromotionid",
        tags=[ADMIN_TAG],
        summary="Изменить акцию",
        request=PromotionWriteSerializer,
        responses=with_errors({200: PromotionSerializer}, 400, 401, 403, 404),
    )
    def patch(self, request, promotionId):
        promotion = _get(Promotion, promotionId, "Акция не найдена")
        serializer = PromotionWriteSerializer(promotion, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        promotion = serializer.save()
        send_promotion_reminders()
        return Response(PromotionSerializer(promotion).data)

    @extend_schema(
        operation_id="deleteAdminPromotionsPromotionid",
        tags=[ADMIN_TAG],
        summary="Удалить акцию",
        responses=with_errors({204: None}, 401, 403, 404),
    )
    def delete(self, request, promotionId):
        _get(Promotion, promotionId, "Акция не найдена").delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
