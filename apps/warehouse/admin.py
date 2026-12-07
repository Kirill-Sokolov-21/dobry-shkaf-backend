from django.contrib import admin

from .models import Intake, IntakeItem


class IntakeItemInline(admin.TabularInline):
    model = IntakeItem
    extra = 0


@admin.register(Intake)
class IntakeAdmin(admin.ModelAdmin):
    list_display = ("id", "point", "user", "accepted_by", "points_added", "created_at")
    list_filter = ("point",)
    raw_id_fields = ("user", "accepted_by")
    inlines = [IntakeItemInline]


from .models import Issue, IssueItem, WriteOff, WriteOffItem  # noqa: E402


class IssueItemInline(admin.TabularInline):
    model = IssueItem
    extra = 0


@admin.register(Issue)
class IssueAdmin(admin.ModelAdmin):
    list_display = ("id", "point", "user", "issued_by", "points_spent", "created_at")
    list_filter = ("point",)
    raw_id_fields = ("user", "issued_by")
    inlines = [IssueItemInline]


class WriteOffItemInline(admin.TabularInline):
    model = WriteOffItem
    extra = 0


@admin.register(WriteOff)
class WriteOffAdmin(admin.ModelAdmin):
    list_display = ("id", "point", "created_by", "reason", "created_at")
    list_filter = ("point",)
    raw_id_fields = ("created_by",)
    inlines = [WriteOffItemInline]
