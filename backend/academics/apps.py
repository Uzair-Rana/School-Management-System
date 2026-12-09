from django.apps import AppConfig


class AcademicsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "academics"

    def ready(self):
        from core import live

        live.connect()
        from django.db.models.signals import post_save

        from .models import Period

        def period_added(sender, instance, created, **kw):
            if created and not instance.is_break:
                from .timetable import schedule_fill

                schedule_fill()

        post_save.connect(period_added, sender=Period, dispatch_uid="timetable_period_added")
