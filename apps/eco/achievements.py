"""Достижения: значки за действия на сайте.

Условия считаются по данным, а полученный значок сохраняется навсегда: если участник
потом уберёт лайк или удалит объявление, достижение останется.
"""
from collections.abc import Callable
from dataclasses import dataclass

from django.db.models import Q, Sum

from apps.notifications.models import Notification
from apps.notifications.services import notify

from .models import EcoEvent, UserAchievement


def _favorites(user):
    from apps.listings.models import Favorite

    return Favorite.objects.filter(user=user).count()


def _profile(user):
    return sum(bool(value) for value in (user.first_name, user.last_name, user.birth_date))


def _listings(user):
    from apps.listings.models import Listing

    return Listing.objects.filter(owner=user, status__in=Listing.PUBLIC_STATUSES).count()


def _exchanges(user):
    from apps.exchanges.models import Exchange

    return Exchange.objects.filter(Q(giver=user) | Q(receiver=user), status=Exchange.Status.COMPLETED).count()


def _intakes(user):
    return EcoEvent.objects.filter(shares__user=user, kind=EcoEvent.Kind.INTAKE).count()


def _reuse_kg(user):
    total = EcoEvent.objects.filter(shares__user=user).aggregate(kg=Sum("reuse_mass_kg"))["kg"]
    return int(total or 0)


def _reviews(user):
    from apps.reviews.models import Review

    return Review.objects.filter(author=user).count()


def _shifts(user):
    from apps.shifts.models import ShiftSignup

    return ShiftSignup.objects.filter(user=user, checked_in_at__isnull=False).count()


@dataclass(frozen=True)
class Achievement:
    code: str
    title: str
    description: str
    goal: int
    progress: Callable


ACHIEVEMENTS = [
    Achievement("first_like", "Присмотрел вещь", "Добавьте объявление в избранное", 1, _favorites),
    Achievement("profile", "Будем знакомы", "Заполните имя, фамилию и дату рождения", 3, _profile),
    Achievement("first_listing", "Первая вещь", "Опубликуйте объявление", 1, _listings),
    Achievement("first_exchange", "Вещь в добрых руках", "Завершите обмен", 1, _exchanges),
    Achievement("five_exchanges", "Мастер обмена", "Завершите 5 обменов", 5, _exchanges),
    Achievement("first_review", "Честное мнение", "Оставьте отзыв после обмена", 1, _reviews),
    Achievement("first_intake", "Дорога в пункт", "Сдайте вещи в пункт приёма", 1, _intakes),
    Achievement("ten_kg", "Десять килограммов", "Дайте вторую жизнь 10 кг вещей", 10, _reuse_kg),
    Achievement("first_shift", "На смене", "Отработайте смену волонтёром", 1, _shifts),
]


def check_achievements(user) -> list[dict]:
    """Выдаёт новые значки (с уведомлением) и возвращает все достижения с прогрессом."""
    earned = {item.code: item.earned_at for item in UserAchievement.objects.filter(user=user)}
    result = []
    for item in ACHIEVEMENTS:
        progress = item.goal if item.code in earned else min(item.progress(user), item.goal)
        if progress >= item.goal and item.code not in earned:
            award, created = UserAchievement.objects.get_or_create(user=user, code=item.code)
            earned[item.code] = award.earned_at
            if created:
                notify(user, Notification.Kind.ACHIEVEMENT, f"Новое достижение: «{item.title}»")
        result.append(
            {
                "code": item.code,
                "title": item.title,
                "description": item.description,
                "goal": item.goal,
                "progress": progress,
                "earned_at": earned.get(item.code),
            }
        )
    return result
