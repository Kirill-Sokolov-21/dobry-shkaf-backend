"""Склад пункта: остатки по категориям, выдача, списание, история и отчёт.

Остаток = принятые вещи (кроме отправленных на переработку) − выданные − списанные.
Учёт ведётся по категориям верхнего уровня, в штуках и килограммах.
"""
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.bonus.models import PointsEntry
from apps.bonus.services import add_entry, get_balance
from apps.core.exceptions import Conflict
from apps.eco.models import EcoEvent
from apps.listings.models import Category
from apps.shifts.models import Shift, ShiftSignup

from .models import Intake, IntakeItem, Issue, IssueItem, WriteOff, WriteOffItem

ZERO = Decimal(0)


def _top(category: Category) -> int:
    return category.parent_id or category.pk


def _grouped(queryset):
    """{id категории верхнего уровня: (штук, кг, штук без веса)}"""
    rows = (
        queryset.annotate(top=Coalesce(F("category__parent_id"), F("category_id")))
        .values("top")
        .annotate(
            count=Count("id"),
            kg=Coalesce(Sum("weight_kg"), ZERO),
            unweighed=Count("id", filter=Q(weight_kg__isnull=True)),
        )
    )
    return {row["top"]: (row["count"], row["kg"], row["unweighed"]) for row in rows}


def stock(point) -> list[dict]:
    incoming = _grouped(IntakeItem.objects.filter(intake__point=point, for_recycling=False))
    issued = _grouped(IssueItem.objects.filter(issue__point=point))
    written = _grouped(WriteOffItem.objects.filter(writeoff__point=point))

    result = []
    for category in Category.objects.filter(parent__isnull=True):
        items_in, kg_in, _ = incoming.get(category.pk, (0, ZERO, 0))
        items_issued, kg_issued, unweighed_issued = issued.get(category.pk, (0, ZERO, 0))
        items_written, kg_written, unweighed_written = written.get(category.pk, (0, ZERO, 0))
        if not (items_in or items_issued or items_written):
            continue
        items_left = max(items_in - items_issued - items_written, 0)
        # Вещи, выданные или списанные без взвешивания, считаем по среднему весу принятых
        average = kg_in / items_in if items_in else ZERO
        kg_out = kg_issued + kg_written + average * (unweighed_issued + unweighed_written)
        weight_left = max(kg_in - kg_out, ZERO) if items_left else ZERO
        result.append(
            {
                "category_id": category.pk,
                "category": category.slug,
                "category_name": category.name,
                "items_in": items_in,
                "items_issued": items_issued,
                "items_written_off": items_written,
                "items_left": items_left,
                "weight_left_kg": weight_left.quantize(Decimal("0.001")),
            }
        )
    return result


def _check_stock(point, items):
    left = {row["category_id"]: row["items_left"] for row in stock(point)}
    need = defaultdict(int)
    for item in items:
        need[_top(item["category"])] += 1
    short = [
        Category.objects.get(pk=category_id).name
        for category_id, count in need.items()
        if left.get(category_id, 0) < count
    ]
    if short:
        raise Conflict(f"На складе не хватает: {', '.join(sorted(short))}")


@transaction.atomic
def create_issue(point, member, volunteer, items, points_cost: int) -> Issue:
    # Блокируем участника: параллельные выдачи не спишут одни и те же баллы дважды
    get_user_model().objects.select_for_update().filter(pk=member.pk).first()
    _check_stock(point, items)
    if points_cost and get_balance(member) < points_cost:
        raise Conflict("У участника недостаточно эко-баллов")

    issue = Issue.objects.create(point=point, user=member, issued_by=volunteer, points_spent=points_cost)
    IssueItem.objects.bulk_create(
        IssueItem(issue=issue, category=item["category"], weight_kg=item.get("weight_kg")) for item in items
    )
    if points_cost:
        add_entry(member, -points_cost, PointsEntry.Reason.ISSUE, f"issue:{issue.pk}")
    return issue


@transaction.atomic
def create_writeoff(point, user, items, reason: str) -> WriteOff:
    _check_stock(point, items)
    writeoff = WriteOff.objects.create(point=point, created_by=user, reason=reason)
    WriteOffItem.objects.bulk_create(
        WriteOffItem(writeoff=writeoff, category=item["category"], weight_kg=item.get("weight_kg")) for item in items
    )
    return writeoff


