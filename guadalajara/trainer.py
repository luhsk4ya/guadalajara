import json
import random
import shutil
import time
import traceback
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .detector import Detector
from .paths import FROZEN
from .profile import imread, imwrite, read_labels, results_meta, write_labels


def _windows(w, h, tile, boxes, rng):
    if w <= tile and h <= tile:
        return [(0, 0)]
    tw, th = min(tile, w), min(tile, h)
    stride = int(tile * 0.75)

    def axis(size, t):
        if size <= t:
            return [0]
        pos = list(range(0, size - t, stride))
        return pos + [size - t]

    out = [(x, y) for y in axis(h, th) for x in axis(w, tw)]
    for _, x0, y0, x1, y1 in boxes:
        cx = (x0 + x1) / 2 + rng.uniform(-tile / 4, tile / 4)
        cy = (y0 + y1) / 2 + rng.uniform(-tile / 4, tile / 4)
        out.append((int(min(max(cx - tw / 2, 0), w - tw)), int(min(max(cy - th / 2, 0), h - th))))
    return out


def build_dataset(profile, tile):
    ds = profile.dir / "dataset"
    shutil.rmtree(ds, ignore_errors=True)
    (ds / "images").mkdir(parents=True)
    (ds / "labels").mkdir()
    sources = [img for img in profile.images() if profile.label_path(img).exists()]
    if not sources:
        raise RuntimeError("no annotated (validated) images in this profile")
    rng = random.Random(0)
    rng.shuffle(sources)
    n_val = max(1, len(sources) // 7) if len(sources) >= 5 else 0
    val_src = set(sources[:n_val])
    train, val = [], []
    for src in sources:
        img = imread(src)
        if img is None:
            continue
        h, w = img.shape[:2]
        boxes = [(c, (cx - bw / 2) * w, (cy - bh / 2) * h, (cx + bw / 2) * w, (cy + bh / 2) * h)
                 for c, cx, cy, bw, bh in read_labels(profile.label_path(src))]
        for i, (x0, y0) in enumerate(_windows(w, h, tile, boxes, rng)):
            x1, y1 = min(x0 + tile, w), min(y0 + tile, h)
            cw, ch = x1 - x0, y1 - y0
            lines = []
            for c, bx0, by0, bx1, by1 in boxes:
                ix0, iy0, ix1, iy1 = max(bx0, x0), max(by0, y0), min(bx1, x1), min(by1, y1)
                if ix1 <= ix0 or iy1 <= iy0:
                    continue
                if (ix1 - ix0) * (iy1 - iy0) < 0.4 * (bx1 - bx0) * (by1 - by0):
                    continue
                lines.append((c, ((ix0 + ix1) / 2 - x0) / cw, ((iy0 + iy1) / 2 - y0) / ch,
                              (ix1 - ix0) / cw, (iy1 - iy0) / ch))
            out = ds / "images" / f"{src.stem}_{i}.png"
            imwrite(out, img[y0:y1, x0:x1])
            write_labels(ds / "labels" / f"{src.stem}_{i}.txt", lines)
            (val if src in val_src else train).append(str(out))
    if not train and not val:
        raise RuntimeError("no readable images in this profile")
    if not val:
        val = list(train)
    (ds / "train.txt").write_text("\n".join(train), encoding="utf-8")
    (ds / "val.txt").write_text("\n".join(val), encoding="utf-8")
    names = "\n".join(f"  {i}: {json.dumps(n, ensure_ascii=False)}" for i, n in enumerate(profile.class_names()))
    yaml = ds / "data.yaml"
    yaml.write_text(f"path: {json.dumps(str(ds))}\ntrain: train.txt\nval: val.txt\nnames:\n{names}\n", encoding="utf-8")
    return yaml, len(train), len(val), len(sources)


class TrainWorker(QThread):
    progress = Signal(int, int)
    log = Signal(str)
    done = Signal(bool, str)

    def __init__(self, profile, name, replace=False):
        super().__init__()
        self.profile = profile
        self.name = name
        self.replace = replace
        self._stop = False
        self._save = True

    def stop(self, save=True):
        self._stop = True
        self._save = save

    def run(self):
        try:
            import torch
            from ultralytics import YOLO

            p, cfg = self.profile, self.profile.data["train"]
            if not p.data["classes"]:
                raise RuntimeError("add at least one class in the profile tab")
            tile = p.fov()
            self.log.emit(f"preparing dataset ({tile}px tiles at native scale)...")
            yaml, n_tr, n_val, n_src = build_dataset(p, tile)
            self.log.emit(f"{n_src} source images → {n_tr} train / {n_val} val tiles")

            weights = cfg["base"]
            current = p.active_model()
            if (cfg.get("finetune") and current and current["meta"].get("map50", 0) >= 0.3
                    and current["meta"].get("classes") == p.class_names()):
                try:
                    raw_names = YOLO(str(current["path"])).names
                    cur_names = [raw_names[k] for k in sorted(raw_names)] if isinstance(raw_names, dict) else list(raw_names)
                    if cur_names == p.class_names():
                        weights = str(current["path"])
                except Exception:
                    pass
            self.log.emit(f"starting from: {Path(weights).name.lower()}")
            model = YOLO(weights)
            t0 = time.time()

            def on_epoch(tr):
                if tr.epoch + 1 > tr.epochs:
                    return
                done = tr.epoch + 1
                self.progress.emit(done, tr.epochs)
                m = tr.metrics or {}
                eta = (time.time() - t0) / done * (tr.epochs - done)
                self.log.emit(f"epoch {done}/{tr.epochs}  map50={m.get('metrics/mAP50(B)', 0):.3f}  "
                              f"map50-95={m.get('metrics/mAP50-95(B)', 0):.3f}  · eta ~{eta / 60:.0f} min")
                if self._stop:
                    tr.stop = True

            model.add_callback("on_fit_epoch_end", on_epoch)
            epochs = int(cfg["epochs"])
            workers = 0 if FROZEN else int(cfg["workers"])
            if FROZEN and int(cfg["workers"]) != 0:
                self.log.emit("executable mode: workers forced to 0")
            run_name = f"train-{self.name}"
            model.train(
                data=str(yaml),
                epochs=epochs,
                imgsz=tile,
                batch=int(cfg["batch"]),
                workers=workers,
                device=0 if torch.cuda.is_available() else "cpu",
                project=str(p.dir / "runs"),
                name=run_name,
                exist_ok=True,
                plots=False,
                verbose=False,
                patience=max(20, epochs // 3),
            )
            save_dir = Path(model.trainer.save_dir)
            if not self._save:
                self.done.emit(False, "training canceled, no model saved")
                return
            wdir = save_dir / "weights"
            best = wdir / "best.pt" if (wdir / "best.pt").exists() else wdir / "last.pt"
            if not best.exists():
                self.done.emit(False, "no weights saved (stopped too early)")
                return
            meta = results_meta(save_dir / "results.csv")
            meta.update(date=time.strftime("%Y-%m-%d %H:%M"), epochs_planned=epochs, stopped=self._stop,
                        images=n_src, boxes=sum(p.counts()["per_class"]), classes=p.class_names(),
                        fov=tile, base=Path(weights).name)
            name = p.add_model(best, self.name, meta, replace=self.replace)
            off = p.compute_offsets()
            if off:
                self.log.emit("learned relative offsets: " +
                              ", ".join(f"{k.lower()}=({v[0]:.2f}, {v[1]:.2f})" for k, v in off.items()))
            self.done.emit(True, f"model '{name.lower()}' saved and activated — quality (map50) "
                                 f"{meta.get('map50', 0):.0%} after {meta.get('epochs', 0)} epochs")
        except Exception as e:
            self.log.emit(traceback.format_exc().lower())
            self.done.emit(False, str(e).lower())


class AutoLabelWorker(QThread):
    progress = Signal(int, int)
    error = Signal(str)
    done = Signal(int)

    def __init__(self, profile, models, images=None, overwrite_pending=False):
        super().__init__()
        self.profile, self.models = profile, models
        self.images = images
        self.overwrite = overwrite_pending
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        n = 0
        try:
            p = self.profile
            det = self.models.get(p)
            if det:
                want = ("todo", "pending") if self.overwrite else ("todo",)
                todo = self.images if self.images is not None else [
                    i for i, st in p.statuses().items() if st in want]
                for k, (img_path, img) in enumerate(_read_ahead(todo)):
                    if self._stop:
                        break
                    autolabel_image(p, det, img_path, img)
                    n += 1
                    self.progress.emit(k + 1, len(todo))
        except Exception as e:
            self.error.emit(str(e).lower())
        finally:
            self.done.emit(n)


class AutoValidateWorker(QThread):
    progress = Signal(int, int)
    error = Signal(str)
    done = Signal(int, int, bool)

    def __init__(self, profile, models, review_incomplete=False):
        super().__init__()
        self.profile, self.models = profile, models
        self.review_incomplete = review_incomplete
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        validated = review = 0
        try:
            p = self.profile
            det = self.models.get(p)
            if det is None:
                return
            todo = [i for i, st in p.statuses().items() if st != "done"]
            n_cls = len(p.data["classes"])
            conf = float(p.data["train"]["auto_conf"])
            added = set()
            for k, (img_path, img) in enumerate(_read_ahead(todo)):
                if self._stop:
                    break
                if img is not None and not p.label_path(img_path).exists():
                    h, w = img.shape[:2]
                    boxes = [(c, (x0 + x1) / 2 / w, (y0 + y1) / 2 / h, (x1 - x0) / w, (y1 - y0) / h)
                             for c, _, x0, y0, x1, y1 in det.predict(img, conf=conf) if c < n_cls]
                    complete = len({b[0] for b in boxes}) == n_cls
                    if boxes and (complete or not self.review_incomplete):
                        write_labels(p.label_path(img_path), boxes)
                        p.pending_path(img_path).unlink(missing_ok=True)
                        added.add(Path(img_path).stem)
                        validated += 1
                    else:
                        write_labels(p.pending_path(img_path), boxes)
                        review += 1
                self.progress.emit(k + 1, len(todo))
                if len(added) >= 50:
                    p.update_auto_validated(add=added)
                    added.clear()
            if added:
                p.update_auto_validated(add=added)
        except Exception as e:
            self.error.emit(str(e).lower())
        finally:
            self.done.emit(validated, review, self._stop)


def _read_ahead(paths, ahead=4):
    with ThreadPoolExecutor(2) as pool:
        it = iter(paths)
        queue = deque()
        for path in it:
            queue.append((path, pool.submit(imread, path)))
            if len(queue) >= ahead:
                break
        while queue:
            path, fut = queue.popleft()
            nxt = next(it, None)
            if nxt is not None:
                queue.append((nxt, pool.submit(imread, nxt)))
            try:
                img = fut.result()
            except Exception:
                img = None
            yield path, img


def autolabel_image(profile, det: Detector, img_path, img=None):
    img = imread(img_path) if img is None else img
    if img is None:
        return
    h, w = img.shape[:2]
    dets = det.predict(img, conf=float(profile.data["train"]["auto_conf"]))
    n_cls = len(profile.data["classes"])
    boxes = [(c, (x0 + x1) / 2 / w, (y0 + y1) / 2 / h, (x1 - x0) / w, (y1 - y0) / h)
             for c, _, x0, y0, x1, y1 in dets if c < n_cls]
    write_labels(profile.pending_path(img_path), boxes)
