from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from apps.bonus.models import PointsEntry
from apps.bonus.services import add_entry
from apps.eco.achievements import check_achievements
from apps.eco.models import EcoEvent
from apps.eco.services import EcoItem, record_event

from .models import Intake, IntakeItem


def calculate_points(items) -> int:
    """Баллы по весу и категории: сумма(вес × баллов_за_кг категории), округление до целого."""
    total = sum((Decimal(item["weight_kg"]) * item["category"].points_per_kg for item in items), Decimal(0))
    return int(total.quantize(Decimal(1), rounding=ROUND_HALF_UP))


@transaction.atomic
def create_intake(point, member, volunteer, items) -> Intake:
    """Оформляет приём: вещи на склад пункта, баллы в журнал участника, экоэффект участнику.

    items — [{"category": Category, "weight_kg": Decimal, "for_recycling": bool}].
    """
    points = calculate_points(items)
    intake = Intake.objects.create(point=point, user=member, accepted_by=volunteer, points_added=points)
    IntakeItem.objects.bulk_create(
        IntakeItem(
            intake=intake,
            category=item["category"],
            weight_kg=item["weight_kg"],
            for_recycling=item.get("for_recycling", False),
        )
        for item in items
    )

    event_key = f"intake:{intake.pk}"
    if points > 0:
        add_entry(member, points, PointsEntry.Reason.INTAKE, event_key)
    record_event(
        event_key,
        EcoEvent.Kind.INTAKE,
        [EcoItem(item["weight_kg"], reuse=not item.get("for_recycling", False)) for item in items],
        [member],
    )
    check_achievements(member)
    return intake
