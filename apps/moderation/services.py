from django.db import transaction
from rest_framework.exceptions import NotFound

from apps.core.exceptions import Conflict
from apps.eco.achievements import check_achievements
from apps.exchanges.services import cancel_open_exchanges
from apps.listings.models import Listing
from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.notifications.subscriptions import notify_subscribers

from .models import ModerationDecision

Decision = ModerationDecision.Decision


@transaction.atomic
def decide(listing_id: int, admin, decision: str, reason: str = "") -> Listing:
    listing = Listing.objects.select_for_update().filter(pk=listing_id).first()
    if listing is None:
        raise NotFound("Объявление не найдено")

    if decision in (Decision.APPROVE, Decision.REJECT) and listing.status != Listing.Status.PENDING:
        raise Conflict("Одобрить или отклонить можно только объявление на проверке")
    if decision == Decision.BLOCK and listing.status in (Listing.Status.BLOCKED, Listing.Status.COMPLETED):
        raise Conflict(f"Объявление в статусе «{listing.get_status_display()}» заблокировать нельзя")

    if decision == Decision.APPROVE:
        listing.status, listing.rejection_reason = Listing.Status.ACTIVE, ""
        text = f"Объявление «{listing.title}» одобрено и опубликовано"
    elif decision == Decision.REJECT:
        listing.status, listing.rejection_reason = Listing.Status.REJECTED, reason
        text = f"Объявление «{listing.title}» отклонено: {reason}"
    else:
        cancel_open_exchanges(listing)
        listing.status, listing.rejection_reason = Listing.Status.BLOCKED, reason
        text = f"Объявление «{listing.title}» заблокировано: {reason}"

    listing.save(update_fields=["status", "rejection_reason", "updated_at"])
    ModerationDecision.objects.create(listing=listing, admin=admin, decision=decision, reason=reason)
    notify(listing.owner, Notification.Kind.MODERATION, text)
    if decision == Decision.APPROVE:
        notify_subscribers(listing)
        check_achievements(listing.owner)
    return listing
