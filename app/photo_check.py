"""Upload validation shared by orders and curated styles."""
import io
import warnings
from uuid import uuid4
from PIL import Image, ImageOps
from .auth import fail

MAX_BYTES = 15 * 1024 * 1024
MAX_FILES = 6
Image.MAX_IMAGE_PIXELS = 24_000_000

def clean_image(raw):
    if len(raw) > MAX_BYTES:
        fail("upload_size", 413)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                image.verify()
            with Image.open(io.BytesIO(raw)) as image:
                image = ImageOps.exif_transpose(image).convert("RGB")
                image.thumbnail((4096,4096))
                out = io.BytesIO()
                image.save(out, format="JPEG", quality=94, exif=b"")
                return out.getvalue()
    except Exception:
        fail("invalid_image", 422)

async def read_upload(upload):
    raw = await upload.read(MAX_BYTES+1)
    return clean_image(raw)

def save_upload(directory, raw):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (uuid4().hex + ".jpg")
    path.write_bytes(raw)
    return path
