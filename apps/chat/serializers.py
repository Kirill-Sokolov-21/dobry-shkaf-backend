from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Chat, Message


class MessageSerializer(serializers.ModelSerializer):
    sender_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Message
        fields = ["id", "sender_id", "text", "created_at"]
        read_only_fields = fields


class MessageCreateSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=4000)


class ChatCreateSerializer(serializers.Serializer):
    listing_id = serializers.IntegerField(min_value=1, help_text="Объявление, по которому начинается диалог")


class ChatSerializer(serializers.ModelSerializer):
    listing_id = serializers.IntegerField(read_only=True)
    partner_name = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()

    class Meta:
        model = Chat
        fields = ["id", "listing_id", "partner_name", "last_message"]
        read_only_fields = fields

    @extend_schema_field(serializers.CharField())
    def get_partner_name(self, chat):
        me = self.context["request"].user
        partner = chat.listing.owner if chat.initiator_id == me.pk else chat.initiator
        return partner.first_name

    @extend_schema_field(serializers.CharField())
    def get_last_message(self, chat):
        if hasattr(chat, "last_text"):
            return chat.last_text or ""
        last = chat.messages.first()
        return last.text if last else ""
