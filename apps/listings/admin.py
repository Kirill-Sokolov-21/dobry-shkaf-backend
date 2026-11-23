from django.contrib import admin

from .models import Category, Listing, ListingPhoto


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "typical_weight_kg", "points_per_kg")


class ListingPhotoInline(admin.TabularInline):
    model = ListingPhoto
    extra = 0


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "owner", "category", "deal_type", "price_points", "status", "created_at")
    list_filter = ("status", "deal_type", "category")
    search_fields = ("title", "description", "owner__phone")
    raw_id_fields = ("owner",)
    inlines = [ListingPhotoInline]
