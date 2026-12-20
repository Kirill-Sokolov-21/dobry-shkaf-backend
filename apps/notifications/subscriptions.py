"""Подписки: новые объявления по фильтру и напоминания об акциях.

Каждому участнику о каждом объявлении и каждой акции пишем не больше одного раза —
за это отвечают таблицы ListingAlert и PromotionReminder.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from .models import ListingAlert, ListingSubscription, Notification, PromotionReminder
from .services import notify

REMIND_BEFORE = timedelta(hours=24)


def notify_subscribers(listing) -> int:
    """Объявление опубликовано: сообщаем тем, у кого подошёл фильтр подписки."""
    matching = (
        ListingSubscription.objects.filter(user__is_active=True)
        .filter(Q(category__isnull=True) | Q(category=listing.category_id))
        .filter(Q(deal_type="") | Q(deal_type=listing.deal_type))
        .filter(Q(size="") | Q(size__iexact=listing.size.strip()))
        .filter(Q(city="") | Q(city__iexact=listing.city.strip()))
        .exclude(user=listing.owner_id)
        .select_related("user")
        .order_by("user_id", "id")
        .distinct("user_id")
    )
    sent = 0
    for subscription in matching:
        _, created = ListingAlert.objects.get_or_create(user=subscription.user, listing=listing)
        if created:
            notify(
                subscription.user,
                Notification.Kind.LISTING,
                f"Новое объявление по вашей подписке: «{listing.title}»",
                f"/listings/{listing.pk}",
            )
            sent += 1
    return sent


def send_promotion_reminders(user=None) -> int:
    """Напоминает подписчикам об акциях, которые идут или начнутся в ближайшие сутки."""
    from apps.content.models import Promotion

    now = timezone.now()
    users = get_user_model().objects.filter(is_active=True, promo_reminders=True)
    if user is not None:
        users = users.filter(pk=user.pk)
    sent = 0
    for promotion in Promotion.objects.filter(is_published=True, starts_at__lte=now + REMIND_BEFORE, ends_at__gte=now):
        when = timezone.localtime(promotion.starts_at).strftime("%d.%m в %H:%M")
        text = (
            f"Акция «{promotion.title}» уже идёт"
            if promotion.starts_at <= now
            else f"Скоро акция «{promotion.title}»: {when}"
        )
        for recipient in users.exclude(promotion_reminders__promotion=promotion):
            _, created = PromotionReminder.objects.get_or_create(user=recipient, promotion=promotion)
            if created:
                notify(recipient, Notification.Kind.PROMOTION, text)
                sent += 1
    return sent
