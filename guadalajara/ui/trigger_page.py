import threading
import time

import cv2
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout,
                               QLabel, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout,
                               QWidget)

from .. import capture
from ..checks import ERR, INFO, OK, WARN, blocking, readiness
from ..hotkeys import display
from ..profile import Profile
from ..runtime import analyse, draw_preview, resolve_mode
from .model_page import quality_text
from .theme import ACCENT, ProfilePill, SliderField, ask_yes_no, set_role, set_variant

DOT = {OK: "#4ade80", WARN: "#facc15", ERR: "#ff6b6b", INFO: "#8c8c8c"}
AIM_MODES = [("auto (detects game or desktop)", ("auto", "auto")),
             ("game: screen center, relative mouse", ("center", "relative")),
             ("desktop: cursor, absolute move", ("cursor", "absolute"))]


class Checklist(QFrame):
    action = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 12, 16, 14)
        self.lay.setSpacing(6)

    def set_items(self, items):
        def drop(w):
            w.setParent(None)
            w.deleteLater()

        while self.lay.count():
            it = self.lay.takeAt(0)
            if it.widget():
                drop(it.widget())
            elif it.layout():
                while it.layout().count():
                    w = it.layout().takeAt(0).widget()
                    if w:
                        drop(w)
        self.lay.addWidget(set_role(QLabel("before launching"), "hint"))
        for level, text, action in items:
            row = QHBoxLayout()
            row.setSpacing(8)
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {DOT[level]}; font-size: 11px;")
            dot.setFixedWidth(14)
            dot.setAlignment(Qt.AlignCenter)
            lab = QLabel(text.lower())
            lab.setWordWrap(True)
            if level == INFO:
                set_role(lab, "muted")
            row.addWidget(dot, 0, Qt.AlignVCenter)
            row.addWidget(lab, 1, Qt.AlignVCenter)
            if action:
                b = QPushButton("fix →")
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, a=action: self.action.emit(a))
                row.addWidget(b, 0, Qt.AlignVCenter)
            self.lay.addLayout(row)


