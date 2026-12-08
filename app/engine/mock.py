from PIL import Image
from .base import Engine

class MockEngine(Engine):
    def run(self, directory, options):
        with Image.open(next((directory / "in").glob("*.jpg"))) as image:
            image.convert("RGB").save(directory / "result.jpg", quality=92)
        return dict(model="mock", quality="medium", size="original", seconds=0,
                    ratio=None, verdict="unmeasured", attempts=1)
