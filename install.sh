#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
umask 077
if [[ "$(uname -s)" != Linux ]]; then echo "Ubuntu/Debian Linux is required."; exit 1; fi
if [[ ! -f /etc/debian_version ]]; then echo "Ubuntu/Debian is required."; exit 1; fi
SUDO=""
if [[ "$EUID" -ne 0 ]]; then SUDO="sudo"; fi
if ! command -v docker >/dev/null 2>&1; then
  installer="$(mktemp)"
  curl -fsSL https://get.docker.com -o "$installer"
  $SUDO sh "$installer"
  rm -f -- "$installer"
fi
if ! command -v python3 >/dev/null 2>&1; then
  $SUDO apt-get update
  $SUDO apt-get install -y python3
fi
read -r -p "Domain with an A record pointing here: " domain
if [[ ! "$domain" =~ ^([a-zA-Z0-9]([a-zA-Z0-9-]*[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}$ ]]; then
  echo "Invalid domain"; exit 1
fi
read -r -p "Optional ACME email: " email
if [[ -n "$email" && ! "$email" =~ ^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$ ]]; then
  echo "Invalid email"; exit 1
fi
while true; do
  public_ip="$(curl -4fsS --max-time 10 https://api.ipify.org || true)"
  if command -v dig >/dev/null 2>&1; then
    addresses="$(dig +short A "$domain")"
  else
    addresses="$(getent ahostsv4 "$domain" | awk '{print $1}' | sort -u || true)"
  fi
  if [[ -n "$public_ip" ]] && printf '%s\n' "$addresses" | grep -Fxq "$public_ip"; then break; fi
  echo "Warning: domain A record does not match this server's public IPv4."
  read -r -p "Retry / skip / abort [r/s/a]: " answer
  case "$answer" in s|S) break;; r|R) continue;; *) exit 1;; esac
done
# Preserve existing settings and secrets; .env is never sourced as shell code.
python3 - <<'PY'
from pathlib import Path
import base64, os, secrets
path=Path(".env")
existing=path.read_text() if path.exists() else ""
keys={line.split("=",1)[0]:line.split("=",1)[1] for line in existing.splitlines() if "=" in line and not line.startswith("#")}
required={"GALLERYTO_SECRET_KEY":base64.urlsafe_b64encode(os.urandom(32)).decode(),
          "GALLERYTO_SETUP_TOKEN":secrets.token_urlsafe(32)}
for key,value in required.items():
    if key not in keys:
        existing += ("\n" if existing and not existing.endswith("\n") else "") + key+"="+value+"\n"
    elif not keys[key]:
        raise SystemExit(key+" is empty; fill it explicitly before retrying. Existing secrets were not overwritten.")
path.write_text(existing)
path.chmod(0o600)
PY
DOMAIN="$domain" EMAIL="$email" python3 - <<'PY'
from pathlib import Path
import os
template=Path("Caddyfile.template").read_text()
if not os.environ["EMAIL"]:
    template=template.replace("    email {{EMAIL}}\n","")
Path("Caddyfile").write_text(template.replace("{{DOMAIN}}",os.environ["DOMAIN"]).replace("{{EMAIL}}",os.environ["EMAIL"]))
PY
$SUDO docker compose up -d --build
DOMAIN="$domain" python3 - <<'PY'
from pathlib import Path
import os
values=dict(line.split("=",1) for line in Path(".env").read_text().splitlines() if "=" in line and not line.startswith("#"))
print("Open https://"+os.environ["DOMAIN"]+"/setup?token="+values["GALLERYTO_SETUP_TOKEN"])
PY
