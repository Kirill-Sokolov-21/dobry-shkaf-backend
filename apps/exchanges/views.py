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
    giver_id = serializers.IntegerField(read_only=True)
    receiver_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Exchange
        fields = [
            "id",
            "listing_id",
            "giver_id",
            "receiver_id",
            "status",
            "confirmed_by_giver",
            "confirmed_by_receiver",
            "reserved_until",
        ]
        read_only_fields = fields


class ReserveView(APIView):
    @extend_schema(
        operation_id="postListingsListingidReserve",
        tags=[TAG],
        summary="Забронировать вещь",
        request=None,
        responses=with_errors({201: ExchangeSerializer}, 401, 403, 404, 409),
    )
    def post(self, request, listingId):
        exchange = services.reserve(listingId, request.user)
        return Response(ExchangeSerializer(exchange).data, status=status.HTTP_201_CREATED)


class ConfirmView(APIView):
    @extend_schema(
        operation_id="postExchangesExchangeidConfirm",
        tags=[TAG],
        summary="Подтвердить передачу вещи",
        request=None,
        responses=with_errors({200: ExchangeSerializer}, 401, 404, 409),
    )
    def post(self, request, exchangeId):
        exchange = services.confirm(exchangeId, request.user)
        return Response(ExchangeSerializer(exchange).data)
