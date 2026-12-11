"""Authenticated encryption for tenant provider credentials."""

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings


def _cipher(settings: Settings) -> Fernet:
    key = settings.provider_credential_encryption_key
    if key is None:
        raise RuntimeError(
            "PROVIDER_CREDENTIAL_ENCRYPTION_KEY is required for provider credentials"
        )
    try:
        return Fernet(key.get_secret_value().encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise RuntimeError("Invalid provider credential encryption key") from exc


def encrypt_credentials(plaintext: str, settings: Settings) -> bytes:
    """Return only authenticated ciphertext for storage."""
    return _cipher(settings).encrypt(plaintext.encode("utf-8"))


def decrypt_credentials(ciphertext: bytes, settings: Settings) -> str:
    """Decrypt at the provider call boundary; never include secrets in errors."""
    try:
        return _cipher(settings).decrypt(ciphertext).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError) as exc:
        raise ValueError("Provider credentials could not be decrypted") from exc
