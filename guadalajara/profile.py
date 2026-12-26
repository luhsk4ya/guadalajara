import copy
import json
import os
import shutil
import threading
import time
from pathlib import Path

import cv2
import numpy as np

from .paths import APP_DIR, PROFILES_DIR

ROOT = APP_DIR
IMG_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv", ".m4v"}

SCHEMA = 2
DEFAULTS = {
    "schema": SCHEMA,
    "classes": [],
    "target": None,
    "offsets": {},
    "active_model": None,
    "trigger": {
        "hotkey": "mouse:x2",
        "mode": "always",
        "arm_hotkey": "key:f8",
        "screenshot_hotkey": "key:f9",
        "screenshot_enabled": True,
        "screenshot_autolabel": True,
    },
    "capture": {"zone": "screen", "fov": 640, "reference": "auto", "monitor": 1},
    "aim": {
        "method": "auto",
        "smooth": 0.35,
        "max_step": 80,
        "sensitivity": 1.0,
        "conf": 0.35,
        "deadzone": 2,
    },
    "deframer": {"keep": 300, "similar": 0.0, "last_video": ""},
    "look": {"cover": "auto", "hue": None, "focus_x": 0.5, "focus_y": 0.35, "dim": 0.27},
    "train": {
        "base": "yolo11n.pt",
        "epochs": 100,
        "batch": 16,
        "workers": 2,
        "finetune": True,
        "auto_min": 20,
        "auto_conf": 0.35,
    },
}
FORBIDDEN = '\\/:*?"<>|'


def _atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def clean_name(name):
    name = (name or "").strip()
    if not name or any(ch in name for ch in FORBIDDEN) or name.startswith(".") or name.endswith("."):
        raise ValueError(f"invalid name (empty, leading/trailing dot, or contains one of {FORBIDDEN})")
    return name


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def read_labels(path):
    boxes = []
    if path.exists():
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return boxes
        for line in text.splitlines():
            p = line.split()
            if len(p) >= 5:
                try:
                    boxes.append((int(p[0]), *map(float, p[1:5])))
                except ValueError:
                    continue
    return boxes


def write_labels(path, boxes):
    _atomic_write(
        path,
        "".join(f"{c} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}\n" for c, cx, cy, w, h in boxes),
    )


def imread(path):
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
        if data.size == 0:
            return None
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except Exception:
        return None


def imwrite(path, img, quality=95, png_compression=1):
    path = Path(path)
    ext = path.suffix.lower() or ".png"
    if ext in (".jpg", ".jpeg"):
        params = [cv2.IMWRITE_JPEG_QUALITY, quality]
    elif ext == ".png":
        params = [cv2.IMWRITE_PNG_COMPRESSION, png_compression]
    else:
        params = []
    ok, buf = cv2.imencode(ext, img, params)
    if ok:
        path.parent.mkdir(parents=True, exist_ok=True)
        buf.tofile(str(path))
    return bool(ok)


def _scan_txt(directory):
    try:
        with os.scandir(directory) as it:
            out = {}
            for e in it:
                if e.name.endswith(".txt"):
                    st = e.stat()
                    out[e.name[:-4]] = (st.st_size, st.st_mtime_ns)
            return out
    except FileNotFoundError:
        return {}


def _unique(path):
    if not path.exists():
        return path
    i = 1
    while True:
        p = path.with_name(f"{path.stem}_{i}{path.suffix}")
        if not p.exists():
            return p
        i += 1


def results_meta(csv_path):
    meta = {}
    if not Path(csv_path).exists():
        return meta
    lines = [l.split(",") for l in Path(csv_path).read_text(encoding="utf-8").splitlines() if l.strip()]
    if len(lines) < 2:
        return meta
    head = [h.strip() for h in lines[0]]
    rows = lines[1:]

    def col(name):
        i = head.index(name) if name in head else None
        out = []
        if i is not None:
            for r in rows:
                if i < len(r) and r[i].strip():
                    try:
                        out.append(float(r[i]))
                    except ValueError:
                        pass
        return out

    m50, m5095 = col("metrics/mAP50(B)"), col("metrics/mAP50-95(B)")
    meta["epochs"] = len(rows)
    if m50:
        meta["map50"] = round(max(m50), 4)
    if m5095:
        meta["map50_95"] = round(max(m5095), 4)
    return meta


_LOADED = {}


