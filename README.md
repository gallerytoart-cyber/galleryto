# Galleryto
[فارسی](README.fa.md)

Portraits that still look like you — and it shows the measured likeness. Galleryto is a self-hosted photo studio: restore and colour an old photo, or bring a style photo and make a new portrait with your own face. Your server, your provider, your photos.

![A style photo and two selfies become a new portrait; the ring counts the measured likeness](docs/poster.gif)

<sub>Poster: a real order, shown with the person's permission. No sample photos ship with the app.</sub>

- Restore the same photo, preserving its people, clothes, expressions and composition.
- Style from an upload or your own curated Explore collection; choose clothes and a front-facing pose.
- SFace likeness estimate for photographic results, one automatic correction, keeping the better image.
- Persian (RTL, Persian digits) and English; day/night themes, three steps, waiting stages and result ring.
- HTTPS-first setup, encrypted API key, private/invitation/public modes, daily caps and automatic retention.
- Empty Explore, no telemetry, local fonts, no third-party browser assets.

## Quick start

On a fresh Ubuntu/Debian VPS, point your domain's A record at the server and run the installer from a reviewed checkout:

    git clone https://github.com/gallerytoart-cyber/galleryto.git && cd galleryto && bash install.sh

The installer checks DNS, installs Docker from its official installation script if needed, preserves existing secrets, builds the services, and prints your HTTPS setup link. Review scripts before running them. It needs curl and sudo (or root). Allow inbound HTTP/HTTPS for Caddy's certificate issuance.

Open the printed link: choose language → provider (test and list image models) → admin password → access mode. For a custom provider, explicitly confirm the destination host. Caddy alone publishes ports; the app is reachable only through its container network.

## Local mode
Python **3.12**:

    python -m venv .venv
    # Activate your virtual environment, then:
    pip install -r requirements.txt
    python -m scripts.get_models
    python -m app

Visit http://localhost:8801/setup. Loopback setup does not need a token. For a UI-only dry run set GALLERYTO_ENGINE=mock; it copies your input and does not claim a measured likeness. The application does not load .env in local mode: export variables in the process environment. Docker Compose reads .env.

## How the match percentage works
OpenCV YuNet finds the largest face. SFace aligns it and computes a feature from the face and its mirror image. The **baseline** is how alike your own photos are to each other (each photo against the average of the others), with a floor of 0.60 so one blurry selfie cannot inflate the score; with a single photo (restore) it is 0.68. The result's similarity to the average of your photos is divided by that baseline and shown as a percentage, capped at 100%. Below 98% a photographic result gets one automatic correction and the better image is kept. Faces under 100 px wide are refused.

These numbers were calibrated on 50 real orders that had been scored with a stronger (non-commercial) face model: SFace agreed with its pass/fail verdict on 39 of 50, refused none of them, and photos of different people never scored above 70%.

This is an **SFace estimate, not proof of identity**. Lighting, pose and age affect it. An uploaded non-photo style can make the number meaningless. Curated recipes marked 3d show no percentage and do not trigger the correction.

## Configuration
Non-secret settings live in data/config.json. Admin settings update them; GALLERYTO_* environment values override saved values at startup.

