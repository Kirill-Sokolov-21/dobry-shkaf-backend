from django.apps import AppConfig


class RolesConfig(AppConfig):
    name = "apps.roles"
    verbose_name = "Роли и команды пунктов"

    def ready(self):
        from . import signals  # noqa: F401
