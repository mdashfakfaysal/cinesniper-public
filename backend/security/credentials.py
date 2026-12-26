"""OS-native secure credential storage (Windows Credential Manager via keyring)."""
from __future__ import annotations

import logging
import os

logger = logging.getLogger("cinesniper.security")

SERVICE_NAME = "CineSniper"


def get_secret(key: str, env_fallback: str | None = None) -> str:
    """Read secret from OS credential vault first, falling back to environment variable."""
    try:
        import keyring

        val = keyring.get_password(SERVICE_NAME, key)
        if val:
            return val
    except Exception as exc:
        logger.debug("Keyring unavailable for %s: %s", key, type(exc).__name__)

    if env_fallback:
        return os.environ.get(env_fallback, "")
    return ""


def set_secret(key: str, value: str) -> bool:
    """Persist secret in OS credential vault (never writes plaintext files)."""
    try:
        import keyring

        if not value:
            delete_secret(key)
            return True
        keyring.set_password(SERVICE_NAME, key, value)
        return True
    except Exception as exc:
        logger.warning("Failed storing secret %s in OS keyring: %s", key, type(exc).__name__)
        return False


def delete_secret(key: str) -> bool:
    try:
        import keyring

        keyring.delete_password(SERVICE_NAME, key)
        return True
    except Exception:
        return False
