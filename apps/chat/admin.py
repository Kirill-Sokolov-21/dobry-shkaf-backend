from django.contrib import admin

from .models import Chat, Message


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    raw_id_fields = ("sender",)


@admin.register(Chat)
class ChatAdmin(admin.ModelAdmin):
    list_display = ("id", "listing", "initiator", "created_at", "last_message_at")
    raw_id_fields = ("listing", "initiator")
    inlines = [MessageInline]
