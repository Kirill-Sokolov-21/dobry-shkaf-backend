from django.contrib import admin

from .models import Category, Listing, ListingPhoto


class SubcategoryInline(admin.TabularInline):
    model = Category
    fk_name = "parent"
    fields = ("name", "position", "typical_weight_kg", "points_per_kg")
    extra = 0


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "slug", "parent", "typical_weight_kg", "points_per_kg")
    list_filter = ("parent",)
    inlines = [SubcategoryInline]


class ListingPhotoInline(admin.TabularInline):
    model = ListingPhoto
    extra = 0


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "owner", "category", "city", "deal_type", "price_points", "status", "created_at")
    list_filter = ("status", "deal_type", "category")
    search_fields = ("title", "description", "city", "owner__phone")
    raw_id_fields = ("owner",)
    inlines = [ListingPhotoInline]


from .models import Favorite  # noqa: E402


@admin.register(Favorite)
class FavoriteAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "listing", "created_at")
    raw_id_fields = ("user", "listing")
