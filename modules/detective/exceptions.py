"""Pure domain exceptions for Data Detective (independent of HTTP/FastAPI)."""

from __future__ import annotations


class DetectiveDomainError(Exception):
    """Base domain exception mapped to HTTP responses at the presentation boundary."""

    status_code: int = 400


class SessionNotFoundError(DetectiveDomainError):
    status_code = 404


class DatasetNotFoundError(DetectiveDomainError):
    status_code = 404


class SnapshotNotFoundError(DetectiveDomainError):
    status_code = 404


class InvalidFileError(DetectiveDomainError):
    status_code = 400


class PayloadTooLargeError(DetectiveDomainError):
    status_code = 413


class ProviderConnectionError(DetectiveDomainError):
    status_code = 400


class ProviderBadGatewayError(DetectiveDomainError):
    status_code = 502
