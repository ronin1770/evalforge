"""Session-bound CSRF tokens for cookie-authenticated requests."""

import hashlib
import hmac

from app.core.config import Settings


def csrf_token(raw_session: str, settings: Settings) -> str:
    key = settings.jwt_signing_key.get_secret_value().encode()
    return hmac.new(key, b"csrf\0" + raw_session.encode(), hashlib.sha256).hexdigest()


def valid_csrf(raw_session: str, supplied: str | None, settings: Settings) -> bool:
    return bool(supplied) and hmac.compare_digest(
        csrf_token(raw_session, settings), supplied
    )
