from django.contrib import admin

from .models import EcoEvent, EcoShare


class EcoShareInline(admin.TabularInline):
    model = EcoShare
    extra = 0
    raw_id_fields = ("user",)


@admin.register(EcoEvent)
class EcoEventAdmin(admin.ModelAdmin):
    list_display = ("id", "event_key", "kind", "mass_kg", "co2_kg", "water_l", "money_rub", "created_at")
    list_filter = ("kind",)
    inlines = [EcoShareInline]
