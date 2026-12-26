import hashlib
import math
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QConicalGradient, QFont, QFontMetrics, QImage, QImageReader, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

from ..checks import ERR, readiness
from .theme import HERO_FONT, ICONS, rounded_menu, set_role, set_variant

_art = {}


def name_hue(name):
    return int(hashlib.md5(name.encode("utf-8")).hexdigest()[:4], 16) % 360


def look(profile):
    return profile.data["look"]


def profile_hue(profile):
    hue = look(profile).get("hue")
    return name_hue(profile.name) if hue is None else int(hue) % 360


def cover_path(profile):
    mode = look(profile).get("cover", "auto")
    if mode == "file":
        f = getattr(profile, "cover_preview", None) or profile.cover_file
        if f:
            return f
    if mode != "generated":
        imgs = profile.images()
        if imgs:
            return imgs[0]
    return None


def generated_art(hue):
    key = ("gen", hue)
    if key not in _art:
        _art[key] = _generated_art(hue)
    return _art[key]


def load_image(path, max_w=1800):
    path = Path(path)
    try:
        key = (str(path), path.stat().st_mtime_ns, max_w)
    except OSError:
        return None
    if key not in _art:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid() and size.width() > max_w:
            reader.setScaledSize(size * (max_w / size.width()))
        img = reader.read()
        for old in [k for k in _art if k[0] == key[0]]:
            del _art[old]
        _art[key] = QPixmap.fromImage(img) if not img.isNull() else None
    return _art[key]


def _generated_art(hue, w=1400, h=1000):
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    c, r = QPointF(w * 0.6, h * 0.46), h * 0.34
    cols = [QColor.fromHsl(hue, 210, 120), QColor.fromHsl((hue + 40) % 360, 200, 150),
            QColor.fromHsl((hue + 320) % 360, 190, 110)]
    cone = QConicalGradient(c, 35)
    for t, col in zip((0.0, 0.35, 0.7, 1.0), cols + cols[:1]):
        cone.setColorAt(t, col)
    p.setBrush(Qt.NoBrush)
    for width, alpha in ((260, 0.05), (170, 0.08), (110, 0.12), (64, 0.2), (34, 0.32), (14, 0.6), (4, 0.95)):
        p.setOpacity(alpha)
        p.setPen(QPen(cone, width))
        p.drawEllipse(c, r, r)
    p.setOpacity(1.0)
    p.setPen(Qt.NoPen)
    step = 13
    for y in range(0, h, step):
        for x in range(0, w, step):
            d = abs(math.hypot(x - c.x(), y - c.y()) - r)
            v = math.exp(-(d / (h * 0.16)) ** 2)
            if v < 0.06:
                continue
            col = QColor(cols[1])
            col.setAlphaF(min(1.0, 0.42 * v))
            p.setBrush(col)
            p.drawEllipse(QPointF(x, y), 0.45 * step * v, 0.45 * step * v)
    p.end()
    return QPixmap.fromImage(img)


def hero_art(profile):
    path = cover_path(profile)
    pm = load_image(path) if path else None
    return pm if pm is not None else generated_art(profile_hue(profile))


def _quality_label(meta):
    q, ep = meta.get("map50"), meta.get("epochs")
    if ep is not None and ep < 10:
        return "unusable"
    if q is None:
        return "unknown quality"
    if q < 0.4:
        return f"low {q:.0%}"
    if q < 0.7:
        return f"fair {q:.0%}"
    return f"good {q:.0%}"