class TriggerPage(QWidget):
    record_requested = Signal(str)
    arm_toggled = Signal(bool)
    hotkeys_changed = Signal()
    profile_linked = Signal(str)
    goto = Signal(str, str)
    models_changed = Signal()
    tested = Signal(object, str)

    def __init__(self, runtime, models):
        super().__init__()
        self.runtime = runtime
        self.models = models
        self.profile = None
        self._last_seq = 0
        self._countdown = 0

        self.pill = ProfilePill()
        self.pill.setToolTip("profile used by the trigger (independent from the profile being edited)")
        self.pill.selected.connect(self.link_profile)
        self.model_combo = QComboBox()
        self.model_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.model_combo.setMinimumContentsLength(14)
        self.model_combo.activated.connect(self._model_chosen)
        self.b_arm = QPushButton()
        self.b_arm.setCheckable(True)
        self.b_arm.setProperty("size", "lg")
        self.b_arm.setCursor(Qt.PointingHandCursor)
        self.b_arm.toggled.connect(self._arm)
        self.status = set_role(QLabel(), "muted")
        self.status.setWordWrap(True)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet(f"color: {ACCENT[1]};")
        self.warning.hide()
        launch = QFrame()
        launch.setObjectName("card")
        ll = QFormLayout(launch)
        ll.setContentsMargins(16, 14, 16, 14)
        ll.setVerticalSpacing(10)
        ll.addRow(set_role(QLabel("profile to run"), "hint"), self.pill)
        ll.addRow(set_role(QLabel("model"), "hint"), self.model_combo)
        ll.addRow(self.b_arm)
        ll.addRow(self.status)
        ll.addRow(self.warning)

        self.checklist = Checklist()
        self.checklist.action.connect(lambda a: self.goto.emit(a, self.profile.name if self.profile else ""))
        self.b_test = QPushButton("test detection on screen (in 3 s)")
        self.b_test.setToolTip("switch to your game: in 3 seconds the screen is analyzed once without moving the mouse")
        self.b_test.clicked.connect(self.start_test)
        self.tested.connect(self._show_test)

        self.hk = {}
        hk_box = QGroupBox("hotkeys")
        hf = QFormLayout(hk_box)
        hf.setVerticalSpacing(12)
        hf.setHorizontalSpacing(16)
        for key, label in (("hotkey", "trigger key"), ("arm_hotkey", "start / stop"),
                           ("screenshot_hotkey", "dataset capture")):
            b = QPushButton()
            b.setToolTip("click then press the desired key or mouse button")
            b.clicked.connect(lambda _=False, k=key: self._record(k))
            self.hk[key] = b
            hf.addRow(label, b)
        self.mode = QComboBox()
        self.mode.addItem("continuous tracking (while started)", "always")
        self.mode.addItem("hold = track", "hold")
        self.mode.addItem("press = toggle on / off", "toggle")
        self.mode.addItem("press = aim once", "once")
        hf.addRow("mode", self.mode)
        self.shot_en = QCheckBox("enable dataset capture")
        self.shot_auto = QCheckBox("pre-annotate captures (if model)")
        hf.addRow(self.shot_en)
        hf.addRow(self.shot_auto)

        cap_box = QGroupBox("capture & detection")
        cf = QFormLayout(cap_box)
        cf.setVerticalSpacing(12)
        cf.setHorizontalSpacing(16)
        self.zone = QComboBox()
        self.zone.addItem("full screen", "screen")
        self.zone.addItem("square around crosshair (faster)", "fov")
        self.fov = QSpinBox()
        self.fov.setRange(160, 1920)
        self.fov.setSingleStep(32)
        self.fov.setSuffix(" px")
        self.fov.setToolTip("training tile size and capture square size in fov mode")
        self.monitor = QSpinBox()
        self.monitor.setRange(1, max(1, len(capture.monitors()) - 1))
        self.conf = SliderField(0.01, 0.99, 0.01, 2)
        self.conf.setToolTip("lower = detects more, with more false positives")
        cf.addRow("zone", self.zone)
        cf.addRow("fov size", self.fov)
        cf.addRow("monitor", self.monitor)
        cf.addRow("min confidence", self.conf)

        aim_box = QGroupBox("aim && calibration")
        af = QFormLayout(aim_box)
        af.setVerticalSpacing(12)
        af.setHorizontalSpacing(16)
        self.aim_mode = QComboBox()
        for label, data in AIM_MODES:
            self.aim_mode.addItem(label, data)
        self.smooth = SliderField(0.01, 1.0, 0.01, 2)
        self.smooth.setToolTip("fraction of distance moved each frame: lower = smoother, 1 = instant")
        self.max_step = SliderField(1, 1000, 1, 0, " px")
        self.max_step.setToolTip("maximum pixel step per frame: lower = calmer motion")
        self.sens = SliderField(0.01, 10, 0.01, 2)
        self.sens.setToolTip("game: mouse counts per screen pixel. overshooting → lower; too slow → raise")
        self.deadzone = SliderField(0, 50, 1, 0, " px")
        self.deadzone.setToolTip("within this distance the crosshair stops moving")
        af.addRow("mode", self.aim_mode)
        af.addRow("smoothing", self.smooth)
        af.addRow("max step", self.max_step)
        af.addRow("sensitivity (calibration)", self.sens)
        af.addRow("deadzone", self.deadzone)

        for w in (self.mode, self.zone, self.aim_mode):
            w.currentIndexChanged.connect(self._store)
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(12)
        for w in (self.monitor, self.fov, self.max_step, self.deadzone, self.smooth, self.sens, self.conf):
            w.valueChanged.connect(self._store)
        for w in (self.shot_en, self.shot_auto):
            w.toggled.connect(self._store)

        self.preview_cb = QCheckBox("live preview (detects without moving the mouse)")
        self.preview_cb.toggled.connect(self._preview)
        self.view = QLabel("run a test or enable live preview to see model detections")
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setWordWrap(True)
        self.view.setMinimumSize(360, 300)
        self.view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.view.setStyleSheet("background: rgba(0,0,0,0.28); color: #5f6b85; border: 1px solid rgba(255,255,255,0.07); "
                                "border-radius: 18px;")
        self.view_caption = set_role(QLabel(), "muted")
        self.view_caption.setWordWrap(True)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 12, 0)
        left.setSpacing(12)
        for w in (launch, self.checklist, self.b_test, hk_box, cap_box, aim_box):
            left.addWidget(w)
        left.addStretch(1)
        lw = QWidget()
        lw.setObjectName("clear")
        lw.setLayout(left)
        scroll = QScrollArea()
        scroll.setWidget(lw)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.viewport().setObjectName("clear")
        scroll.setFixedWidth(500)
        right = QVBoxLayout()
        right.addWidget(self.preview_cb)
        right.addWidget(self.view, 1)
        right.addWidget(self.view_caption)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        lay.addWidget(scroll)
        lay.addLayout(right, 1)

        self._arm(False)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(100)

    def link_profile(self, name):
        self.set_armed(False)
        self.profile = None
        p = Profile.load(name)
        t, c, a = p.data["trigger"], p.data["capture"], p.data["aim"]
        for key, b in self.hk.items():
            b.setText(display(t[key]))
        self.mode.setCurrentIndex(max(0, self.mode.findData(t["mode"])))
        self.hk["hotkey"].setEnabled(t["mode"] != "always")
        self.shot_en.setChecked(t["screenshot_enabled"])
        self.shot_auto.setChecked(t["screenshot_autolabel"])
        self.zone.setCurrentIndex(max(0, self.zone.findData(c.get("zone", "screen"))))
        self.fov.setValue(c["fov"])
        self.monitor.setValue(c["monitor"])
        self.conf.setValue(a["conf"])
        pair = (c["reference"], a["method"])
        idx = next((i for i, (_, d) in enumerate(AIM_MODES) if d == pair), None)
        if idx is None:
            idx = 1 if a["method"] == "relative" else 2 if a["method"] == "absolute" else 0
        self.aim_mode.setCurrentIndex(idx)
        self.smooth.setValue(a["smooth"])
        self.max_step.setValue(a["max_step"])
        self.sens.setValue(a["sensitivity"])
        self.deadzone.setValue(a["deadzone"])
        self.profile = p
        self.pill.set_current(name)
        self.refresh()
        self.profile_linked.emit(name)

    def refresh(self):
        p = self.profile
        if not p:
            return
        self.model_combo.clear()
        active = p.active_model()
        for m in p.list_models():
            self.model_combo.addItem(f"{m['name'].lower()}  ·  {quality_text(m['meta'])[0]}", m["name"])
        if self.model_combo.count() == 0:
            self.model_combo.addItem("no trained model", None)
        elif active:
            self.model_combo.setCurrentIndex(max(0, self.model_combo.findData(active["name"])))
        self.checklist.set_items(readiness(p))

    def _model_chosen(self, _idx):
        name = self.model_combo.currentData()
        if name and self.profile:
            self.profile.set_active_model(name)
            self.refresh()
            self.models_changed.emit()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.refresh()

    def _store(self, *_):
        p = self.profile
        if not p:
            return
        ref, method = self.aim_mode.currentData()
        p.data["trigger"].update(mode=self.mode.currentData(), screenshot_enabled=self.shot_en.isChecked(),
                                 screenshot_autolabel=self.shot_auto.isChecked())
        self.hk["hotkey"].setEnabled(self.mode.currentData() != "always")
        p.data["capture"].update(zone=self.zone.currentData(), reference=ref, monitor=self.monitor.value(),
                                 fov=self.fov.value() // 32 * 32)
        p.data["aim"].update(method=method, smooth=self.smooth.value(), max_step=self.max_step.value(),
                             sensitivity=self.sens.value(), deadzone=self.deadzone.value(), conf=self.conf.value())
        p.save()
        self.checklist.set_items(readiness(p))

    def _record(self, key):
        self.hk[key].setText("press a key… (esc = cancel)")
        self.record_requested.emit(key)

    def recorded(self, key, spec):
        if spec and self.profile:
            self.profile.data["trigger"][key] = spec
            self.profile.save()
            self.hotkeys_changed.emit()
            self.checklist.set_items(readiness(self.profile))
        if self.profile:
            self.hk[key].setText(display(self.profile.data["trigger"][key]))

    def set_armed(self, on):
        self.b_arm.setChecked(on)

    def _arm(self, on):
        if on and self.profile and blocking(readiness(self.profile)):
            errs = "\n".join(f"• {t}" for lvl, t, _ in readiness(self.profile) if lvl == ERR)
            ok = ask_yes_no(self, "not ready", f"the trigger cannot run properly:\n\n{errs}\n\n"
                            "start anyway?", default_no=True)
            if not ok:
                self.b_arm.blockSignals(True)
                self.b_arm.setChecked(False)
                self.b_arm.blockSignals(False)
                on = False
        self.b_arm.setText("■  stop" if on else "▶  start")
        set_variant(self.b_arm, "armed" if on else "primary")
        self.arm_toggled.emit(on)

    def start_test(self):
        if not self.profile:
            return
        self._countdown = 3
        self.b_test.setEnabled(False)
        self._count()

    def _count(self):
        if self._countdown > 0:
            self.b_test.setText(f"analyzing in {self._countdown}…")
            self._countdown -= 1
            QTimer.singleShot(1000, self._count)
            return
        prof = self.profile
        if not prof:
            self._show_test(None, "no profile selected.")
            return
        self.b_test.setText("analyzing…")

        def work():
            try:
                det = self.models.get(prof)
                if det is None:
                    self.tested.emit(None, "no trained model for this profile.")
                    return
                ref_mode, method = resolve_mode(prof)
                r = analyse(prof, det, ref_mode)
                img = draw_preview(r["img"], r["dets"], det.names, r["hit"], r["local_ref"])
                h, w = r["img"].shape[:2]
                msg = (f"{len(r['dets'])} detection(s) on {w}×{h} · "
                       + ("target found" if r["hit"] else "target not found")
                       + f" · aim: {'game' if method == 'relative' else 'desktop'}")
                if r["black"]:
                    msg += " · ⚠ black capture: switch the game to borderless windowed mode"
                elif not r["dets"]:
                    msg += (" · nothing detected: lower min confidence, check model quality "
                            "or add images of this scene")
                self.tested.emit(img, msg)
            except Exception as e:
                self.tested.emit(None, f"error: {str(e).lower()}")
            finally:
                capture.close_thread()

        threading.Thread(target=work, daemon=True).start()

    def _show_test(self, img, msg):
        self.b_test.setEnabled(True)
        self.b_test.setText("test detection on screen (in 3 s)")
        self.view_caption.setText(msg.lower())
        if img is not None:
            self._set_view(img)
        else:
            self.view.setText(msg.lower())

    def _set_view(self, bgr):
        if self.view.width() <= 0 or self.view.height() <= 0:
            return
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        qimg = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        self.view.setPixmap(QPixmap.fromImage(qimg).scaled(self.view.size(), Qt.KeepAspectRatio,
                                                           Qt.SmoothTransformation))

    def _preview(self, on):
        self.runtime.preview_enabled = on
        if not on:
            self.view.setText("preview disabled")

    def _tick(self):
        s = self.runtime.stats
        key_seen = time.time() - s.get("last_key", 0) < 1.5
        parts = [s["status"].lower()]
        if s["fps"] and s["status"] not in ("stopped", "waiting for hotkey"):
            parts.append(f"{s['fps']:.0f} fps · {s['dets']} detection(s)")
        if s.get("mode") and self.runtime.armed:
            parts.append(s["mode"].lower())
        if key_seen:
            parts.append("trigger key received ✓")
        self.status.setText("  ·  ".join(parts))
        warn = s.get("warning", "").lower()
        self.warning.setText(warn)
        self.warning.setVisible(bool(warn) and (self.runtime.armed or self.preview_cb.isChecked()))
        pv = self.runtime.preview
        if self.preview_cb.isChecked() and pv and pv[0] != self._last_seq and self.isVisible():
            self._last_seq = pv[0]
            self._set_view(pv[1])
