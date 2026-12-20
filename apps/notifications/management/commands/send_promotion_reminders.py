from django.core.management.base import BaseCommand

from apps.notifications.subscriptions import send_promotion_reminders


class Command(BaseCommand):
    help = "Рассылает напоминания об акциях на ближайшие сутки (запускается по расписанию сервисом scheduler)"

    def handle(self, *args, **options):
        self.stdout.write(f"Отправлено напоминаний: {send_promotion_reminders()}")
