"""Galleryto application factory. One durable queue worker per process."""
import asyncio
import json
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4
from fastapi import FastAPI, Request, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from .auth import Auth, RateLimiter, client_ip, fail, install_logging, peer, same_origin, verify_password, COOKIE, secure, loopback
from .config import Config
from .secrets_store import SecretsStore
from .queue_db import QueueDB
from .photo_check import read_upload, save_upload, MAX_FILES
from .engine.mock import MockEngine
from .engine.openai_images import OpenAIImagesEngine, ProviderBudgetExceeded, connection_test
from .face.score import Scorer
from .retention import cleanup
from . import setup_wizard

STATIC = Path(__file__).resolve().parent.parent / "static"
PRESETS = {item["id"]: item for item in json.loads((STATIC / "presets.json").read_text(encoding="utf8"))}
CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")

class SecurityMiddleware:
    def __init__(self, app):
        self.app=app
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope,receive,send)
        headers=dict(scope["headers"])
        limit=92*1024*1024 if b"multipart/form-data" in headers.get(b"content-type",b"") else 65536
        count=0
        async def limited():
            nonlocal count
            message=await receive()
            count+=len(message.get("body",b""))
            if count > limit:
                fail("upload_size",413)
            return message
        async def hardened(message):
            if message["type"] == "http.response.start":
                message["headers"] += [(b"content-security-policy",CSP.encode()),
                  (b"x-content-type-options",b"nosniff"),(b"referrer-policy",b"no-referrer"),
                  (b"permissions-policy",b"camera=(), microphone=(), geolocation=()"),
                  (b"cache-control",b"no-store")]
            await send(message)
        await self.app(scope,limited,hardened)

