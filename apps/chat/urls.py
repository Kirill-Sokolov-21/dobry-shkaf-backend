from django.urls import path

from . import team, views

urlpatterns = [
    path("chats", views.ChatListCreateView.as_view(), name="chats"),
    path("chats/<int:chatId>/messages", views.ChatMessagesView.as_view(), name="chat-messages"),
    path("points/<int:pointId>/team-chat", team.TeamChatView.as_view(), name="point-team-chat"),
]
