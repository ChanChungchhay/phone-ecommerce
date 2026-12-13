import logging
from smtplib import SMTPException
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import authenticate, password_validation
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers, status
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from .access import CAPABILITIES, allowed
from .models import Address, AuditEvent, User, WarrantyRecord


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
    token = serializers.CharField()
    user = UserSerializer()


def issue_token(user):
    User.objects.select_for_update().get(pk=user.pk)
    Token.objects.filter(user=user).delete()
    return {"token": Token.objects.create(user=user).key, "user": UserSerializer(user).data}


@method_decorator(never_cache, name="dispatch")
class IdentityView(generics.GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "identity"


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
        user = authenticate(request=request, username=username, password=credentials["password"])
        if user is None:
            return Response({"detail": "Invalid username or password."}, status=status.HTTP_401_UNAUTHORIZED)
        return Response(issue_token(user))


class RegistrationView(IdentityView):
    serializer_class = RegisterSerializer

    @extend_schema(responses={201: SessionSerializer})
    @transaction.atomic
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(issue_token(serializer.save()), status=status.HTTP_201_CREATED)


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
        request.auth.delete()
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
    @transaction.atomic
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            user_id = int(force_str(urlsafe_base64_decode(values["uid"])))
            user = User.objects.select_for_update().get(pk=user_id, is_active=True)
        except (User.DoesNotExist, ValueError, OverflowError):
            raise ValidationError({"detail": "Invalid or expired recovery link."})
        if not default_token_generator.check_token(user, values["token"]):
            raise ValidationError({"detail": "Invalid or expired recovery link."})
        try:
            password_validation.validate_password(values["password"], user)
        except DjangoValidationError as error:
            raise ValidationError({"password": error.messages}) from error
        user.set_password(values["password"])
        user.save(update_fields=["password"])
        Token.objects.filter(user=user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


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


class StaffSerializer(serializers.ModelSerializer):
    permissions = serializers.DictField(child=serializers.BooleanField(), required=False)

    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "role", "permissions"]
        read_only_fields = ["id", "username", "first_name", "last_name"]

    def validate_role(self, role):
        if role == User.Role.OWNER:
            raise ValidationError("Owner accounts are managed by the deployment operator.")
        return role

    def validate_permissions(self, permissions):
        if set(permissions) - (CAPABILITIES - {"manage_roles"}):
            raise ValidationError("One or more permissions cannot be delegated.")
        return permissions

    def update(self, instance, validated_data):
        return _update_user_fields(instance, validated_data)


class StaffUsers:
    serializer_class = StaffSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return User.objects.none()
        if not allowed(self.request.user, "manage_roles"):
            raise PermissionDenied()
        return User.objects.exclude(role=User.Role.OWNER).exclude(is_superuser=True).exclude(is_staff=True).order_by("username")


class StaffListView(StaffUsers, generics.ListAPIView):
    pass


class StaffDetailView(StaffUsers, generics.RetrieveUpdateAPIView):
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        queryset = super().get_queryset()
        return queryset.select_for_update() if self.request.method == "PATCH" else queryset

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        user = serializer.save()
        AuditEvent.objects.create(
            actor=self.request.user, action="STAFF_PERMISSIONS_UPDATED", target=f"user:{user.pk}",
            details={"role": user.role, "permissions": user.permissions},
        )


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