| Variable | Default / purpose |
| --- | --- |
| GALLERYTO_SECRET_KEY | Fernet encryption key; generate before container startup |
| GALLERYTO_SETUP_TOKEN | Random first-run token; installer generates it |
| GALLERYTO_API_KEY | Optional provider-key override; managed only in the environment |
| GALLERYTO_DATA | ./data (container: /data) |
| GALLERYTO_MODELS | ./models (container: bundled verified models) |
| GALLERYTO_ENGINE | openai; mock for development |
| GALLERYTO_BASE_URL | https://api.openai.com/v1 |
| GALLERYTO_MODEL | gpt-image-1; choose from your provider's image models |
| GALLERYTO_QUALITY | medium (low / medium / high) |
| GALLERYTO_SIZE | 1024x1536; also 1024x1024, 1536x1024, auto |
| GALLERYTO_LANGUAGE | en (fa / en) |
| GALLERYTO_ACCESS_MODE | private (private / invite / public) |
| GALLERYTO_DAILY_CAP | 10 orders per device per UTC day |
| GALLERYTO_RETENTION_DAYS | 30 days |
| GALLERYTO_TRUSTED_PROXIES | Empty locally; exact Caddy peer in Compose |
| GALLERYTO_AUTHOR_URL | Author link (default: the maintainer's LinkedIn) |
| GALLERYTO_REPO_URL | Repository link shown in the footer (default: https://github.com/gallerytoart-cyber/galleryto) |

Keep the Compose subnet free on the host, or change both its addresses and trusted-proxy setting together. Run one application process/worker; do not enable multiple uvicorn workers.

## Where does my API key go?
- It is encrypted with Fernet on **your server** in data/secrets/provider.json.
- The encryption key lives outside the data volume in the environment, or locally in secret.key beside data.
- It is sent only to your configured provider URL over HTTPS (HTTP is allowed only for localhost).
- No API returns it: settings show only the last four characters, and logs redact key patterns and Authorization.
- No telemetry, analytics, external scripts or remote fonts; see [the small credential module](app/secrets_store.py) and [security details](SECURITY.md).

Use a restricted Images-only key and set a monthly budget in your provider dashboard. A custom provider receives your key and photos; choose one you trust.

## Privacy and access
Uploads are decoded and re-encoded to JPEG, stripping EXIF/GPS. They stay on your server and are sent only to your image provider, including close face crops. Completed order photos are automatically removed after the configured retention period. Curated Explore copies persist until managed separately and are public to visitors when visible; curate only photos you have permission to share. Hidden styles are visible to admins only.

Private mode is admin-only. Invitation links can be revoked and have an aggregate daily cap in addition to device caps. Public device caps use an HttpOnly session cookie: clearing cookies or switching browsers resets device identity. They are abuse friction, not an account or payment system. Sessions expire after 14 days; images remain accessible only to the creating session or admin.

## Admin and recovery
Visit /admin. Replace/forget the provider key, test models, configure retention and default language, create/revoke invitations, and add styles from an upload or a completed order. Edit recipe, kind, tags and visibility there. Likes are per session.

    docker compose exec app python -m app.cli reset-setup
    docker compose exec app python -m app.cli rotate-key
    docker compose exec app python -m app.cli set-password

The latter commands prompt privately; recovery revokes all sessions. reset-setup unlocks the wizard without deleting data and still requires the setup token over HTTPS. Back up the encryption secret separately from data. Removing it makes saved ciphertext unreadable.

## Provider compatibility and costs
You pay your provider per image; see their pricing. An automatic correction can make a second image request. Galleryto sends multipart /images/edits with identity photos, close face crops and the style reference, up to 16 inputs. It drops explicitly unsupported optional parameters and accepts **inline base64 image responses only**. Redirects and remote image URLs are refused to keep outbound traffic restricted to the configured provider. Provider API quotas and errors can prevent generation.

## Development / checks
    pip install -r requirements-dev.txt
    pytest -q
    pip-audit -r requirements.txt

Tests use MockEngine and HTTP mock transports, never real provider requests. Face-model loading tests skip unless reviewed models are available through GALLERYTO_MODELS. Production Docker, HTTPS, real provider compatibility, mobile accessibility and calibrated identity accuracy require deployment/manual validation. The supplied installer is not executed by the test suite.

## Need it installed or customised?
Want Galleryto running on your own domain, hosted for you, or rebuilt with your studio's brand and styles? I build and run it for photographers, studios and agencies. [Message me on LinkedIn](https://www.linkedin.com/in/sajadtabasi) — Sajad Tabasi.

## License and credits
MIT, Copyright (c) 2026 Sajad Tabasi. Anyone is welcome to grow it and use it commercially.
Vazirmatn by Saber Rastikerdar and contributors; OpenCV YuNet and SFace; see [THIRD_PARTY.md](THIRD_PARTY.md).