class Profile:
    def __init__(self, directory):
        self.dir = Path(directory)
        self._cls_cache = {}
        self._auto_lock = threading.Lock()
        f = self.dir / "profile.json"
        raw = {}
        if f.exists():
            try:
                loaded = json.loads(f.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    raw = loaded
            except (json.JSONDecodeError, OSError):
                raw = {}
        self.data = _merge(DEFAULTS, raw)
        if raw and raw.get("schema", 1) < SCHEMA:
            self._migrate_v1()

    def _migrate_v1(self):
        self.data["capture"].update(zone="screen", reference="auto")
        self.data["aim"]["method"] = "auto"
        old = self.dir / "model.pt"
        if old.exists():
            self.models_dir.mkdir(exist_ok=True)
            meta = results_meta(self.dir / "runs" / "train" / "results.csv")
            meta.update(date=time.strftime("%Y-%m-%d %H:%M", time.localtime(old.stat().st_mtime)),
                        classes=self.class_names(), fov=self.fov())
            shutil.move(str(old), self.models_dir / "model-1.pt")
            _atomic_write(self.models_dir / "model-1.json", json.dumps(meta, indent=2, ensure_ascii=False))
            self.data["active_model"] = "model-1"
        self.data["schema"] = SCHEMA
        self.save()

    @staticmethod
    def list_all():
        PROFILES_DIR.mkdir(exist_ok=True)
        return sorted(p.name for p in PROFILES_DIR.iterdir() if p.is_dir() and (p / "profile.json").exists())

    @classmethod
    def create(cls, name):
        name = clean_name(name)
        d = PROFILES_DIR / name
        if d.exists():
            raise ValueError(f"profile '{name.lower()}' already exists")
        d.mkdir(parents=True)
        p = cls(d)
        p.save()
        _LOADED[name] = p
        return p

    @classmethod
    def load(cls, name):
        p = _LOADED.get(name)
        if p is None or not p.dir.exists():
            p = _LOADED[name] = cls(PROFILES_DIR / name)
        return p

    def save(self):
        _atomic_write(self.dir / "profile.json", json.dumps(self.data, indent=2, ensure_ascii=False))

    def is_stale(self):
        return _LOADED.get(self.name) is not self or not self.dir.exists()

    def duplicate(self, name):
        name = clean_name(name)
        d = PROFILES_DIR / name
        if d.exists():
            raise ValueError(f"profile '{name.lower()}' already exists")
        shutil.copytree(self.dir, d, ignore=shutil.ignore_patterns("runs", "dataset", "staging"))
        return Profile.load(name)

    def rename(self, name):
        name = clean_name(name)
        d = PROFILES_DIR / name
        if d.exists():
            raise ValueError(f"profile '{name.lower()}' already exists")
        old_name = self.name
        self.dir.rename(d)
        _LOADED.pop(old_name, None)
        self.dir = d
        _LOADED[name] = self

    def delete(self):
        _LOADED.pop(self.name, None)
        shutil.rmtree(self.dir, ignore_errors=True)

    @property
    def name(self):
        return self.dir.name

    @property
    def images_dir(self):
        return self.dir / "images"

    @property
    def cover_file(self):
        if self.dir.exists():
            for f in sorted(self.dir.glob("cover.*")):
                if f.suffix.lower() in IMG_EXT:
                    return f
        return None

    def set_cover_file(self, src):
        src = Path(src)
        dst = self.dir / f"cover{src.suffix.lower()}"
        if src.resolve() == dst.resolve():
            return dst
        for f in self.dir.glob("cover.*"):
            if f.resolve() != src.resolve():
                f.unlink(missing_ok=True)
        shutil.copy(src, dst)
        return dst

    def remove_cover_file(self):
        for f in self.dir.glob("cover.*"):
            f.unlink(missing_ok=True)

    @property
    def labels_dir(self):
        return self.dir / "labels"

    @property
    def pending_dir(self):
        return self.dir / "pending"

    @property
    def staging_dir(self):
        return self.dir / "staging"

    @property
    def models_dir(self):
        return self.dir / "models"

    def list_models(self):
        if not self.models_dir.exists():
            return []
        out = []
        for pt in self.models_dir.glob("*.pt"):
            mf = pt.with_suffix(".json")
            meta = {}
            if mf.exists():
                try:
                    loaded = json.loads(mf.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        meta = loaded
                except (json.JSONDecodeError, OSError):
                    meta = {}
            out.append({"name": pt.stem, "path": pt, "meta": meta})
        return sorted(out, key=lambda m: m["meta"].get("date", ""), reverse=True)

    @property
    def model_path(self):
        name = self.data.get("active_model")
        if name and (self.models_dir / f"{name}.pt").exists():
            return self.models_dir / f"{name}.pt"
        models = self.list_models()
        return models[0]["path"] if models else None

    def active_model(self):
        p = self.model_path
        return next((m for m in self.list_models() if m["path"] == p), None) if p else None

    def set_active_model(self, name):
        self.data["active_model"] = name
        self.save()

    def next_model_name(self):
        i = len(self.list_models()) + 1
        while (self.models_dir / f"model-{i}.pt").exists():
            i += 1
        return f"model-{i}"

    def add_model(self, src, name, meta, replace=False):
        name = clean_name(name)
        self.models_dir.mkdir(exist_ok=True)
        dst = self.models_dir / f"{name}.pt"
        if dst.exists() and not replace:
            raise ValueError(f"model '{name.lower()}' already exists")
        tmp = dst.with_name(f".{dst.name}.tmp")
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
        _atomic_write(self.models_dir / f"{name}.json", json.dumps(meta, indent=2, ensure_ascii=False))
        self.set_active_model(name)
        return name

    def rename_model(self, old, new):
        new = clean_name(new)
        if new == old:
            return
        if (self.models_dir / f"{new}.pt").exists():
            raise ValueError(f"model '{new.lower()}' already exists")
        for ext in (".pt", ".json"):
            src = self.models_dir / f"{old}{ext}"
            if src.exists():
                src.rename(self.models_dir / f"{new}{ext}")
        if self.data.get("active_model") == old:
            self.set_active_model(new)

    def delete_model(self, name):
        for ext in (".pt", ".json"):
            (self.models_dir / f"{name}{ext}").unlink(missing_ok=True)
        if self.data.get("active_model") == name:
            rest = self.list_models()
            self.set_active_model(rest[0]["name"] if rest else None)

    def fov(self):
        return max(160, int(self.data["capture"]["fov"]) // 32 * 32)

    def class_names(self):
        return [c["name"] for c in self.data["classes"]]

    def class_index(self, name):
        names = self.class_names()
        return names.index(name) if name in names else None

    def add_class(self, name, parent=None):
        name = (name or "").strip()
        if not name or name in self.class_names():
            raise ValueError("class name is empty or already used")
        self.data["classes"].append({"name": name, "parent": parent})
        if self.data["target"] is None:
            self.data["target"] = name
        self.save()

    def rename_class(self, old, new):
        new = (new or "").strip()
        if new == old:
            return
        if not new or new in self.class_names():
            raise ValueError("class name is empty or already used")
        for c in self.data["classes"]:
            if c["name"] == old:
                c["name"] = new
            if c["parent"] == old:
                c["parent"] = new
        if self.data["target"] == old:
            self.data["target"] = new
        if old in self.data["offsets"]:
            self.data["offsets"][new] = self.data["offsets"].pop(old)
        self.save()

    def set_parent(self, name, parent):
        for c in self.data["classes"]:
            if c["name"] == name:
                c["parent"] = parent or None
        self.save()

    def remove_class(self, idx):
        name = self.data["classes"][idx]["name"]
        del self.data["classes"][idx]
        for c in self.data["classes"]:
            if c["parent"] == name:
                c["parent"] = None
        if self.data["target"] == name:
            self.data["target"] = self.class_names()[0] if self.data["classes"] else None
        self.data["offsets"].pop(name, None)
        for folder in (self.labels_dir, self.pending_dir):
            if not folder.exists():
                continue
            for f in folder.glob("*.txt"):
                boxes = [(c - (c > idx), *b) for c, *b in read_labels(f) if c != idx]
                write_labels(f, boxes)
        self._cls_cache.clear()
        self.save()

    def target_info(self):
        t = self.data["target"]
        ti = self.class_index(t) if t else None
        if ti is None:
            return None, None, None
        parent = self.data["classes"][ti]["parent"]
        pi = self.class_index(parent) if parent else None
        return ti, pi, self.data["offsets"].get(t)

    def images(self):
        try:
            with os.scandir(self.images_dir) as it:
                return sorted(Path(e.path) for e in it if os.path.splitext(e.name)[1].lower() in IMG_EXT)
        except FileNotFoundError:
            return []

    def label_index(self):
        return _scan_txt(self.labels_dir), _scan_txt(self.pending_dir)

    def statuses(self, imgs=None):
        labels, pending = self.label_index()
        return {p: "done" if p.stem in labels else "pending" if p.stem in pending else "todo"
                for p in (self.images() if imgs is None else imgs)}

    def empty_pending(self):
        return {s for s, (size, _m) in _scan_txt(self.pending_dir).items() if size == 0}

    @property
    def auto_validated_file(self):
        return self.dir / "auto_validated.txt"

    def auto_validated(self):
        with self._auto_lock:
            f = self.auto_validated_file
            return set(f.read_text(encoding="utf-8").split()) if f.exists() else set()

    def set_auto_validated(self, stems):
        with self._auto_lock:
            if stems:
                _atomic_write(self.auto_validated_file, "\n".join(sorted(stems)) + "\n")
            else:
                self.auto_validated_file.unlink(missing_ok=True)

    def update_auto_validated(self, add=(), remove=()):
        with self._auto_lock:
            f = self.auto_validated_file
            cur = set(f.read_text(encoding="utf-8").split()) if f.exists() else set()
            cur.update(add)
            cur.difference_update(remove)
            if cur:
                _atomic_write(f, "\n".join(sorted(cur)) + "\n")
            else:
                f.unlink(missing_ok=True)
            return cur

    def label_path(self, img):
        return self.labels_dir / (Path(img).stem + ".txt")

    def pending_path(self, img):
        return self.pending_dir / (Path(img).stem + ".txt")

    def status(self, img):
        if self.label_path(img).exists():
            return "done"
        if self.pending_path(img).exists():
            return "pending"
        return "todo"

    def add_image_file(self, src):
        self.images_dir.mkdir(parents=True, exist_ok=True)
        src = Path(src)
        dst = _unique(self.images_dir / src.name)
        shutil.copy2(src, dst)
        return dst

    def move_image_file(self, src):
        self.images_dir.mkdir(parents=True, exist_ok=True)
        src = Path(src)
        dst = _unique(self.images_dir / src.name)
        shutil.move(str(src), dst)
        return dst

    def add_image_array(self, img, prefix="cap"):
        self.images_dir.mkdir(parents=True, exist_ok=True)
        dst = _unique(self.images_dir / f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}.png")
        imwrite(dst, img)
        return dst

    def delete_image(self, img):
        for p in (Path(img), self.label_path(img), self.pending_path(img)):
            p.unlink(missing_ok=True)
        self._cls_cache.pop(Path(img).stem, None)

    def counts(self):
        imgs = self.images()
        labels, pending = self.label_index()
        if len(self._cls_cache) > len(labels):
            self._cls_cache = {k: v for k, v in self._cls_cache.items() if k in labels}
        per_class = [0] * len(self.data["classes"])
        done = pend = 0
        for img in imgs:
            s = img.stem
            if s in labels:
                done += 1
                hit = self._cls_cache.get(s)
                if hit is None or hit[0] != labels[s]:
                    hit = self._cls_cache[s] = (labels[s], [b[0] for b in read_labels(self.labels_dir / f"{s}.txt")])
                for c in hit[1]:
                    if 0 <= c < len(per_class):
                        per_class[c] += 1
            elif s in pending:
                pend += 1
        return {
            "images": len(imgs),
            "done": done,
            "pending": pend,
            "todo": len(imgs) - done - pend,
            "per_class": per_class,
        }

    def compute_offsets(self):
        names = self.class_names()
        offsets = {}
        for ci, c in enumerate(self.data["classes"]):
            pi = self.class_index(c["parent"]) if c["parent"] else None
            if pi is None:
                continue
            rel = []
            for img in self.images():
                boxes = read_labels(self.label_path(img))
                parents = [b for b in boxes if b[0] == pi]
                for _, cx, cy, _, _ in (b for b in boxes if b[0] == ci):
                    best = None
                    for _, px, py, pw, ph in parents:
                        x0, y0 = px - pw / 2, py - ph / 2
                        mx, my = pw * 0.25, ph * 0.25
                        inside = x0 - mx <= cx <= x0 + pw + mx and y0 - my <= cy <= y0 + ph + my
                        if inside and (best is None or pw * ph < best[2] * best[3]):
                            best = (x0, y0, pw, ph)
                    if best:
                        rel.append(((cx - best[0]) / best[2], (cy - best[1]) / best[3]))
            if rel:
                offsets[names[ci]] = [sum(r[0] for r in rel) / len(rel), sum(r[1] for r in rel) / len(rel)]
        self.data["offsets"] = offsets
        self.save()
        return offsets
