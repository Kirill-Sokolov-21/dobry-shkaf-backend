from rest_framework.authentication import TokenAuthentication


class BearerTokenAuthentication(TokenAuthentication):
    """Заголовок `Authorization: Bearer <token>` (по схеме bearerAuth)."""

    keyword = "Bearer"
