"""Weekly ratings reminder (bell + email). Run once a week, e.g. by a systemd timer."""

from django.core.management.base import BaseCommand

from hub.services.ratings import send_weekly_reminders


class Command(BaseCommand):
    help = "Remind employees who still have ratings to do this week (in-app + email)."

    def handle(self, *args, **options):
        n = send_weekly_reminders()
        self.stdout.write(self.style.SUCCESS(f"Rating reminders sent: {n}"))
