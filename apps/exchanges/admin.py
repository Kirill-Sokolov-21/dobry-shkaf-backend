from django.contrib import admin

from .models import Exchange


@admin.register(Exchange)
class ExchangeAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "listing",
        "giver",
        "receiver",
        "status",
        "confirmed_by_giver",
        "confirmed_by_receiver",
        "reserved_until",
    )
    list_filter = ("status",)
    raw_id_fields = ("listing", "giver", "receiver")
