import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "static" / "i18n"

def strings(language="en"):
    return json.loads((ROOT / (language if language in ("fa", "en") else "en")).with_suffix(".json").read_text(encoding="utf8"))

def translate(key, language="en", **params):
    return strings(language).get(key, key).format(**params)

def fa_num(value, language="fa"):
    return str(value).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")) if language == "fa" else str(value)
