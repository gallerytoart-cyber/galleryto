"""Download reviewed OpenCV Zoo artifacts; reject unverified bytes."""
import hashlib
import os
from pathlib import Path
import urllib.request

YUNET_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
# Checked 2026-12-08 against the Git LFS pointer in opencv/opencv_zoo (size 38696353 bytes).
SFACE_SHA256 = "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"
ROOT = "https://github.com/opencv/opencv_zoo/raw/main/models/"
MODELS = (
    ("face_detection_yunet_2023mar.onnx", ROOT+"face_detection_yunet/face_detection_yunet_2023mar.onnx", YUNET_SHA256),
    ("face_recognition_sface_2021dec.onnx", ROOT+"face_recognition_sface/face_recognition_sface_2021dec.onnx", SFACE_SHA256),
)

def main():
    directory=Path(os.getenv("GALLERYTO_MODELS","models"))
    directory.mkdir(parents=True,exist_ok=True)
    for name,url,expected in MODELS:
        target=directory / name
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest()==expected:
            print(name+": verified")
            continue
        with urllib.request.urlopen(url,timeout=120) as response:
            raw=response.read(100*1024*1024)
        if hashlib.sha256(raw).hexdigest()!=expected:
            raise SystemExit(name+": checksum mismatch; nothing installed")
        temporary=target.with_suffix(".tmp")
        temporary.write_bytes(raw)
        temporary.replace(target)
        print(name+": verified")

if __name__=="__main__":
    main()
