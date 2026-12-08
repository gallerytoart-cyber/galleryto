import base64
import io
import json
import os
from pathlib import Path
import httpx
import numpy as np
import pytest
from cryptography.fernet import Fernet
from PIL import Image
from app.config import Config
from app.secrets_store import SecretsStore
from app.engine.openai_images import OpenAIImagesEngine, connection_test
from app.face.score import Scorer, frontal, unit
from app.queue_db import QueueDB
from app.retention import cleanup

def engine(tmp_path,monkeypatch):
    monkeypatch.setenv("GALLERYTO_SECRET_KEY",Fernet.generate_key().decode())
    monkeypatch.delenv("GALLERYTO_API_KEY",raising=False)
    config=Config(tmp_path/"data")
    store=SecretsStore(config.data)
    store.save_key("sk-fake_test_1234567890")
    return OpenAIImagesEngine(config,store),config,store

def jpeg():
    out=io.BytesIO()
    Image.new("RGB",(200,200),"gray").save(out,"JPEG")
    return out.getvalue()

def transport(monkeypatch,handler):
    original=httpx.Client
    monkeypatch.setattr(httpx,"Client",lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))

def test_provider_one_models_call(tmp_path,monkeypatch):
    _,config,store=engine(tmp_path,monkeypatch)
    requests=[]
    def handler(request):
        requests.append(request)
        return httpx.Response(200,json={"data":[{"id":"gpt-image-test"},{"id":"text-only"}]})
    transport(monkeypatch,handler)
    assert connection_test(config,store)=={"models":["gpt-image-test"]}
    assert len(requests)==1 and requests[0].url.path=="/v1/models"

def test_optional_fallback_and_no_redirect(tmp_path,monkeypatch):
    e,c,_=engine(tmp_path,monkeypatch)
    p=tmp_path/"input.jpg";p.write_bytes(jpeg())
    requests=[]
    def handler(request):
        requests.append(request)
        if len(requests)==1:
            return httpx.Response(400,text="Unsupported parameter input_fidelity")
        return httpx.Response(200,json={"data":[{"b64_json":base64.b64encode(jpeg()).decode()}]})
    transport(monkeypatch,handler)
    meta=e.edit([p],"prompt",tmp_path/"out.jpg",c.values)
    assert meta["dropped_params"]==["input_fidelity"]
    assert len(requests)==2
    assert b'input_fidelity' not in requests[1].content

def test_result_url_never_fetched(tmp_path,monkeypatch):
    e,c,_=engine(tmp_path,monkeypatch)
    p=tmp_path/"input.jpg";p.write_bytes(jpeg())
    calls=[]
    def handler(request):
        calls.append(request)
        return httpx.Response(200,json={"data":[{"url":"https://untrusted.example/image"}]})
    transport(monkeypatch,handler)
    with pytest.raises(ValueError,match="provider_image"):
        e.edit([p],"prompt",tmp_path/"out.jpg",c.values)
    assert len(calls)==1

def test_landmark_frontal():
    face=np.zeros(15,dtype=np.float32)
    face[4:10]=[100,100,200,100,150,150]
    assert frontal(face)
    face[8]=210
    assert not frontal(face)
    assert np.linalg.norm(unit([3,4]))==pytest.approx(1)

def test_models_optional():
    directory=Path(os.getenv("GALLERYTO_MODELS","models"))
    if not all((directory/name).exists() for name in ("face_detection_yunet_2023mar.onnx","face_recognition_sface_2021dec.onnx")):
        pytest.skip("Reviewed local models not supplied")
    assert Scorer(directory)

def test_retention_and_recovery(tmp_path,monkeypatch):
    from uuid import uuid4
    import time
    _,config,_=engine(tmp_path,monkeypatch)
    queue=QueueDB(config.data/"queue.sqlite")
    oid=str(uuid4())
    directory=config.data/"orders"/oid;directory.mkdir(parents=True)
    (directory/"photo.jpg").write_bytes(jpeg())
    queue.add(oid,"owner",{})
    assert queue.claim()["id"]==oid
    queue.recover()
    assert queue.get(oid)["error"]=="interrupted"
    with queue.connect() as db:
        db.execute("UPDATE orders SET created=?",(time.time()-40*86400,))
    cleanup(config,queue)
    assert not directory.exists()
    assert queue.get(oid) is None


@pytest.mark.parametrize("kind,ratios,expected_calls,expected_byte",[
    ("photo",[.80,.99],2,b"better"),
    ("photo",[.80,.70],2,b"first"),
    ("photo",[.99],1,b"first"),
    ("3d",[],1,b"first"),
])
def test_regeneration_keeps_better_and_skips_3d(tmp_path,monkeypatch,kind,ratios,expected_calls,expected_byte):
    import app.engine.openai_images as module
    e,c,_=engine(tmp_path,monkeypatch)
    directory=tmp_path/"order";(directory/"in").mkdir(parents=True)
    (directory/"in"/"a.jpg").write_bytes(jpeg())
    (directory/"in"/"b.jpg").write_bytes(jpeg())
    (directory/"style.jpg").write_bytes(jpeg())
    remaining=iter(ratios)
    class FakeScorer:
        def __init__(self,models):pass
        def references(self,refs,gate=False):
            return np.array([1.0]),1.0,[]
        def score(self,reference,baseline,path):
            ratio=next(remaining)
            return {"ratio":ratio,"verdict":"pass" if ratio>=.95 else "fail"}
    monkeypatch.setattr(module,"Scorer",FakeScorer)
    calls=[]
    def edit(images,prompt,output,settings):
        calls.append((images,prompt))
        output.write_bytes(b"first" if len(calls)==1 else b"better")
        return {"seconds":1}
    monkeypatch.setattr(e,"edit",edit)
    meta=e.run(directory,{"service":"style","recipe_kind":kind,"recipe":"clay portrait"})
    assert len(calls)==expected_calls
    assert (directory/"result.jpg").read_bytes()==expected_byte
    if kind=="3d":
        assert meta["ratio"] is None
        assert "NEVER a realistic photographed face" in calls[0][1]
    assert len(calls[0][0])<=16

def test_failed_correction_keeps_first_result(tmp_path,monkeypatch):
    import app.engine.openai_images as module
    e,c,_=engine(tmp_path,monkeypatch)
    directory=tmp_path/"order";(directory/"in").mkdir(parents=True)
    (directory/"in"/"a.jpg").write_bytes(jpeg())
    class FakeScorer:
        def __init__(self,models):pass
        def references(self,refs,gate=False):return np.array([1.0]),1.0,[]
        def score(self,*args):return {"ratio":.80,"verdict":"fail"}
    monkeypatch.setattr(module,"Scorer",FakeScorer)
    calls=[]
    def edit(images,prompt,output,settings):
        calls.append(1)
        if len(calls)>1:raise ValueError("provider_error")
        output.write_bytes(b"initial");return {"seconds":1}
    monkeypatch.setattr(e,"edit",edit)
    meta=e.run(directory,{"service":"restore"})
    assert (directory/"result.jpg").read_bytes()==b"initial"
    assert meta["attempts"]==2
