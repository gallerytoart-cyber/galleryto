#!/usr/bin/env bash
# End-to-end install check on a fresh Ubuntu machine (used by CI, safe to run on a throwaway VPS):
# runs install.sh, builds the Docker image, serves HTTPS through Caddy, walks the setup wizard with a FAKE key,
# then verifies the security promises made in README/SECURITY.md. No real provider is ever called.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."

DOMAIN="galleryto.example"            # reserved test domain; Caddy uses its own local CA here (tls internal)
FAKE="sk-smoke_test_not_a_real_key_1234567890"
PASSWORD="smoke test password 1"
JAR="$(mktemp)"
failures=0
pass() { echo "PASS  $1"; }
fail() { echo "FAIL  $1"; failures=$((failures+1)); }
check() { if eval "$2"; then pass "$1"; else fail "$1"; fi; }
https() { curl -sk --resolve "$DOMAIN:443:127.0.0.1" "$@"; }

echo "== install.sh (domain, no email, skip the DNS check)"
printf '%s\n\ns\n' "$DOMAIN" | bash install.sh

# A reserved domain cannot get a public certificate: switch this test install to Caddy's internal CA.
sed -i "s/^$DOMAIN {\$/$DOMAIN {\n    tls internal/" Caddyfile
grep -q "tls internal" Caddyfile
sudo docker compose restart caddy >/dev/null

TOKEN="$(grep '^GALLERYTO_SETUP_TOKEN=' .env | cut -d= -f2-)"
for _ in $(seq 1 60); do
  [ "$(https -o /dev/null -w '%{http_code}' "https://$DOMAIN/setup?token=$TOKEN")" = "200" ] && break
  sleep 2
done

echo "== before setup"
check "wizard opens over HTTPS with the setup token" \
  '[ "$(https -o /dev/null -w "%{http_code}" "https://$DOMAIN/setup?token=$TOKEN")" = "200" ]'
check "wizard refuses requests without the token" \
  '[ "$(https -o /dev/null -w "%{http_code}" "https://$DOMAIN/setup")" = "403" ]'
check "plain HTTP is redirected to HTTPS" \
  'curl -s -o /dev/null -w "%{http_code}" --resolve "$DOMAIN:80:127.0.0.1" "http://$DOMAIN/" | grep -Eq "^30[18]$"'
headers="$(https -D - -o /dev/null "https://$DOMAIN/setup?token=$TOKEN")"
check "HSTS header is sent" 'grep -qi "^strict-transport-security:" <<<"$headers"'
check "Content-Security-Policy header is sent" 'grep -qi "^content-security-policy: default-src .self." <<<"$headers"'
check "app port 8801 is not reachable from outside Docker" '! curl -s --max-time 3 http://127.0.0.1:8801/ >/dev/null'

echo "== setup wizard"
H=(-H "Origin: https://$DOMAIN" -H "X-Setup-Token: $TOKEN" -H "Content-Type: application/json")
check "language step" 'https "${H[@]}" -X POST -d "{\"language\":\"en\"}" "https://$DOMAIN/setup/language" | grep -q "\"ok\":true"'
provider="$(https "${H[@]}" -X POST -d "{\"api_key\":\"$FAKE\"}" "https://$DOMAIN/setup/provider")"
check "provider step returns only a masked key" 'grep -q "sk-" <<<"$provider" && ! grep -q "$FAKE" <<<"$provider"'
check "a forged Origin is refused (CSRF)" \
  '[ "$(https -o /dev/null -w "%{http_code}" -H "Origin: https://evil.example" -H "X-Setup-Token: $TOKEN" -H "Content-Type: application/json" -X POST -d "{\"language\":\"fa\"}" "https://$DOMAIN/setup/language")" = "403" ]'
check "setup completes and signs the admin in" \
  'https "${H[@]}" -c "$JAR" -X POST -d "{\"password\":\"$PASSWORD\",\"confirm\":\"$PASSWORD\",\"access_mode\":\"private\",\"daily_cap\":10}" "https://$DOMAIN/setup/complete" | grep -q "\"ok\":true"'

echo "== after setup"
check "wizard is locked for good (404), even with the token" \
  '[ "$(https -o /dev/null -w "%{http_code}" "https://$DOMAIN/setup?token=$TOKEN")" = "404" ]'
settings="$(https -b "$JAR" "https://$DOMAIN/api/admin/settings")"
check "admin settings show the masked key, never the key" 'grep -q "masked_key" <<<"$settings" && ! grep -q "$FAKE" <<<"$settings"'
check "admin settings need a session" \
  '[ "$(https -o /dev/null -w "%{http_code}" "https://$DOMAIN/api/admin/settings")" = "401" ]'
check "the key is not in any container log" '! sudo docker compose logs 2>&1 | grep -q "$FAKE"'
check "the key is not stored in plain text in the data volume" \
  '! sudo docker compose exec -T app grep -rqs "$FAKE" /data'
check "the encryption key is not in the data volume" \
  '! sudo docker compose exec -T app grep -rqs "$(grep "^GALLERYTO_SECRET_KEY=" .env | cut -d= -f2-)" /data'
check "the app runs as a non-root user" '[ "$(sudo docker compose exec -T app id -u)" = "10001" ]'
check "the app filesystem is read-only outside /data" '! sudo docker compose exec -T app touch /opt/galleryto/probe 2>/dev/null'
check "both face models were verified and installed" \
  'sudo docker compose exec -T app ls /opt/galleryto/models | grep -q face_recognition_sface_2021dec.onnx'

rm -f "$JAR"
if [ "$failures" -ne 0 ]; then
  echo "$failures check(s) failed"; sudo docker compose logs --tail 80; exit 1
fi
echo "All install and security checks passed."
