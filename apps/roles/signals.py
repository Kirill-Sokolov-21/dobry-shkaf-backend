"""Синхронизация членства в команде пункта с объектными правами django-guardian."""
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver
from guardian.shortcuts import assign_perm, remove_perm

from .models import PointMembership

ALL_POINT_PERMS = sorted({perm for perms in PointMembership.PERMISSIONS.values() for perm in perms})


def _revoke(user, point):
    for perm in ALL_POINT_PERMS:
        remove_perm(perm, user, point)


@receiver(pre_save, sender=PointMembership)
def _remember_previous(sender, instance, **kwargs):
    # Если в существующем членстве поменяли пользователя или пункт, старые права нужно снять
    instance._previous = (
        PointMembership.objects.filter(pk=instance.pk).values_list("user_id", "point_id").first()
        if instance.pk
        else None
    )


@receiver(post_save, sender=PointMembership)
def _grant(sender, instance, **kwargs):
    previous = getattr(instance, "_previous", None)
    if previous and previous != (instance.user_id, instance.point_id):
        from django.contrib.auth import get_user_model

        from apps.points.models import Point

        _revoke(get_user_model().objects.get(pk=previous[0]), Point.objects.get(pk=previous[1]))

    _revoke(instance.user, instance.point)
    for perm in PointMembership.PERMISSIONS[instance.role]:
        assign_perm(perm, instance.user, instance.point)


@receiver(post_delete, sender=PointMembership)
def _revoke_on_delete(sender, instance, **kwargs):
    _revoke(instance.user, instance.point)
