"""YuNet landmarks and SFace identity features. No network or alternate face models."""
import threading
import cv2
import numpy as np

# Calibrated 2026-12-08 on 50 real orders that had been scored with ArcFace (private data, numbers only):
# with a 0.60 baseline floor and a 0.98 pass line SFace agrees with the ArcFace verdict on 39/50 orders, refuses
# none of them, and photos of DIFFERENT people never score above 0.70 (2,226 cross-person pairs).
PASS_RATIO = 0.98        # result vs the person's own photos, as a share of how alike those photos are to each other
BASELINE_FLOOR = 0.60    # SFace sees some genuine selfie pairs as barely alike (0.2); without a floor the ratio explodes
ASSUMED_BASELINE = 0.68  # one photo only (restore): median baseline of the calibration orders
MIN_AGREE = 0.10         # refuse only photo sets that are clearly not one person; stricter gates refused real customers
MIN_FACE_PX = 100        # smallest usable face width; below this there is no eye/lip detail left
MAX_SIDE = 1600        # YuNet works on a downscaled copy; landmarks are mapped back to full resolution

def unit(feature):
    feature = np.asarray(feature).flatten()
    return feature / max(float(np.linalg.norm(feature)), 1e-12)

def frontal(face):
    left, right, nose = face[4:6], face[6:8], face[8:10]
    distance = float(np.linalg.norm(right-left))
    return distance > 0 and abs(float(nose[0] - (left[0]+right[0])/2)) / distance <= 0.25

def baseline(features):
    """How alike the person's own photos are: each photo vs the mean of the others (leave-one-out), averaged.
    The result is compared with the mean of all photos, so this keeps the two numbers on the same footing."""
    if len(features) < 2:
        return ASSUMED_BASELINE
    return max(BASELINE_FLOOR, float(np.mean([features[k] @ unit(np.sum([f for j, f in enumerate(features) if j != k], axis=0))
                          for k in range(len(features))])))

class Scorer:
    def __init__(self, models):
        self.detector = cv2.FaceDetectorYN.create(str(models / "face_detection_yunet_2023mar.onnx"), "", (320,320), 0.6)  # default 0.9 misses real faces
        self.recognizer = cv2.FaceRecognizerSF.create(str(models / "face_recognition_sface_2021dec.onnx"), "")
        self.lock = threading.Lock()

    def inspect(self, path):
        with self.lock:
            image = cv2.imread(str(path))
            if image is None:
                raise ValueError("invalid_image")
            scale = min(1.0, MAX_SIDE / max(image.shape[:2]))
            small = cv2.resize(image, (round(image.shape[1]*scale), round(image.shape[0]*scale))) if scale < 1 else image
            self.detector.setInputSize((small.shape[1], small.shape[0]))
            _, faces = self.detector.detect(small)
            if faces is None or not len(faces):
                raise ValueError("no_face")
            confident = [f for f in faces if f[14] >= 0.85] or [max(faces, key=lambda f: f[14])]  # hair/plants fool YuNet
            face = max(confident, key=lambda f: f[2]*f[3]).copy()
            face[:14] /= scale
            aligned = self.recognizer.alignCrop(image, face)
            original = self.recognizer.feature(aligned).flatten().copy()
            flipped = self.recognizer.feature(cv2.flip(aligned, 1)).flatten().copy()
            return unit(original + flipped), face.copy(), aligned

    def references(self, paths, gate=True, front=False):
        inspected = [self.inspect(p) for p in paths]
        if gate:
            if min(float(v[1][2]) for v in inspected) < MIN_FACE_PX:
                raise ValueError("face_small")
            if front and not any(frontal(v[1]) for v in inspected):
                raise ValueError("front_required")
        features = [v[0] for v in inspected]
        pairwise = [float(a @ b) for i,a in enumerate(features) for b in features[i+1:]]
        if gate and pairwise and max(pairwise) < MIN_AGREE:
            raise ValueError("identity_disagree")
        return unit(np.sum(features, axis=0)), max(baseline(features), 1e-6), inspected

    def score(self, references, baseline, result):
        feature, _, _ = self.inspect(result)
        ratio = max(0.0, float(feature @ references) / baseline)
        return dict(ratio=ratio, match_percent=round(min(100, ratio*100),1),
                    verdict="pass" if ratio >= PASS_RATIO else "fail")
