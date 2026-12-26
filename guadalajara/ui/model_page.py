from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from ..profile import clean_name
from ..trainer import AutoLabelWorker, TrainWorker
from .theme import ACCENT, StatTile, ask_text, ask_yes_no, set_role, set_variant, show_info, show_warn

BASE_MODELS = ["yolo11n.pt", "yolo11s.pt", "yolo11m.pt", "yolo26n.pt", "yolo26s.pt"]


def quality_text(meta):
    q, ep = meta.get("map50"), meta.get("epochs")
    if ep is not None and ep < 10:
        return "unusable", "#ff6b6b"
    if q is None:
        return "unknown quality", "#8c8c8c"
    if q < 0.4:
        return f"low {q:.0%}", ACCENT[1]
    if q < 0.7:
        return f"fair {q:.0%}", "#facc15"
    return f"good {q:.0%}", "#4ade80"


class ModelPage(QWidget):
    model_updated = Signal()
    labels_changed = Signal()

    def __init__(self, models):
        super().__init__()
        self.models = models
        self.profile = None
        self.worker = None
        self._worker_profile = None
        self._epoch = (0, 0)

        self.tiles = {k: StatTile(label) for k, label in (
            ("images", "images"), ("done", "validated"), ("pending", "to review"), ("model", "active model"))}
        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        for t in self.tiles.values():
            tiles.addWidget(t)

        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. zombies-v2")
        self.base = QComboBox()
        self.base.setEditable(True)
        self.base.addItems(BASE_MODELS)
        self.epochs = QSpinBox()
        self.epochs.setRange(10, 2000)
        self.batch = QSpinBox()
        self.batch.setRange(1, 128)
        self.workers = QSpinBox()
        self.workers.setRange(0, 16)
        self.finetune = QCheckBox("fine-tune active model (if good and same classes)")
        self.auto_min = QSpinBox()
        self.auto_min.setRange(1, 10000)
        self.auto_min.setSuffix("  validated images")
        self.auto_conf = QDoubleSpinBox()
        self.auto_conf.setRange(0.01, 0.99)
        self.auto_conf.setSingleStep(0.05)
        for w in (self.epochs, self.batch, self.workers, self.auto_min):
            w.valueChanged.connect(self._store)
        self.auto_conf.valueChanged.connect(self._store)
        self.base.currentTextChanged.connect(self._store)
        self.finetune.toggled.connect(self._store)
        g = QGroupBox("new model")
        f = QFormLayout(g)
        f.setVerticalSpacing(10)
        f.addRow("name", self.name)
        f.addRow("base", self.base)
        f.addRow("epochs", self.epochs)
        f.addRow("batch", self.batch)
        f.addRow("workers", self.workers)
        f.addRow(self.finetune)
        f.addRow("auto mode after", self.auto_min)
        f.addRow("auto confidence", self.auto_conf)
        self.b_train = QPushButton("train")
        set_variant(self.b_train, "primary")
        self.b_train.clicked.connect(self.train)
        self.b_stop = QPushButton("stop…")
        self.b_stop.setEnabled(False)
        self.b_stop.clicked.connect(self.ask_stop)
        row = QHBoxLayout()
        row.addWidget(self.b_train, 1)
        row.addWidget(self.b_stop)
        f.addRow(row)
        g.setFixedWidth(430)

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _it: self.activate())
        self.list.currentItemChanged.connect(lambda *_: self._update_buttons())
        self.b_activate = QPushButton("activate")
        self.b_activate.clicked.connect(self.activate)
        self.b_rename = QPushButton("rename")
        self.b_rename.clicked.connect(self.rename)
        self.b_delete = QPushButton("delete")
        self.b_delete.clicked.connect(self.delete)
        self.b_auto = QPushButton("auto mode: pre-annotate images")
        self.b_auto.setToolTip("the active model proposes boxes on unannotated images; review them in annotation")
        self.b_auto.clicked.connect(self.autolabel)
        mrow = QHBoxLayout()
        for b in (self.b_activate, self.b_rename, self.b_delete):
            mrow.addWidget(b)
        mrow.addStretch(1)
        mrow.addWidget(self.b_auto)
        mg = QGroupBox("profile models")
        ml = QVBoxLayout(mg)
        ml.addWidget(self.list, 1)
        ml.addLayout(mrow)

        self.bar = QProgressBar()
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setProperty("role", "log")
        self.log.setMaximumBlockCount(2000)
        self.log.setPlaceholderText("training log will appear here.")

        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(mg, 3)
        right.addWidget(self.bar)
        right.addWidget(self.log, 2)
        left = QVBoxLayout()
        left.addWidget(g)
        hint = set_role(QLabel("recommended loop: annotate ~30 images → train to completion → auto mode → review "
                               "('to review' filter) → retrain under a new name and compare quality."), "hint")
        hint.setWordWrap(True)
        hint.setFixedWidth(430)
        left.addWidget(hint)
        left.addStretch(1)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addLayout(left)
        body.addLayout(right, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addLayout(tiles)
        lay.addLayout(body, 1)

    def stop_worker(self):
        if self.worker and self.worker.isRunning():
            if isinstance(self.worker, TrainWorker):
                self.worker.stop(save=False)
            else:
                self.worker.stop()
            self.worker.wait(5000)

    def set_profile(self, profile):
        self.profile = profile
        t = profile.data["train"]
        widgets = (self.epochs, self.batch, self.workers, self.auto_min, self.auto_conf, self.base, self.finetune)
        for w in widgets:
            w.blockSignals(True)
        self.base.setCurrentText(t["base"])
        self.epochs.setValue(t["epochs"])
        self.batch.setValue(t["batch"])
        self.workers.setValue(t["workers"])
        self.finetune.setChecked(t["finetune"])
        self.auto_min.setValue(t["auto_min"])
        self.auto_conf.setValue(t["auto_conf"])
        for w in widgets:
            w.blockSignals(False)
        self.name.clear()
        self.refresh_stats()

    def _store(self, *_):
        if not self.profile:
            return
        self.profile.data["train"].update(
            base=self.base.currentText().strip(), epochs=self.epochs.value(), batch=self.batch.value(),
            workers=self.workers.value(), finetune=self.finetune.isChecked(), auto_min=self.auto_min.value(),
            auto_conf=self.auto_conf.value())
        self.profile.save()

    def refresh_stats(self):
        p = self.profile
        if not p:
            return
        c = p.counts()
        self.tiles["images"].set_value(c["images"], f"{c['todo']} to annotate")
        self.tiles["done"].set_value(c["done"], f"{sum(c['per_class'])} boxes")
        self.tiles["pending"].set_value(c["pending"], "proposed by model")
        active = p.active_model()
        if active:
            txt, _ = quality_text(active["meta"])
            self.tiles["model"].set_value(active["name"].lower(), txt)
        else:
            self.tiles["model"].set_value("—", "no trained model")
        self.name.setPlaceholderText(p.next_model_name())
        self._fill_list()

    def _fill_list(self):
        p = self.profile
        current = self.list.currentItem().data(Qt.UserRole) if self.list.currentItem() else None
        active = p.active_model()
        self.list.clear()
        for m in p.list_models():
            meta = m["meta"]
            qtxt, _qcol = quality_text(meta)
            is_active = active is not None and m["name"] == active["name"]
            ep = meta.get("epochs")
            plan = meta.get("epochs_planned")
            unit = "epoch" if ep == 1 else "epochs"
            epochs = f"{ep}/{plan} {unit}" if ep is not None and plan else (f"{ep} {unit}" if ep is not None else "")
            parts = [qtxt, epochs, f"{meta['images']} img" if meta.get("images") else "", meta.get("date", "")]
            it = QListWidgetItem(("●  " if is_active else "     ") + m["name"].lower() + "    —    " +
                                 "  ·  ".join(x for x in parts if x) + ("    (active)" if is_active else ""))
            it.setData(Qt.UserRole, m["name"])
            it.setForeground(QColor("#ffffff" if is_active else "#a8a8a8"))
            it.setToolTip(qtxt)
            self.list.addItem(it)
            if m["name"] == (current or (active and active["name"])):
                self.list.setCurrentItem(it)
        if not self.list.count():
            it = QListWidgetItem("no models yet. enter a name and click train.")
            it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)
        self._update_buttons()

    def _selected(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _update_buttons(self):
        sel = self._selected()
        busy = bool(self.worker and self.worker.isRunning())
        self.b_train.setEnabled(not busy)
        self.b_stop.setEnabled(busy and isinstance(self.worker, TrainWorker))
        for b in (self.b_activate, self.b_rename, self.b_delete):
            b.setEnabled(bool(sel) and not busy)
        self.b_auto.setEnabled(self.profile is not None and self.profile.model_path is not None and not busy)

    def activate(self):
        name = self._selected()
        if name and self.profile:
            self.profile.set_active_model(name)
            self.refresh_stats()
            self.model_updated.emit()

    def rename(self):
        old = self._selected()
        if not old or not self.profile:
            return
        new, ok = ask_text(self, "rename model", "new name:", text=old)
        if ok and new.strip() and new.strip() != old:
            try:
                self.profile.rename_model(old, new)
            except (ValueError, OSError) as e:
                show_warn(self, "rename", str(e))
            self.refresh_stats()
            self.model_updated.emit()

    def delete(self):
        name = self._selected()
        if name and self.profile and ask_yes_no(self, "delete", f"delete model '{name.lower()}'?"):
            self.profile.delete_model(name)
            self.refresh_stats()
            self.model_updated.emit()

    def train(self):
        if not self.profile or (self.worker and self.worker.isRunning()):
            return
        try:
            name = clean_name(self.name.text() or self.name.placeholderText())
        except ValueError as e:
            show_warn(self, "model name", str(e))
            return
        replace = False
        if (self.profile.models_dir / f"{name}.pt").exists():
            if not ask_yes_no(self, "name already used", f"model '{name.lower()}' already exists. replace it?"):
                return
            replace = True
        c = self.profile.counts()
        if c["done"] < 10:
            show_info(self, "not enough images",
                      f"only {c['done']} validated image(s). annotate at least ten.")
            return
        self.log.clear()
        self.log.appendPlainText(f"training '{name.lower()}' ({self.profile.name.lower()}) — "
                                 "let it run to completion: stopping after a few epochs leaves it unable to detect.")
        self._worker_profile = self.profile
        self.worker = TrainWorker(self.profile, name, replace=replace)
        self.worker.log.connect(self.log.appendPlainText)
        self.worker.progress.connect(self._progress)
        self.worker.done.connect(self._trained)
        self.bar.setValue(0)
        self._epoch = (0, self.epochs.value())
        self.worker.start()
        self._update_buttons()

    def _progress(self, a, b):
        self._epoch = (a, b)
        self.bar.setMaximum(b)
        self.bar.setValue(a)

    def ask_stop(self):
        if not (self.worker and self.worker.isRunning() and isinstance(self.worker, TrainWorker)):
            return
        done, total = self._epoch
        box = QMessageBox(self)
        box.setWindowTitle("stop training?")
        warn = (" with so few epochs, the model will barely detect anything." if done < 20 else "")
        box.setText(f"epoch {done}/{total}.{warn}")
        keep = box.addButton("stop and keep", QMessageBox.AcceptRole)
        discard = box.addButton("cancel and discard", QMessageBox.DestructiveRole)
        box.addButton("continue", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is keep:
            self.worker.stop(save=True)
            self.log.appendPlainText("stop requested: finishing current epoch then saving…")
        elif box.clickedButton() is discard:
            self.worker.stop(save=False)
            self.log.appendPlainText("cancel requested: nothing will be saved.")

    def _trained(self, ok, msg):
        same_prof = self.profile is self._worker_profile
        self._worker_profile = None
        self.log.appendPlainText(("✓ " if ok else "✗ ") + msg.lower())
        self.name.clear()
        if same_prof:
            self.refresh_stats()
        else:
            self._update_buttons()
        if ok:
            self.model_updated.emit()

    def autolabel(self):
        if not self.profile or self.profile.model_path is None or (self.worker and self.worker.isRunning()):
            return
        self._worker_profile = self.profile
        self.worker = AutoLabelWorker(self.profile, self.models)
        self.worker.progress.connect(lambda a, b: (self.bar.setMaximum(b), self.bar.setValue(a)))
        self.worker.error.connect(lambda err: self.log.appendPlainText(f"✗ pre-annotation error: {err}"))
        self.worker.done.connect(self._autolabelled)
        self.bar.setValue(0)
        self.log.appendPlainText("pre-annotating…")
        self.worker.start()
        self._update_buttons()

    def _autolabelled(self, n):
        same_prof = self.profile is self._worker_profile
        self._worker_profile = None
        self.log.appendPlainText(f"✓ {n} image(s) pre-annotated. open annotation and use the 'to review (auto)' filter.")
        if same_prof:
            self.refresh_stats()
        else:
            self._update_buttons()
        self.labels_changed.emit()
