import io
import json
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from PIL import Image
from app.main import create_app
from app.engine.mock import MockEngine
from app.auth import hash_password
from app.photo_check import clean_image
from app.config import validate_url
from app.i18n import strings, fa_num

FAKE="sk-test_only_never_real_12345678"
ORIGIN={"Origin":"http://testserver"}

@pytest.fixture
def app(tmp_path,monkeypatch):
    monkeypatch.setenv("GALLERYTO_SECRET_KEY",Fernet.generate_key().decode())
    monkeypatch.setenv("GALLERYTO_SETUP_TOKEN","test-bootstrap-token-not-a-secret")
    monkeypatch.setenv("GALLERYTO_ENGINE","mock")
    monkeypatch.delenv("GALLERYTO_API_KEY",raising=False)
    return create_app(tmp_path / "data",engine=MockEngine())

def image_bytes():
    out=io.BytesIO()
    image=Image.new("RGB",(300,400),"#987654")
    exif=Image.Exif()
    exif[0x010e]="PRIVATE METADATA"
    image.save(out,"JPEG",exif=exif)
    return out.getvalue()

def ready(app,mode="public"):
    app.state.config.save(setup_done=True,admin_password=hash_password("test password 123"),access_mode=mode)

def admin(client):
    return client.post("/api/login",json={"password":"test password 123"},headers=ORIGIN)

def submit(client,service="restore",**fields):
    data={"service":service,"consent":"true",**fields}
    files=[("photos",("a.jpg",image_bytes(),"image/jpeg"))]
    if service=="style":
        files += [("photos",("b.jpg",image_bytes(),"image/jpeg")),("style",("s.jpg",image_bytes(),"image/jpeg"))]
    return client.post("/api/orders",data=data,files=files,headers=ORIGIN)

def wait(client,oid):
    for _ in range(100):
        row=client.get("/api/orders/"+oid).json()
        if row["status"] in ("done","failed"):
            return row
        time.sleep(.03)
    pytest.fail("Worker did not finish")

def test_setup_http_and_spoofed_forwarded_proto(app):
    with TestClient(app,client=("198.51.100.2",123)) as client:
        response=client.get("/setup?token="+app.state.setup_token,headers={"X-Forwarded-Proto":"https"})
        assert response.status_code==403
        assert "HTTPS" in response.text

def test_setup_token_and_trusted_proxy(app):
    app.state.config.trusted_proxies={"198.51.100.3"}
    with TestClient(app,client=("198.51.100.3",123)) as client:
        assert client.get("/setup",headers={"X-Forwarded-Proto":"https"}).status_code==403
        assert client.get("/setup?token=wrong",headers={"X-Forwarded-Proto":"https"}).status_code==403
        assert client.get("/setup?token="+app.state.setup_token,headers={"X-Forwarded-Proto":"https"}).status_code==200

def test_loopback_no_token_and_lock(app):
    with TestClient(app,client=("127.0.0.1",123)) as client:
        assert client.get("/setup").status_code==200
        assert client.post("/setup/language",json={"language":"fa"},headers=ORIGIN).status_code==200
        response=client.post("/setup/complete",json={"password":"test password 123","confirm":"test password 123","access_mode":"private"},headers=ORIGIN)
        assert response.status_code==200
        for url in ("/setup","/setup/status","/setup/anything"):
            assert client.get(url).status_code==404
            assert client.post(url,json={},headers=ORIGIN).status_code==404

def test_setup_tls_cookie(app):
    with TestClient(app,base_url="https://testserver") as client:
        r=client.post("/setup/complete",json={"password":"test password 123","confirm":"test password 123"},
                      headers={"Origin":"https://testserver","X-Setup-Token":app.state.setup_token})
        assert r.status_code==200
        cookie=r.headers["set-cookie"].lower()
        assert "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie

def test_csrf_and_login_limit(app):
    ready(app)
    with TestClient(app,client=("127.0.0.1",123)) as client:
        assert client.post("/api/login",json={"password":"test password 123"}).status_code==403
        assert client.post("/api/login",json={},headers={"Origin":"https://evil.example"}).status_code==403
        for _ in range(5):
            assert client.post("/api/login",json={"password":"wrong"},headers=ORIGIN).status_code==401
        assert client.post("/api/login",json={"password":"wrong"},headers=ORIGIN).status_code==429

def test_key_never_in_json(app):
    ready(app)
    with TestClient(app,client=("127.0.0.1",123)) as client:
        assert admin(client).status_code==200
        responses=[
          client.post("/api/admin/settings",json={"api_key":FAKE},headers=ORIGIN),
          client.get("/api/admin/settings"),client.get("/api/info"),client.get("/api/explore"),
          client.get("/api/admin/invites"),client.get("/api/orders"),
          client.post("/api/admin/settings",json={"quality":FAKE},headers=ORIGIN),
          client.delete("/api/admin/key",headers=ORIGIN)]
        for r in responses:
            assert FAKE not in r.text
            assert "admin_password" not in r.text
        assert not app.state.store.path.exists()