def _items_text(items) -> str:
    counts = defaultdict(int)
    for item in items:
        counts[item.category.name] += 1
    return ", ".join(f"{name} × {count}" if count > 1 else name for name, count in counts.items())


def operations(point, limit: int = 100) -> list[dict]:
    """Последние операции склада: приём, выдача, списание — вперемешку, сначала новые."""
    result = []
    for intake in Intake.objects.filter(point=point).select_related("user", "accepted_by").prefetch_related(
        "items__category"
    )[:limit]:
        items = list(intake.items.all())
        result.append(
            {
                "kind": "intake",
                "id": intake.pk,
                "created_at": intake.created_at,
                "user_id": intake.user_id,
                "user_name": intake.user.first_name,
                "staff_name": intake.accepted_by.first_name,
                "items_count": len(items),
                "weight_kg": sum((item.weight_kg for item in items), ZERO),
                "points": intake.points_added,
                "description": _items_text(items),
            }
        )
    for issue in Issue.objects.filter(point=point).select_related("user", "issued_by").prefetch_related(
        "items__category"
    )[:limit]:
        items = list(issue.items.all())
        result.append(
            {
                "kind": "issue",
                "id": issue.pk,
                "created_at": issue.created_at,
                "user_id": issue.user_id,
                "user_name": issue.user.first_name,
                "staff_name": issue.issued_by.first_name,
                "items_count": len(items),
                "weight_kg": sum((item.weight_kg or ZERO for item in items), ZERO),
                "points": -issue.points_spent,
                "description": _items_text(items),
            }
        )
    for writeoff in WriteOff.objects.filter(point=point).select_related("created_by").prefetch_related(
        "items__category"
    )[:limit]:
        items = list(writeoff.items.all())
        result.append(
            {
                "kind": "writeoff",
                "id": writeoff.pk,
                "created_at": writeoff.created_at,
                "user_id": None,
                "user_name": "",
                "staff_name": writeoff.created_by.first_name,
                "items_count": len(items),
                "weight_kg": sum((item.weight_kg or ZERO for item in items), ZERO),
                "points": 0,
                "description": f"{_items_text(items)}. Причина: {writeoff.reason}",
            }
        )
    result.sort(key=lambda row: row["created_at"], reverse=True)
    return result[:limit]


def report(point, date_from, date_to) -> dict:
    """Отчёт пункта за период (даты включительно, местное время)."""
    tz = timezone.get_current_timezone()
    start = datetime.combine(date_from, time.min, tz)
    end = datetime.combine(date_to + timedelta(days=1), time.min, tz)
    period = Q(created_at__gte=start, created_at__lt=end)

    intakes = Intake.objects.filter(period, point=point)
    intake_items = IntakeItem.objects.filter(intake__in=intakes)
    issues = Issue.objects.filter(period, point=point)
    shifts = Shift.objects.filter(point=point, starts_at__gte=start, starts_at__lt=end)
    signups = ShiftSignup.objects.filter(shift__in=shifts)
    eco = EcoEvent.objects.filter(event_key__in=[f"intake:{pk}" for pk in intakes.values_list("pk", flat=True)])
    eco_totals = eco.aggregate(mass=Sum("mass_kg"), co2=Sum("co2_kg"), water=Sum("water_l"))

    return {
        "date_from": date_from,
        "date_to": date_to,
        "intakes": intakes.count(),
        "intake_items": intake_items.count(),
        "intake_kg": intake_items.aggregate(kg=Coalesce(Sum("weight_kg"), ZERO))["kg"],
        "points_awarded": intakes.aggregate(total=Coalesce(Sum("points_added"), 0))["total"],
        "issues": issues.count(),
        "issued_items": IssueItem.objects.filter(issue__in=issues).count(),
        "points_spent": issues.aggregate(total=Coalesce(Sum("points_spent"), 0))["total"],
        "writeoffs": WriteOff.objects.filter(period, point=point).count(),
        "shifts": shifts.count(),
        "shift_signups": signups.count(),
        "check_ins": signups.filter(checked_in_at__isnull=False).count(),
        "eco_mass_kg": eco_totals["mass"] or ZERO,
        "eco_co2_kg": eco_totals["co2"] or ZERO,
        "eco_water_l": eco_totals["water"] or ZERO,
    }
