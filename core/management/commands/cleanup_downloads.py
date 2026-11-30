from django.core.management.base import BaseCommand

from core.downloads import cleanup_expired_downloads


class Command(BaseCommand):
    help = "Delete expired DownloadHistory records and their stored private files."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=500)

    def handle(self, *args, **options):
        total = 0
        limit = max(1, options["limit"])
        while True:
            removed = cleanup_expired_downloads(limit=limit)
            total += removed
            if removed < limit:
                break
        self.stdout.write(self.style.SUCCESS(f"Cleaned up {total} expired download(s)."))