def test_exif():
    output=clean_image(image_bytes())
    with Image.open(io.BytesIO(output)) as image:
        assert image.format=="JPEG"
        assert not image.getexif()
        assert b"PRIVATE METADATA" not in output

@pytest.mark.parametrize("service",["restore","style"])
def test_order_worker_owner_and_traversal(app,service):
    ready(app)
    with TestClient(app,client=("127.0.0.1",123)) as first:
        assert first.post("/api/session",json={},headers=ORIGIN).status_code==200
        response=submit(first,service)
        assert response.status_code==201,response.text
        oid=response.json()["id"]
        result=wait(first,oid)
        assert result["status"]=="done"
        assert result["service"]==service
        assert result["recipe_kind"]=="photo"
        source=first.get(result["source_url"])
        assert source.status_code==200
        assert source.headers["content-type"]=="image/jpeg"
        with Image.open(io.BytesIO(source.content)) as photo:
            assert not photo.getexif()
        assert first.get(result["result_url"]).status_code==200
        with TestClient(app,client=("127.0.0.1",123)) as second:
            second.post("/api/session",json={},headers=ORIGIN)
            assert second.get("/api/orders/"+oid).status_code==404
            assert second.get(result["result_url"]).status_code==404
            assert second.get(result["source_url"]).status_code==404
        assert first.get("/api/orders/not-a-uuid/source").status_code==422
        assert first.get("/api/orders/not-a-uuid").status_code==422
        for path in ("/data/config.json","/.env","/api/orders/%2e%2e%2fconfig.json","/files/"+oid+"/result.jpg"):
            assert first.get(path).status_code in (404,422)
        assert (app.state.config.data/"orders"/oid/"log.json").exists()

def test_validation(app):
    ready(app)
    with TestClient(app,client=("127.0.0.1",123)) as client:
        client.post("/api/session",json={},headers=ORIGIN)
        assert submit(client,consent="false").status_code==422
        r=client.post("/api/orders",data={"service":"restore","consent":"true"},
                      files={"photos":("bad.jpg",b"bad","image/jpeg")},headers=ORIGIN)
        assert r.status_code==422
        files=[("photos",("a.jpg",image_bytes(),"image/jpeg"))]*7
        assert client.post("/api/orders",data={"service":"style"},files=files,headers=ORIGIN).status_code==400
        assert not list((app.state.config.data/"orders").iterdir())

def test_headers(app):
    with TestClient(app,client=("127.0.0.1",123)) as client:
        r=client.get("/api/info")
        assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
        assert "'unsafe-inline'" not in r.headers["content-security-policy"]
        assert r.headers["x-content-type-options"]=="nosniff"
        assert r.headers["referrer-policy"]=="no-referrer"

def test_language_parity():
    assert set(strings("fa"))==set(strings("en"))
    assert fa_num(123)=="۱۲۳"
    assert fa_num(123,"en")=="123"
    assert all("?" not in v or v!="?" for v in strings("fa").values())

@pytest.mark.parametrize("url",["http://example.com/v1","https://user:password@example.com","https://example.com?secret=x","file:///etc/passwd"])
def test_provider_url_rejected(url):
    with pytest.raises(ValueError):
        validate_url(url)

def test_public_cap_and_admin_access(app):
    ready(app)
    app.state.config.save(daily_cap=1)
    with TestClient(app,client=("127.0.0.1",123)) as client:
        client.post("/api/session",json={},headers=ORIGIN)
        assert client.get("/api/admin/settings").status_code==401
        assert submit(client).status_code==201
        assert submit(client).status_code==429

