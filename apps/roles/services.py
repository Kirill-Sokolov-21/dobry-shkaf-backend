from .models import PointMembership


def user_role(user) -> str:
    """Роль для поля User.role: admin > organizer > volunteer > user.

    Волонтёр и организатор — это роль хотя бы в одном пункте; права всё равно
    проверяются по конкретному пункту.
    """
    if user.is_staff:
        return "admin"
    roles = set(PointMembership.objects.filter(user=user).values_list("role", flat=True))
    if PointMembership.Role.ORGANIZER in roles:
        return "organizer"
    if PointMembership.Role.VOLUNTEER in roles:
        return "volunteer"
    return "user"
