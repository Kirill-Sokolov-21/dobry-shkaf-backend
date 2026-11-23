from django.urls import path

from . import views

urlpatterns = [
    path("chats", views.ChatListCreateView.as_view(), name="chats"),
    path("chats/<int:chatId>/messages", views.ChatMessagesView.as_view(), name="chat-messages"),
]
