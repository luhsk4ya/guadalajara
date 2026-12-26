import shutil
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal

from .profile import imwrite


def video_info(path):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return None
    info = {
        "frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
        "fps": cap.get(cv2.CAP_PROP_FPS) or 0.0,
        "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
    }
    cap.release()
    return info


class DeframeWorker(QThread):
    progress = Signal(int, int)
    frame_saved = Signal(str)
    done = Signal(int, str)

    def __init__(self, video, out_dir, keep, skip_similar=0.0):
        super().__init__()
        self.video, self.out_dir = Path(video), Path(out_dir)
        self.keep = max(1, int(keep))
        self.skip_similar = float(skip_similar)
        self._stop = False

    def stop(self):
        self._stop = True

    def _count_frames(self):
        cap = cv2.VideoCapture(str(self.video))
        if not cap.isOpened():
            return 0
        n = 0
        while not self._stop and cap.grab():
            n += 1
        cap.release()
        return n

    def run(self):
        try:
            info = video_info(self.video)
            if not info:
                self.done.emit(0, "could not open video")
                return
            total = info["frames"]
            if total <= 0:
                total = self._count_frames()
                if self._stop:
                    self.done.emit(0, "stopped")
                    return
            total = max(1, total)
            shutil.rmtree(self.out_dir, ignore_errors=True)
            self.out_dir.mkdir(parents=True, exist_ok=True)
            keep = min(self.keep, total)
            wanted = set(np.linspace(0, total - 1, keep).round().astype(int).tolist())
            cap = cv2.VideoCapture(str(self.video))
            if not cap.isOpened():
                self.done.emit(0, "could not open video")
                return
            idx = saved = 0
            last_small = None
            stem = self.video.stem
            while not self._stop:
                if idx in wanted:
                    ok, frame = cap.read()
                    if not ok:
                        break
                    small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (64, 36)).astype(np.int16)
                    if not (self.skip_similar and last_small is not None
                            and np.abs(small - last_small).mean() < self.skip_similar):
                        out = self.out_dir / f"{stem}_f{idx:06d}.jpg"
                        if imwrite(out, frame):
                            last_small = small
                            saved += 1
                            self.frame_saved.emit(str(out))
                elif not cap.grab():
                    break
                idx += 1
                if idx % 30 == 0:
                    self.progress.emit(min(idx, total), total)
            cap.release()
            self.progress.emit(total, total)
            self.done.emit(saved, "stopped" if self._stop else "done")
        except Exception as e:
            self.done.emit(0, f"error: {str(e).lower()}")
