"""App configuration and database signal handlers for Offer Trust core."""
from django.apps import AppConfig
from django.db.backends.signals import connection_created


def configure_sqlite_pragmas(sender, connection, **kwargs):
    """Enable high-performance WAL mode and memory caches for SQLite."""
    if connection.vendor == "sqlite":
        try:
            with connection.cursor() as cursor:
                cursor.execute("PRAGMA journal_mode = WAL;")
                cursor.execute("PRAGMA synchronous = NORMAL;")
                cursor.execute("PRAGMA cache_size = -64000;")
                cursor.execute("PRAGMA mmap_size = 268435456;")
                cursor.execute("PRAGMA temp_store = MEMORY;")
        except Exception:
            pass


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"

    def ready(self):
        connection_created.connect(configure_sqlite_pragmas)
