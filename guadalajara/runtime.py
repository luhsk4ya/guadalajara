import math
import threading
import time

import cv2

from . import capture, mouse
from .detector import round32

PALETTE_BGR = [(113, 113, 248), (128, 222, 74), (21, 204, 250), (250, 165, 96), (60, 146, 251),
               (252, 132, 192), (238, 211, 34), (182, 114, 244), (53, 230, 163), (229, 229, 229)]


def _center(d):
    return ((d[2] + d[4]) / 2, (d[3] + d[5]) / 2)


def _contains(d, pt, margin=0.25):
    mx, my = (d[4] - d[2]) * margin, (d[5] - d[3]) * margin
    return d[2] - mx <= pt[0] <= d[4] + mx and d[3] - my <= pt[1] <= d[5] + my


def pick_target(dets, target, parent, offset, ref, lock=None):
    tgts = [d for d in dets if d[0] == target]
    parents = [d for d in dets if d[0] == parent] if parent is not None else []
    if parents:
        inside = [d for d in tgts if any(_contains(p, _center(d)) for p in parents)]
        if inside:
            tgts = inside
    pts = [(_center(d), d) for d in tgts]
    if not pts and parents and offset:
        pts = [((p[2] + offset[0] * (p[4] - p[2]), p[3] + offset[1] * (p[5] - p[3])), p) for p in parents]
    if not pts:
        return None
    if lock is not None:
        near = min(pts, key=lambda t: math.dist(t[0], lock))
        d = near[1]
        radius = max(60.0, 1.5 * max(d[4] - d[2], d[5] - d[3]))
        if math.dist(near[0], lock) <= radius:
            return near
    return min(pts, key=lambda t: math.dist(t[0], ref))


