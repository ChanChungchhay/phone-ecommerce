"""Request IDs, structured logs with redaction, and JSON errors for the API.

Every response carries an ``X-Request-ID`` header. The same ID is added to each
log record written while the request is handled and to the JSON body of an
unhandled API error, so a customer or staff member can quote it to support.
"""

import re
import uuid

from django.http import JsonResponse
from django.views import defaults

from smcs.logs import bind_request_id, current_request_id, unbind_request_id

REQUEST_ID_HEADER = "X-Request-ID"
# Accept an upstream ID (for example from Nginx) only if it is short and plain, so it cannot inject log lines.
_SAFE_INCOMING_ID = re.compile(r"[A-Za-z0-9-]{8,64}")


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = incoming if _SAFE_INCOMING_ID.fullmatch(incoming) else uuid.uuid4().hex
        request.request_id = request_id
        token = bind_request_id(request_id)
        try:
            response = self.get_response(request)
        finally:
            unbind_request_id(token)
        response[REQUEST_ID_HEADER] = request_id
        return response


def problem(request, status, code, title, detail):
    """An RFC 9457 problem response in the shape described in docs/api/README.md."""
    return JsonResponse(
        {
            "type": "about:blank",
            "title": title,
            "status": status,
            "code": code,
            "detail": detail,
            "request_id": getattr(request, "request_id", current_request_id()),
        },
        status=status,
        content_type="application/problem+json",
    )


def server_error(request, *args, **kwargs):
    """handler500: JSON for API clients, Django's plain page for everything else."""
    if request.path.startswith("/api/"):
        return problem(
            request, 500, "SERVER_ERROR", "Server error",
            "The server could not complete the request. Quote the request ID if you contact the store.",
        )
    return defaults.server_error(request, *args, **kwargs)
