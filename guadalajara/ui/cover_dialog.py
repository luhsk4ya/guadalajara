import copy
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QColorDialog, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout)

from ..profile import DEFAULTS
from .home_page import cover_path, profile_hue
from .theme import GradientTitle, SliderField, dark_titlebar, set_role, set_variant, show_warn

SOURCES = (("auto", "dataset image"), ("file", "my image"), ("generated", "generated visual"))


def _swatch(hue):
    pm = QPixmap(28, 28)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor.fromHsl(hue, 210, 130))
    p.drawEllipse(1, 1, 12, 12)
    p.end()
    return QIcon(pm)


class CoverDialog(QDialog):
    changed = Signal()

    def __init__(self, profile, parent=None):
        super().__init__(parent)
        self.profile = profile
        self.look = profile.data["look"]
        self.saved = copy.deepcopy(self.look)
        self._ready = False
        profile.cover_preview = None
        self.setWindowTitle(f"background image — {profile.name.lower()}")
        self.setMinimumWidth(460)

        self.src = QButtonGroup(self)
        src_row = QHBoxLayout()
        src_row.setSpacing(6)
        for i, (_key, label) in enumerate(SOURCES):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            set_variant(b, "seg")
            self.src.addButton(b, i)
            src_row.addWidget(b)
        src_row.addStretch(1)
        if not profile.images():
            self.src.button(0).setToolTip("this profile has no images yet: the generated visual is shown")
        self.src.idClicked.connect(self._source)

        self.b_pick = QPushButton("choose an image…")
        self.b_pick.setCursor(Qt.PointingHandCursor)
        self.b_pick.clicked.connect(self._pick)
        self.file_label = set_role(QLabel(), "muted")
        pick_row = QHBoxLayout()
        pick_row.addWidget(self.b_pick)
        pick_row.addWidget(self.file_label, 1)

        self.b_color = QPushButton("visual color…")
        self.b_color.setCursor(Qt.PointingHandCursor)
        self.b_color.clicked.connect(self._color)

        self.fx = SliderField(0, 100, 1, 0, " %")
        self.fx.setToolTip("visible part of the image when it overflows: left (0 %) → right (100 %)")
        self.fy = SliderField(0, 100, 1, 0, " %")
        self.fy.setToolTip("visible part of the image when it overflows: top (0 %) → bottom (100 %)")
        self.dim = SliderField(0, 90, 1, 0, " %")
        self.dim.setToolTip("darkens the image to keep text readable")
        for w in (self.fx, self.fy, self.dim):
            w.valueChanged.connect(self._sliders)

        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.setHorizontalSpacing(16)
        form.addRow("source", src_row)
        form.addRow("", pick_row)
        form.addRow("color", self.b_color)
        form.addRow("horizontal framing", self.fx)
        form.addRow("vertical framing", self.fy)
        form.addRow("darken", self.dim)

        b_reset = QPushButton("reset")
        b_reset.clicked.connect(self._reset)
        b_cancel = QPushButton("cancel")
        b_cancel.clicked.connect(self.reject)
        b_save = QPushButton("save")
        set_variant(b_save, "primary")
        b_save.setDefault(True)
        b_save.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addWidget(b_reset)
        buttons.addStretch(1)
        buttons.addWidget(b_cancel)
        buttons.addWidget(b_save)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(6)
        lay.addWidget(GradientTitle("background image", 24))
        lay.addWidget(set_role(QLabel(f"profile '{profile.name.lower()}': home, tile and avatar. "
                                      "live preview updates behind this window."), "muted"))
        lay.addSpacing(12)
        lay.addLayout(form)
        lay.addSpacing(16)
        lay.addLayout(buttons)
        self._sync()
        self._ready = True

    def _sync(self):
        lk = self.look
        self._ready, ready = False, self._ready
        self.src.button([k for k, _ in SOURCES].index(lk.get("cover", "auto"))).setChecked(True)
        f = self.profile.cover_preview or self.profile.cover_file
        self.file_label.setText(Path(f).name.lower() if f else "no image chosen")
        self.b_color.setIcon(_swatch(profile_hue(self.profile)))
        self.b_color.setEnabled(cover_path(self.profile) is None)
        self.fx.setValue(round(lk["focus_x"] * 100))
        self.fy.setValue(round(lk["focus_y"] * 100))
        self.dim.setValue(round(lk["dim"] * 100))
        self._ready = ready

    def _emit(self):
        self._sync()
        self.changed.emit()

    def _source(self, idx):
        key = SOURCES[idx][0]
        if key == "file" and not (self.profile.cover_preview or self.profile.cover_file):
            self._pick()
            self._sync()
            return
        self.look["cover"] = key
        self._emit()

    def _pick(self):
        f, _ = QFileDialog.getOpenFileName(self, "background image", "", "images (*.png *.jpg *.jpeg *.bmp *.webp)")
        if f:
            self.profile.cover_preview = Path(f)
            self.look["cover"] = "file"
            self._emit()

    def _color(self):
        c = QColorDialog.getColor(QColor.fromHsl(profile_hue(self.profile), 210, 130), self, "visual color")
        if c.isValid() and c.hslHue() >= 0:
            self.look["hue"] = c.hslHue()
            self._emit()

    def _sliders(self, *_):
        if not self._ready:
            return
        self.look.update(focus_x=self.fx.value() / 100, focus_y=self.fy.value() / 100, dim=self.dim.value() / 100)
        self.changed.emit()

    def _reset(self):
        self.look.clear()
        self.look.update(copy.deepcopy(DEFAULTS["look"]))
        self.profile.cover_preview = None
        self._emit()

    def accept(self):
        if self.profile.cover_preview:
            try:
                self.profile.set_cover_file(self.profile.cover_preview)
            except OSError as e:
                show_warn(self, "background image", str(e))
                return
        self.profile.cover_preview = None
        self.profile.save()
        self.changed.emit()
        super().accept()

    def reject(self):
        self.look.clear()
        self.look.update(self.saved)
        self.profile.cover_preview = None
        self.changed.emit()
        super().reject()

    def showEvent(self, ev):
        super().showEvent(ev)
        dark_titlebar(self)
        par = self.parentWidget()
        if par is not None:
            g = par.geometry()
            self.move(g.x() + 60, g.y() + (g.height() - self.height()) // 2)