def draw_preview(img, dets, names, hit, ref):
    out = img.copy()
    thick = max(2, round(max(img.shape[:2]) / 700))
    for c, s, x0, y0, x1, y1 in dets:
        col = PALETTE_BGR[c % len(PALETTE_BGR)]
        cv2.rectangle(out, (int(x0), int(y0)), (int(x1), int(y1)), col, thick)
        name = names[c].lower() if c < len(names) else str(c)
        label = f"{name} {s:.2f}"
        cv2.putText(out, label, (int(x0), max(14, int(y0) - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.5 * thick, col,
                    thick, cv2.LINE_AA)
    rx, ry = int(ref[0]), int(ref[1])
    cv2.drawMarker(out, (rx, ry), (255, 255, 255), cv2.MARKER_CROSS, 18 * thick, thick)
    if hit:
        tx, ty = int(hit[0][0]), int(hit[0][1])
        cv2.line(out, (rx, ry), (tx, ty), (0, 255, 255), thick, cv2.LINE_AA)
        cv2.circle(out, (tx, ty), 6 * thick, (0, 255, 255), thick)
    return out


def resolve_mode(prof, captured=None):
    ref, method = prof.data["capture"]["reference"], prof.data["aim"]["method"]
    if "auto" in (ref, method):
        captured = mouse.cursor_captured() if captured is None else captured
        if ref == "auto":
            ref = "center" if captured else "cursor"
        if method == "auto":
            method = "relative" if captured else "absolute"
    return ref, method


def analyse(prof, det, ref_mode, lock=None):
    cap, aim = prof.data["capture"], prof.data["aim"]
    mon = capture.monitor(cap["monitor"])
    if ref_mode == "center":
        ref = (mon["left"] + mon["width"] // 2, mon["top"] + mon["height"] // 2)
    else:
        ref = mouse.get_cursor_pos()
    if cap.get("zone", "screen") == "screen":
        left, top, w, h = mon["left"], mon["top"], mon["width"], mon["height"]
        imgsz = (round32(h), round32(w))
    else:
        fov = prof.fov()
        w, h = min(fov, mon["width"]), min(fov, mon["height"])
        left = min(max(ref[0] - w // 2, mon["left"]), mon["left"] + mon["width"] - w)
        top = min(max(ref[1] - h // 2, mon["top"]), mon["top"] + mon["height"] - h)
        imgsz = (round32(h), round32(w))
    img = capture.grab(left, top, w, h)
    dets = det.predict(img, conf=float(aim["conf"]), imgsz=imgsz)
    local_ref = (ref[0] - left, ref[1] - top)
    local_lock = (lock[0] - left, lock[1] - top) if lock else None
    ti, pi, offset = prof.target_info()
    hit = pick_target(dets, ti, pi, offset, local_ref, local_lock) if ti is not None else None
    return {
        "img": img,
        "dets": dets,
        "hit": hit,
        "ref": ref,
        "local_ref": local_ref,
        "origin": (left, top),
        "black": bool(int(img[::16, ::16].max()) < 12),
    }


class TriggerRuntime:
    def __init__(self, models):
        self.models = models
        self.profile = None
        self.armed = False
        self.preview_enabled = False
        self.preview = None
        self.stats = {"fps": 0.0, "status": "stopped", "dets": 0, "warning": "", "mode": "", "last_key": 0.0}
        self._held = False
        self._toggled = False
        self._once_until = 0.0
        self._rem = [0.0, 0.0]
        self._lock = None
        self._aim = None
        self._vel = (0.0, 0.0)
        self._lost_since = 0.0
        self._env_warn = ""
        self._black_warn = ""
        self._seq = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        if not self._thread.is_alive():
            self._thread.start()

    def shutdown(self):
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _reset_motion(self):
        self._held = False
        self._toggled = False
        self._once_until = 0.0
        self._rem = [0.0, 0.0]
        self._lock = None
        self._aim = None
        self._vel = (0.0, 0.0)
        self._lost_since = 0.0

    def set_armed(self, on):
        on = bool(on)
        self.armed = on
        if not on:
            self._reset_motion()
            self._env_warn = ""
            self._sync_warning()

    def set_profile(self, profile):
        self.profile = profile
        self._reset_motion()
        self.preview = None
        self._env_warn = ""
        self._black_warn = ""
        self._sync_warning()

    def _sync_warning(self):
        parts = [w for w in (self._env_warn, self._black_warn) if w]
        self.stats["warning"] = " · ".join(parts)

    def on_press(self):
        self.stats["last_key"] = time.time()
        if not self.armed or not self.profile:
            return
        mode = self.profile.data["trigger"]["mode"]
        if mode == "hold":
            self._held = True
        elif mode == "toggle":
            self._toggled = not self._toggled
        elif mode == "once":
            self._once_until = time.perf_counter() + 0.6

    def on_release(self):
        self._held = False

    def following(self):
        if not self.armed or not self.profile:
            return False
        mode = self.profile.data["trigger"]["mode"]
        if mode == "always":
            return True
        if mode == "hold":
            return self._held
        if mode == "toggle":
            return self._toggled
        return time.perf_counter() < self._once_until

    def _check_environment(self):
        title, elevated = mouse.foreground_info()
        if elevated and not mouse.is_admin():
            win_name = (title or "the active window").lower()
            return (f"'{win_name}' is running as administrator: windows blocks "
                    "hotkeys and mouse input. restart guadalajara as administrator.")
        return ""

    def _loop(self):
        last_preview = last_env = 0.0
        try:
            while not self._stop.is_set():
                prof = self.profile
                following = self.following()
                now = time.perf_counter()
                if self.armed and now - last_env > 1.0:
                    self._env_warn = self._check_environment()
                    self._sync_warning()
                    last_env = now
                if not following:
                    self._lock = self._aim = None
                    self._vel = (0.0, 0.0)
                    self._lost_since = 0.0
                if prof is None or not (following or self.preview_enabled):
                    self.stats["status"] = "waiting for hotkey" if self.armed else "stopped"
                    self.stats["fps"] = 0.0
                    self._rem = [0.0, 0.0]
                    if not self.preview_enabled:
                        self._black_warn = ""
                        self._sync_warning()
                    time.sleep(0.01)
                    continue
                try:
                    det = self.models.get(prof)
                except Exception as e:
                    self.stats["status"] = f"model error: {str(e).lower()}"
                    time.sleep(0.5)
                    continue
                if det is None:
                    self.stats["status"] = "no trained model for this profile"
                    time.sleep(0.2)
                    continue
                t0 = time.perf_counter()
                ref_mode, method = resolve_mode(prof)
                self.stats["mode"] = ("game · center + relative mouse" if method == "relative"
                                      else "desktop · absolute cursor")
                try:
                    r = analyse(prof, det, ref_mode, self._lock if following else None)
                except Exception as e:
                    self.stats["status"] = f"capture error: {str(e).lower()}"
                    time.sleep(0.2)
                    continue
                self._black_warn = (
                    "black capture: the game is likely in exclusive fullscreen. "
                    "switch it to borderless windowed mode."
                ) if r["black"] else ""
                self._sync_warning()
                hit = r["hit"]
                if following and hit:
                    hx, hy = hit[0][0] + r["origin"][0], hit[0][1] + r["origin"][1]
                    if self._aim is None or self._lock is None:
                        self._aim = (hx, hy)
                    else:
                        self._aim = (self._aim[0] + (hx - self._aim[0]) * 0.2,
                                     self._aim[1] + (hy - self._aim[1]) * 0.2)
                    mx, my = self._step(self._aim[0] - r["ref"][0], self._aim[1] - r["ref"][1], prof, r["ref"], method)
                    if method == "relative":
                        self._lock, self._aim = (hx - mx, hy - my), (self._aim[0] - mx, self._aim[1] - my)
                    else:
                        self._lock = (hx, hy)
                    self._lost_since = 0.0
                elif following and self._lock is not None:
                    self._lost_since = self._lost_since or time.perf_counter()
                    if time.perf_counter() - self._lost_since > 0.4:
                        self._lock = self._aim = None
                        self._vel = (0.0, 0.0)
                now = time.perf_counter()
                if self.preview_enabled and now - last_preview > 0.066:
                    self._seq += 1
                    self.preview = (self._seq, draw_preview(r["img"], r["dets"], det.names, hit, r["local_ref"]))
                    last_preview = now
                dt = now - t0
                fps_now = 1.0 / max(dt, 1e-4)
                self.stats["fps"] = fps_now if self.stats["fps"] == 0.0 else 0.9 * self.stats["fps"] + 0.1 * fps_now
                self.stats["dets"] = len(r["dets"])
                self.stats["status"] = ("tracking target center" if hit else "target not found") if following else "preview"
                if not following:
                    time.sleep(0.02)
        finally:
            capture.close_thread()

    def _step(self, dx, dy, prof, ref, method):
        aim = prof.data["aim"]
        dist = math.hypot(dx, dy)
        if dist <= float(aim["deadzone"]):
            if prof.data["trigger"]["mode"] == "once":
                self._once_until = 0.0
            self._vel = (0.0, 0.0)
            self._rem = [0.0, 0.0]
            return 0.0, 0.0
        k = min(max(float(aim["smooth"]), 0.01), 1.0)
        mx, my = dx * k, dy * k
        step, ms = math.hypot(mx, my), float(aim["max_step"])
        if step > ms and step > 0:
            mx, my = mx * ms / step, my * ms / step
        vx, vy = self._vel
        if math.hypot(mx, my) > math.hypot(vx, vy):
            mx, my = vx + (mx - vx) * 0.2, vy + (my - vy) * 0.2
        self._vel = (mx, my)
        if method == "absolute":
            ix, iy = round(mx), round(my)
            if ix == 0 and iy == 0:
                ix = (1 if dx > 0 else -1) if abs(dx) >= 1 else 0
                iy = (1 if dy > 0 else -1) if abs(dy) >= 1 else 0
            if ix or iy:
                mouse.set_cursor_pos(ref[0] + ix, ref[1] + iy)
            return float(ix), float(iy)
        s = float(aim["sensitivity"])
        if s <= 0:
            return 0.0, 0.0
        self._rem[0] += mx * s
        self._rem[1] += my * s
        ix, iy = int(self._rem[0]), int(self._rem[1])
        self._rem[0] -= ix
        self._rem[1] -= iy
        if ix or iy:
            mouse.move_relative(ix, iy)
        return ix / s, iy / s
