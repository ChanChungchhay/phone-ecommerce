import hashlib
import logging
from smtplib import SMTPException
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import authenticate, password_validation, update_session_auth_hash
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers, status
from rest_framework.exceptions import PermissionDenied, Throttled, ValidationError
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from .access import CAPABILITIES, allowed
from .models import Address, AuditEvent, User, WarrantyRecord
from .sessions import end_session, enforce_csrf, is_staff_account, start_session


logger = logging.getLogger(__name__)


def _update_user_fields(user, changes):
    for field, value in changes.items():
        setattr(user, field, value)
    if changes:
        user.save(update_fields=tuple(changes))
    return user


class UserSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "role", "language", "phone", "permissions"]
        read_only_fields = ["id", "username", "email", "role"]

    def get_permissions(self, user) -> dict[str, bool]:
        return {capability: allowed(user, capability) for capability in sorted(CAPABILITIES)}

    def update(self, instance, validated_data):
        return _update_user_fields(instance, validated_data)


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)
    staff = serializers.BooleanField(default=False, help_text="Staff sign-in: refuse customer accounts instead of signing them in.")


class RegisterSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(required=True, max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

    class Meta:
        model = User
        fields = ["username", "email", "password", "first_name", "last_name", "language"]

    def validate(self, attrs):
        attrs["email"] = attrs["email"].lower()
        if User.objects.filter(email__iexact=attrs["email"]).exists():
            raise ValidationError({"email": "This email address is already registered."})
        try:
            password_validation.validate_password(attrs["password"], User(**attrs))
        except DjangoValidationError as error:
            raise ValidationError({"password": error.messages}) from error
        return attrs

    def create(self, validated_data):
        try:
            with transaction.atomic():
                return User.objects.create_user(**validated_data)
        except IntegrityError as error:
            if User.objects.filter(email=validated_data["email"]).exists():
                raise ValidationError({"email": "This email address is already registered."}) from error
            raise ValidationError({"username": "This username is already registered."}) from error


class SessionSerializer(serializers.Serializer):
    user = UserSerializer()


def signed_in(request, user):
    """Starts the cookie session. The response carries the profile only; the session key stays in the HttpOnly cookie."""
    start_session(request._request, user)
    return {"user": UserSerializer(user).data}


def _failure_key(username):
    return "smcs-login-failures:" + hashlib.sha256(username.strip().lower().encode()).hexdigest()


def _count_failure(key):
    timeout = settings.SMCS_LOGIN_FAILURE_MINUTES * 60
    if not cache.add(key, 1, timeout):
        try:
            cache.incr(key)
        except ValueError:  # The entry expired between add and incr.
            cache.set(key, 1, timeout)


class CsrfSerializer(serializers.Serializer):
    csrf_token = serializers.CharField()


class CurrentSessionSerializer(serializers.Serializer):
    user = UserSerializer(allow_null=True)


@method_decorator(ensure_csrf_cookie, name="dispatch")
@method_decorator(never_cache, name="dispatch")
class CurrentSessionView(generics.GenericAPIView):
    """App start-up: who is signed in on this device (user is null when no one is). Also sets the CSRF cookie."""

    permission_classes = [AllowAny]
    serializer_class = CurrentSessionSerializer

    def get(self, request):
        user = request.user if request.user.is_authenticated else None
        return Response({"user": UserSerializer(user).data if user else None})


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(generics.GenericAPIView):
    """Sets the CSRF cookie. Clients send its value in the X-CSRFToken header on every unsafe request."""

    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = CsrfSerializer

    def get(self, request):
        return Response({"csrf_token": get_token(request)})


@method_decorator(never_cache, name="dispatch")
class IdentityView(generics.GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "identity"

    def initial(self, request, *args, **kwargs):
        enforce_csrf(request)  # No one is signed in yet, so the session check that normally does this has not run.
        super().initial(request, *args, **kwargs)


class LoginView(IdentityView):
    serializer_class = LoginSerializer

    @extend_schema(responses=SessionSerializer)
    @transaction.atomic
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        credentials = serializer.validated_data
        supplied = credentials["username"]
        users = User.objects.select_for_update()
        account = users.filter(email__iexact=supplied).first() if "@" in supplied else None
        if account is None:
            account = users.filter(username=supplied).first()
        username = account.username if account else supplied
        # Limit guesses per account as well as per address (the "identity" throttle), without revealing whether it exists.
        failures = _failure_key(username)
        if cache.get(failures, 0) >= settings.SMCS_LOGIN_FAILURE_LIMIT:
            raise Throttled(wait=settings.SMCS_LOGIN_FAILURE_MINUTES * 60, detail="Too many failed sign-in attempts. Try again later.")
        user = authenticate(request=request, username=username, password=credentials["password"])
        if user is None:
            _count_failure(failures)
            return Response({"detail": "Invalid username or password."}, status=status.HTTP_401_UNAUTHORIZED)
        cache.delete(failures)
        if credentials["staff"] and not is_staff_account(user):
            return Response(
                {"detail": "This sign-in is for shop staff. Customers sign in from My account."}, status=status.HTTP_403_FORBIDDEN,
            )
        return Response(signed_in(request, user))


class RegistrationView(IdentityView):
    serializer_class = RegisterSerializer

    @extend_schema(responses={201: SessionSerializer})
    @transaction.atomic
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        AuditEvent.objects.create(actor=user, action="ACCOUNT_REGISTERED", target=f"user:{user.pk}")
        return Response(signed_in(request, user), status=status.HTTP_201_CREATED)


@method_decorator(never_cache, name="dispatch")
class ProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user


@method_decorator(never_cache, name="dispatch")
class LogoutView(generics.GenericAPIView):
    serializer_class = LoginSerializer

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        end_session(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


@method_decorator(never_cache, name="dispatch")
class PasswordChangeView(generics.GenericAPIView):
    """Signed-in password change. This device stays signed in; every other session of the account ends."""

    serializer_class = PasswordChangeSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "identity"

    @extend_schema(responses={204: None})
    @transaction.atomic
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        user = User.objects.select_for_update().get(pk=request.user.pk)
        if not user.check_password(values["current_password"]):
            raise ValidationError({"current_password": "The current password is not correct."})
        try:
            password_validation.validate_password(values["new_password"], user)
        except DjangoValidationError as error:
            raise ValidationError({"new_password": error.messages}) from error
        user.set_password(values["new_password"])
        user.save(update_fields=["password"])
        # Sessions carry a hash of the password. Update this one (with a new key) so only the other sessions end.
        update_session_auth_hash(request._request, user)
        AuditEvent.objects.create(actor=user, action="PASSWORD_CHANGED", target=f"user:{user.pk}")
        return Response(status=status.HTTP_204_NO_CONTENT)


class RecoverySerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class RecoveryView(IdentityView):
    serializer_class = RecoverySerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(email__iexact=serializer.validated_data["email"], is_active=True).first()
        if user and user.has_usable_password():
            AuditEvent.objects.create(actor=None, action="PASSWORD_RESET_REQUESTED", target=f"user:{user.pk}")
            token = default_token_generator.make_token(user)
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            fragment = urlencode({"uid": uid, "token": token})
            url = f"{settings.STOREFRONT_ORIGIN.rstrip('/')}/reset-password#{fragment}"
            try:
                send_mail("Reset your SMCS password", f"Use this link to reset your password: {url}", None, [user.email])
            except (SMTPException, OSError):
                logger.warning("SMCS password recovery could not send email.")
        return Response({"detail": "If an active account matches, recovery instructions will be sent."})


class ResetSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=80)
    token = serializers.CharField(max_length=100)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class ResetView(IdentityView):
    serializer_class = ResetSerializer

    @extend_schema(responses={204: None})
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        with transaction.atomic():
            rejected = self.reset(values)
        if rejected is not None:
            # Written after the transaction ends, so the record is kept although the reset is refused.
            AuditEvent.objects.create(actor=None, action="PASSWORD_RESET_REJECTED", target=f"user:{rejected.pk}")
            raise ValidationError({"detail": "Invalid or expired recovery link."})
        return Response(status=status.HTTP_204_NO_CONTENT)

    def reset(self, values):
        """Sets the new password. Returns the account when the link is wrong or expired, otherwise None."""
        try:
            user_id = int(force_str(urlsafe_base64_decode(values["uid"])))
            user = User.objects.select_for_update().get(pk=user_id, is_active=True)
        except (User.DoesNotExist, ValueError, OverflowError):
            raise ValidationError({"detail": "Invalid or expired recovery link."})
        if not default_token_generator.check_token(user, values["token"]):
            return user
        try:
            password_validation.validate_password(values["password"], user)
        except DjangoValidationError as error:
            raise ValidationError({"password": error.messages}) from error
        user.set_password(values["password"])
        user.save(update_fields=["password"])
        # Sessions store a hash of the password, so every existing session of this account stops working now.
        AuditEvent.objects.create(actor=None, action="PASSWORD_RESET_COMPLETED", target=f"user:{user.pk}")
        return None


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = ["id", "name", "phone", "line1", "city", "label"]


class OwnAddresses:
    serializer_class = AddressSerializer

    def get_queryset(self):
        return Address.objects.filter(customer=self.request.user).order_by("id")


class AddressListView(OwnAddresses, generics.ListCreateAPIView):
    def perform_create(self, serializer):
        serializer.save(customer=self.request.user)


class AddressDetailView(OwnAddresses, generics.RetrieveUpdateDestroyAPIView):
    pass


STAFF_ROLES = [User.Role.MANAGER, User.Role.CASHIER, User.Role.STOCK_KEEPER]
STAFF_ROLE_CHOICES = [(role.value, role.label) for role in STAFF_ROLES]


class CanManageRoles(BasePermission):
    """Only the owner (or someone the owner explicitly allowed) may see or change staff accounts."""

    def has_permission(self, request, view):
        return allowed(request.user, "manage_roles")


class StaffSerializer(serializers.ModelSerializer):
    permissions = serializers.DictField(child=serializers.BooleanField(), required=False)
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True, allow_null=True)

    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "email", "role", "permissions", "is_active", "last_login"]
        read_only_fields = ["id", "username", "last_login"]

    def validate_role(self, role):
        if role == User.Role.OWNER:
            raise ValidationError("Owner accounts are managed by the deployment operator.")
        return role

    def validate_permissions(self, permissions):
        if set(permissions) - (CAPABILITIES - {"manage_roles"}):
            raise ValidationError("One or more permissions cannot be delegated.")
        return permissions

    def validate_email(self, email):
        email = (email or "").strip().lower() or None
        others = User.objects.exclude(pk=self.instance.pk) if self.instance else User.objects.all()
        if email and others.filter(email__iexact=email).exists():
            raise ValidationError("This email address is already registered.")
        return email

    def update(self, instance, validated_data):
        return _update_user_fields(instance, validated_data)


