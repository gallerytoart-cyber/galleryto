"""The ONLY module accessing provider keys. Never include plaintext in exceptions or logs."""
import json
import os
from pathlib import Path
from cryptography.fernet import Fernet

class SecretsStore:
    def __init__(self, data_dir):
        self.path = Path(data_dir) / "secrets" / "provider.json"
        self.local_key = Path(data_dir).parent / "secret.key"
        secret = os.environ.get("GALLERYTO_SECRET_KEY")
        if secret is None:
            # Exclusive creation prevents concurrent startups from replacing the key.
            if not self.local_key.exists():
                try:
                    descriptor = os.open(self.local_key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(descriptor, "wb") as stream:
                        stream.write(Fernet.generate_key())
                    self.local_key.chmod(0o600)
                except FileExistsError:
                    pass
            secret = self.local_key.read_bytes()
        self.cipher = Fernet(secret)

    def environment_provided(self):
        return bool(os.environ.get("GALLERYTO_API_KEY"))

    def save_key(self, key):
        if self.environment_provided():
            raise ValueError("environment_key")
        if not isinstance(key, str) or not 8 <= len(key) <= 4096 or any(c.isspace() for c in key):
            raise ValueError("invalid_key")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.path.with_suffix(".tmp")
        descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf8") as stream:
            json.dump({"ciphertext": self.cipher.encrypt(key.encode()).decode(), "last4": key[-4:]}, stream)
        tmp.chmod(0o600)
        tmp.replace(self.path)

    def get_key(self):
        """Called only by the image engine and provider connection test."""
        override = os.environ.get("GALLERYTO_API_KEY")
        if override:
            return override
        if not self.path.exists():
            return None
        payload = json.loads(self.path.read_text(encoding="utf8"))
        return self.cipher.decrypt(payload["ciphertext"].encode()).decode()

    def masked(self):
        override = os.environ.get("GALLERYTO_API_KEY")
        if override:
            return "sk-\u2026" + override[-4:]
        if not self.path.exists():
            return None
        return "sk-\u2026" + json.loads(self.path.read_text(encoding="utf8"))["last4"]

    def delete_key(self):
        if self.environment_provided():
            raise ValueError("environment_key")
        self.path.unlink(missing_ok=True)
