from pathlib import Path

import numpy as np
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QSplitter,
                               QVBoxLayout, QWidget)

from .. import capture
from ..profile import IMG_EXT, imread, read_labels, write_labels
from ..trainer import AutoValidateWorker
from .canvas import Canvas, class_color
from .imgload import ImageCache
from .theme import ACCENT, ask_text, set_role, set_variant, show_info, show_warn

STATUS_ICON = {"done": "✓", "pending": "◐", "todo": "○", "empty": "◌", "auto": "✓"}
STATUS_COLOR = {"done": "#f2f2f2", "pending": ACCENT[1], "todo": "#707070", "empty": "#facc15", "auto": "#8fb4ff"}
FILTERS = [("all", None), ("to annotate", "todo"), ("to review (auto)", "pending"),
           ("empty to confirm (auto)", "empty"), ("validated", "done"), ("auto-validated", "auto")]
EMPTY_FILTER = [k for _, k in FILTERS].index("empty")
PREFETCH = 3


def _swatch(color):
    pm = QPixmap(28, 28)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawEllipse(QRectF(2, 2, 10, 10))
    p.end()
    return QIcon(pm)


def _debounce(parent, ms, fn):
    t = QTimer(parent)
    t.setSingleShot(True)
    t.setInterval(ms)
    t.timeout.connect(fn)
    return t


