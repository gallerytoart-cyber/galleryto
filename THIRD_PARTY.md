# Third-party components
Runtime dependencies are pinned in requirements.txt; development tooling is in requirements-dev.txt. Models are not bundled in source.

| Component | License | Source |
| --- | --- | --- |
| Vazirmatn variable font | SIL Open Font License 1.1 | https://github.com/rastikerdar/vazirmatn |
| YuNet face detector | MIT | https://github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/LICENSE |
| SFace face recognition model | Apache License 2.0 | https://github.com/opencv/opencv_zoo/blob/main/models/face_recognition_sface/LICENSE |
| FastAPI, uvicorn, httpx, python-multipart | MIT / BSD-3-Clause / BSD-3-Clause / Apache-2.0 | Their PyPI project metadata and distributions |
| Pillow, NumPy, OpenCV Python | MIT-CMU / BSD-3-Clause / Apache-2.0 | Their distributions, including bundled notices |
| cryptography | Apache-2.0 OR BSD-3-Clause | https://github.com/pyca/cryptography |
| pytest, pip-audit | MIT / Apache-2.0 | Their distributions |

Verified against the model directories' LICENSE files, not an assumed repository-wide license:
YuNet begins “MIT License” and attributes “Copyright (c) 2020 Shiqi Yu”.
SFace begins “Apache License” and “Version 2.0, January 2004”.
Full upstream licenses are in docs/licenses/. The font license is in static/fonts/OFL.txt.
The upstream model licenses permit commercial use subject to their conditions; preserve their notices with model distributions.
Vazirmatn is by Saber Rastikerdar and contributors. Do not sell the font alone or use reserved names for modified font versions.

The application code is MIT. This does not relicense dependencies, fonts or models. No third-party photographs ship with Galleryto. Operators must have rights to images they add to Explore.
