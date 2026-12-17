"""Consistent API error responses and exception handlers.

All API errors use one envelope::

    {"error": {"code": "...", "message": "...", "details": ...}}

Internal error text and tracebacks are never returned to clients.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.database import DatabaseNotConfiguredError

logger = logging.getLogger("api.errors")

_HTTP_ERROR_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
}


class APIError(Exception):
    """An expected API error with a stable machine-readable code."""

    def __init__(self, status_code, code, message, details=None, headers=None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


def error_response(status_code, code, message, details=None):
    """Build one error response in the common envelope."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details,
            }
        },
    )


def _validation_details(error):
    """Return JSON-safe validation error details."""
    details = []
    for item in error.errors():
        details.append(
            {
                "loc": [str(part) for part in item.get("loc", ())],
                "message": str(item.get("msg", "Invalid value.")),
                "type": str(item.get("type", "invalid")),
            }
        )
    return details


async def _handle_api_error(request, error):
    response = error_response(
        error.status_code,
        error.code,
        error.message,
        error.details,
    )
    if getattr(error, "headers", None):
        response.headers.update(error.headers)
    return response


async def _handle_validation_error(request, error):
    return error_response(
        422,
        "validation_error",
        "Request validation failed.",
        _validation_details(error),
    )


async def _handle_http_error(request, error):
    status_code = error.status_code
    detail = error.detail
    if isinstance(detail, str):
        message = detail
        details = None
    else:
        message = "Request failed."
        details = detail
    return error_response(
        status_code,
        _HTTP_ERROR_CODES.get(status_code, "http_error"),
        message,
        details,
    )


async def _handle_database_not_configured(request, error):
    return error_response(
        503,
        "database_not_configured",
        "Database is not configured.",
        None,
    )


async def _handle_unexpected_error(request, error):
    logger.exception(
        "Unhandled API error on %s %s",
        request.method,
        request.url.path,
    )
    return error_response(
        500,
        "internal_error",
        "An internal server error occurred.",
        None,
    )


def register_error_handlers(app: FastAPI):
    """Attach the common error handlers to one FastAPI app."""
    app.add_exception_handler(APIError, _handle_api_error)
    app.add_exception_handler(
        RequestValidationError, _handle_validation_error)
    app.add_exception_handler(
        StarletteHTTPException, _handle_http_error)
    app.add_exception_handler(
        DatabaseNotConfiguredError, _handle_database_not_configured)
    app.add_exception_handler(Exception, _handle_unexpected_error)
