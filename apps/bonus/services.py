"""Журнал эко-баллов. Баланс всегда считается как сумма записей журнала."""
from django.db.models import Sum

from .models import PointsEntry


def get_balance(user) -> int:
    return PointsEntry.objects.filter(user=user).aggregate(total=Sum("amount"))["total"] or 0


def add_entry(user, amount: int, reason: str, event_key: str) -> PointsEntry:
    """Записывает операцию в журнал. Повторный вызов с тем же event_key ничего не меняет.

    Вызывать внутри transaction.atomic() вместе с изменением, которое породило
    операцию. Если операция списывает баллы, вызывающий код должен заранее
    заблокировать строку пользователя (select_for_update) и проверить баланс.
    """
    entry, _ = PointsEntry.objects.get_or_create(
        user=user, event_key=event_key, defaults={"amount": amount, "reason": reason}
    )
    return entry