class AnnotatorPage(QWidget):
    images_changed = Signal()
    classes_changed = Signal()

    def __init__(self, models):
        super().__init__()
        self.models = models
        self.profile = None
        self.cur = None
        self.dirty = False
        self._orphans = []
        self.history = []
        self.qstep = 0
        self.st = {}
        self.items = {}
        self.empty = set()
        self.auto = set()
        self.cache = ImageCache()
        self.worker = None
        self._worker_profile = None
        self._stats_timer = _debounce(self, 250, self._update_stats)
        self._changed_timer = _debounce(self, 600, self.images_changed.emit)

        self.filter = QComboBox()
        for label, _ in FILTERS:
            self.filter.addItem(label)
        self.filter.currentIndexChanged.connect(self._filter_changed)
        self.list = QListWidget()
        self.list.setUniformItemSizes(True)
        self.list.currentItemChanged.connect(self._on_select)
        b_files = QPushButton("load images…")
        b_files.clicked.connect(self.import_files)
        b_folder = QPushButton("load folder…")
        b_folder.clicked.connect(self.import_folder)
        b_cap = QPushButton("screen capture")
        b_cap.setToolTip("hides the window and captures the profile monitor")
        b_cap.clicked.connect(self.screen_capture)
        b_del = QPushButton("delete image")
        b_del.clicked.connect(self.delete_image)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.addWidget(self.filter)
        left.addWidget(self.list, 1)
        for b in (b_files, b_folder, b_cap, b_del):
            left.addWidget(b)
        lw = QWidget()
        lw.setLayout(left)

        self.canvas = Canvas()
        self.canvas.changed.connect(self._on_changed)
        self.canvas.box_drawn.connect(self._on_box_drawn)
        self.info = set_role(QLabel("no image"), "muted")
        self.quick = QCheckBox("quick mode")
        self.quick.setToolTip("draws one box per class in order, then automatically moves to the next image")
        self.quick.toggled.connect(self._on_quick_toggled)
        self.b_auto = QPushButton("⚡  auto annotate")
        self.b_auto.setCursor(Qt.PointingHandCursor)
        self.b_auto.setToolTip("the model labels all unvalidated images; you then confirm any it found empty")
        self.b_auto.clicked.connect(self.auto_mode)

        self.auto_label = QLabel()
        self.auto_bar = QProgressBar()
        self.b_auto_stop = QPushButton("stop")
        self.b_auto_stop.clicked.connect(lambda: self.worker and self.worker.stop())
        abar = QHBoxLayout()
        abar.setContentsMargins(14, 8, 8, 8)
        abar.addWidget(self.auto_label)
        abar.addWidget(self.auto_bar, 1)
        abar.addWidget(self.b_auto_stop)
        self.autobar = QFrame()
        self.autobar.setObjectName("quickbar")
        self.autobar.setLayout(abar)
        self.autobar.hide()
        self.review_label = QLabel()
        self.review_label.setWordWrap(True)
        self.b_empty = QPushButton("confirm empty  ·  enter")
        set_variant(self.b_empty, "primary")
        self.b_empty.setToolTip("no boxes: validates the image as empty. if you drew boxes, they are saved.")
        self.b_empty.clicked.connect(self.validate)
        b_leave = QPushButton("exit review")
        b_leave.clicked.connect(lambda: self.filter.setCurrentIndex(0))
        rbar = QHBoxLayout()
        rbar.setContentsMargins(14, 8, 8, 8)
        rbar.addWidget(self.review_label, 1)
        rbar.addWidget(self.b_empty)
        rbar.addWidget(b_leave)
        self.reviewbar = QFrame()
        self.reviewbar.setObjectName("quickbar")
        self.reviewbar.setLayout(rbar)
        self.reviewbar.hide()
        self.prompt = QLabel()
        self.prompt.setAlignment(Qt.AlignCenter)
        self.prompt.setStyleSheet("font-size: 15px; font-weight: 600; padding: 2px 8px;")
        self.b_back = QPushButton("←  back")
        self.b_back.setToolTip("backspace / ctrl+z")
        self.b_back.clicked.connect(self.back)
        self.b_skip = QPushButton("absent  ·  space")
        self.b_skip.clicked.connect(self.skip_step)
        top = QHBoxLayout()
        top.addWidget(self.info, 1)
        top.addWidget(self.b_auto)
        top.addSpacing(8)
        top.addWidget(self.quick)
        qbar = QHBoxLayout()
        qbar.setContentsMargins(8, 6, 8, 6)
        qbar.addWidget(self.b_back)
        qbar.addWidget(self.prompt, 1)
        qbar.addWidget(self.b_skip)
        self.qbar = QFrame()
        self.qbar.setObjectName("quickbar")
        self.qbar.setLayout(qbar)
        canvas_card = QFrame()
        canvas_card.setObjectName("card")
        cl = QVBoxLayout(canvas_card)
        cl.setContentsMargins(6, 6, 6, 6)
        cl.addWidget(self.canvas)
        self.noclass = QFrame()
        self.noclass.setObjectName("quickbar")
        nl = QHBoxLayout(self.noclass)
        nl.setContentsMargins(14, 8, 8, 8)
        msg = QLabel("this profile has no classes: add what you want to detect before drawing boxes.")
        msg.setStyleSheet(f"color: {ACCENT[1]}; font-weight: 600;")
        msg.setWordWrap(True)
        b_first = QPushButton("＋  add class")
        set_variant(b_first, "primary")
        b_first.clicked.connect(self.add_class)
        nl.addWidget(msg, 1)
        nl.addWidget(b_first)
        self.noclass.hide()
        self.canvas.needs_class.connect(self.add_class)
        centre = QVBoxLayout()
        centre.setContentsMargins(0, 0, 0, 0)
        centre.setSpacing(8)
        centre.addLayout(top)
        centre.addWidget(self.noclass)
        centre.addWidget(self.autobar)
        centre.addWidget(self.reviewbar)
        centre.addWidget(self.qbar)
        centre.addWidget(canvas_card, 1)
        hint = set_role(QLabel("drag: draw · edges: resize · right click: delete · wheel: zoom · "
                               "middle click: pan · 1-9: class · enter: validate · a/d: prev/next · "
                               "n: next to annotate · p: pre-annotate · f: fit"), "hint")
        hint.setWordWrap(True)
        centre.addWidget(hint)
        cw = QWidget()
        cw.setLayout(centre)

        self.classes = QListWidget()
        self.classes.currentRowChanged.connect(self._on_class_row)
        b_val = QPushButton("validate  ·  enter")
        set_variant(b_val, "primary")
        b_val.clicked.connect(self.validate)
        b_pre = QPushButton("pre-annotate with model (p)")
        b_pre.clicked.connect(self.pre_annotate)
        b_clear = QPushButton("clear all boxes")
        b_clear.clicked.connect(self.clear_boxes)
        b_prev = QPushButton("◀ previous")
        b_prev.clicked.connect(lambda: self.step(-1))
        b_next = QPushButton("next ▶")
        b_next.clicked.connect(lambda: self.step(1))
        nav = QHBoxLayout()
        nav.addWidget(b_prev)
        nav.addWidget(b_next)
        b_todo = QPushButton("next to annotate (n)")
        b_todo.clicked.connect(self.next_todo)
        self.stats = set_role(QLabel(), "hint")
        self.stats.setWordWrap(True)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        b_add_cls = QPushButton("＋  add class")
        b_add_cls.clicked.connect(self.add_class)
        right.addWidget(set_role(QLabel("classes"), "hint"))
        right.addWidget(self.classes, 1)
        right.addWidget(b_add_cls)
        right.addWidget(set_role(QLabel("click = active class, or reassign selected box"), "hint"))
        for w in (b_val, b_pre, b_clear):
            right.addWidget(w)
        right.addLayout(nav)
        right.addWidget(b_todo)
        right.addWidget(self.stats)
        rw = QWidget()
        rw.setLayout(right)

        split = QSplitter()
        split.addWidget(lw)
        split.addWidget(cw)
        split.addWidget(rw)
        split.setStretchFactor(1, 1)
        split.setSizes([250, 900, 270])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(split)

        def sc(keys, fn):
            for k in keys:
                s = QShortcut(QKeySequence(k), self)
                s.setContext(Qt.WidgetWithChildrenShortcut)
                s.activated.connect(fn)

        sc(["Return", "Enter"], self.validate)
        sc(["D", "Right"], lambda: self.step(1))
        sc(["A", "Left"], lambda: self.step(-1))
        sc(["N"], self.next_todo)
        sc(["P"], self.pre_annotate)
        sc(["F"], self.canvas.fit)
        sc(["Backspace", "Ctrl+Z"], self.back)
        sc(["Space"], self.skip_step)
        sc(["Ctrl+V"], self.paste)
        for i in range(9):
            sc([str(i + 1)], lambda i=i: self.classes.setCurrentRow(i) if i < self.classes.count() else None)
        self._on_quick_toggled(False)

    def stop_worker(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(3000)

    def shutdown(self):
        self._stats_timer.stop()
        self._changed_timer.stop()
        self.stop_worker()
        self.cache.shutdown()

    def set_profile(self, profile):
        self.flush()
        self.profile = profile
        self.cur = None
        self.history.clear()
        self.qstep = 0
        self.cache.clear()
        self.canvas.clear_image()
        self.refresh_classes()
        self.refresh_list()
        self.b_auto.setEnabled(not (self.worker and self.worker.isRunning()))

    def add_class(self):
        if not self.profile:
            return
        name, ok = ask_text(self, "new class", f"class to detect in '{self.profile.name.lower()}':")
        if not ok or not name.strip():
            return
        try:
            self.profile.add_class(name.strip())
        except ValueError as e:
            show_warn(self, "class", str(e))
            return
        reopen = self.cur
        self.cur = None
        self.refresh_classes()
        if reopen:
            self.open_image(reopen)
        self.classes_changed.emit()

    def refresh_classes(self):
        names = self.profile.class_names() if self.profile else []
        self.noclass.setVisible(self.profile is not None and not names)
        self.canvas.names[:] = names
        row = max(0, self.classes.currentRow())
        self.classes.blockSignals(True)
        self.classes.clear()
        for i, n in enumerate(names):
            parent = self.profile.data["classes"][i]["parent"]
            suffix = f"  (in {parent.lower()})" if parent else ""
            self.classes.addItem(QListWidgetItem(_swatch(class_color(i)), f"{i + 1}. {n.lower()}{suffix}"))
        self.classes.blockSignals(False)
        if names:
            self.classes.setCurrentRow(min(row, len(names) - 1))
        self.canvas.viewport().update()
        self._update_prompt()

    def refresh_list(self, select=None):
        select = str(select) if select else (str(self.cur) if self.cur else None)
        p = self.profile
        self.st = {str(k): v for k, v in p.statuses().items()} if p else {}
        self.empty = p.empty_pending() if p else set()
        self.auto = p.auto_validated() if p else set()
        self.items = {}
        self.list.setUpdatesEnabled(False)
        self.list.blockSignals(True)
        self.list.clear()
        for path in self.st:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, path)
            self._set_status(it, path)
            self.list.addItem(it)
            self.items[path] = it
        self.list.blockSignals(False)
        self._apply_filter()
        self.list.setUpdatesEnabled(True)
        sel_item = self.items.get(select) if select else None
        if sel_item:
            self.list.setCurrentItem(sel_item)
        elif self.cur is None and self.list.count():
            self.next_todo(from_start=True)
        self._update_stats()

    def _kind(self, path):
        st = self.st.get(str(path), "todo")
        stem = Path(path).stem
        if st == "done" and stem in self.auto:
            return "auto"
        if st == "pending" and stem in self.empty:
            return "empty"
        return st

    def _matches(self, path, want):
        if want is None:
            return True
        st, kind = self.st.get(str(path), "todo"), self._kind(path)
        return kind == want if want in ("auto", "empty") else st == want

    def _set_status(self, item, path):
        kind = self._kind(path)
        item.setText(f"{STATUS_ICON[kind]}  {Path(path).name.lower()}")
        item.setForeground(QColor(STATUS_COLOR[kind]))

    def _item_for(self, path):
        return self.items.get(str(path)) if path else None

    def _filter_changed(self):
        self._apply_filter()
        cur = self.list.currentItem()
        if cur is None or cur.isHidden():
            self.next_todo(from_start=True)

    def _apply_filter(self):
        want = FILTERS[self.filter.currentIndex()][1]
        self.list.setUpdatesEnabled(False)
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(not self._matches(it.data(Qt.UserRole), want))
        self.list.setUpdatesEnabled(True)
        self._update_review()

    def _update_review(self):
        on = self.filter.currentIndex() == EMPTY_FILTER
        self.reviewbar.setVisible(on)
        if not on:
            return
        left = sum(1 for path in self.st if self._kind(path) == "empty")
        if left:
            self.review_label.setText(f"<b>the model found nothing here</b> · {left} image{'s' if left > 1 else ''}"
                                      " left to confirm. empty → enter. otherwise draw boxes, then enter.")
        else:
            self.review_label.setText("<b>review complete ✓</b> · all empty images are confirmed.")
        self.b_empty.setEnabled(bool(left))

    def _update_stats(self):
        if not self.profile:
            return
        c = self.profile.counts()
        per = ", ".join(f"{n.lower()}: {k}" for n, k in zip(self.profile.class_names(), c["per_class"]))
        auto = sum(1 for path in self.st if self._kind(path) == "auto")
        self.stats.setText(f"{c['images']} images · {c['done']} validated" + (f" ({auto} by model)" if auto
                                                                              else "") +
                           f" · {c['pending']} to review · {c['todo']} to annotate\nboxes: {per or '—'}")

    def _on_select(self, item, _prev=None):
        if item is None:
            return
        self.list.scrollToItem(item)
        path = Path(item.data(Qt.UserRole))
        if self.cur == path and self.canvas.pix_item is not None:
            return
        self.open_image(path)

    def open_image(self, path):
        if not self.profile:
            return
        if self.cur and self.cur != path:
            self.flush()
        self.cur = path
        img = self.cache.get(path)
        self._prefetch()
        if img.isNull():
            self.info.setText(f"could not read {path.name.lower()}")
            self.canvas.clear_image()
            return
        pm = QPixmap.fromImage(img)
        w, h = pm.width(), pm.height()
        st = self.st.get(str(path)) or self.profile.status(path)
        src = self.profile.label_path(path) if st == "done" else self.profile.pending_path(path)
        labels = read_labels(src)
        n = len(self.canvas.names)
        boxes = [(c, QRectF((cx - bw / 2) * w, (cy - bh / 2) * h, bw * w, bh * h), st == "pending")
                 for c, cx, cy, bw, bh in labels if c < n]
        self._orphans = [b for b in labels if b[0] >= n] if st == "done" else []
        self.canvas.load(pm, boxes)
        self.dirty = False
        self.qstep = sum(1 for p, _ in self.history if p == path)
        labels_map = {
            "done": "validated",
            "pending": "pre-annotated by model, to review",
            "todo": "to annotate",
            "auto": "auto-validated by model (enter to confirm)",
            "empty": "model found nothing: confirm or draw",
        }
        self.info.setText(f"{path.name.lower()}  —  {w}×{h}  —  {labels_map[self._kind(path)]}")
        self._update_prompt()

    def _prefetch(self):
        row = self.list.currentRow()
        ahead, back = [], None
        for r in range(row + 1, self.list.count()):
            it = self.list.item(r)
            if not it.isHidden():
                ahead.append(it.data(Qt.UserRole))
                if len(ahead) >= PREFETCH:
                    break
        for r in range(row - 1, -1, -1):
            if not self.list.item(r).isHidden():
                back = self.list.item(r).data(Qt.UserRole)
                break
        self.cache.prefetch(ahead + ([back] if back else []))

    def save(self):
        if not self.profile or not self.cur or not self.canvas.pix_item:
            return
        pm = self.canvas.pix_item.pixmap()
        w, h = pm.width(), pm.height()
        out = []
        for cls, r in self.canvas.boxes():
            x0, y0 = max(0.0, r.left()), max(0.0, r.top())
            x1, y1 = min(float(w), r.right()), min(float(h), r.bottom())
            if x1 - x0 >= 2 and y1 - y0 >= 2:
                out.append((cls, (x0 + x1) / 2 / w, (y0 + y1) / 2 / h, (x1 - x0) / w, (y1 - y0) / h))
        write_labels(self.profile.label_path(self.cur), out + self._orphans)
        self.profile.pending_path(self.cur).unlink(missing_ok=True)
        for it in self.canvas.box_items():
            it.pending = False
            it.update()
        self.dirty = False
        self.st[str(self.cur)] = "done"
        self.empty.discard(self.cur.stem)
        if self.cur.stem in self.auto:
            self.auto.discard(self.cur.stem)
            self.profile.update_auto_validated(remove=(self.cur.stem,))
        it = self._item_for(self.cur)
        if it:
            self._set_status(it, self.cur)
            it.setHidden(not self._matches(self.cur, FILTERS[self.filter.currentIndex()][1]))
        self._update_review()
        self._stats_timer.start()
        self._changed_timer.start()

    def flush(self):
        if self.dirty:
            self.save()

    def _on_changed(self):
        self.dirty = True
        if self.info.text() and not self.info.text().endswith("*"):
            self.info.setText(self.info.text() + "  *")

    def validate(self):
        if not self.cur:
            return
        if not self.canvas.names:
            self.add_class()
            return
        self.save()
        reviewing = self.filter.currentIndex() == EMPTY_FILTER
        self.next_todo() if self.quick.isChecked() or reviewing else self.step(1)

    def step(self, d):
        cur, n = self.list.currentRow(), self.list.count()
        rng = range(cur + 1, n) if d > 0 else range(cur - 1, -1, -1)
        for r in rng:
            if not self.list.item(r).isHidden():
                self.list.setCurrentRow(r)
                return

    def next_todo(self, from_start=False):
        start = -1 if from_start else self.list.currentRow()
        n = self.list.count()
        for k in range(1, n + 1):
            r = (start + k) % n
            it = self.list.item(r)
            path = it.data(Qt.UserRole)
            if not it.isHidden() and self.st.get(path) != "done" and Path(path) != self.cur:
                self.list.setCurrentRow(r)
                return True
        if not from_start and (self.cur is None or self.st.get(str(self.cur)) == "done"):
            self.prompt.setText("all images are validated")
        return False

    def _on_class_row(self, row):
        if row < 0:
            return
        self.canvas.current_cls = row
        changed = False
        for it in self.canvas.scene().selectedItems():
            if hasattr(it, "cls") and it.cls != row:
                it.cls = row
                it.update()
                changed = True
        if changed:
            self._on_changed()

    def clear_boxes(self):
        for it in self.canvas.box_items():
            self.canvas.scene().removeItem(it)
        self.history = [h for h in self.history if h[0] != self.cur]
        self.qstep = 0
        self._on_changed()
        self._update_prompt()

    def pre_annotate(self):
        if not self.cur or not self.profile:
            return
        try:
            det = self.models.get(self.profile)
        except Exception as e:
            show_warn(self, "model", f"load error: {e}")
            return
        if det is None:
            show_info(self, "no model", "train a model first (model tab).")
            return
        img = imread(self.cur)
        if img is None:
            show_warn(self, "image", f"could not read {self.cur.name.lower()}.")
            return
        try:
            dets = det.predict(img, conf=float(self.profile.data["train"]["auto_conf"]))
        except Exception as e:
            show_warn(self, "detection", f"error: {e}")
            return
        for it in self.canvas.box_items():
            self.canvas.scene().removeItem(it)
        for c, _, x0, y0, x1, y1 in dets:
            if c < len(self.canvas.names):
                self.canvas.add_box(c, QRectF(x0, y0, x1 - x0, y1 - y0), pending=True)
        self._on_changed()
        self.info.setText(f"{self.cur.name.lower()} — {len(dets)} detection(s), fix then press enter to validate  *")

    def auto_mode(self):
        if not self.profile or (self.worker and self.worker.isRunning()):
            return
        model = self.profile.active_model()
        if model is None or self.profile.model_path is None:
            show_info(self, "no model", "train a model first (model tab).")
            return
        self.flush()
        n = sum(1 for st in self.st.values() if st != "done")
        if not n:
            show_info(self, "auto annotate", "all images are already validated.")
            return
        conf = float(self.profile.data["train"]["auto_conf"])
        box = QMessageBox(self)
        box.setWindowTitle("auto annotate")
        box.setText(f"model '{model['name'].lower()}' will annotate {n} unvalidated image{'s' if n > 1 else ''} "
                    f"(confidence ≥ {conf:.2f}).")
        box.setInformativeText("• finds something → image is validated (use the 'auto-validated' filter to check).\n"
                               "• finds nothing → shown afterward so you can confirm it is empty or draw boxes.")
        incomplete = QCheckBox("also review images missing a class")
        incomplete.setToolTip("e.g. apple found without its stem: image stays pending instead of auto-validated")
        box.setCheckBox(incomplete)
        go = box.addButton("start", QMessageBox.AcceptRole)
        box.addButton("cancel", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not go:
            return
        self._worker_profile = self.profile
        self.worker = AutoValidateWorker(self.profile, self.models, review_incomplete=incomplete.isChecked())
        self.worker.progress.connect(self._auto_progress)
        self.worker.error.connect(lambda err: self.window().statusBar().showMessage(f"auto annotate error: {err}", 8000))
        self.worker.done.connect(self._auto_done)
        self.auto_label.setText("auto annotating…")
        self.auto_bar.setMaximum(n)
        self.auto_bar.setValue(0)
        self.b_auto_stop.setEnabled(True)
        self.autobar.show()
        self.b_auto.setEnabled(False)
        self.worker.start()

    def _auto_progress(self, a, b):
        self.auto_bar.setMaximum(b)
        self.auto_bar.setValue(a)
        self.auto_label.setText(f"auto annotating…  {a}/{b}")

    def _auto_done(self, validated, review, stopped):
        same_prof = self.profile is self._worker_profile
        self._worker_profile = None
        self.autobar.hide()
        self.b_auto.setEnabled(True)
        if same_prof:
            self.cur = None
            self.refresh_list()
        self.images_changed.emit()
        msg = (f"{'stopped' if stopped else 'done'}: {validated} image{'s' if validated > 1 else ''} "
               f"auto-validated, {review} to review.")
        if same_prof:
            target = (EMPTY_FILTER if any(self._kind(p) == "empty" for p in self.st)
                      else [k for _, k in FILTERS].index("pending") if review else None)
            if target is not None:
                self.filter.blockSignals(True)
                self.filter.setCurrentIndex(target)
                self.filter.blockSignals(False)
                self._filter_changed()
        self.window().statusBar().showMessage(msg, 8000)
        self.canvas.setFocus()

    def _sequence(self):
        return list(range(len(self.canvas.names)))

    def _on_quick_toggled(self, on):
        self.canvas.set_draw_only(on)
        self.qbar.setVisible(on)
        self._update_prompt()

    def start_quick(self, first_image=None):
        self.quick.setChecked(True)
        self.filter.setCurrentIndex(0)
        if first_image and self._item_for(first_image):
            self.list.setCurrentItem(self._item_for(first_image))
        else:
            self.next_todo(from_start=True)
        self.canvas.setFocus()

    def _update_prompt(self):
        if not self.quick.isChecked():
            return
        seq = self._sequence()
        if not seq:
            self.prompt.setText("add classes in the profile tab")
            return
        if self.qstep < len(seq):
            c = seq[self.qstep]
            self.canvas.current_cls = c
            self.classes.blockSignals(True)
            self.classes.setCurrentRow(c)
            self.classes.blockSignals(False)
            col = class_color(c).name()
            self.prompt.setText(f"draw: <span style='color:{col}'>{self.canvas.names[c].lower()}</span>"
                                f"  ({self.qstep + 1}/{len(seq)})")

    def _on_box_drawn(self, item):
        if not self.quick.isChecked():
            return
        for it in self.canvas.box_items():
            if it is not item and it.pending and it.cls == item.cls:
                self.canvas.scene().removeItem(it)
        self.history.append((self.cur, "box"))
        self.qstep += 1
        self._advance()

    def skip_step(self):
        if not self.quick.isChecked() or not self.cur or not self.canvas.names:
            return
        seq = self._sequence()
        if self.qstep < len(seq):
            for it in self.canvas.box_items():
                if it.pending and it.cls == seq[self.qstep]:
                    self.canvas.scene().removeItem(it)
        self.history.append((self.cur, "skip"))
        self.qstep += 1
        self.dirty = True
        self._advance()

    def _advance(self):
        if self.qstep >= len(self._sequence()):
            self.save()
            QTimer.singleShot(0, self.next_todo)
        else:
            self._update_prompt()

    def back(self):
        if not self.history:
            boxes = self.canvas.box_items()
            if boxes:
                self.canvas.remove(boxes[-1])
            return
        path, kind = self.history.pop()
        if path != self.cur:
            item = self._item_for(path)
            if item is None:
                return
            self.flush()
            self.filter.setCurrentIndex(0)
            self.list.blockSignals(True)
            self.list.setCurrentItem(item)
            self.list.blockSignals(False)
            self.open_image(path)
        if kind == "box":
            boxes = [b for b in self.canvas.box_items() if not b.pending]
            if boxes:
                self.canvas.scene().removeItem(boxes[-1])
        self.qstep = sum(1 for p, _ in self.history if p == path)
        self.dirty = True
        self._update_prompt()

    def _added(self, paths):
        if paths:
            self.refresh_list(select=paths[0])
            self.images_changed.emit()

    def import_files(self):
        if not self.profile:
            return
        files, _ = QFileDialog.getOpenFileNames(self, "images", "", "images (*.png *.jpg *.jpeg *.bmp *.webp)")
        self._added([self.profile.add_image_file(f) for f in files])

    def import_folder(self):
        if not self.profile:
            return
        d = QFileDialog.getExistingDirectory(self, "image folder")
        if d:
            self._added([self.profile.add_image_file(f) for f in sorted(Path(d).iterdir())
                         if f.is_file() and f.suffix.lower() in IMG_EXT])

    def paste(self):
        if not self.profile:
            return
        img = QApplication.clipboard().image()
        if img.isNull():
            return
        img = img.convertToFormat(QImage.Format_RGB888)
        if img.height() <= 0 or img.bytesPerLine() < img.width() * 3:
            return
        arr = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())
        arr = arr[:, : img.width() * 3].reshape(img.height(), img.width(), 3)[:, :, ::-1].copy()
        self._added([self.profile.add_image_array(arr, "paste")])

    def screen_capture(self):
        if not self.profile:
            return
        win = self.window()
        prof = self.profile
        win.hide()

        def grab():
            try:
                if prof is self.profile and not prof.is_stale():
                    img = capture.grab_monitor(prof.data["capture"]["monitor"])
                    self._added([prof.add_image_array(img)])
            except Exception as e:
                show_warn(win, "capture", str(e))
            finally:
                win.show()

        QTimer.singleShot(400, grab)

    def delete_image(self):
        if not self.cur or not self.profile:
            return
        row = self.list.currentRow()
        self.profile.delete_image(self.cur)
        self.cache.forget(self.cur)
        self.history = [h for h in self.history if h[0] != self.cur]
        self.cur = None
        self.dirty = False
        self.refresh_list()
        if self.list.count():
            chosen = None
            for r in range(min(row, self.list.count() - 1), self.list.count()):
                if not self.list.item(r).isHidden():
                    chosen = r
                    break
            if chosen is None:
                for r in range(min(row - 1, self.list.count() - 1), -1, -1):
                    if not self.list.item(r).isHidden():
                        chosen = r
                        break
            if chosen is not None:
                self.list.setCurrentRow(chosen)
            else:
                self.canvas.clear_image()
        else:
            self.canvas.clear_image()
        self.images_changed.emit()
