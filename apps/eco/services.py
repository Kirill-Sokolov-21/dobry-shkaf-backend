"""Расчёт экоэффекта по docs/Algoritm_ekoeffekta.docx.

масса  = сумма(m)
CO₂    = масса (вторая жизнь) × K_co2
вода   = масса (вторая жизнь) × K_water
деньги = масса (вторая жизнь) × K_money

Вещи на переработку дают только массу. В базе — три знака после запятой.
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db.models import Sum

from .models import EcoEvent, EcoShare

THREE_PLACES = Decimal("0.001")


@dataclass(frozen=True)
class EcoItem:
    weight_kg: Decimal
    reuse: bool = True  # False — вещь ушла на переработку или списана


def _coef(name):
    return Decimal(str(getattr(settings, name)))


def _q(value: Decimal) -> Decimal:
    return value.quantize(THREE_PLACES, rounding=ROUND_HALF_UP)


def calculate(items) -> dict:
    mass = sum((Decimal(str(i.weight_kg)) for i in items), Decimal(0))
    reuse_mass = sum((Decimal(str(i.weight_kg)) for i in items if i.reuse), Decimal(0))
    return {
        "mass_kg": _q(mass),
        "reuse_mass_kg": _q(reuse_mass),
        "co2_kg": _q(reuse_mass * _coef("ECO_CO2_PER_KG")),
        "water_l": _q(reuse_mass * _coef("ECO_WATER_L_PER_KG")),
        "money_rub": _q(reuse_mass * _coef("ECO_MONEY_RUB_PER_KG")),
    }


def record_event(event_key: str, kind: str, items, users) -> EcoEvent:
    """Записывает экоэффект события один раз и засчитывает его каждому из users.

    Повторный вызов с тем же event_key новую запись не создаёт.
    """
    event, _ = EcoEvent.objects.get_or_create(event_key=event_key, defaults={"kind": kind, **calculate(items)})
    for user in users:
        EcoShare.objects.get_or_create(event=event, user=user)
    return event


def level_for(reuse_mass_kg) -> int:
    """Уровень 1–4 по суммарной массе вещей, получивших вторую жизнь."""
    mass = Decimal(str(reuse_mass_kg))
    return sum(1 for threshold in settings.ECO_LEVEL_THRESHOLDS_KG if mass >= Decimal(str(threshold)))


def level_bounds(level: int):
    """С какой массы начинается уровень и сколько нужно для следующего (None — уровень последний)."""
    steps = settings.ECO_LEVEL_THRESHOLDS_KG
    return steps[level - 1], steps[level] if level < len(steps) else None


def user_stats(user) -> dict:
    totals = EcoEvent.objects.filter(shares__user=user).aggregate(
        mass=Sum("mass_kg"), reuse=Sum("reuse_mass_kg"), co2=Sum("co2_kg"), water=Sum("water_l")
    )
    zero = Decimal(0)
    level = level_for(totals["reuse"] or zero)
    level_from, next_level = level_bounds(level)
    return {
        "textile_kg": totals["mass"] or zero,
        "co2_kg": totals["co2"] or zero,
        "water_l": totals["water"] or zero,
        "level": level,
        "reuse_kg": totals["reuse"] or zero,
        "level_from_kg": level_from,
        "next_level_kg": next_level,
        "history": EcoEvent.objects.filter(shares__user=user)[:20],
    }
