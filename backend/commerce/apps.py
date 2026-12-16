from django.apps import AppConfig


class CommerceConfig(AppConfig):
    name = "commerce"

    def ready(self):
        from . import payway, security_audit  # noqa: F401  (sign-in audit receivers; PayWay settings check)
