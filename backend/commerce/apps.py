from django.apps import AppConfig


class CommerceConfig(AppConfig):
    name = "commerce"

    def ready(self):
        from . import security_audit  # noqa: F401  (connects the sign-in audit receivers)