def test_explore_invites_and_revoke(app):
    ready(app,"invite")
    with TestClient(app,client=("127.0.0.1",123)) as owner:
        admin(owner)
        invite=owner.post("/api/admin/invites",json={"daily_cap":1},headers=ORIGIN).json()["id"]
        with TestClient(app,client=("127.0.0.1",123)) as guest:
            assert guest.post("/api/invite",json={"token":invite},headers=ORIGIN).status_code==200
            assert submit(guest).status_code==201
            assert submit(guest).status_code==429
            assert owner.delete("/api/admin/invites/"+invite,headers=ORIGIN).status_code==200
            assert guest.get("/api/orders").status_code==403
        created=owner.post("/api/admin/explore",data={"recipe":"A clay doll","recipe_kind":"3d","tags":"clay"},
                           files={"photo":("style.jpg",image_bytes(),"image/jpeg")},headers=ORIGIN)
        assert created.status_code==201
        iid=created.json()["id"]
        assert len(owner.get("/api/explore").json()["items"])==1
        assert not owner.get("/api/explore").json()["items"][0]["liked"]
        assert owner.post("/api/explore/"+iid+"/like",json={},headers=ORIGIN).json()["liked"]
        assert owner.get("/api/explore").json()["items"][0]["liked"]
        with TestClient(app,client=("127.0.0.1",123)) as anonymous:
            assert not anonymous.get("/api/explore").json()["items"][0]["liked"]
        assert owner.post("/api/admin/explore/"+iid,json={"recipe":"Clay","recipe_kind":"3d","visible":False},headers=ORIGIN).status_code==200
        with TestClient(app,client=("127.0.0.1",123)) as guest:
            assert guest.get("/api/explore").json()["items"]==[]
            assert guest.get("/api/explore/"+iid+"/image").status_code==404

def test_admin_credential_transport_requires_https(app):
    ready(app)
    with TestClient(app,client=("198.51.100.5",123)) as client:
        assert client.post("/api/login",json={"password":"test password 123"},headers=ORIGIN).status_code==403
        assert client.post("/api/admin/settings",json={"api_key":FAKE},headers=ORIGIN).status_code==403


def test_session_tokens_hashed_at_rest_and_logout_revokes(app):
    ready(app)
    with TestClient(app,client=("127.0.0.1",123)) as client:
        assert admin(client).status_code==200
        token=client.cookies.get("galleryto_session")
        with app.state.auth.db() as db:
            stored=db.execute("SELECT id FROM sessions").fetchone()["id"]
        assert stored != token
        assert client.get("/api/admin/settings").status_code==200
        assert client.post("/api/logout",json={},headers=ORIGIN).status_code==200
        client.cookies.set("galleryto_session",token)
        assert client.get("/api/admin/settings").status_code==401

def test_local_reverse_proxy_is_not_loopback(app):
    # nginx on the same machine relaying internet traffic to 127.0.0.1 must not get the tokenless loopback setup.
    with TestClient(app,client=("127.0.0.1",123)) as client:
        assert client.get("/setup").status_code==200
        assert client.get("/setup",headers={"X-Forwarded-For":"203.0.113.9"}).status_code==403
        assert client.get("/setup",headers={"X-Real-IP":"203.0.113.9"}).status_code==403

def test_rate_limit_per_client_behind_trusted_proxy(app):
    ready(app)
    app.state.config.trusted_proxies={"172.30.88.2"}
    secure={"Origin":"https://testserver","X-Forwarded-Proto":"https"}
    with TestClient(app,client=("172.30.88.2",443)) as client:
        for _ in range(5):
            assert client.post("/api/login",json={"password":"wrong password 1"},
                               headers={**secure,"X-Forwarded-For":"203.0.113.7"}).status_code==401
        assert client.post("/api/login",json={"password":"wrong password 1"},
                           headers={**secure,"X-Forwarded-For":"203.0.113.7"}).status_code==429
        # another visitor behind the same proxy is not locked out by the attacker
        assert client.post("/api/login",json={"password":"test password 123"},
                           headers={**secure,"X-Forwarded-For":"198.51.100.4"}).status_code==200

def test_non_ascii_setup_token_is_refused_not_crash(app):
    with TestClient(app,client=("198.51.100.2",123),base_url="https://testserver") as client:
        assert client.get("/setup",params={"token":"توکن"}).status_code==403

def test_studio_preset_demo_from_landing_to_owned_result(app):
    ready(app)
    with TestClient(app,client=("127.0.0.1",123)) as client:
        assert 'compare-dialog' in client.get("/").text
        catalog=client.get("/static/presets.json").json()
        assert len({p["id"] for p in catalog}) == 12
        assert client.post("/api/session",json={},headers=ORIGIN).status_code==200
        item=catalog[0]["id"]
        response=client.post("/api/orders", data={"service":"style","consent":"true","preset_id":item},
                             files=[("photos",(name,image_bytes(),"image/jpeg")) for name in ("a.jpg","b.jpg")],
                             headers=ORIGIN)
        assert response.status_code==201
        row=wait(client,response.json()["id"])
        assert row["status"]=="done"
        assert client.get(row["source_url"]).status_code==200
        assert client.get(row["result_url"]).headers["content-type"]=="image/jpeg"
        assert row["meta"]["verdict"]=="unmeasured"

def test_provider_budget_is_atomic_shared_and_persistent(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from app.queue_db import QueueDB
    db=QueueDB(tmp_path/"studio.sqlite")
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(lambda _: db.reserve_provider_request(7),range(16))) == 7
    assert QueueDB(db.path).reserve_provider_request(7) is False