def create_app(data_dir=None, engine=None, start_worker=True):
    install_logging()
    config=Config(data_dir)
    store=SecretsStore(config.data)
    auth=Auth(config.data / "auth.sqlite")
    queue=QueueDB(config.data / "queue.sqlite")
    (config.data / "orders").mkdir(exist_ok=True)
    (config.data / "explore").mkdir(exist_ok=True)
    selected=engine or (MockEngine() if config.engine == "mock" else OpenAIImagesEngine(config, store, lambda: queue.reserve_provider_request(
        int(config.values["provider_daily_request_cap"]))))

    async def worker():
        last_cleanup=0
        while True:
            if time.time()-last_cleanup > 3600:
                await asyncio.to_thread(cleanup,config,queue)
                last_cleanup=time.time()
            order=queue.claim()
            if not order:
                await asyncio.sleep(.25)
                continue
            directory=config.data / "orders" / order["id"]
            try:
                meta=await asyncio.to_thread(selected.run,directory,json.loads(order["options"]))
                (directory / "log.json").write_text(json.dumps(meta,indent=2),encoding="utf8")
                queue.finish(order["id"],meta=meta)
            except ProviderBudgetExceeded:
                queue.finish(order["id"],error="provider_budget")
            except asyncio.CancelledError:
                raise
            except Exception:
                # Never log provider payloads, exception text, headers, or user input.
                logging.getLogger(__name__).warning("Order generation failed")
                queue.finish(order["id"],error="generation_failed")

    @asynccontextmanager
    async def lifespan(app):
        queue.recover()
        task=asyncio.create_task(worker()) if start_worker else None
        yield
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    app=FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.config,app.state.store,app.state.auth,app.state.queue=config,store,auth,queue
    app.state.limiter=RateLimiter()

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request,exc):
        detail=exc.detail if isinstance(exc.detail,dict) else {"code":"not_found" if exc.status_code==404 else "invalid_request","params":{}}
        if request.url.path.startswith("/setup") and exc.status_code==403 and request.method=="GET":
            from .i18n import translate
            import html
            lang=request.cookies.get("galleryto_language",config.values["language"])
            return HTMLResponse("<!doctype html><html><body><p>"+html.escape(translate(detail["code"],lang))+"</p></body></html>",status_code=403)
        return JSONResponse(detail,status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def invalid(request,exc):
        return JSONResponse({"code":"invalid_request","params":{}},status_code=422)

    @app.exception_handler(ValueError)
    async def value_error(request,exc):
        allowed={"provider_url","invalid_settings","invalid_key","environment_key","password_length","provider_error","provider_image"}
        code=str(exc) if str(exc) in allowed else "invalid_request"
        return JSONResponse({"code":code,"params":{}},status_code=422)

    @app.exception_handler(Exception)
    async def internal_error(request,exc):
        return JSONResponse({"code":"internal_error","params":{}},status_code=500)

    @app.middleware("http")
    async def csrf(request,call_next):
        if request.url.path.startswith("/setup") and config.values["setup_done"]:
            return JSONResponse({"code":"not_found","params":{}},status_code=404)
        if (request.url.path.startswith("/api/admin") or request.url.path=="/api/login") and not secure(request) and not loopback(request):
            return JSONResponse({"code":"https_required","params":{}},status_code=403)
        if request.method not in ("GET","HEAD","OPTIONS"):
            try:
                same_origin(request)
            except HTTPException as exc:
                return JSONResponse(exc.detail,status_code=exc.status_code)
        return await call_next(request)

    @app.get("/")
    async def index():
        if not config.values["setup_done"]:
            return RedirectResponse("/setup")
        return FileResponse(STATIC / "index.html")

    @app.get("/admin")
    async def admin_page():
        return FileResponse(STATIC / "admin.html")

    @app.get("/api/info")
    async def info(request: Request):
        s=auth.session(request)
        return dict(language=config.values["language"],setup_done=config.values["setup_done"],
                    access_mode=config.values["access_mode"],admin=bool(s and s["admin"]),
                    authenticated=bool(s),mock=isinstance(selected,MockEngine),
                    author_url=config.values["author_url"],repo_url=config.values["repo_url"])

    @app.post("/api/session")
    async def session(request: Request):
        if not config.values["setup_done"]:
            fail("setup_required",403)
        response=JSONResponse({"ok":True})
        if not auth.session(request):
            if config.values["access_mode"] != "public":
                fail("login_required",401)
            app.state.limiter.check(("session",client_ip(request)))
            auth.new(response,request)
        return response

    @app.post("/api/login")
    async def login(request: Request):
        app.state.limiter.check(("login",client_ip(request)))
        body=await request.json()
        if not verify_password(body.get("password",""),config.values["admin_password"]):
            fail("login_failed",401)
        response=JSONResponse({"ok":True})
        old=auth.session(request)
        if old:
            with auth.db() as db:
                db.execute("DELETE FROM sessions WHERE id=?",(old["id"],))
        auth.new(response,request,admin=True)
        return response

    @app.post("/api/logout")
    async def logout(request: Request):
        with auth.db() as db:
            db.execute("DELETE FROM sessions WHERE id=?",((auth.session(request) or {}).get("id",""),))
        response=JSONResponse({"ok":True})
        response.delete_cookie(COOKIE)
        return response

    @app.post("/api/invite")
    async def accept_invite(request: Request):
        app.state.limiter.check(("invite",client_ip(request)))
        token=(await request.json()).get("token","")
        with auth.db() as db:
            row=db.execute("SELECT id FROM invites WHERE id=? AND active=1",(token,)).fetchone()
        if not row or config.values["access_mode"] != "invite":
            fail("invite_required",403)
        response=JSONResponse({"ok":True})
        old=auth.session(request)
        if not old:
            auth.new(response,request,invite=token)
        else:
            with auth.db() as db:
                db.execute("UPDATE sessions SET invite=? WHERE id=?",(token,old["id"]))
        return response

    @app.post("/api/orders",status_code=201)
    async def submit(request: Request):
        s=auth.require(request)
        async with request.form(max_files=MAX_FILES,max_fields=12,max_part_size=65536) as form:
            photos=form.getlist("photos")
            style=form.get("style")
            service=form.get("service","style")
            options=dict(service=service,clothes=form.get("clothes","style"),pose=form.get("pose","front"),
                         description=str(form.get("description","")))
            if (service not in ("restore","style") or options["clothes"] not in ("mine","style")
                    or options["pose"] not in ("front","style") or len(options["description"])>1000
                    or form.get("consent") != "true"):
                fail("invalid_request",422)
            if len(photos) != 1 and service=="restore":
                fail("photo_count",422)
            if service=="style" and not 2 <= len(photos) <= 5:
                fail("photo_count",422)
            item_id=form.get("explore_id")
            style_bytes=None
            if service=="style":
                if item_id:
                    try:
                        item_id=str(UUID(item_id))
                    except ValueError:
                        fail("invalid_request",422)
                    item=next((i for i in queue.explore() if i["id"]==item_id),None)
                    if not item:
                        fail("not_found",404)
                    options.update(recipe=item["recipe"],recipe_kind=item["recipe_kind"])
                    style_bytes=(config.data / "explore" / (item_id+".jpg")).read_bytes()
                elif preset:=PRESETS.get(str(form.get("preset_id", ""))):
                    options.update(preset_id=preset["id"], recipe=preset["recipe"], recipe_kind="photo")
                elif style and hasattr(style,"read"):
                    style_bytes=await read_upload(style)
                else:
                    fail("style_required",422)
            clean=[]
            for photo in photos:
                if not hasattr(photo,"read"):
                    fail("invalid_image",422)
                clean.append(await read_upload(photo))
        oid=str(uuid4())
        directory=config.data / "orders" / oid
        directory.mkdir()
        try:
            return await enqueue(directory, clean, style_bytes, options, service, s, oid)
        except Exception:
            import shutil
            if directory.resolve().parent == (config.data / "orders").resolve() and not directory.is_symlink():
                shutil.rmtree(directory)
            raise

    async def enqueue(directory, clean, style_bytes, options, service, s, oid):
        paths=[save_upload(directory / "in",raw) for raw in clean]
        if style_bytes:
            (directory / "style.jpg").write_bytes(style_bytes)
        if not isinstance(selected,MockEngine):
            try:
                scorer=Scorer(config.models)
                await asyncio.to_thread(scorer.references,paths,service=="style",options["pose"]=="front")
            except ValueError as exc:
                code=str(exc) if str(exc) in ("no_face","face_small","front_required","identity_disagree") else "invalid_image"
                fail(code,422)
            except Exception:
                fail("models_missing",503)
        auth.consume(s,config.values["daily_cap"])
        queue.add(oid,s["id"],options)
        return {"id":oid,"status":"queued"}

    def owned(request,oid):
        s=auth.require(request)
        row=queue.get(str(oid))
        if not row or (row["owner"]!=s["id"] and not s["admin"]):
            fail("not_found",404)
        return row

    @app.get("/api/orders")
    async def recent(request: Request):
        s=auth.require(request)
        return {"orders":queue.recent(s["id"])}

    @app.get("/api/orders/{oid}")
    async def order(request: Request, oid: UUID):
        row=owned(request,oid)
        meta=json.loads(row["meta"] or "{}")
        options=json.loads(row["options"])
        return dict(id=str(oid),status=row["status"],error=row["error"],meta=meta,
                    service=options.get("service","style"),recipe_kind=options.get("recipe_kind","photo"),
                    source_url=(f"/static/preset-covers/{options['preset_id']}.webp" if options.get("preset_id") in PRESETS
                                else f"/api/orders/{oid}/source"),
                    result_url=f"/api/orders/{oid}/result" if row["status"]=="done" else None)

    @app.get("/api/orders/{oid}/source")
    async def order_source(request: Request, oid: UUID):
        row=owned(request,oid)
        directory=config.data / "orders" / str(oid)
        if json.loads(row["options"]).get("service")=="restore":
            source=next((directory / "in").glob("*.jpg"),None)
        else:
            source=directory / "style.jpg"
        if source is None or not source.is_file():
            fail("not_found",404)
        return FileResponse(source,media_type="image/jpeg")

    @app.get("/api/orders/{oid}/result")
    async def result(request: Request, oid: UUID):
        row=owned(request,oid)
        if row["status"]!="done":
            fail("not_found",404)
        return FileResponse(config.data / "orders" / str(oid) / "result.jpg",media_type="image/jpeg")

    @app.get("/api/explore")
    async def explore(request: Request):
        s=auth.session(request)
        admin=bool(s and s["admin"])
        liked=set()
        if s:
            with queue.connect() as db:
                liked={r["item"] for r in db.execute("SELECT item FROM likes WHERE owner=?",(s["id"],))}
        return {"items":[dict(i,url="/api/explore/"+i["id"]+"/image",liked=i["id"] in liked) for i in queue.explore(admin)]}

    @app.get("/api/explore/{iid}/image")
    async def explore_image(request: Request, iid: UUID):
        s=auth.session(request)
        items=queue.explore(bool(s and s["admin"]))
        if not any(i["id"]==str(iid) for i in items):
            fail("not_found",404)
        return FileResponse(config.data / "explore" / (str(iid)+".jpg"),media_type="image/jpeg")

    @app.post("/api/explore/{iid}/like")
    async def like(request: Request, iid: UUID):
        s=auth.require(request)
        if not any(i["id"]==str(iid) for i in queue.explore()):
            fail("not_found",404)
        with queue.connect() as db:
            old=db.execute("SELECT 1 FROM likes WHERE item=? AND owner=?",(str(iid),s["id"])).fetchone()
            if old:
                db.execute("DELETE FROM likes WHERE item=? AND owner=?",(str(iid),s["id"]))
            else:
                db.execute("INSERT INTO likes VALUES (?,?)",(str(iid),s["id"]))
        return {"liked":not bool(old)}

    @app.get("/api/admin/settings")
    async def settings(request: Request):
        auth.require(request,admin=True)
        return dict(settings=config.public(),masked_key=store.masked(),environment_key=store.environment_provided())

    @app.post("/api/admin/settings")
    async def update_settings(request: Request):
        auth.require(request,admin=True)
        body=await request.json()
        setup_wizard.provider_settings(app.state,body)
        allowed=("language","access_mode","daily_cap","retention_days")
        config.save(**{k:body[k] for k in allowed if k in body})
        return {"ok":True,"masked_key":store.masked()}

    @app.delete("/api/admin/key")
    async def forget(request: Request):
        auth.require(request,admin=True)
        store.delete_key()
        return {"ok":True}

    @app.post("/api/admin/test")
    async def test_provider(request: Request):
        auth.require(request,admin=True)
        return await asyncio.to_thread(connection_test,config,store)

    @app.get("/api/admin/invites")
    async def invites(request: Request):
        auth.require(request,admin=True)
        with auth.db() as db:
            return {"invites":[dict(i) for i in db.execute("SELECT * FROM invites")]}

    @app.post("/api/admin/invites",status_code=201)
    async def create_invite(request: Request):
        auth.require(request,admin=True)
        cap=int((await request.json()).get("daily_cap",10))
        if not 1 <= cap <= 10000:
            fail("invalid_request",422)
        iid=secrets.token_urlsafe(32)
        with auth.db() as db:
            db.execute("INSERT INTO invites VALUES (?,?,1)",(iid,cap))
        return {"id":iid,"path":"/#invite="+iid}

    @app.delete("/api/admin/invites/{iid}")
    async def revoke(request: Request, iid: str):
        auth.require(request,admin=True)
        with auth.db() as db:
            db.execute("UPDATE invites SET active=0 WHERE id=?",(iid,))
        return {"ok":True}

    @app.post("/api/admin/explore",status_code=201)
    async def add_explore(request: Request):
        auth.require(request,admin=True)
        async with request.form(max_files=1,max_fields=6) as form:
            oid=form.get("order_id")
            if oid:
                try:
                    oid=str(UUID(oid))
                except ValueError:
                    fail("invalid_request",422)
                row=owned(request,UUID(oid))
                if row["status"]!="done":
                    fail("invalid_request",422)
                raw=(config.data / "orders" / oid / "result.jpg").read_bytes()
            elif form.get("photo"):
                raw=await read_upload(form["photo"])
            else:
                fail("style_required",422)
            kind=form.get("recipe_kind","photo")
            recipe=str(form.get("recipe",""))
            tags=str(form.get("tags",""))
            if kind not in ("photo","3d") or len(recipe)>10000 or len(tags)>1000:
                fail("invalid_request",422)
        iid=str(uuid4())
        (config.data / "explore" / (iid+".jpg")).write_bytes(raw)
        with queue.connect() as db:
            db.execute("INSERT INTO explore VALUES (?,?,?,?,1,?)",(iid,recipe,kind,tags,time.time()))
        return {"id":iid}

    @app.post("/api/admin/explore/{iid}")
    async def edit_explore(request: Request, iid: UUID):
        auth.require(request,admin=True)
        body=await request.json()
        if (body.get("recipe_kind","photo") not in ("photo","3d") or len(body.get("recipe",""))>10000
                or len(body.get("tags",""))>1000):
            fail("invalid_request",422)
        with queue.connect() as db:
            db.execute("UPDATE explore SET recipe=?,recipe_kind=?,tags=?,visible=? WHERE id=?",
                       (body.get("recipe",""),body.get("recipe_kind","photo"),body.get("tags",""),
                        int(bool(body.get("visible",True))),str(iid)))
        return {"ok":True}

    setup_wizard.mount(app,STATIC)
    app.mount("/static",StaticFiles(directory=STATIC),name="static")
    app.add_middleware(SecurityMiddleware)
    return app
