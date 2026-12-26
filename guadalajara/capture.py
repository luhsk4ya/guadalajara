import threading

import cv2
import mss
import numpy as np

_local = threading.local()
_MSS = getattr(mss, "MSS", None) or mss.mss


def _sct():
    s = getattr(_local, "sct", None)
    if s is None:
        s = _local.sct = _MSS()
    return s


def close_thread():
    s = getattr(_local, "sct", None)
    if s is not None:
        _local.sct = None
        try:
            s.close()
        except Exception:
            pass


def monitors():
    return _sct().monitors


def monitor(idx):
    mons = monitors()
    if len(mons) <= 1:
        return mons[0]
    return mons[max(1, min(int(idx), len(mons) - 1))]


def grab(left, top, width, height):
    w, h = int(width), int(height)
    if w <= 0 or h <= 0:
        raise ValueError(f"invalid capture dimensions: {w}x{h}")
    shot = _sct().grab({"left": int(left), "top": int(top), "width": w, "height": h})
    return cv2.cvtColor(np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4),
                        cv2.COLOR_BGRA2BGR)


def grab_monitor(idx):
    m = monitor(idx)
    return grab(m["left"], m["top"], m["width"], m["height"])
