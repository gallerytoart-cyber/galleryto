"""Local recovery commands; nothing prints credentials."""
import argparse
from getpass import getpass
from cryptography.fernet import Fernet
from .auth import hash_password
from .config import Config
from .secrets_store import SecretsStore

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=["reset-setup","rotate-key","set-password"])
    args=parser.parse_args()
    config=Config()
    store=SecretsStore(config.data)
    if args.command == "reset-setup":
        config.save(setup_done=False)
    elif args.command == "rotate-key":
        # Replace the provider credential; the existing encryption key remains unchanged.
        store.save_key(getpass("New provider API key: "))
    else:
        password=getpass("New admin password: ")
        if password != getpass("Confirm password: "):
            raise SystemExit("Passwords differ")
        config.save(admin_password=hash_password(password))
    # Revoke all sessions after a recovery action.
    from .auth import Auth
    with Auth(config.data / "auth.sqlite").db() as db:
        db.execute("DELETE FROM sessions")
    print("Updated. No credential was printed.")

if __name__ == "__main__":
    main()
