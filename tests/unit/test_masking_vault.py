"""Unit tests for the encrypted local token vault and masking integration."""

from __future__ import annotations

import sqlite3

import pytest

from pvcfo.config import get_settings, reload_settings
from pvcfo.core.crypto import DecryptionError
from pvcfo.masking.masking import mask_text
from pvcfo.masking.vault import TokenVault

SALT = "vault-test-salt"
IBAN = "DE89 3704 0044 0532 0130 00"


@pytest.fixture
def isolated_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("PVC_FO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PVC_FO_MASKING_SALT", SALT)
    monkeypatch.setenv("PVC_FO_ENCRYPTION_KEY", "vault-test-encryption-key")
    monkeypatch.setenv("PVC_FO_TOKEN_MAP_TTL_MINUTES", "15")
    reload_settings()
    yield tmp_path
    monkeypatch.undo()
    reload_settings()


def test_default_vault_uses_settings_path_key_and_ttl(isolated_settings) -> None:
    settings = get_settings()
    assert settings.token_vault_path == isolated_settings / "data" / "token_vault.db"
    vault = TokenVault()
    assert vault.path == settings.token_vault_path
    assert vault.secret == "vault-test-encryption-key"
    assert vault.ttl_seconds == 900
    assert vault.path.exists()


def test_store_resolve_and_encryption_at_rest(isolated_settings) -> None:
    vault = TokenVault()
    token = "[IBAN_ABCDEFGHIJ]"
    vault.store(token, "IBAN", IBAN)
    entry = vault.resolve(token)
    assert entry is not None
    assert entry.token == token
    assert entry.entity_type == "IBAN"
    assert entry.value == IBAN
    assert entry.expires_at > entry.created_at

    # Unknown and malformed tokens resolve to None.
    assert vault.resolve("[IBAN_UNKNOWN123]") is None
    assert vault.resolve("[IBAN_ABCDEFGHIJ]x") is None
    assert vault.resolve("") is None

    # The SQLite database must not contain the raw value (only ciphertext).
    raw_db = vault.path.read_bytes()
    assert IBAN.encode("utf-8") not in raw_db
    assert b"3704" not in raw_db
    assert b"0532" not in raw_db
    # Sanity check: the token row itself is stored (as an index key).
    with sqlite3.connect(vault.path) as connection:
        rows = connection.execute("SELECT token, entity_type, ciphertext FROM token_map").fetchall()
    assert len(rows) == 1
    assert rows[0][0] == token and rows[0][1] == "IBAN"
    assert rows[0][2] != IBAN and IBAN not in rows[0][2]


def test_ttl_expiry_is_clock_driven_and_purge_removes_rows(tmp_path) -> None:
    now = [1_000_000.0]
    vault = TokenVault(
        tmp_path / "vault.db",
        secret="test-secret",
        ttl_minutes=15,
        clock=lambda: now[0],
    )
    token = "[PERSON_ABCDEFGHIJ]"
    vault.store(token, "PERSON", "Max Mustermann")
    assert vault.resolve(token) is not None

    now[0] += 14 * 60
    assert vault.resolve(token) is not None  # still inside the 15 minute TTL

    now[0] += 2 * 60
    assert vault.resolve(token) is None  # expired
    assert vault.purge_expired() == 1
    assert vault.purge_expired() == 0
    assert vault.resolve(token) is None

    # Re-storing refreshes the TTL.
    vault.store(token, "PERSON", "Max Mustermann")
    assert vault.resolve(token) is not None
    now[0] += 16 * 60
    assert vault.resolve(token) is None


def test_store_upserts_value_and_refreshes_expiry(tmp_path) -> None:
    now = [500.0]
    vault = TokenVault(tmp_path / "vault.db", secret="s", ttl_minutes=5, clock=lambda: now[0])
    token = "[EMAIL_ABCDEFGHIJ]"
    vault.store(token, "EMAIL", "old@example.org")
    now[0] += 240
    vault.store(token, "EMAIL", "new@example.org")
    now[0] += 240
    entry = vault.resolve(token)
    assert entry is not None
    assert entry.value == "new@example.org"
    assert entry.expires_at == 740.0 + 300  # refreshed at t=740, not at t=980
    now[0] += 61
    assert vault.resolve(token) is None


def test_default_ttl_comes_from_settings(isolated_settings) -> None:
    now = [10_000.0]
    vault = TokenVault(clock=lambda: now[0])
    vault.store("[IBAN_ABCDEFGHIJ]", "IBAN", IBAN)
    now[0] += 15 * 60 - 1
    assert vault.resolve("[IBAN_ABCDEFGHIJ]") is not None
    now[0] += 1
    assert vault.resolve("[IBAN_ABCDEFGHIJ]") is None


def test_secret_falls_back_to_masking_salt(isolated_settings, monkeypatch) -> None:
    monkeypatch.setenv("PVC_FO_ENCRYPTION_KEY", "")
    reload_settings()
    vault = TokenVault()
    assert vault.secret == SALT
    token = "[CARD_ABCDEFGHIJ]"
    vault.store(token, "CARD", "4111 1111 1111 1111")
    entry = vault.resolve(token)
    assert entry is not None and entry.value == "4111 1111 1111 1111"


def test_wrong_secret_cannot_decrypt_stored_value(tmp_path) -> None:
    path = tmp_path / "vault.db"
    TokenVault(path, secret="right-secret", ttl_minutes=5).store(
        "[IBAN_ABCDEFGHIJ]", "IBAN", IBAN
    )
    wrong = TokenVault(path, secret="wrong-secret", ttl_minutes=5)
    with pytest.raises(DecryptionError):
        wrong.resolve("[IBAN_ABCDEFGHIJ]")


def test_vault_argument_to_mask_text_registers_tokens(tmp_path) -> None:
    now = [2_000.0]
    vault = TokenVault(tmp_path / "vault.db", secret="s", ttl_minutes=15, clock=lambda: now[0])
    text = "Kontoinhaber: Max Mustermann\nIBAN: DE89 3704 0044 0532 0130 00\nBIC: NORDDEFFXXX"
    result = mask_text(text, SALT, vault=vault)
    assert len(result.entities) == 3
    expected_raw = {
        "PERSON": "Max Mustermann",
        "IBAN": IBAN,
        "SWIFT": "NORDDEFFXXX",
    }
    for entity in result.entities:
        entry = vault.resolve(entity.token)
        assert entry is not None
        assert entry.value == expected_raw[entity.entity_type]
    # The vault database never contains a raw value.
    raw_db = vault.path.read_bytes()
    assert b"Max Mustermann" not in raw_db
    assert b"DE89" not in raw_db
    # Expired tokens are no longer resolvable through the vault.
    now[0] += 16 * 60
    for entity in result.entities:
        assert vault.resolve(entity.token) is None


def test_vault_rejects_invalid_store_arguments(tmp_path) -> None:
    vault = TokenVault(tmp_path / "vault.db", secret="s", ttl_minutes=1)
    with pytest.raises(ValueError):
        vault.store("", "IBAN", IBAN)
    with pytest.raises(ValueError):
        vault.store("[IBAN_ABCDEFGHIJ]", "", IBAN)
    with pytest.raises(ValueError):
        vault.store("[IBAN_ABCDEFGHIJ]", "IBAN", "")
    with pytest.raises(ValueError):
        TokenVault(tmp_path / "x.db", secret="", ttl_minutes=1)
    with pytest.raises(ValueError):
        TokenVault(tmp_path / "x.db", secret="s", ttl_minutes=-1)
