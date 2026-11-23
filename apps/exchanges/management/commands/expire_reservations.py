from django.core.management.base import BaseCommand

from apps.exchanges.services import expire_reservations


class Command(BaseCommand):
    help = "Снимает просроченные брони (запускать по расписанию, например раз в 10 минут)"

    def handle(self, *args, **options):
        count = expire_reservations()
        self.stdout.write(self.style.SUCCESS(f"Снято просроченных броней: {count}"))
