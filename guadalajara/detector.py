import threading
from pathlib import Path


def round32(n):
    return max(32, (int(n) + 31) // 32 * 32)


def _norm_imgsz(imgsz, img):
    if imgsz is None:
        return (round32(img.shape[0]), round32(img.shape[1]))
    if isinstance(imgsz, (tuple, list)):
        return (round32(imgsz[0]), round32(imgsz[1]))
    return round32(imgsz)


class Detector:
    def __init__(self, path):
        import torch
        from ultralytics import YOLO

        self.path = Path(path).resolve()
        self.mtime_ns = self.path.stat().st_mtime_ns
        self.model = YOLO(str(self.path))
        self.device = 0 if torch.cuda.is_available() else "cpu"
        self.half = self.device == 0
        raw_names = self.model.names
        if isinstance(raw_names, dict):
            self.names = [raw_names[k] for k in sorted(raw_names)]
        else:
            self.names = list(raw_names)
        self.lock = threading.Lock()

    def predict(self, img, conf=0.25, imgsz=None):
        sz = _norm_imgsz(imgsz, img)
        with self.lock:
            r = self.model.predict(
                img,
                conf=conf,
                imgsz=sz,
                rect=True,
                channels_last=self.half,
                device=self.device,
                quantize=16 if self.half else None,
                verbose=False,
            )[0]
        b = r.boxes
        if b is None or len(b) == 0:
            return []
        rows = b.data.cpu().numpy()
        if rows.shape[1] < 6:
            return []
        return [
            (int(row[-1]), float(row[-2]), float(row[0]), float(row[1]), float(row[2]), float(row[3]))
            for row in rows
        ]


class ModelManager:
    def __init__(self):
        self._det = None
        self._lock = threading.Lock()

    def clear(self):
        with self._lock:
            if self._det is not None:
                had_gpu = self._det.device == 0
                self._det = None
                if had_gpu:
                    try:
                        import torch
                        if torch.cuda.is_available():
                            torch.cuda.empty_cache()
                    except Exception:
                        pass

    def get(self, profile):
        p = profile.model_path
        if p is None:
            self.clear()
            return None
        try:
            rp = p.resolve()
            mtime_ns = rp.stat().st_mtime_ns
        except OSError:
            self.clear()
            return None
        with self._lock:
            d = self._det
            if d is None or d.path != rp or d.mtime_ns != mtime_ns:
                self._det = d = Detector(rp)
            return d
