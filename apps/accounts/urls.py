from django.urls import path

from . import views, vk

urlpatterns = [
    path("auth/register", views.RegisterView.as_view(), name="auth-register"),
    path("auth/login", views.LoginView.as_view(), name="auth-login"),
    path("auth/vk", vk.VkLoginView.as_view(), name="auth-vk"),
    path("auth/email/confirm", views.EmailConfirmView.as_view(), name="email-confirm"),
    path("me", views.MeView.as_view(), name="me"),
    path("me/email", views.MeEmailView.as_view(), name="me-email"),
    path("users/<int:userId>", views.UserLookupView.as_view(), name="user-lookup"),
    path("admin/users", views.AdminUserListView.as_view(), name="admin-users"),
    path("admin/users/<int:userId>", views.AdminUserDetailView.as_view(), name="admin-user"),
]
