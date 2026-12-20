from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.bonus.services import get_balance
from apps.roles.services import user_role

from .models import User, phone_validator

ROLE_CHOICES = ["user", "volunteer", "organizer", "admin"]


class MembershipSerializer(serializers.Serializer):
    point_id = serializers.IntegerField()
    point_name = serializers.CharField(source="point.name")
    role = serializers.ChoiceField(choices=["volunteer", "organizer"])


class UserSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    points_balance = serializers.SerializerMethodField()
    memberships = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "phone",
            "vk_id",
            "avatar_url",
            "email",
            "email_confirmed",
            "first_name",
            "last_name",
            "birth_date",
            "gender",
            "city",
            "address",
            "role",
            "points_balance",
            "promo_reminders",
            "memberships",
        ]
        read_only_fields = fields

    @extend_schema_field(MembershipSerializer(many=True))
    def get_memberships(self, user):
        """Пункты, где пользователь волонтёр или организатор."""
        memberships = user.memberships.select_related("point").filter(point__is_active=True).order_by("point_id")
        return MembershipSerializer(memberships, many=True).data

    @extend_schema_field(serializers.ChoiceField(choices=ROLE_CHOICES))
    def get_role(self, user):
        return user_role(user)

    @extend_schema_field(serializers.IntegerField())
    def get_points_balance(self, user):
        return get_balance(user)


class RegisterSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=12, validators=[phone_validator])
    password = serializers.CharField(min_length=8, max_length=128, write_only=True, trim_whitespace=False)
    first_name = serializers.CharField(max_length=150)
    agree_personal_data = serializers.BooleanField(help_text="Согласие на обработку персональных данных")

    def validate_agree_personal_data(self, value):
        if not value:
            raise serializers.ValidationError("Без согласия на обработку персональных данных регистрация невозможна")
        return value

    def validate(self, attrs):
        candidate = User(phone=attrs["phone"], first_name=attrs["first_name"])
        try:
            password_validation.validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        return attrs


class MeUpdateSerializer(serializers.ModelSerializer):
    """Изменение своего профиля («Мои данные»). Почта меняется отдельно: PUT /me/email."""

    phone = serializers.CharField(
        max_length=12, required=False, allow_null=True, allow_blank=True, help_text="+7XXXXXXXXXX"
    )

    class Meta:
        model = User
        fields = ["first_name", "last_name", "birth_date", "gender", "phone", "city", "address", "promo_reminders"]
        extra_kwargs = {"first_name": {"required": False, "allow_blank": False}}

    def validate_phone(self, value):
        value = (value or "").strip() or None
        if value is None and self.instance and not self.instance.vk_id:
            raise serializers.ValidationError("Телефон нужен для входа — удалить его нельзя")
        if value is not None:
            phone_validator(value)
        return value

    def validate_birth_date(self, value):
        from django.utils import timezone

        if value and value > timezone.localdate():
            raise serializers.ValidationError("Дата рождения не может быть в будущем")
        return value


class LoginSerializer(serializers.Serializer):
    phone = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False)


class AuthResultSerializer(serializers.Serializer):
    token = serializers.CharField(help_text="Токен для заголовка Authorization")
    user = UserSerializer()


class EmailSetSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate_email(self, value):
        return value.strip().lower()


class AdminUserSerializer(UserSerializer):
    """Пользователь в админке сайта: роли, пункты, права администратора."""

    is_admin = serializers.BooleanField(source="is_staff", read_only=True)

    class Meta(UserSerializer.Meta):
        fields = [
            "id",
            "phone",
            "vk_id",
            "first_name",
            "city",
            "role",
            "is_admin",
            "points_balance",
            "memberships",
            "date_joined",
            "is_active",
        ]
        read_only_fields = fields


class AdminUserUpdateSerializer(serializers.Serializer):
    is_admin = serializers.BooleanField(help_text="Выдать или снять права администратора")


class PublicUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "first_name"]
        read_only_fields = fields


class InfoMessageSerializer(serializers.Serializer):
    message = serializers.CharField()
