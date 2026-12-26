from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QComboBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QListWidget, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ..profile import Profile, clean_name
from .theme import ask_text, ask_yes_no, set_role, set_variant, show_warn


class ProfilePage(QWidget):
    profile_selected = Signal(str)
    profile_created = Signal(str)
    profile_renamed = Signal(str, str)
    classes_changed = Signal()

    def __init__(self):
        super().__init__()
        self.profile = None
        self.list = QListWidget()
        self.list.currentTextChanged.connect(self._on_pick)
        btns = QGridLayout()
        for i, (label, fn) in enumerate((("new", self.new), ("duplicate", self.dup), ("rename", self.rename),
                                         ("delete", self.delete))):
            b = QPushButton(label)
            b.clicked.connect(fn)
            if i == 0:
                set_variant(b, "primary")
            btns.addWidget(b, i // 2, i % 2)
        left = QVBoxLayout()
        left.addWidget(set_role(QLabel("profiles"), "hint"))
        left.addWidget(self.list, 1)
        left.addLayout(btns)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["class", "contained in (parent)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setShowGrid(False)
        self.table.itemChanged.connect(self._renamed)
        b_add = QPushButton("add class")
        b_add.clicked.connect(self.add_class)
        b_rm = QPushButton("delete class")
        b_rm.clicked.connect(self.remove_class)
        cb = QHBoxLayout()
        cb.addWidget(b_add)
        cb.addWidget(b_rm)
        self.target = QComboBox()
        self.target.currentTextChanged.connect(self._target_changed)
        self.offsets = set_role(QLabel(), "muted")
        self.offsets.setWordWrap(True)
        help_ = QLabel("example: class 'apple' (no parent) then 'stem' with parent 'apple', and target = stem. "
                       "the trigger looks for the stem inside the apple; if only the apple is visible, it aims "
                       "at the average stem offset learned from your annotations.\nclass order = drawing order "
                       "in quick mode (draw the parent first).")
        help_.setWordWrap(True)
        set_role(help_, "hint")
        g = QGroupBox("profile classes")
        gl = QVBoxLayout(g)
        gl.addWidget(self.table, 1)
        gl.addLayout(cb)
        f = QFormLayout()
        f.addRow("target class:", self.target)
        gl.addLayout(f)
        gl.addWidget(self.offsets)
        gl.addWidget(help_)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        left.setContentsMargins(0, 24, 0, 0)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(300)
        lay.addWidget(lw)
        lay.addWidget(g, 1)
        self._names = []
        self.refresh_list()

    def _on_pick(self, _text):
        it = self.list.currentItem()
        if it is not None:
            name = it.data(Qt.UserRole)
            if name:
                self.profile_selected.emit(name)

    def refresh_list(self, select=None):
        self._names = Profile.list_all()
        self.list.blockSignals(True)
        self.list.clear()
        sel_item = None
        for n in self._names:
            from PySide6.QtWidgets import QListWidgetItem
            it = QListWidgetItem(n.lower())
            it.setData(Qt.UserRole, n)
            self.list.addItem(it)
            if select and n == select:
                sel_item = it
        if sel_item is not None:
            self.list.setCurrentItem(sel_item)
        self.list.blockSignals(False)

    def set_profile(self, profile):
        self.profile = profile
        self.refresh_list(profile.name)
        self.refresh_classes()

    def refresh_classes(self):
        p = self.profile
        if p is None:
            return
        names = p.class_names()
        self.table.blockSignals(True)
        self.table.setRowCount(len(names))
        for r, c in enumerate(p.data["classes"]):
            self.table.setItem(r, 0, QTableWidgetItem(c["name"].lower()))
            combo = QComboBox()
            combo.addItem("(none)", None)
            for n in names:
                if n != c["name"]:
                    combo.addItem(n.lower(), n)
            idx = combo.findData(c["parent"]) if c["parent"] else 0
            combo.setCurrentIndex(max(0, idx))
            combo.currentIndexChanged.connect(lambda _i, n=c["name"], cb=combo: self._parent_changed(n, cb.currentData()))
            self.table.setCellWidget(r, 1, combo)
        self.table.blockSignals(False)
        self.target.blockSignals(True)
        self.target.clear()
        for n in names:
            self.target.addItem(n.lower(), n)
        tidx = self.target.findData(p.data["target"]) if p.data["target"] else -1
        if tidx >= 0:
            self.target.setCurrentIndex(tidx)
        self.target.blockSignals(False)
        off = p.data["offsets"]
        self.offsets.setText("learned offsets (relative to parent): " +
                             (", ".join(f"{k.lower()} → x {v[0]:.0%}, y {v[1]:.0%}" for k, v in off.items()) or
                              "— (computed during training)"))

    def _changed(self):
        self.refresh_classes()
        self.classes_changed.emit()

    def add_class(self):
        if not self.profile:
            return
        name, ok = ask_text(self, "new class", "name:")
        if ok and name.strip():
            try:
                self.profile.add_class(name.strip())
            except ValueError as e:
                show_warn(self, "class", str(e))
            self._changed()

    def remove_class(self):
        if not self.profile:
            return
        r = self.table.currentRow()
        if r < 0:
            return
        name = self.profile.class_names()[r]
        if ask_yes_no(self, "delete", f"delete class '{name.lower()}' and all its boxes?"):
            self.profile.remove_class(r)
            self._changed()

    def _renamed(self, item):
        if not self.profile or item.row() >= len(self.profile.class_names()):
            return
        old = self.profile.class_names()[item.row()]
        new = item.text().strip()
        if new != old:
            try:
                self.profile.rename_class(old, new)
            except ValueError as e:
                show_warn(self, "class", str(e))
        QTimer.singleShot(0, self._changed)

    def _parent_changed(self, name, parent):
        if self.profile:
            self.profile.set_parent(name, parent)
            self.classes_changed.emit()

    def _target_changed(self, _text):
        if self.profile and self.target.currentData():
            self.profile.data["target"] = self.target.currentData()
            self.profile.save()
            self.classes_changed.emit()

    def _ask_name(self, title, default=""):
        name, ok = ask_text(self, title, "profile name:", text=default)
        if not ok:
            return None
        try:
            return clean_name(name)
        except ValueError as e:
            show_warn(self, "profile", str(e))
            return None

    def new(self):
        name = self._ask_name("new profile")
        if name:
            try:
                Profile.create(name)
                self.refresh_list(name)
                self.profile_created.emit(name)
            except ValueError as e:
                show_warn(self, "profile", str(e))

    def dup(self):
        if not self.profile:
            return
        name = self._ask_name("duplicate", self.profile.name + " copy")
        if name:
            try:
                self.profile.duplicate(name)
                self.refresh_list(name)
                self.profile_selected.emit(name)
            except ValueError as e:
                show_warn(self, "profile", str(e))

    def rename(self):
        if not self.profile:
            return
        old = self.profile.name
        name = self._ask_name("rename", old)
        if name and name != old:
            try:
                self.profile.rename(name)
                self.refresh_list(name)
                self.profile_renamed.emit(old, name)
            except (ValueError, OSError) as e:
                show_warn(self, "profile", str(e))

    def delete(self):
        if not self.profile:
            return
        c = self.profile.counts()
        n_models = len(self.profile.list_models())
        ok = ask_yes_no(
            self, "delete profile",
            f"permanently delete '{self.profile.name.lower()}'?\n\n{c['images']} images, {c['done']} "
            f"annotations and {n_models} model(s) will be erased. this cannot be undone.",
            default_no=True, yes_label="delete", no_label="cancel")
        if not ok:
            return
        self.profile.delete()
        names = Profile.list_all()
        if not names:
            Profile.create("default")
            names = ["default"]
        self.refresh_list(names[0])
        self.profile_selected.emit(names[0])
