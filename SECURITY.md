# Security and credential handling

| Item | Stored where | Protection / lifetime |
| --- | --- | --- |
| Provider API key | data/secrets/provider.json | Fernet ciphertext, file mode 600; settings show last four characters |
| Fernet encryption key | GALLERYTO_SECRET_KEY in process environment; installer .env | Outside data volume; installer file mode 600 |
| Local encryption key | secret.key next to data directory | Mode 600; never inside the data backup |
| Environment API key | GALLERYTO_API_KEY | Overrides saved ciphertext; no API can reveal/delete it |
| Admin password | data/config.json | scrypt, random 16-byte salt, n=16384, r=8, p=1 |
| Sessions | data/auth.sqlite | Random 32-byte cookie tokens, only SHA256 digests stored; HttpOnly, SameSite Strict, Secure over HTTPS; 14 days |
| Invitations / daily usage | data/auth.sqlite | Revocable random links; aggregate and per-session caps per UTC day |
| Order uploads, crops, result, log | data/orders/UUID/ | Session owner or admin only; completed jobs auto-expire, default 30 days |
| Explore copies / recipes | data/explore and queue.sqlite | Visible styles are public; hidden styles admin-only; retained independently |
| Queue and measurements | data/queue.sqlite | Server-side, no credentials |
| Language / theme | Cookie / localStorage | Preference only |

## Threat model in plain words
We protect against a visitor reading another visitor's order by guessing an ID, cross-site state changes, accidental EXIF/GPS disclosure, leaking credentials through normal API responses, and a data-only backup exposing the encrypted provider key. The encryption secret and provider key must not be backed up with data.

We do **not** protect against a root user on your server: root can read memory, environment and files. A compromised application process can also access the provider key. Your provider receives uploaded images and close face crops; its retention and training policies are outside this application. TLS, DNS, Docker and host patching are the operator's responsibility. Encryption does not make a malicious provider safe. This is not identity verification or a guarantee of likeness.

## Request security
All mutations require a same-host Origin or Referer with the correct scheme. Login and invite endpoints are rate-limited by immediate peer IP, 5/minute and 30/hour. Setup allows 30/minute and 120/hour to accommodate its steps. Caddy peer identity is trusted only from the exact configured address for X-Forwarded-Proto; forwarded client IPs are ignored. Behind Caddy this means rate limits are shared across users. Do not publish the app port or enable uvicorn's automatic proxy-header trust.

Admin login and credential settings also refuse plain HTTP from non-loopback peers. Setup needs HTTPS unless the immediate peer is loopback, plus a constant-time-checked random token for non-loopback peers. It locks after completion until the local recovery CLI unlocks it. Access logs are disabled to avoid logging bootstrap tokens in query strings. HTTPS cookies remain Secure even behind the trusted proxy.

Public device caps are cookie-based and can be bypassed by clearing cookies; invitation caps also apply across all sessions using that invitation. This is modest abuse protection. Use a private instance for sensitive or expensive workloads. A single process is required for the in-memory IP limiter and queue worker.

Uploads: 15 MB per file, at most six uploads, bounded request bytes and decoded pixel counts. Pillow verifies and rewrites JPEG, strips metadata; filenames are random. UUID order IDs are validated before building paths. Internal data directories are never mounted as static files. Rejected uploads are removed instead of leaving orphaned photos.

CSP forbids external resources, inline scripts/styles and framing. Other headers disable MIME sniffing, referrers, camera, microphone and geolocation. Caddy supplies HSTS. Provider redirects and remote response image URLs are not followed. Provider base URLs require HTTPS except literal localhost/loopback; userinfo, query strings and fragments are rejected. Configuring a custom provider requires explicit host acknowledgement.

Logs filter Authorization and sk- key patterns; HTTP client loggers are WARNING. Provider exceptions are represented by fixed error codes and never logged with headers or payloads. Never enable debug HTTP logging or expose .env. Setup tokens are printed once when generated; treat the initial console as privileged.

## Key rotation and recovery
To replace the provider key in /admin, save the new key then revoke the old one in your provider dashboard. Forget key removes the saved ciphertext; it cannot revoke an upstream key. For environment overrides, update the host .env and recreate the container. Local CLI:

    docker compose exec app python -m app.cli rotate-key

This prompts for the new **provider credential**, retains the current Fernet key and revokes sessions. set-password updates the scrypt password and revokes sessions; reset-setup unlocks provisioning and revokes sessions. If you rotate the Fernet encryption secret, first configure a replacement provider credential after changing the environment; existing ciphertext cannot be decrypted by a new secret. Keep a separate offline backup or intentionally forget old ciphertext before changing encryption secrets.

## Report a vulnerability
Do not publish credentials, photos or exploit details in an issue. Use GitHub's private vulnerability reporting on the final repository (REPO_URL is still a placeholder) if enabled, or contact the maintainer through AUTHOR_URL to request a private reporting channel. Both final URLs and the reporting channel must be set before public release.
