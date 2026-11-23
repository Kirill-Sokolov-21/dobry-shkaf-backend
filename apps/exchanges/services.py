"""Бронь и обмен.

Правила (docs/BACKEND_BRIEF.md, docs/Polzovatelskiy_scenariy.docx):
* бронь и обмен — одно действие: reserve() бронирует вещь и создаёт обмен;
* обмен завершается, только когда передачу подтвердили обе стороны;
* при завершении — перевод баллов (если вещь за баллы) и экоэффект обеим сторонам;
* бронь живёт RESERVATION_TTL_HOURS, потом снимается и вещь снова доступна.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.bonus.models import PointsEntry
from apps.bonus.services import add_entry, get_balance
from apps.core.exceptions import Conflict
from apps.eco.models import EcoEvent
from apps.eco.services import EcoItem, record_event
from apps.listings.models import Listing
from apps.notifications.models import Notification
from apps.notifications.services import notify

from .models import Exchange

ALREADY_RESERVED = "Вещь уже зарезервирована"


def _cancel(exchange: Exchange, now) -> None:
    exchange.status = Exchange.Status.CANCELLED
    exchange.cancelled_at = now
    exchange.save(update_fields=["status", "cancelled_at"])
    Listing.objects.filter(pk=exchange.listing_id, status=Listing.Status.RESERVED).update(
        status=Listing.Status.ACTIVE, updated_at=now
    )


def expire_reservations(now=None, *, listing_id=None, exchange_id=None) -> int:
    """Снимает просроченные брони. Возвращает, сколько броней снято.

    Вызывается лениво перед бронированием и подтверждением, а также по
    расписанию командой `python manage.py expire_reservations`.
    """
    now = now or timezone.now()
    stale = Exchange.objects.filter(status=Exchange.Status.RESERVED, reserved_until__lte=now)
    if listing_id is not None:
        stale = stale.filter(listing_id=listing_id)
    if exchange_id is not None:
        stale = stale.filter(pk=exchange_id)

    expired = 0
    for pk in stale.values_list("pk", flat=True):
        with transaction.atomic():
            exchange = Exchange.objects.select_for_update().get(pk=pk)
            if exchange.status == Exchange.Status.RESERVED and exchange.reserved_until <= now:
                _cancel(exchange, now)
                expired += 1
    return expired


def cancel_open_exchanges(listing: Listing) -> None:
    """Отменяет действующую бронь вещи (например, если объявление заблокировали)."""
    now = timezone.now()
    for exchange in Exchange.objects.select_for_update().filter(listing=listing, status=Exchange.Status.RESERVED):
        _cancel(exchange, now)


def reserve(listing_id: int, user) -> Exchange:
    expire_reservations(listing_id=listing_id)
    with transaction.atomic():
        listing = (
            Listing.objects.select_for_update()
            .filter(pk=listing_id, status__in=Listing.PUBLIC_STATUSES)
            .first()
        )
        if listing is None:
            raise NotFound("Объявление не найдено")
        if listing.owner_id == user.pk:
            raise PermissionDenied("Нельзя забронировать своё объявление")
        if listing.status == Listing.Status.RESERVED:
            raise Conflict(ALREADY_RESERVED)
        if listing.status != Listing.Status.ACTIVE:
            raise Conflict("Вещь уже отдана")
        if listing.deal_type == Listing.DealType.POINTS and get_balance(user) < listing.price_points:
            raise Conflict("Недостаточно баллов, чтобы забронировать вещь")

        try:
            with transaction.atomic():
                exchange = Exchange.objects.create(
                    listing=listing,
                    giver_id=listing.owner_id,
                    receiver=user,
                    price_points=listing.price_points,
                    reserved_until=timezone.now() + timedelta(hours=settings.RESERVATION_TTL_HOURS),
                )
        except IntegrityError as exc:  # бронь уже создана параллельным запросом
            raise Conflict(ALREADY_RESERVED) from exc
        listing.status = Listing.Status.RESERVED
        listing.save(update_fields=["status", "updated_at"])
    return exchange


def _complete(exchange: Exchange) -> None:
    now = timezone.now()
    event_key = f"exchange:{exchange.pk}"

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
    Listing.objects.filter(pk=exchange.listing_id).update(status=Listing.Status.COMPLETED, updated_at=now)

    category = exchange.listing.category
    if category is not None and category.typical_weight_kg:
        record_event(
            event_key,
            EcoEvent.Kind.EXCHANGE,
            [EcoItem(category.typical_weight_kg)],
            [exchange.giver, exchange.receiver],
        )

    text = f"Обмен по объявлению «{exchange.listing.title}» завершён"
    notify(exchange.giver, Notification.Kind.EXCHANGE, text)
    notify(exchange.receiver, Notification.Kind.EXCHANGE, text)


def confirm(exchange_id: int, user) -> Exchange:
    expire_reservations(exchange_id=exchange_id)
    with transaction.atomic():
        exchange = (
            Exchange.objects.select_for_update(of=("self",))
            .select_related("listing__category", "giver", "receiver")
            .filter(pk=exchange_id)
            .first()
        )
        if exchange is None or user.pk not in (exchange.giver_id, exchange.receiver_id):
            raise NotFound("Обмен не найден")
        if exchange.status == Exchange.Status.COMPLETED:
            raise Conflict("Обмен уже завершён")
        if exchange.status == Exchange.Status.CANCELLED:
            raise Conflict("Бронь отменена или истекла")

        if user.pk == exchange.giver_id:
            exchange.confirmed_by_giver = True
        else:
            exchange.confirmed_by_receiver = True
        if exchange.confirmed_by_giver and exchange.confirmed_by_receiver:
            _complete(exchange)
        exchange.save()
    return exchange
