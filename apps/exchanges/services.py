"""Обмен вещью без брони.

* «Хочу забрать» (start) создаёт обмен; объявление остаётся в каталоге, и другие
  участники тоже могут откликнуться;
* если вещь за баллы, при отклике проверяется, что баллов хватает;
* обмен завершается, только когда передачу подтвердили обе стороны; тогда баллы
  списываются у получателя и начисляются отдающему, экоэффект — обеим сторонам,
  объявление закрывается, остальные открытые обмены по нему отменяются;
* любая сторона может отменить незавершённый обмен.
"""
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.bonus.models import PointsEntry
from apps.bonus.services import add_entry, get_balance
from apps.core.exceptions import Conflict
from apps.eco.achievements import check_achievements
from apps.eco.models import EcoEvent
from apps.eco.services import EcoItem, record_event
from apps.listings.models import Listing
from apps.notifications.models import Notification
from apps.notifications.services import notify

from .models import Exchange

NOT_ENOUGH_POINTS = "Недостаточно баллов, чтобы забрать эту вещь"


def _cancel(exchange: Exchange, now) -> None:
    exchange.status = Exchange.Status.CANCELLED
    exchange.cancelled_at = now
    exchange.save(update_fields=["status", "cancelled_at"])


def cancel_open_exchanges(listing: Listing, *, except_id=None) -> None:
    """Отменяет все открытые обмены по объявлению (вещь отдана, удалена или заблокирована)."""
    now = timezone.now()
    open_exchanges = Exchange.objects.select_for_update().filter(listing=listing, status=Exchange.Status.IN_PROGRESS)
    if except_id is not None:
        open_exchanges = open_exchanges.exclude(pk=except_id)
    for exchange in open_exchanges:
        _cancel(exchange, now)


def start(listing_id: int, user) -> tuple[Exchange, bool]:
    """«Хочу забрать». Возвращает (обмен, создан ли новый).

    Повторный запрос того же участника возвращает уже открытый обмен.
    """
    with transaction.atomic():
        listing = Listing.objects.select_for_update().filter(pk=listing_id, status__in=Listing.PUBLIC_STATUSES).first()
        if listing is None:
            raise NotFound("Объявление не найдено")
        if listing.owner_id == user.pk:
            raise PermissionDenied("Нельзя забрать свою вещь")
        if listing.status != Listing.Status.ACTIVE:
            raise Conflict("Вещь уже отдана")

        existing = Exchange.objects.filter(listing=listing, receiver=user, status=Exchange.Status.IN_PROGRESS).first()
        if existing is not None:
            return existing, False

        price = listing.price_points if listing.deal_type == Listing.DealType.POINTS else None
        if price and get_balance(user) < price:
            raise Conflict(NOT_ENOUGH_POINTS)

        try:
            with transaction.atomic():
                exchange = Exchange.objects.create(
                    listing=listing, giver_id=listing.owner_id, receiver=user, price_points=price
                )
        except IntegrityError:  # параллельный запрос того же участника уже создал обмен
            return Exchange.objects.get(listing=listing, receiver=user, status=Exchange.Status.IN_PROGRESS), False
        notify(
            listing.owner,
            Notification.Kind.EXCHANGE,
            f"{user.first_name} хочет забрать «{listing.title}»",
        )
    return exchange, True


def _complete(exchange: Exchange) -> None:
    now = timezone.now()
    event_key = f"exchange:{exchange.pk}"
    listing = (
        Listing.objects.select_for_update(of=("self",))
        .select_related("category", "subcategory__parent")
        .get(pk=exchange.listing_id)
    )
    if listing.status != Listing.Status.ACTIVE:
        raise Conflict("Вещь уже отдана по другому обмену")

    if exchange.price_points:
        # Блокируем обоих участников в одном порядке, чтобы не было взаимной блокировки
        list(
            get_user_model()
            .objects.select_for_update()
            .filter(pk__in=[exchange.giver_id, exchange.receiver_id])
            .order_by("pk")
        )
        if get_balance(exchange.receiver) < exchange.price_points:
            raise Conflict("У получателя недостаточно баллов, чтобы завершить обмен")
        add_entry(exchange.receiver, -exchange.price_points, PointsEntry.Reason.EXCHANGE, event_key)
        add_entry(exchange.giver, exchange.price_points, PointsEntry.Reason.EXCHANGE, event_key)

    exchange.status = Exchange.Status.COMPLETED
    exchange.completed_at = now
    listing.status = Listing.Status.COMPLETED
    listing.save(update_fields=["status", "updated_at"])
    cancel_open_exchanges(listing, except_id=exchange.pk)

    weight = listing.eco_weight_kg
    if weight:
        record_event(event_key, EcoEvent.Kind.EXCHANGE, [EcoItem(weight)], [exchange.giver, exchange.receiver])

    text = f"Обмен по объявлению «{listing.title}» завершён"
    notify(exchange.giver, Notification.Kind.EXCHANGE, text)
    notify(exchange.receiver, Notification.Kind.EXCHANGE, text)


def _get_own_open(exchange_id: int, user) -> Exchange:
    exchange = (
        Exchange.objects.select_for_update(of=("self",))
        .select_related("listing", "giver", "receiver")
        .filter(pk=exchange_id)
        .first()
    )
    if exchange is None or user.pk not in (exchange.giver_id, exchange.receiver_id):
        raise NotFound("Обмен не найден")
    if exchange.status == Exchange.Status.COMPLETED:
        raise Conflict("Обмен уже завершён")
    if exchange.status == Exchange.Status.CANCELLED:
        raise Conflict("Обмен отменён")
    return exchange


def confirm(exchange_id: int, user) -> Exchange:
    with transaction.atomic():
        exchange = _get_own_open(exchange_id, user)
        if user.pk == exchange.giver_id:
            exchange.confirmed_by_giver = True
        else:
            exchange.confirmed_by_receiver = True
        if exchange.confirmed_by_giver and exchange.confirmed_by_receiver:
            _complete(exchange)
        exchange.save()
        if exchange.status == Exchange.Status.COMPLETED:
            check_achievements(exchange.giver)
            check_achievements(exchange.receiver)
    return exchange


def cancel(exchange_id: int, user) -> Exchange:
    with transaction.atomic():
        exchange = _get_own_open(exchange_id, user)
        _cancel(exchange, timezone.now())
        partner = exchange.receiver if user.pk == exchange.giver_id else exchange.giver
        notify(partner, Notification.Kind.EXCHANGE, f"Обмен по объявлению «{exchange.listing.title}» отменён")
    return exchange
