from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QLabel, QMenu, QScrollArea, QWidget

from ..profile import Profile
from .home_page import cover_path, generated_art, look, profile_hue
from .theme import ACCENT, HERO_FONT, ICON_FONT, ICONS, ProfilePill, rounded_menu, set_role

TILE, TILE_SEL, GAP = 76, 120, 8
_thumbs = {}


def _thumb(profile):
    path = cover_path(profile)
    if path is None:
        return None
    fx, fy = look(profile)["focus_x"], look(profile)["focus_y"]
    try:
        key = (str(path), path.stat().st_mtime_ns, fx, fy)
    except OSError:
        return None
    if key in _thumbs:
        return _thumbs[key]
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and min(size.width(), size.height()) > 0:
        k = 2 * TILE_SEL / min(size.width(), size.height())
        if k < 1:
            reader.setScaledSize(size * k)
    img = reader.read()
    if img.isNull():
        return None
    side = min(img.width(), img.height())
    img = img.copy(round((img.width() - side) * fx), round((img.height() - side) * fy), side, side)
    for old in [k for k in _thumbs if k[0] == key[0]]:
        del _thumbs[old]
    _thumbs[key] = QPixmap.fromImage(img)
    return _thumbs[key]


def _paint_generated(p, r, hue, letters, px):
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, QColor.fromHsl(hue, 70, 46))
    g.setColorAt(1, QColor.fromHsl(hue, 80, 16))
    p.fillRect(r, g)
    art = generated_art(hue)
    side = art.height() * 0.86
    p.drawPixmap(r, art, QRectF(art.width() * 0.6 - side / 2, art.height() * 0.46 - side / 2, side, side))
    f = QFont(HERO_FONT)
    f.setPixelSize(px)
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 240))
    p.drawText(r, Qt.AlignCenter, letters.lower())


class _Tile(QWidget):
    clicked = Signal()
    hovered = Signal(bool)

    RADIUS = 10

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.hover = False

    def enterEvent(self, ev):
        self.hover = True
        self.hovered.emit(True)
        self.update()

    def leaveEvent(self, ev):
        self.hover = False
        self.hovered.emit(False)
        self.update()

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.clicked.emit()

    def _ring(self, p, focused):
        if focused or self.hover:
            r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(232, 236, 243, 255 if focused else 130), 2))
            p.drawRoundedRect(r, self.RADIUS + 4, self.RADIUS + 4)


class ProfileTile(_Tile):
    def __init__(self, name):
        super().__init__()
        self.name = name
        self.selected = False
        self.running = False
        self.pix = None
        self.hue = 0
        self.setContextMenuPolicy(Qt.CustomContextMenu)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        clip = QPainterPath()
        clip.addRoundedRect(r, self.RADIUS, self.RADIUS)
        p.save()
        p.setClipPath(clip)
        if self.pix is not None:
            p.drawPixmap(r.toRect(), self.pix)
        else:
            _paint_generated(p, r, self.hue, self.name[:2].lower(), int(r.height() * 0.42))
        p.restore()
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, self.RADIUS, self.RADIUS)
        if self.running:
            p.setPen(QPen(QColor(255, 255, 255, 230), 1.5))
            p.setBrush(QColor(ACCENT[0]))
            p.drawEllipse(QPointF(r.right() - 9, r.top() + 9), 5, 5)
        self._ring(p, self.selected)


class ActionTile(_Tile):
    def __init__(self, kind, label, tip):
        super().__init__()
        self.kind, self.label, self.tip, self.armed = kind, label.lower(), tip.lower(), False
        self.setFixedSize(TILE, TILE)

    def set_state(self, kind, label, armed):
        self.kind, self.label, self.armed = kind, label.lower(), armed
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        if self.armed:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor(ACCENT[0]))
            g.setColorAt(0.55, QColor(ACCENT[1]))
            g.setColorAt(1, QColor(ACCENT[2]))
            p.setBrush(g)
        else:
            p.setBrush(QColor(38, 46, 64, 235) if self.hover else QColor(30, 37, 52, 220))
        p.setPen(QPen(QColor(255, 255, 255, 18), 1))
        p.drawRoundedRect(r, self.RADIUS, self.RADIUS)
        f = QFont(ICON_FONT)
        f.setPixelSize(24)
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.drawText(r, Qt.AlignCenter, ICONS[self.kind])
        self._ring(p, False)


class ProfileAvatar(ProfilePill):
    def __init__(self):
        super().__init__()
        self.setFixedSize(36, 36)

    def set_current(self, name):
        super().set_current(name)
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        clip = QPainterPath()
        clip.addEllipse(r)
        p.save()
        p.setClipPath(clip)
        name = self.current or "?"
        pix, hue = None, 0
        try:
            prof = Profile.load(name) if self.current else None
            if prof is not None:
                pix, hue = _thumb(prof), profile_hue(prof)
        except Exception:
            pass
        if pix is not None:
            p.drawPixmap(r.toRect(), pix)
        else:
            _paint_generated(p, r, hue, name[:1].lower(), 15)
        p.restore()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 200 if self.underMouse() else 40), 1.5))
        p.drawEllipse(r)
        p.setPen(QPen(QColor(27, 35, 55), 2))
        p.setBrush(QColor("#4ade80"))
        p.drawEllipse(QPointF(r.right() - 3, r.bottom() - 3), 4, 4)

    def enterEvent(self, ev):
        super().enterEvent(ev)
        self.update()

    def leaveEvent(self, ev):
        super().leaveEvent(ev)
        self.update()