class StaffCreateSerializer(StaffSerializer):
    """The owner sets a first password; it must pass the same rules as every other password."""

    role = serializers.ChoiceField(choices=STAFF_ROLE_CHOICES)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

    class Meta(StaffSerializer.Meta):
        fields = StaffSerializer.Meta.fields + ["password"]
        read_only_fields = ["id", "is_active", "last_login"]

    def validate(self, attrs):
        candidate = User(**{key: value for key, value in attrs.items() if key not in {"password", "permissions"}})
        try:
            password_validation.validate_password(attrs["password"], candidate)
        except DjangoValidationError as error:
            raise ValidationError({"password": error.messages}) from error
        return attrs

    def create(self, validated_data):
        try:
            with transaction.atomic():
                return User.objects.create_user(**validated_data)
        except IntegrityError as error:
            raise ValidationError({"username": "This username is already registered."}) from error


class StaffUsers:
    serializer_class = StaffSerializer
    permission_classes = [IsAuthenticated, CanManageRoles]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return User.objects.none()
        if not allowed(self.request.user, "manage_roles"):
            raise PermissionDenied()
        return User.objects.exclude(role=User.Role.OWNER).exclude(is_superuser=True).exclude(is_staff=True).order_by("username")


class StaffListView(StaffUsers, generics.ListCreateAPIView):
    """Staff accounts. ?role=CUSTOMER lists customer accounts instead, for example to promote one."""

    def get_serializer_class(self):
        return StaffCreateSerializer if self.request.method == "POST" else StaffSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        role = self.request.query_params.get("role")
        return queryset.filter(role=role) if role in User.Role.values else queryset.exclude(role=User.Role.CUSTOMER)

    @transaction.atomic
    def perform_create(self, serializer):
        user = serializer.save()
        AuditEvent.objects.create(
            actor=self.request.user, action="STAFF_CREATED", target=f"user:{user.pk}",
            details={"role": user.role, "permissions": user.permissions},
        )


