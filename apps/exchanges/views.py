from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.schema import with_errors

from . import services
from .models import Exchange

TAG = "Обмены"


class ExchangeSerializer(serializers.ModelSerializer):
    listing_id = serializers.IntegerField(read_only=True)
    listing_title = serializers.CharField(source="listing.title", read_only=True)
    giver_id = serializers.IntegerField(read_only=True)
    giver_name = serializers.CharField(source="giver.first_name", read_only=True)
    receiver_id = serializers.IntegerField(read_only=True)
    receiver_name = serializers.CharField(source="receiver.first_name", read_only=True)

    class Meta:
        model = Exchange
        fields = [
            "id",
            "listing_id",
            "listing_title",
            "giver_id",
            "giver_name",
            "receiver_id",
            "receiver_name",
            "status",
            "confirmed_by_giver",
            "confirmed_by_receiver",
            "price_points",
            "created_at",
        ]
        read_only_fields = fields


class StartExchangeView(APIView):
    @extend_schema(
        operation_id="postListingsListingidExchanges",
        tags=[TAG],
        summary="Хочу забрать вещь",
        description=(
            "Создаёт обмен по объявлению. Брони нет: объявление остаётся в каталоге, пока обмен "
            "не завершён. Если у участника уже есть открытый обмен по этому объявлению, он и возвращается (200)."
        ),
        request=None,
        responses=with_errors({200: ExchangeSerializer, 201: ExchangeSerializer}, 401, 403, 404, 409),
    )
    def post(self, request, listingId):
        exchange, created = services.start(listingId, request.user)
        return Response(
            ExchangeSerializer(exchange).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )


class MyExchangesView(APIView):
    @extend_schema(
        operation_id="getMeExchanges",
        tags=[TAG],
        summary="Мои обмены",
        description="Обмены, где я отдаю или получаю вещь. Сначала новые.",
        responses=with_errors({200: ExchangeSerializer(many=True)}, 401),
    )
    def get(self, request):
        exchanges = Exchange.objects.filter(Q(giver=request.user) | Q(receiver=request.user)).select_related(
            "listing", "giver", "receiver"
        )
        return Response(ExchangeSerializer(exchanges, many=True).data)


class ConfirmView(APIView):
    @extend_schema(
        operation_id="postExchangesExchangeidConfirm",
        tags=[TAG],
        summary="Подтвердить передачу вещи",
        request=None,
        responses=with_errors({200: ExchangeSerializer}, 401, 404, 409),
    )
    def post(self, request, exchangeId):
        return Response(ExchangeSerializer(services.confirm(exchangeId, request.user)).data)


class CancelView(APIView):
    @extend_schema(
        operation_id="postExchangesExchangeidCancel",
        tags=[TAG],
        summary="Отменить обмен",
        request=None,
        responses=with_errors({200: ExchangeSerializer}, 401, 404, 409),
    )
    def post(self, request, exchangeId):
        return Response(ExchangeSerializer(services.cancel(exchangeId, request.user)).data)