class HomePage(QWidget):
    start = Signal(str)
    action = Signal(str)

    MENU = (("edit", "edit profile"), ("cover", "background image…"), ("images", "add images"),
            ("annotate", "annotate"),
            ("deframe", "extract video"), ("train", "train a model"), ("settings", "trigger settings"),
            (None, None), ("new", "new profile"))

    def __init__(self):
        super().__init__()
        self.profile = None
        self.tag = set_role(QLabel("guadalajara"), "tag")
        self.title = QLabel()
        self.title_font = QFont(HERO_FONT)
        self.title_font.setLetterSpacing(QFont.PercentageSpacing, 98)
        self.tagline = set_role(QLabel(), "tagline")
        self.b_play = QPushButton("start")
        self.b_play.setCursor(Qt.PointingHandCursor)
        set_variant(self.b_play, "hero")
        self.b_play.clicked.connect(lambda: self.profile and self.start.emit(self.profile.name))
        self.b_more = QPushButton(ICONS["more"])
        self.b_more.setCursor(Qt.PointingHandCursor)
        self.b_more.setToolTip("more actions")
        set_variant(self.b_more, "hero-round")
        self.b_more.clicked.connect(self._menu)
        self.status = set_role(QLabel(), "muted")
        self.status.setTextFormat(Qt.RichText)
        self.status.linkActivated.connect(lambda _l: self.action.emit("settings"))

        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        buttons.addWidget(self.b_play)
        buttons.addWidget(self.b_more)
        buttons.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 0, 0, 0)
        lay.setSpacing(0)
        lay.addStretch(1)
        lay.addWidget(self.tag, 0, Qt.AlignLeft)
        lay.addSpacing(8)
        lay.addWidget(self.title)
        lay.addSpacing(2)
        lay.addWidget(self.tagline)
        lay.addSpacing(30)
        lay.addLayout(buttons)
        lay.addSpacing(16)
        lay.addWidget(self.status)
        lay.addSpacing(54)

    def set_profile(self, profile):
        self.profile = profile
        self.refresh()

    def refresh(self):
        p = self.profile
        if p is None:
            return
        self._fit_title()
        target = p.data.get("target")
        parent = next((c["parent"] for c in p.data["classes"] if c["name"] == target), None)
        if target and parent:
            self.tagline.setText(f"targets '{target.lower()}' inside '{parent.lower()}'.")
        elif target:
            self.tagline.setText(f"targets '{target.lower()}'.")
        else:
            self.tagline.setText("choose a target class to get started.")
        errs = sum(1 for lvl, _t, _a in readiness(p) if lvl == ERR)
        model = p.active_model()
        parts = []
        if errs:
            parts.append(f'<span style="color:#facc15">●</span>&nbsp; {errs} issue{"s" if errs > 1 else ""} to fix '
                         f'before launching · <a href="settings" style="color:#ffffff; text-decoration:none">view →</a>')
        else:
            parts.append('<span style="color:#4ade80">●</span>&nbsp; ready to launch')
        if model:
            parts.append(f"model '{model['name'].lower()}' · quality {_quality_label(model['meta'])}")
        self.status.setText("&nbsp;&nbsp;·&nbsp;&nbsp;".join(parts))

    def set_running(self, on):
        self.b_play.setText("stop" if on else "start")
        set_variant(self.b_play, "hero-armed" if on else "hero")

    def _fit_title(self):
        if self.profile is None:
            return
        text = self.profile.name.lower()
        room = max(300, int(self.width() * 0.55))
        px = 92
        while px > 40:
            self.title_font.setPixelSize(px)
            if QFontMetrics(self.title_font).horizontalAdvance(text) <= room:
                break
            px -= 4
        self.title.setStyleSheet(f'color: #ffffff; font-family: "{HERO_FONT}"; font-size: {px}px;')
        self.title.setText(QFontMetrics(self.title_font).elidedText(text, Qt.ElideRight, room))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._fit_title()

    def _menu(self):
        m = rounded_menu(QMenu(self))
        for key, label in self.MENU:
            if key is None:
                m.addSeparator()
            else:
                m.addAction(label).triggered.connect(lambda _=False, k=key: self.action.emit(k))
        m.exec(self.b_more.mapToGlobal(QPointF(0, self.b_more.height() + 6).toPoint()))
