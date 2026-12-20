from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

phone_validator = RegexValidator(r"^\+7\d{10}$", "Телефон в формате +7XXXXXXXXXX")


class UserManager(BaseUserManager):
    def create_user(self, phone, password=None, **extra):
        if not phone:
            raise ValueError("Нужен номер телефона")
        user = self.model(phone=phone, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("first_name", "Администратор")
        return self.create_user(phone, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """Участник платформы. Вход по телефону и паролю.

    Роль `admin` — это is_staff. Волонтёр и организатор — членство в команде
    конкретного пункта (приложение roles), а не поле пользователя.
    """

    phone = models.CharField(
        "телефон", max_length=12, unique=True, null=True, blank=True, validators=[phone_validator]
    )
    vk_id = models.CharField("VK ID", max_length=32, unique=True, null=True, blank=True)
    avatar_url = models.URLField("аватар", blank=True)
    email = models.EmailField("почта", unique=True, null=True, blank=True)
    email_confirmed = models.BooleanField("почта подтверждена", default=False)
    first_name = models.CharField("имя", max_length=150)
    last_name = models.CharField("фамилия", max_length=150, blank=True)
    birth_date = models.DateField("дата рождения", null=True, blank=True)
    gender = models.CharField(
        "пол", max_length=6, blank=True, choices=[("female", "женский"), ("male", "мужской")]
    )
    city = models.CharField("город", max_length=150, blank=True)
    address = models.CharField("адрес", max_length=255, blank=True)
    personal_data_agreed_at = models.DateTimeField("согласие на обработку ПДн", null=True, blank=True)
    promo_reminders = models.BooleanField("напоминать об акциях", default=False)
    is_active = models.BooleanField("активен", default=True)
    is_staff = models.BooleanField("администратор", default=False)
    date_joined = models.DateTimeField("дата регистрации", default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = ["first_name"]

    class Meta:
        verbose_name = "пользователь"
        verbose_name_plural = "пользователи"

    def __str__(self):
        return f"{self.first_name} ({self.phone or f'VK {self.vk_id}'})"
