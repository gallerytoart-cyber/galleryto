import hashlib
import json
import re
from pathlib import Path
import pytest
from scripts import get_models

ROOT=Path(__file__).resolve().parent.parent

def test_model_checksums_are_pinned():
    for _,url,expected in get_models.MODELS:
        assert url.startswith("https://github.com/opencv/opencv_zoo/")
        assert re.fullmatch(r"[0-9a-f]{64}",expected)

def test_checksum_mismatch_never_installs(monkeypatch,tmp_path):
    import io
    monkeypatch.setenv("GALLERYTO_MODELS",str(tmp_path/"models"))
    monkeypatch.setattr(get_models.urllib.request,"urlopen",lambda *a,**k:io.BytesIO(b"untrusted bytes"))
    with pytest.raises(SystemExit,match="checksum mismatch"):
        get_models.main()
    assert not list((tmp_path/"models").glob("*.onnx"))

def test_static_translations_and_csp():
    en=json.loads((ROOT/"static/i18n/en.json").read_text(encoding="utf8"))
    for page in (ROOT/"static").glob("*.html"):
        text=page.read_text(encoding="utf8")
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>",text,re.I)
        assert not re.search(r"\s(?:style|onload|onclick)\s*=",text,re.I)
        assert set(re.findall(r'data-i18n="([^"]+)"',text)) <= set(en)
        assert "https://fonts." not in text

def test_every_html_translation_key_exists_in_both_languages():
    dictionaries={lang:json.loads((ROOT/f"static/i18n/{lang}.json").read_text(encoding="utf8"))
                  for lang in ("fa","en")}
    assert dictionaries["fa"].keys()==dictionaries["en"].keys()
    for page in (ROOT/"static").glob("*.html"):
        keys=set(re.findall(r'data-i18n(?:-alt|-label|-placeholder)?="([^"]+)"',page.read_text(encoding="utf8")))
        for lang,dictionary in dictionaries.items():
            assert keys <= dictionary.keys(),(page.name,lang,keys-dictionary.keys())

def test_private_progress_and_assets():
    ignore=(ROOT/".gitignore").read_text()
    assert "PROGRESS.md" in ignore.splitlines()
    # Only the generated preset previews ship as raster assets in the app.
    static = ROOT / "static"
    presets = json.loads((static / "presets.json").read_text(encoding="utf8"))
    covers = {static / "preset-covers" / (preset["id"] + ".webp") for preset in presets}
    raster_assets = {path for path in static.rglob("*")
                     if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif")}
    assert raster_assets == covers
    assert (ROOT/"static/fonts/OFL.txt").is_file()
    assert (ROOT/"docs/licenses/YuNet-LICENSE").is_file()
    assert (ROOT/"docs/licenses/SFace-LICENSE").is_file()
