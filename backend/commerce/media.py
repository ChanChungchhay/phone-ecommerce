from io import BytesIO
import re
from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404
from django.views.decorators.http import require_safe
from drf_spectacular.utils import extend_schema
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from .access import allowed
from .models import AuditEvent


MAX_UPLOAD_BYTES = 4 * 1024 * 1024
MAX_PHOTO_PIXELS = 12_000_000
MAX_PHOTO_SIDE = 5_000
PHOTO_FORMATS = ("JPEG", "PNG", "WEBP")
UPLOAD_CAPABILITIES = {"catalog": "manage_catalog", "device": "receive_purchase"}
CATALOG_IMAGE_ROUTE = r"media/catalog/(?P<name>[0-9a-f]{32}\.webp)"


class UploadTooLarge(APIException):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_detail = "Upload one image of up to 4 MB."


def is_catalog_media_url(url):
    return re.fullmatch("/" + CATALOG_IMAGE_ROUTE, url) is not None


def normalize_photo(upload):
    if upload.size > MAX_UPLOAD_BYTES:
        raise UploadTooLarge()
    output = BytesIO()
    try:
        with Image.open(upload, formats=PHOTO_FORMATS) as source:
            if (max(source.size) > MAX_PHOTO_SIDE or source.width * source.height > MAX_PHOTO_PIXELS):
                raise ValidationError({"image": "Use a photo up to 12 megapixels and 5,000 pixels on either side."})
            if getattr(source, "is_animated", False):
                raise ValidationError({"image": "Upload a single still image."})
            photo = ImageOps.exif_transpose(source)
            photo.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            mode = "RGBA" if "A" in photo.getbands() or "transparency" in photo.info else "RGB"
            photo = photo.convert(mode)
            photo.save(output, format="WEBP", quality=85, exif=b"", icc_profile=b"", xmp=b"")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError) as error:
        raise ValidationError({"image": "Upload a valid JPEG, PNG or WebP photo."}) from error
    return output.getvalue(), photo.width, photo.height


class CatalogImageInput(serializers.Serializer):
    image = serializers.FileField()
    purpose = serializers.ChoiceField(choices=list(UPLOAD_CAPABILITIES), default="catalog")


class CatalogImageResult(serializers.Serializer):
    url = serializers.CharField()
    width = serializers.IntegerField()
    height = serializers.IntegerField()


class CatalogImageUploadView(GenericAPIView):
    serializer_class = CatalogImageInput
    parser_classes = [MultiPartParser]

    @extend_schema(responses={201: CatalogImageResult})
    def post(self, request):
        if not any(allowed(request.user, permission) for permission in UPLOAD_CAPABILITIES.values()):
            raise PermissionDenied()
        length = request.META.get("CONTENT_LENGTH", "")
        if length and length.isdigit() and int(length) > MAX_UPLOAD_BYTES + 64 * 1024:
            raise UploadTooLarge()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        purpose = serializer.validated_data["purpose"]
        if not allowed(request.user, UPLOAD_CAPABILITIES[purpose]):
            raise PermissionDenied()
        photo, width, height = normalize_photo(serializer.validated_data["image"])
        name = default_storage.save(f"catalog/{uuid4().hex}.webp", ContentFile(photo))
        try:
            AuditEvent.objects.create(actor=request.user, action="catalog.image_upload", target=name,
                                      details={"purpose": purpose, "width": width, "height": height})
        except Exception:
            default_storage.delete(name)
            raise
        return Response({"url": default_storage.url(name), "width": width, "height": height},
                        status=status.HTTP_201_CREATED)


@require_safe
def catalog_image(request, name):
    try:
        file = default_storage.open("catalog/" + name, "rb")
    except FileNotFoundError as error:
        raise Http404 from error
    response = FileResponse(file, content_type="image/webp")
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response
