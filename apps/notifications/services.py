from .models import Notification

# Куда ведёт уведомление на сайте, если отправитель не указал адрес
DEFAULT_URLS = {
    Notification.Kind.MODERATION: "/profile/listings",
    Notification.Kind.EXCHANGE: "/profile/exchanges",
    Notification.Kind.POINTS: "/profile/eco",
    Notification.Kind.ROLE: "/role-request",
    Notification.Kind.ACHIEVEMENT: "/profile/achievements",
    Notification.Kind.PROMOTION: "/info?tab=promotions",
}


def notify(user, kind: str, text: str, url: str = "") -> Notification:
    return Notification.objects.create(user=user, kind=kind, text=text[:500], url=url or DEFAULT_URLS.get(kind, ""))