class StaffDetailView(StaffUsers, generics.RetrieveUpdateAPIView):
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        queryset = super().get_queryset()
        return queryset.select_for_update() if self.request.method == "PATCH" else queryset

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        before = (serializer.instance.role, dict(serializer.instance.permissions), serializer.instance.is_active)
        user = serializer.save()
        if before[:2] != (user.role, user.permissions):
            AuditEvent.objects.create(
                actor=self.request.user, action="STAFF_PERMISSIONS_UPDATED", target=f"user:{user.pk}",
                details={"role": user.role, "permissions": user.permissions},
            )
        if before[2] != user.is_active:
            # An inactive account is signed out on its next request: Django's session check rejects inactive users.
            action = "STAFF_REACTIVATED" if user.is_active else "STAFF_DEACTIVATED"
            AuditEvent.objects.create(actor=self.request.user, action=action, target=f"user:{user.pk}")


class AuditSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.username", read_only=True, allow_null=True)

    class Meta:
        model = AuditEvent
        fields = ["id", "actor", "action", "target", "details", "created_at"]


class AuditListView(generics.ListAPIView):
    serializer_class = AuditSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return AuditEvent.objects.none()
        if not allowed(self.request.user, "read_audit"):
            raise PermissionDenied()
        queryset = AuditEvent.objects.select_related("actor")
        for attribute in ("action", "target"):
            term = self.request.query_params.get(attribute, "").strip()[:160]
            if term:
                queryset = queryset.filter(**{attribute + "__iexact": term})
        return queryset


class AccountWarrantySerializer(serializers.ModelSerializer):
    product = serializers.CharField(source="line.name", read_only=True)
    order = serializers.CharField(source="line.order.number", read_only=True)
    serial_suffix = serializers.SerializerMethodField()

    class Meta:
        model = WarrantyRecord
        fields = ["id", "product", "order", "serial_suffix", "starts_at", "ends_at", "terms"]

    def get_serial_suffix(self, warranty) -> str:
        return warranty.unit.serial_number[-4:]


class WarrantyListView(generics.ListAPIView):
    serializer_class = AccountWarrantySerializer

    def get_queryset(self):
        queryset = WarrantyRecord.objects.select_related("line__order", "unit").order_by("-starts_at", "-id")
        if allowed(self.request.user, "view_orders"):
            term = self.request.query_params.get("search")
            if term:
                queryset = queryset.filter(unit__serial_number__iexact=term)
            return queryset
        return queryset.filter(line__order__customer=self.request.user)
