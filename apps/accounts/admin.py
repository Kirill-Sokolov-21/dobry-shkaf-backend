from django.contrib import admin

from .models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("id", "phone", "vk_id", "first_name", "email", "email_confirmed", "is_staff", "date_joined")
    search_fields = ("phone", "vk_id", "first_name", "email")
    list_filter = ("is_staff", "email_confirmed", "is_active")
    exclude = ("password",)
