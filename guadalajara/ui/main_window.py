import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QPushButton,
                               QStackedWidget, QStatusBar, QToolButton, QVBoxLayout, QWidget)

from .. import capture
from ..detector import ModelManager
from ..hotkeys import HotkeyHub
from ..paths import PROFILES_DIR
from ..profile import Profile
from ..runtime import TriggerRuntime
from ..trainer import autolabel_image
from . import brand
from .annotator import AnnotatorPage
from .cover_dialog import CoverDialog
from .deframer_page import DeframerPage
from .home_page import HomePage, hero_art
from .model_page import ModelPage
from .pages import ProfilePage
from .shelf import ProfileAvatar, ProfileShelf
from .theme import (ICONS, UI_FONT, AppBackground, PageHeader, ask_new_profile, dark_titlebar, set_role,
                    set_variant)
from .trigger_page import TriggerPage


class Bridge(QObject):
    recorded = Signal(str, str)
    toggle_arm = Signal()
    image_added = Signal(str)


def _read(name):
    f = PROFILES_DIR / name
    return f.read_text(encoding="utf-8").strip() if f.exists() else ""


def _write(name, value):
    PROFILES_DIR.mkdir(exist_ok=True)
    (PROFILES_DIR / name).write_text(value, encoding="utf-8")


