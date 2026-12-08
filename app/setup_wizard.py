"""HTTPS-only first-run provisioning, locked after completion."""
import hmac
import html
import logging
import os
import secrets
from urllib.parse import urlsplit
from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse
from .auth import client_ip, fail, hash_password, loopback, peer, secure
from .config import validate_url
from .engine.openai_images import connection_test
from .i18n import translate

def initialize(app):
    app.state.setup_token = os.getenv("GALLERYTO_SETUP_TOKEN") or secrets.token_urlsafe(32)
    if not os.getenv("GALLERYTO_SETUP_TOKEN") and not app.state.config.values["setup_done"]:
        # Required bootstrap disclosure; access logging is disabled so the query token is not logged again.
        logging.getLogger(__name__).warning("First-run setup token: %s", app.state.setup_token)

def guard(request):
    state = request.app.state
    if state.config.values["setup_done"]:
        fail("not_found",404)
    if not secure(request) and not loopback(request):
        fail("https_required",403)
    state.limiter.check(("setup",client_ip(request)), minute=30, hour=120)
    supplied = request.headers.get("x-setup-token") or request.query_params.get("token","")
    if not loopback(request) and not hmac.compare_digest(supplied.encode(), state.setup_token.encode()):
        fail("setup_token",403)

def provider_settings(state, body):
    base = validate_url(body.get("base_url",state.config.values["base_url"]))
    host = urlsplit(base).hostname
    if base != "https://api.openai.com/v1" and body.get("ack_host") != host:
        fail("provider_warning",422,host=host)
    updates = {k:body[k] for k in ("model","quality","size") if k in body}
    state.config.save(base_url=base, **updates)
    if body.get("api_key") and not state.store.environment_provided():
        state.store.save_key(body["api_key"])

def mount(app, static):
    initialize(app)

    @app.get("/setup", response_class=HTMLResponse)
    async def setup_page(request: Request):
        guard(request)
        lang=request.cookies.get("galleryto_language", app.state.config.values["language"])
        text=(static / "setup.html").read_text(encoding="utf8")
        return HTMLResponse(text.replace("{{title}}",html.escape(translate("setup_title",lang)))
                            .replace("{{key_panel}}",html.escape(translate("key_panel",lang))))

    @app.get("/setup/status")
    async def status(request: Request):
        guard(request)
        return {"language":app.state.config.values["language"], "environment_key":app.state.store.environment_provided(),
                "masked_key":app.state.store.masked(), "settings":app.state.config.public()}

    @app.post("/setup/language")
    async def language(request: Request):
        guard(request)
        body=await request.json()
        app.state.config.save(language=body.get("language","en"))
        return {"ok":True}

    @app.post("/setup/provider")
    async def provider(request: Request):
        guard(request)
        provider_settings(app.state,await request.json())
        return {"masked_key":app.state.store.masked()}

    @app.post("/setup/test")
    async def test(request: Request):
        guard(request)
        return await __import__("asyncio").to_thread(connection_test, app.state.config, app.state.store)

    @app.post("/setup/complete")
    async def complete(request: Request):
        guard(request)
        body=await request.json()
        if body.get("password") != body.get("confirm"):
            fail("password_confirm",422)
        if app.state.config.engine != "mock" and not app.state.store.masked():
            fail("key_required",422)
        password=hash_password(body.get("password",""))
        app.state.config.save(admin_password=password, setup_done=True,
                              access_mode=body.get("access_mode","private"), daily_cap=int(body.get("daily_cap",10)))
        response=JSONResponse({"ok":True})
        app.state.auth.new(response,request,admin=True)
        return response

    @app.api_route("/setup/{rest:path}",methods=["GET","POST","PUT","DELETE","PATCH"])
    async def unknown(request: Request, rest: str):
        guard(request)
        fail("not_found",404)
