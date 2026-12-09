"""OpenAI-compatible Images edits. Only the configured provider receives requests."""
import base64
import json
import time
from urllib.parse import urlsplit
import cv2
import httpx
from .base import Engine
from .prompts import build_prompt, regen_prompt
from ..config import validate_url
from ..face.score import Scorer, PASS_RATIO
from ..photo_check import clean_image

class ProviderBudgetExceeded(ValueError):
    pass

def connection_test(config, store):
    key = store.get_key()
    if not key:
        raise ValueError("key_required")
    base = validate_url(config.values["base_url"])
    try:
        with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as client:
            response = client.get(base + "/models", headers={"Authorization": "Bearer " + key})
            if response.status_code != 200:
                raise ValueError("provider_error")
            names = [m["id"] for m in response.json().get("data", [])
                     if isinstance(m.get("id"), str) and "image" in m["id"].lower()]
            return {"models": names}
    except (httpx.HTTPError, KeyError, TypeError):
        raise ValueError("provider_error") from None

class OpenAIImagesEngine(Engine):
    def __init__(self, config, store, reserve_request=None):
        self.config, self.store = config, store
        self.reserve_request = reserve_request

    def edit(self, images, prompt, output, settings):
        key = self.store.get_key()
        if not key:
            raise ValueError("key_required")
        base = validate_url(settings["base_url"])
        data = dict(model=settings["model"], prompt=prompt, n="1", quality=settings["quality"], size=settings["size"])
        if "gpt-image" in settings["model"]:
            data.update(input_fidelity="high", output_format="png")
        started = time.monotonic()
        dropped = []
        with httpx.Client(timeout=600, follow_redirects=False, trust_env=False) as client:
            for _ in range(5):
                files = [("image[]", (p.name, p.read_bytes(), "image/jpeg")) for p in images[:16]]
                if self.reserve_request and not self.reserve_request():
                    raise ProviderBudgetExceeded()
                try:
                    response = client.post(base + "/images/edits", headers={"Authorization": "Bearer " + key},
                                           data=data, files=files)
                except httpx.HTTPError:
                    raise ValueError("provider_error") from None
                if response.status_code == 400:
                    message = response.text.lower()
                    bad = next((k for k in ("input_fidelity","output_format","quality","size")
                                if k in message and k in data and ("unsupported" in message or "unknown" in message
                                                                  or "not supported" in message)), None)
                    if bad:
                        data.pop(bad)
                        dropped.append(bad)
                        continue
                if response.status_code != 200:
                    raise ValueError("provider_error")
                break
            else:
                raise ValueError("provider_error")
        try:
            item = response.json()["data"][0]
            # Never fetch provider-returned URLs: that could exfiltrate to arbitrary hosts.
            raw = base64.b64decode(item["b64_json"], validate=True)
            output.write_bytes(clean_image(raw))
        except (KeyError, IndexError, TypeError, ValueError):
            raise ValueError("provider_image") from None
        return {"seconds": round(time.monotonic()-started,2), "dropped_params": dropped}

    def run(self, directory, options):
        settings = self.config.values.copy()
        refs = sorted((directory / "in").glob("*.jpg"))
        images = refs.copy()
        scorer = Scorer(self.config.models)
        measured = options.get("recipe_kind") != "3d"
        reference, baseline, inspected = scorer.references(refs, gate=False)
        faces = directory / "faces"
        faces.mkdir(exist_ok=True)
        for i, (_, _, aligned) in enumerate(inspected):
            path = faces / (str(i)+".jpg")
            cv2.imwrite(str(path), aligned)
            images.append(path)
        if options["service"] == "style" and not options.get("preset_id"):
            images.append(directory / "style.jpg")
        result = directory / "result.jpg"
        attempts = [self.edit(images, build_prompt(options), result, settings)]
        def measure(path):
            try:
                return scorer.score(reference,baseline,path)
            except ValueError:
                return {"ratio":0.0, "match_percent":0.0, "verdict":"fail"}
        score = measure(result) if measured else {"ratio":None, "verdict":"stylised"}
        if measured and score["ratio"] < PASS_RATIO:
            retry = directory / "retry.jpg"
            # A single correction pass; retain the better result and preserve the style.
            try:
                attempts.append(self.edit([result] + images, regen_prompt(), retry, settings))
                candidate = measure(retry)
                if candidate["ratio"] > score["ratio"]:
                    retry.replace(result)
                    score = candidate
            except (ValueError, httpx.HTTPError):
                attempts.append({"seconds":0, "error":"correction_failed"})
        return dict(model=settings["model"], quality=settings["quality"], size=settings["size"],
                    seconds=sum(a["seconds"] for a in attempts), timings=attempts, attempts=len(attempts), **score)
