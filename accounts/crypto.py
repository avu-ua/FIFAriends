import base64
import hashlib
import hmac

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _fernet():
    key = settings.FIELD_ENCRYPTION_KEY
    if not key:
        if not settings.DEBUG:
            raise ImproperlyConfigured("FIELD_ENCRYPTION_KEY must be configured.")
        digest = hashlib.sha256(settings.SECRET_KEY.encode()).digest()
        key = base64.urlsafe_b64encode(digest).decode()
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise ImproperlyConfigured("FIELD_ENCRYPTION_KEY must be a valid Fernet key.") from exc


def encrypt(value):
    if not value:
        return ""
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value):
    if not value:
        return ""
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return "[encrypted]"


def blind_index(value):
    normalized = value.strip().casefold()
    return hmac.new(
        settings.BLIND_INDEX_KEY.encode(),
        normalized.encode(),
        hashlib.sha256,
    ).hexdigest()


def code_digest(code):
    return hmac.new(
        settings.BLIND_INDEX_KEY.encode(),
        code.encode(),
        hashlib.sha256,
    ).hexdigest()
