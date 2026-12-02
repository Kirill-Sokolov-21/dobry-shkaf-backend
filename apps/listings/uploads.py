"""Сохранение фото объявлений: проверяем, что это настоящая картинка, и даём файлу случайное имя."""
import uuid

from django.conf import settings
from django.core.files.storage import default_storage
from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

from .serializers import PHOTOS_DIR

ALLOWED_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


def save_photo(upload) -> str:
    """Сохраняет файл и возвращает путь относительно MEDIA_ROOT."""
    if upload.size > settings.UPLOAD_MAX_FILE_SIZE:
        raise ValidationError({"files": [f"«{upload.name}» больше 5 МБ"]})
    try:
        with Image.open(upload) as image:
            image_format = image.format
            image.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValidationError({"files": [f"«{upload.name}» — не изображение"]}) from exc
    if image_format not in ALLOWED_FORMATS:
        raise ValidationError({"files": ["Допустимы только JPEG, PNG и WebP"]})

    upload.seek(0)
    name = f"{PHOTOS_DIR}{uuid.uuid4().hex}.{ALLOWED_FORMATS[image_format]}"
    return default_storage.save(name, upload)
