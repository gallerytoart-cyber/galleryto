"""Non-secret configuration. Provider credentials belong only to secrets_store."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

DEFAULTS = dict(language="en", base_url="https://api.openai.com/v1", model="gpt-image-1",
                quality="medium", size="1024x1536", access_mode="private", daily_cap=10,
                provider_daily_request_cap=60, retention_days=30, setup_done=False, admin_password="",
                author_url="https://www.linkedin.com/in/sajadtabasi", repo_url="https://github.com/gallerytoart-cyber/galleryto")

def validate_url(value):
    u = urlsplit(value)
    if (u.scheme not in ("http", "https") or not u.hostname or u.username or u.password
            or u.query or u.fragment or (u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1", "::1"))):
        raise ValueError("provider_url")
    return value.rstrip("/")

class Config:
    def __init__(self, data_dir=None):
        self.data = Path(data_dir or os.getenv("GALLERYTO_DATA", "data")).resolve()
        self.data.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.data / "config.json"
        self.values = DEFAULTS.copy()
        if self.path.exists():
            self.values.update(json.loads(self.path.read_text(encoding="utf8")))
        for key, default in DEFAULTS.items():
            if key in ("admin_password", "setup_done"):
                continue
            value = os.getenv("GALLERYTO_" + key.upper())
            if value is not None:
                self.values[key] = int(value) if isinstance(default, int) else value
        validate_url(self.values["base_url"])
        if not 1 <= int(self.values["provider_daily_request_cap"]) <= 100000:
            raise ValueError("invalid_settings")
        self.engine = os.getenv("GALLERYTO_ENGINE", "openai")
        self.models = Path(os.getenv("GALLERYTO_MODELS", "models"))
        self.trusted_proxies = set(filter(None, os.getenv("GALLERYTO_TRUSTED_PROXIES", "").split(",")))

    def save(self, **changes):
        if set(changes) - set(DEFAULTS):
            raise ValueError("invalid_settings")
        v = dict(self.values, **changes)
        validate_url(v["base_url"])
        if (v["language"] not in ("fa", "en") or v["quality"] not in ("low", "medium", "high")
                or v["access_mode"] not in ("private", "invite", "public")
                or not 1 <= int(v["retention_days"]) <= 3650 or not 1 <= int(v["daily_cap"]) <= 10000
                or len(v["model"]) > 160 or v["size"] not in ("1024x1024", "1024x1536", "1536x1024", "auto")):
            raise ValueError("invalid_settings")
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(v, ensure_ascii=False, indent=2), encoding="utf8")
        tmp.chmod(0o600)
        tmp.replace(self.path)
        self.values = v

    def public(self):
        return {k: v for k, v in self.values.items() if k != "admin_password"}
