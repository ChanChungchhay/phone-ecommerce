"""Audit records for sign-in events (Phase 04). Connected in CommerceConfig.ready().

Records name the account by ID only. Attempted usernames, passwords and IP addresses are not stored.
"""

from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .models import AuditEvent, User


@receiver(user_logged_in, dispatch_uid="smcs-audit-sign-in")
def signed_in(sender, request, user, **kwargs):
    from .sessions import is_staff_account

    AuditEvent.objects.create(actor=user, action="SIGN_IN", target=f"user:{user.pk}", details={"staff": is_staff_account(user)})


@receiver(user_logged_out, dispatch_uid="smcs-audit-sign-out")
def signed_out(sender, request, user, **kwargs):
    if user is not None and user.pk:
        AuditEvent.objects.create(actor=user, action="SIGN_OUT", target=f"user:{user.pk}")


@receiver(user_login_failed, dispatch_uid="smcs-audit-sign-in-failed")
def sign_in_failed(sender, credentials, request=None, **kwargs):
    account = User.objects.filter(username=credentials.get("username", "")).only("pk").first()
    AuditEvent.objects.create(actor=None, action="SIGN_IN_FAILED", target=f"user:{account.pk}" if account else "user:unknown")
