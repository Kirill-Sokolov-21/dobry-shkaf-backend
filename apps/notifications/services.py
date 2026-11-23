from .models import Notification


def notify(user, kind: str, text: str) -> Notification:
    return Notification.objects.create(user=user, kind=kind, text=text[:500])
