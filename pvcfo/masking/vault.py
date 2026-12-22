"""Encrypted, local-only token vault for detokenisation.

The vault maps a deterministic masking token (for example
``[IBAN_7KQ2M4XW]``) to its raw value.  It is intentionally separate from the
privacy gateway and must never be exposed to it.

* Storage: SQLite at ``settings.token_vault_path`` (default
  ``data/token_vault.db``), table ``token_map``.
* Encryption: Fernet (via :func:`pvcfo.core.crypto.encrypt_text`) using
  ``settings.encryption_key or settings.masking_salt`` as the secret.  Only
  ciphertext is stored; the raw value is never written to the database or logs.
* TTL: ``settings.token_map_ttl_minutes`` (default 15 minutes).  Expired entries
  are ignored by :meth:`TokenVault.resolve` and removed by
  :meth:`TokenVault.purge_expired`.
* Tests may inject a clock callable returning epoch seconds.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from pvcfo.config import Settings, get_settings
from pvcfo.core.crypto import decrypt_text, encrypt_text

__all__ = ["TokenVault", "VaultEntry"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS token_map (
    token TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    ciphertext TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_token_map_expires_at ON token_map(expires_at);
"""


@dataclass(frozen=True, slots=True)
class VaultEntry:
    """A resolved token mapping.  ``value`` is the raw local value."""

    token: str
    entity_type: str
    value: str
    created_at: float
    expires_at: float


class TokenVault:
    """SQLite + Fernet token vault with TTL.

    Parameters
    ----------
    path:
        SQLite file path.  Defaults to ``settings.token_vault_path``.
    settings:
        Settings object to use.  Defaults to ``pvcfo.config.get_settings()``.
    secret:
        Override encryption secret.  Defaults to
        ``settings.encryption_key or settings.masking_salt``.
    ttl_minutes:
        Override TTL.  Defaults to ``settings.token_map_ttl_minutes``.
    clock:
        Callable returning the current epoch time in seconds (test injection).
    """

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        settings: Settings | None = None,
        secret: str | None = None,
        ttl_minutes: float | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.path = Path(path) if path is not None else Path(self.settings.token_vault_path)
        if secret is not None:
            self.secret = secret
        else:
            self.secret = self.settings.encryption_key or self.settings.masking_salt
        if not self.secret:
            raise ValueError("Token vault encryption secret is empty")
        if ttl_minutes is None:
            ttl_minutes = self.settings.token_map_ttl_minutes
        if ttl_minutes < 0:
            raise ValueError("ttl_minutes must be >= 0")
        self.ttl_seconds = int(round(float(ttl_minutes) * 60))
        self._clock: Callable[[], float] = clock or time.time
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    # -- internals -------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path), timeout=5.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def _ensure_schema(self) -> None:
        with closing(self._connect()) as connection, connection:
            connection.executescript(_SCHEMA)

    def now(self) -> float:
        """Current vault time according to the injected clock."""

        return float(self._clock())

    # -- public API ------------------------------------------------------
    def store(
        self,
        token: str,
        entity_type: str,
        value: str,
        *,
        ttl_seconds: float | None = None,
    ) -> None:
        """Store/replace ``token`` with an encrypted raw value.

        Re-storing refreshes the TTL (the newest value wins, which handles the
        same token appearing with different formatting in a later document).
        """

        if not isinstance(token, str) or not token.strip():
            raise ValueError("token must be a non-empty string")
        if not isinstance(entity_type, str) or not entity_type.strip():
            raise ValueError("entity_type must be a non-empty string")
        if not isinstance(value, str) or not value:
            raise ValueError("value must be a non-empty string")
        ttl = self.ttl_seconds if ttl_seconds is None else float(ttl_seconds)
        if ttl < 0:
            raise ValueError("ttl_seconds must be >= 0")
        now = self.now()
        expires_at = now + ttl
        ciphertext = encrypt_text(value, self.secret)
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                    INSERT INTO token_map (token, entity_type, ciphertext, created_at, expires_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(token) DO UPDATE SET
                        entity_type = excluded.entity_type,
                        ciphertext = excluded.ciphertext,
                        created_at = excluded.created_at,
                        expires_at = excluded.expires_at
                    """,
                (token, entity_type.strip().upper(), ciphertext, now, expires_at),
            )

    def resolve(self, token: str) -> VaultEntry | None:
        """Return the entry for ``token`` or ``None`` if unknown/expired."""

        if not isinstance(token, str) or not token:
            return None
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT token, entity_type, ciphertext, created_at, expires_at "
                "FROM token_map WHERE token = ?",
                (token,),
            ).fetchone()
        if row is None:
            return None
        if float(row["expires_at"]) <= self.now():
            return None
        value = decrypt_text(str(row["ciphertext"]), self.secret)
        return VaultEntry(
            token=str(row["token"]),
            entity_type=str(row["entity_type"]),
            value=value,
            created_at=float(row["created_at"]),
            expires_at=float(row["expires_at"]),
        )

    def purge_expired(self) -> int:
        """Delete expired entries and return how many rows were removed."""

        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "DELETE FROM token_map WHERE expires_at <= ?", (self.now(),)
            )
            return int(cursor.rowcount or 0)