class _Row(QWidget):
    def __init__(self, shelf):
        super().__init__()
        self.shelf = shelf
        self.title = set_role(QLabel(self), "caption")
        self.sub = set_role(QLabel(self), "muted")
        self.setFixedHeight(TILE + 56)

    def relayout(self):
        s = self.shelf
        x, sel_right = 0, None
        for t in s.tiles:
            if t.selected:
                t.setGeometry(x, 0, TILE_SEL, TILE_SEL)
                sel_right = x + TILE_SEL
                x += TILE_SEL + GAP
            else:
                t.setGeometry(x, 4, TILE, TILE)
                x += TILE + GAP
        x += 10
        for a in s.actions:
            a.move(x, 4)
            x += TILE + GAP
        end = x - GAP
        cap_x = (sel_right if sel_right is not None else 0) + 10
        width = max(360, end - cap_x)
        self.title.setGeometry(cap_x, TILE + 10, width, 26)
        self.sub.setGeometry(cap_x, TILE + 36, width, 18)
        self.setMinimumWidth(max(end, cap_x + 360))


class ProfileShelf(QScrollArea):
    selected = Signal(str)
    start = Signal(str)
    edit = Signal(str)
    add_images = Signal(str)
    cover = Signal(str)
    create = Signal()

    def __init__(self):
        super().__init__()
        self.current = None
        self.running = None
        self.info = ""
        self.hovered = None
        self.tiles = []
        self.row = _Row(self)
        self.row.setObjectName("clear")
        self.a_start = ActionTile("play", "start", "launch the trigger with this profile (f8)")
        self.a_edit = ActionTile("edit", "edit", "classes, target and profile settings")
        self.a_imgs = ActionTile("image", "add images", "import images into this profile, then annotate them")
        self.a_new = ActionTile("plus", "new profile", "one profile per game or use case")
        self.actions = [self.a_start, self.a_edit, self.a_imgs, self.a_new]
        for a in self.actions:
            a.setParent(self.row)
            a.hovered.connect(lambda on, a=a: self._hover((a.label, a.tip) if on else None))
        self.a_start.clicked.connect(lambda: self.current and self.start.emit(self.current))
        self.a_edit.clicked.connect(lambda: self.current and self.edit.emit(self.current))
        self.a_imgs.clicked.connect(lambda: self.current and self.add_images.emit(self.current))
        self.a_new.clicked.connect(self.create.emit)
        self.setWidget(self.row)
        self.setWidgetResizable(False)
        self.setFrameShape(QScrollArea.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.viewport().setObjectName("clear")
        self.setFixedHeight(self.row.height())

    def wheelEvent(self, ev):
        bar = self.horizontalScrollBar()
        bar.setValue(bar.value() - ev.angleDelta().y())

    def set_current(self, name):
        self.current = name
        self.refresh()

    def set_running(self, name):
        self.running = name
        self.refresh()

    def _tile_menu(self, tile, pos):
        m = rounded_menu(QMenu(self))
        m.addAction("background image…").triggered.connect(lambda: self.cover.emit(tile.name))
        m.addAction("edit profile").triggered.connect(lambda: self.edit.emit(tile.name))
        m.addAction("add images").triggered.connect(lambda: self.add_images.emit(tile.name))
        m.addSeparator()
        on = self.running == tile.name
        m.addAction("stop" if on else "start").triggered.connect(lambda: self.start.emit(tile.name))
        m.exec(tile.mapToGlobal(pos))

    def _hover(self, label_tip):
        self.hovered = label_tip
        self._caption()

    def _caption(self):
        if self.hovered:
            self.row.title.setText(self.hovered[0].lower())
            self.row.sub.setText(self.hovered[1].lower())
        else:
            on = self.running is not None and self.running == self.current
            self.row.title.setText((self.current or "").lower())
            self.row.sub.setText((self.info + ("  ·  running" if on else "")).lower())

    def refresh(self):
        names = Profile.list_all()
        if [t.name for t in self.tiles] != names:
            for t in self.tiles:
                t.deleteLater()
            self.tiles = []
            self.hovered = None
            for n in names:
                t = ProfileTile(n)
                t.setParent(self.row)
                t.clicked.connect(lambda n=n: self.selected.emit(n))
                t.hovered.connect(lambda on, n=n: self._hover((n.lower(), "click: show · right click: more") if on
                                                              else None))
                t.customContextMenuRequested.connect(lambda pos, t=t: self._tile_menu(t, pos))
                t.show()
                self.tiles.append(t)
        self.info = ""
        for t in self.tiles:
            t.selected = t.name == self.current
            t.running = t.name == self.running
            try:
                prof = Profile.load(t.name)
                t.pix = _thumb(prof)
                t.hue = profile_hue(prof)
                if t.selected:
                    model = prof.active_model()
                    n = len(prof.images())
                    self.info = f"{n} image{'s' if n > 1 else ''}  ·  " + (
                        f"model '{model['name'].lower()}'" if model else "no model")
            except Exception:
                t.pix = None
            t.update()
        on = self.running is not None and self.running == self.current
        self.a_start.set_state("stop" if on else "play", "stop" if on else "start", on)
        self._caption()
        self.row.relayout()
        self.row.resize(self.row.minimumWidth(), self.row.height())
        sel = next((t for t in self.tiles if t.selected), None)
        if sel is not None:
            QTimer.singleShot(0, lambda: self.ensureWidgetVisible(sel, 40, 0))
