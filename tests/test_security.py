import json
import logging
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from app.auth import hash_password, verify_password, RedactingFilter, RateLimiter
from app.secrets_store import SecretsStore

FAKE = "sk-test_only_never_real_12345678"

def test_password():
    hashed = hash_password("test password 123")
    assert verify_password("test password 123", hashed)
    assert not verify_password("wrong", hashed)
    assert hash_password("test password 123") != hashed

def test_store(tmp_path, monkeypatch):
    monkeypatch.delenv("GALLERYTO_API_KEY", raising=False)
    monkeypatch.setenv("GALLERYTO_SECRET_KEY", Fernet.generate_key().decode())
    store = SecretsStore(tmp_path / "data")
    store.save_key(FAKE)
    assert FAKE not in store.path.read_text()
    assert store.get_key() == FAKE
    assert store.masked() == "sk-\u2026" + FAKE[-4:]
    store.delete_key()
    assert store.masked() is None

def test_local_key_outside_data(tmp_path, monkeypatch):
    monkeypatch.delenv("GALLERYTO_SECRET_KEY", raising=False)
    store = SecretsStore(tmp_path / "data")
    assert store.local_key == tmp_path / "secret.key"
    assert store.local_key.exists()

def test_environment_override(tmp_path, monkeypatch):
    monkeypatch.setenv("GALLERYTO_API_KEY", FAKE)
    s = SecretsStore(tmp_path / "data")
    assert s.get_key() == FAKE
    assert s.environment_provided()
    with pytest.raises(ValueError):
        s.delete_key()

def test_log_redaction():
    rec = logging.LogRecord("test", 40, "", 0, "Authorization: Bearer other-secret %s", (FAKE,), None)
    RedactingFilter().filter(rec)
    assert FAKE not in rec.getMessage()
    assert "other-secret" not in rec.getMessage()

def test_limit():
    limiter = RateLimiter()
    for _ in range(5):
        limiter.check("login")
    with pytest.raises(HTTPException) as exc:
        limiter.check("login")
    assert exc.value.status_code == 429