class MainWindow(QMainWindow):
    def __init__(self, start_profile=None):
        super().__init__()
        self.setWindowTitle(brand.NAME)
        self.setWindowIcon(brand.app_icon())
        self.resize(1440, 920)
        self.models = ModelManager()
        self.runtime = TriggerRuntime(self.models)
        self.hub = HotkeyHub()
        self.bridge = Bridge()
        self.profile = None

        self.home = HomePage()
        self.p_profile = ProfilePage()
        self.p_annot = AnnotatorPage(self.models)
        self.p_defr = DeframerPage()
        self.p_model = ModelPage(self.models)
        self.p_trig = TriggerPage(self.runtime, self.models)
        self._page_keys = {"profile": self.p_profile, "deframer": self.p_defr, "annotation": self.p_annot,
                           "model": self.p_model, "trigger": self.p_trig}

        self.nav = QButtonGroup(self)
        nav_lay = QHBoxLayout()
        nav_lay.setContentsMargins(0, 0, 0, 0)
        nav_lay.setSpacing(24)
        self.running = set_role(QLabel(), "running")
        self.running.hide()
        self.b_gear = QToolButton()
        self.b_gear.setText(ICONS["gear"])
        self.b_gear.setToolTip("trigger settings")
        self.b_gear.setCursor(Qt.PointingHandCursor)
        set_variant(self.b_gear, "icon")
        self.avatar = ProfileAvatar()
        self.avatar.setToolTip("switch profile")
        self.clock = set_role(QLabel(), "clock")
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addLayout(nav_lay)
        top.addStretch(1)
        top.addWidget(self.running)
        top.addSpacing(18)
        top.addWidget(self.b_gear)
        top.addSpacing(14)
        top.addWidget(self.avatar)
        top.addSpacing(40)
        top.addWidget(self.clock)
        self._tick_clock()
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start(5000)

        self.shelf = ProfileShelf()

        self.stack = QStackedWidget()
        self._pages = []
        tab_font = QFont(UI_FONT)
        tab_font.setPixelSize(21)
        tab_font.setWeight(QFont.DemiBold)
        pages = [
            ("home", self.home, None),
            ("profile", self.p_profile, PageHeader("profiles & classes",
                                                  "one profile per game or use case: classes, target, and models.")),
            ("deframer", self.p_defr, PageHeader("video → dataset",
                                                 "extract frames from a video, prune them, send them to the linked profile.",
                                                 extra=self.p_defr.link)),
            ("annotation", self.p_annot, PageHeader("annotate images",
                                                    "draw boxes manually, or review boxes proposed by the model.")),
            ("model", self.p_model, PageHeader("train a model",
                                               "name it, train to completion, compare quality, activate the best one.")),
            ("trigger", self.p_trig, PageHeader("trigger settings",
                                                "model, checklist, aim calibration, smoothing, and live test.")),
        ]
        for i, (label, page, header) in enumerate(pages):
            box = QWidget()
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(0)
            if header is not None:
                v.addWidget(header)
            v.addWidget(page, 1)
            self.stack.addWidget(box)
            self._pages.append(page)
            b = QPushButton(label)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            set_variant(b, "nav")
            b.setFixedWidth(QFontMetrics(tab_font).horizontalAdvance(label) + 6)
            self.nav.addButton(b, i)
            nav_lay.addWidget(b)
        self.nav.idClicked.connect(self._goto_index)

        self.bg = AppBackground()
        lay = QVBoxLayout(self.bg)
        lay.setContentsMargins(64, 22, 56, 6)
        lay.setSpacing(0)
        lay.addLayout(top)
        lay.addSpacing(20)
        lay.addWidget(self.shelf)
        lay.addSpacing(10)
        lay.addWidget(self.stack, 1)
        self._status = QStatusBar()
        self._status.setSizeGripEnabled(False)
        lay.addWidget(self._status)
        self.setCentralWidget(self.bg)

        self.shelf.selected.connect(self.open_profile)
        self.shelf.create.connect(self._new_profile)
        self.shelf.edit.connect(lambda _n: self.goto(self.p_profile))
        self.shelf.add_images.connect(self._add_images)
        self.shelf.start.connect(self._start_profile)
        self.shelf.cover.connect(self._edit_cover)
        self.home.start.connect(self._start_profile)
        self.home.action.connect(self._home_action)
        self.avatar.selected.connect(self.open_profile)
        self.avatar.created.connect(self._profile_created)
        self.b_gear.clicked.connect(lambda: self.goto(self.p_trig))
        self.p_profile.profile_created.connect(self._profile_created)
        self.p_profile.profile_renamed.connect(self._profile_renamed)
        self.p_annot.classes_changed.connect(self.p_profile.refresh_classes)
        self.p_annot.classes_changed.connect(self.p_trig.refresh)
        self.p_annot.classes_changed.connect(self.home.refresh)
        self.p_defr.pill.created.connect(lambda _n: self.p_profile.refresh_list(self.profile.name))
        self.p_defr.pill.created.connect(lambda _n: self.shelf.refresh())
        self.p_trig.pill.created.connect(lambda _n: self.p_profile.refresh_list(self.profile.name))
        self.p_trig.pill.created.connect(lambda _n: self.shelf.refresh())
        self.p_profile.profile_selected.connect(self.open_profile)
        self.p_profile.classes_changed.connect(self.p_annot.refresh_classes)
        self.p_profile.classes_changed.connect(self.p_trig.refresh)
        self.p_profile.classes_changed.connect(self.home.refresh)
        self.p_annot.images_changed.connect(lambda: self.p_model.isVisible() and self.p_model.refresh_stats())
        self.p_annot.images_changed.connect(self._refresh_visuals)
        self.p_defr.send_to_annotation.connect(self._from_deframer)
        self.p_model.labels_changed.connect(lambda: self.p_annot.refresh_list())
        self.p_model.model_updated.connect(self.p_profile.refresh_classes)
        self.p_model.model_updated.connect(self.p_trig.refresh)
        self.p_model.model_updated.connect(self._refresh_visuals)
        self.p_trig.models_changed.connect(self.p_model.refresh_stats)
        self.p_trig.profile_linked.connect(self._trigger_linked)
        self.p_trig.goto.connect(self._goto_fix)
        self.p_trig.record_requested.connect(self._record)
        self.p_trig.arm_toggled.connect(self._armed)
        self.p_trig.hotkeys_changed.connect(self._bind_hotkeys)
        self.bridge.recorded.connect(self.p_trig.recorded)
        self.bridge.toggle_arm.connect(lambda: self.p_trig.set_armed(not self.runtime.armed))
        self.bridge.image_added.connect(self._image_added)

        self.hub.bind("trigger", None, self.runtime.on_press, self.runtime.on_release)
        self.hub.bind("arm", None, self.bridge.toggle_arm.emit)
        self.hub.bind("shot", None, lambda: threading.Thread(target=self._screenshot, daemon=True).start())
        self.hub.start()
        self.runtime.start()

        names = Profile.list_all()
        if not names:
            Profile.create("default")
            names = ["default"]
        if start_profile and start_profile not in names:
            Profile.create(start_profile)
            names = Profile.list_all()
        edit = start_profile or _read(".last")
        self.open_profile(edit if edit in names else names[0])
        run = start_profile or _read(".trigger")
        self.p_trig.link_profile(run if run in names else self.profile.name)
        self.goto(self.p_trig if start_profile else self.home)

    def statusBar(self):
        return self._status

    def showEvent(self, ev):
        super().showEvent(ev)
        dark_titlebar(self)

    def goto(self, page):
        self._goto_index(self._pages.index(page))

    def _goto_index(self, idx):
        if self._pages[self.stack.currentIndex()] is self.p_annot and idx != self.stack.currentIndex():
            self.p_annot.flush()
        self.stack.setCurrentIndex(idx)
        self.nav.button(idx).setChecked(True)
        self.bg.set_strength(1.0 if self._pages[idx] is self.home else 0.14)
        if self._pages[idx] is self.p_model:
            self.p_model.refresh_stats()
        elif self._pages[idx] is self.home:
            self.home.refresh()

    def _home_action(self, key):
        if key == "images":
            self._add_images(self.profile.name)
        elif key == "cover":
            self._edit_cover(self.profile.name)
        elif key == "new":
            self._new_profile()
        else:
            self.goto({"edit": self.p_profile, "annotate": self.p_annot, "deframe": self.p_defr,
                       "train": self.p_model, "settings": self.p_trig}[key])

    def _goto_fix(self, key, profile_name):
        if profile_name:
            self.open_profile(profile_name)
        self.goto(self._page_keys[key])

    def open_profile(self, name):
        for page in (self.p_defr, self.p_trig):
            if page.profile is None or page.profile.is_stale():
                same = page.profile.name if page.profile else None
                page.link_profile(same if same in Profile.list_all() else name)
        if self.profile is not None and self.profile.name == name and not self.profile.is_stale():
            self._refresh_visuals()
            return
        self.p_annot.flush()
        self.profile = Profile.load(name)
        _write(".last", name)
        for page in (self.p_profile, self.p_annot, self.p_model, self.home):
            page.set_profile(self.profile)
        self._refresh_visuals()
        self.setWindowTitle(f"{brand.NAME} — {name.lower()}")

    def _profile_renamed(self, old, new):
        _write(".last", new)
        self.setWindowTitle(f"{brand.NAME} — {new.lower()}")
        if self.p_defr.profile and self.p_defr.profile.name == new:
            self.p_defr.pill.set_current(new)
        if self.p_trig.profile and self.p_trig.profile.name == new:
            self.p_trig.pill.set_current(new)
            _write(".trigger", new)
        self._armed(self.runtime.armed)
        self._refresh_visuals()

    def _refresh_visuals(self):
        name = self.profile.name
        rt = self.runtime
        self.home.refresh()
        self.home.set_running(bool(rt.armed and rt.profile and rt.profile.name == name))
        self._refresh_art()

    def _refresh_art(self):
        lk = self.profile.data["look"]
        self.shelf.set_current(self.profile.name)
        self.avatar.set_current(self.profile.name)
        self.bg.set_art(hero_art(self.profile), (lk["focus_x"], lk["focus_y"]), lk["dim"])

    def _edit_cover(self, name):
        self.open_profile(name)
        self.goto(self.home)
        dlg = CoverDialog(self.profile, self)
        dlg.changed.connect(self._refresh_art)
        dlg.exec()
        self._refresh_visuals()

    def _profile_created(self, name):
        self.p_profile.refresh_list(name)
        self.open_profile(name)
        self.p_defr.link_profile(name)
        self.p_trig.link_profile(name)
        self.statusBar().showMessage(f"profile '{name.lower()}' created: deframer and trigger linked to it", 5000)

    def _new_profile(self):
        name = ask_new_profile(self)
        if name:
            self._profile_created(name)

    def _add_images(self, name):
        self.open_profile(name)
        files, _ = QFileDialog.getOpenFileNames(self, f"add images to '{name.lower()}'", "",
                                                "images (*.png *.jpg *.jpeg *.bmp *.webp)")
        if not files:
            return
        paths = [self.profile.add_image_file(f) for f in files]
        self.p_annot.refresh_list(select=paths[0])
        self.p_model.refresh_stats()
        self._refresh_visuals()
        self.goto(self.p_annot)
        self.statusBar().showMessage(f"{len(paths)} image(s) added to '{name.lower()}'", 4000)

    def _start_profile(self, name):
        rt = self.runtime
        if rt.armed and rt.profile and rt.profile.name == name:
            self.p_trig.set_armed(False)
            return
        if self.p_trig.profile is None or self.p_trig.profile.name != name:
            self.p_trig.link_profile(name)
        self.p_trig.set_armed(True)

    def _tick_clock(self):
        self.clock.setText(time.strftime("%H:%M"))

    def _trigger_linked(self, name):
        self.runtime.set_profile(Profile.load(name))
        _write(".trigger", name)
        self._bind_hotkeys()
        self._armed(self.runtime.armed)

    def _bind_hotkeys(self):
        p = self.runtime.profile
        if not p:
            return
        t = p.data["trigger"]
        self.hub.set_spec("trigger", t["hotkey"])
        self.hub.set_spec("arm", t["arm_hotkey"])
        self.hub.set_spec("shot", t["screenshot_hotkey"])

    def _from_deframer(self, name, paths):
        self.open_profile(name)
        self.p_annot.refresh_list(select=paths[0])
        self.p_model.refresh_stats()
        self.goto(self.p_annot)
        self.p_annot.start_quick(paths[0])

    def _record(self, key):
        self.hub.record(lambda spec: self.bridge.recorded.emit(key, spec or ""))

    def _armed(self, on):
        self.runtime.set_armed(on)
        name = self.runtime.profile.name if self.runtime.profile else ""
        self.shelf.set_running(name if on else None)
        if self.profile is not None:
            self.home.set_running(on and name == self.profile.name)
        self.running.setText(f"●  running · {name.lower()}")
        self.running.setVisible(on)
        if on:
            self.statusBar().showMessage(f"trigger started with '{name.lower()}'", 3000)

    def _screenshot(self):
        p = self.runtime.profile
        if not p or not p.data["trigger"]["screenshot_enabled"]:
            return
        try:
            img = capture.grab_monitor(p.data["capture"]["monitor"])
            path = p.add_image_array(img)
            if p.data["trigger"]["screenshot_autolabel"]:
                try:
                    det = self.models.get(p)
                    if det:
                        autolabel_image(p, det, path, img)
                except Exception:
                    pass
            self.bridge.image_added.emit(str(path))
        except Exception:
            pass
        finally:
            capture.close_thread()

    def _image_added(self, path):
        self.statusBar().showMessage(f"capture added: {path.lower()}", 3000)
        self._refresh_visuals()
        if self.profile is self.runtime.profile:
            self.p_annot.refresh_list()
            self.p_model.refresh_stats()

    def closeEvent(self, ev):
        self.p_annot.flush()
        self.hub.stop()
        self.runtime.shutdown()
        self.p_defr.shutdown()
        self.p_annot.shutdown()
        self.p_model.stop_worker()
        self.models.clear()
        super().closeEvent(ev)
