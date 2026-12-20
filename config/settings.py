"""Настройки проекта «Добрый Шкаф».

Все параметры окружения читаются из переменных среды (см. .env.example).
"""
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    CORS_ALLOWED_ORIGINS=(list, []),
)
environ.Env.read_env(BASE_DIR / ".env", overwrite=False)

DEBUG = env("DJANGO_DEBUG")
SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-insecure-secret-key-change-me")
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS")

# За обратным прокси (Caddy на хостинге): доверяем его заголовкам о схеме и хосте,
# чтобы ссылки на фото строились как https://<домен>/media/...
if env.bool("BEHIND_PROXY", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    USE_X_FORWARDED_HOST = True
# Для входа в админку Django по https://<домен>/django-admin/
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
if not DEBUG and SECRET_KEY.startswith("dev-insecure"):
    raise RuntimeError("На сервере задайте DJANGO_SECRET_KEY (см. .env.prod.example)")

# --- Приложения -------------------------------------------------------------

DJANGO_APPS = [
    "daphne",  # ASGI-runserver для Channels; должен идти до staticfiles
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.gis",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework.authtoken",
    "drf_spectacular",
    "corsheaders",
    "guardian",
    "channels",
]

# Приложения сгруппированы так же, как будущие микросервисы (BACKEND_BRIEF.md)
LOCAL_APPS = [
    "apps.core",
    # пользователи, роли, команды пунктов
    "apps.accounts",
    "apps.roles",
    # пункты, склад и приём вещей, смены
    "apps.points",
    "apps.warehouse",
    "apps.shifts",
    # объявления, резерв и обмен
    "apps.listings",
    "apps.exchanges",
    # диалоги, WebSocket, уведомления
    "apps.chat",
    "apps.notifications",
    # баллы, экоэффект
    "apps.bonus",
    "apps.eco",
    # модерация
    "apps.moderation",
    # статьи и акции, отзывы и рейтинг
    "apps.content",
    "apps.reviews",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# --- База данных (PostgreSQL + PostGIS) -------------------------------------

DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgis://dobry_shkaf:dobry_shkaf@localhost:5432/dobry_shkaf",
    )
}
DATABASES["default"]["ATOMIC_REQUESTS"] = False  # транзакции явно, где нужны (баллы, обмен)

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Redis: кэш и слой каналов ----------------------------------------------

VK_APP_ID = env("VK_APP_ID", default="")

REDIS_URL = env("REDIS_URL", default="redis://localhost:6379/0")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [REDIS_URL]},
    }
}

# --- Пользователи и права ---------------------------------------------------

AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "guardian.backends.ObjectPermissionBackend",  # права в пределах пункта
]

# Анонимный пользователь guardian не нужен: гостю права не выдаём
ANONYMOUS_USER_NAME = None

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- DRF ------------------------------------------------------------------

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.core.authentication.BearerTokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.PagePagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"]
    + (["rest_framework.renderers.BrowsableAPIRenderer"] if DEBUG else []),
    # В контракте вес, CO₂ и вода — number, а не строка
    "COERCE_DECIMAL_TO_STRING": False,
    # Ограничение частоты для регистрации и входа (защита от перебора паролей)
    "DEFAULT_THROTTLE_RATES": {"auth": env("AUTH_THROTTLE_RATE", default="20/min")},
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Добрый Шкаф API",
    "VERSION": "1.0.0",
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    # Поле role есть и у пользователя (user/volunteer/organizer/admin), и у члена команды пункта
    "ENUM_NAME_OVERRIDES": {
        "UserRoleEnum": ["user", "volunteer", "organizer", "admin"],
        "TeamRoleEnum": "apps.roles.models.PointMembership.Role",
    },
}

# --- CORS -----------------------------------------------------------------

CORS_ALLOWED_ORIGINS = env("CORS_ALLOWED_ORIGINS")
# Чтобы сайт мог прочитать общее количество записей в списках
CORS_EXPOSE_HEADERS = ["X-Total-Count"]

# --- Почта ----------------------------------------------------------------

EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="noreply@dobry-shkaf.local")
# Сколько живёт ссылка подтверждения почты
EMAIL_CONFIRM_MAX_AGE_SECONDS = 3 * 24 * 60 * 60

# --- Бизнес-параметры -----------------------------------------------------

# Фото объявлений: до 5 штук, до 5 МБ каждое, JPEG/PNG/WebP
UPLOAD_MAX_FILES = 5
UPLOAD_MAX_FILE_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = UPLOAD_MAX_FILES * UPLOAD_MAX_FILE_SIZE + 1024 * 1024

# Экоэффект (docs/Algoritm_ekoeffekta.docx): коэффициенты на 1 кг текстиля
ECO_CO2_PER_KG = 5.0
ECO_WATER_L_PER_KG = 1600
ECO_MONEY_RUB_PER_KG = 500
ECO_LEVEL_THRESHOLDS_KG = [0, 5, 20, 50]  # уровни 1–4: Новичок, Эко-помощник, Эко-хранитель, Эко-герой

# --- Локаль и статика -----------------------------------------------------

LANGUAGE_CODE = "ru"
# Пункты в Екатеринбурге: по этому времени считаются «открыто сейчас» и смены
TIME_ZONE = env("TIME_ZONE", default="Asia/Yekaterinburg")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", default=str(BASE_DIR / "media")))
# Отдавать загруженные фото самим Django (проще для небольшого хостинга без отдельного nginx)
SERVE_MEDIA = env.bool("SERVE_MEDIA", default=True)
