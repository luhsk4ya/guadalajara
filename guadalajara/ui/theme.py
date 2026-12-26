import ctypes
import tempfile
from ctypes import wintypes
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QIcon, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QInputDialog, QLabel, QMenu, QMessageBox, QSizePolicy,
                               QSlider, QToolButton, QVBoxLayout, QWidget)

from ..profile import Profile
from . import brand

BODY_FONT = "Segoe UI Variable Text"
UI_FONT = "Segoe UI Variable Display"
HERO_FONT = "Bahnschrift SemiBold Condensed"
ICON_FONT = "Segoe Fluent Icons"
MONO_FONT = "Cascadia Mono"
TEXT = "#f4f6fb"
MUTED = "#9aa3b5"
HINT = "#636c80"
LINE = "rgba(255,255,255,0.07)"
LINE_STRONG = "rgba(255,255,255,0.14)"
ACCENT = ("#e5354f", "#f0679c", "#a64be0")
BLUE = "#4f8cff"
BG_TOP, BG_BOTTOM = "#1b2337", "#0a0e18"
POPUP_BG = "#161d2d"
CARD_BG = "rgba(255,255,255,0.05)"
ICONS = {"play": "", "stop": "", "edit": "", "image": "", "plus": "",
         "gear": "", "more": "", "search": ""}

_SVGS = {
    "chev_down": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><path d="M2.5 4.5 6 8l3.5-3.5" '
                 'fill="none" stroke="#a9b4ca" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "chev_up": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><path d="M2.5 7.5 6 4l3.5 3.5" '
               'fill="none" stroke="#a9b4ca" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "check": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><path d="M2.5 6.2 5 8.6l4.6-5" '
             'fill="none" stroke="#0b1222" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
}


def _ui_icons():
    base = brand.ASSETS / "ui"
    out = {}
    fallback = None
    for name, svg in _SVGS.items():
        f = base / f"{name}.svg"
        if not f.exists():
            if fallback is None:
                fallback = Path(tempfile.gettempdir()) / "guadalajara_ui"
                fallback.mkdir(parents=True, exist_ok=True)
            f = fallback / f"{name}.svg"
            if not f.exists() or f.read_text(encoding="utf-8") != svg:
                f.write_text(svg, encoding="utf-8")
        out[name] = f.as_posix()
    return out


def stylesheet():
    i = _ui_icons()
    a0, a1, a2 = ACCENT
    return f"""
* {{ font-family: "{BODY_FONT}"; }}
QWidget {{ color: {TEXT}; font-size: 13px; }}
QMainWindow {{ background: {BG_BOTTOM}; }}
QDialog, QMessageBox, QInputDialog, QFileDialog {{ background: {POPUP_BG}; }}
QLabel {{ background: transparent; }}
QScrollArea {{ background: transparent; border: none; }}
#clear {{ background: transparent; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="hint"] {{ color: {HINT}; font-size: 12px; }}
QLabel[role="section"] {{ color: #c3cbdb; font-weight: 600; }}
QLabel[role="clock"] {{ color: {TEXT}; font-family: "{UI_FONT}"; font-size: 21px; }}
QLabel[role="running"] {{ color: #ffffff; background: rgba(229,53,79,0.22); border: 1px solid rgba(240,103,156,0.55);
    border-radius: 13px; padding: 3px 12px; font-weight: 600; }}
QLabel[role="tag"] {{ color: #ffffff; background: {a0}; font-family: "{UI_FONT}"; font-size: 11px; font-weight: 800;
    letter-spacing: 1px; padding: 2px 6px; border-radius: 2px; }}
QLabel[role="tagline"] {{ color: #e9edf5; font-family: "{UI_FONT}"; font-size: 18px; }}
QLabel[role="caption"] {{ color: #ffffff; font-family: "{UI_FONT}"; font-size: 18px; }}
QToolTip {{ background: {POPUP_BG}; color: {TEXT}; border: 1px solid {LINE_STRONG}; border-radius: 8px; padding: 6px 8px; }}

QPushButton {{
    background: rgba(255,255,255,0.10); border: 2px solid transparent; border-radius: 18px; padding: 6px 18px;
    min-height: 20px; color: {TEXT};
}}
QPushButton:hover {{ background: rgba(255,255,255,0.17); border-color: rgba(255,255,255,0.55); }}
QPushButton:pressed {{ background: rgba(255,255,255,0.06); }}
QPushButton:disabled {{ color: #4f5a70; background: rgba(255,255,255,0.04); }}
QPushButton[variant="primary"] {{ background: #ffffff; color: #0b1222; font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: #ffffff; border-color: rgba(255,255,255,0.35); }}
QPushButton[variant="primary"]:pressed {{ background: #d9e0ee; }}
QPushButton[variant="primary"]:disabled {{ background: rgba(255,255,255,0.08); color: #5f6b85; }}
QPushButton[variant="armed"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {a0}, stop:0.55 {a1}, stop:1 {a2});
    color: #ffffff; border-color: rgba(255,255,255,0.45); font-weight: 700;
}}
QPushButton[variant="nav"] {{
    background: transparent; border: none; color: rgba(255,255,255,0.62); border-radius: 0; padding: 4px 1px;
    font-family: "{UI_FONT}"; font-size: 21px; font-weight: 400; min-height: 32px;
}}
QPushButton[variant="nav"]:hover {{ background: transparent; color: #ffffff; }}
QPushButton[variant="nav"]:checked {{ color: #ffffff; font-weight: 600; }}
QPushButton[variant="hero"] {{
    background: rgba(255,255,255,0.20); border: 2px solid transparent; border-radius: 24px; padding: 0 20px;
    min-height: 44px; min-width: 176px; font-family: "{UI_FONT}"; font-size: 18px; font-weight: 600; color: #ffffff;
}}
QPushButton[variant="hero"]:hover {{ background: #ffffff; color: #111622; border-color: rgba(255,255,255,0.35); }}
QPushButton[variant="hero"]:pressed {{ background: #dfe4ee; }}
QPushButton[variant="hero-armed"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {a0}, stop:0.55 {a1}, stop:1 {a2});
    border: 2px solid rgba(255,255,255,0.45); border-radius: 24px; padding: 0 20px; min-height: 44px; min-width: 176px;
    font-family: "{UI_FONT}"; font-size: 18px; font-weight: 700; color: #ffffff;
}}
QPushButton[variant="hero-round"] {{
    background: rgba(255,255,255,0.20); border: 2px solid transparent; border-radius: 24px; padding: 0;
    min-width: 48px; max-width: 48px; min-height: 48px; max-height: 48px;
    font-family: "{ICON_FONT}"; font-size: 18px; color: #ffffff;
}}
QPushButton[variant="hero-round"]:hover {{ background: #ffffff; color: #111622; }}
QPushButton[variant="seg"] {{ background: rgba(255,255,255,0.08); border-radius: 16px; padding: 5px 14px; }}
QPushButton[variant="seg"]:checked {{ background: #ffffff; color: #111622; }}
QToolButton[variant="icon"] {{ background: transparent; border: none; border-radius: 18px; color: #ffffff;
    font-family: "{ICON_FONT}"; font-size: 20px; min-width: 36px; min-height: 36px; }}
QToolButton[variant="icon"]:hover {{ background: rgba(255,255,255,0.12); }}
QToolButton[variant="icon"]::menu-indicator {{ image: none; width: 0; }}
QPushButton[size="lg"] {{ border-radius: 22px; padding: 9px 22px; min-height: 24px; font-size: 15px; }}

QToolButton#pill {{
    background: rgba(255,255,255,0.08); border: 2px solid transparent; border-radius: 16px;
    padding: 5px 30px 5px 10px; color: {TEXT};
}}
QToolButton#pill:hover {{ border-color: rgba(255,255,255,0.55); background: rgba(255,255,255,0.14); }}
QToolButton#pill::menu-indicator {{
    image: url({i['chev_down']}); subcontrol-origin: padding; subcontrol-position: center right; width: 11px; height: 11px; right: 10px;
}}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.08); border-radius: 10px;
    padding: 5px 10px; selection-background-color: rgba(79,140,255,0.45); selection-color: #fff;
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: rgba(255,255,255,0.55); }}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: rgba(255,255,255,0.28); }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url({i['chev_down']}); width: 11px; height: 11px; }}
QComboBox QAbstractItemView {{
    background: {POPUP_BG}; border: 1px solid {LINE_STRONG}; padding: 4px; outline: 0;
    selection-background-color: rgba(255,255,255,0.12); selection-color: #fff;
}}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 20px; border: none; background: transparent; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
QAbstractSpinBox::up-arrow {{ image: url({i['chev_up']}); width: 9px; height: 9px; }}
QAbstractSpinBox::down-arrow {{ image: url({i['chev_down']}); width: 9px; height: 9px; }}
QPlainTextEdit[role="log"] {{ font-family: "{MONO_FONT}"; font-size: 12px; color: #b4bfd4; background: rgba(0,0,0,0.30); border-radius: 14px; padding: 10px; }}

QSlider {{ background: transparent; min-height: 22px; }}
QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: rgba(255,255,255,0.14); }}
QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: #ffffff; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: #ffffff; }}
QSlider::handle:horizontal:hover {{ background: #dce7ff; }}
QLabel[role="value"] {{ color: {TEXT}; font-family: "{MONO_FONT}"; font-size: 12px; background: rgba(255,255,255,0.07);
    border-radius: 8px; padding: 2px 6px; }}

QCheckBox {{ spacing: 9px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid rgba(255,255,255,0.30); background: rgba(255,255,255,0.05); }}
QCheckBox::indicator:hover {{ border-color: rgba(255,255,255,0.6); }}
QCheckBox::indicator:checked {{ background: #ffffff; border-color: #ffffff; image: url({i['check']}); }}

QListWidget, QTableWidget {{
    background: {CARD_BG}; border: 1px solid {LINE}; border-radius: 16px; padding: 6px; outline: 0;
}}
QListWidget::item {{ padding: 6px 8px; border-radius: 9px; }}
QListWidget::item:hover {{ background: rgba(255,255,255,0.06); }}
QListWidget::item:selected {{ background: rgba(255,255,255,0.13); color: #ffffff; }}
QListWidget#frames::item {{ border: 1px solid transparent; border-radius: 10px; color: {MUTED}; }}
QListWidget#frames::item:selected {{ background: rgba(229,53,79,0.28); border: 1px solid {a1}; color: #fff; }}
QTableWidget {{ gridline-color: rgba(255,255,255,0.05); }}
QTableWidget::item {{ padding: 4px; }}
QTableWidget::item:selected {{ background: rgba(255,255,255,0.12); }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: transparent; color: {MUTED}; border: none; border-bottom: 1px solid {LINE}; padding: 6px; font-weight: 600; }}
QTableCornerButton::section {{ background: transparent; border: none; }}

QGroupBox {{
    background: {CARD_BG}; border: 1px solid {LINE}; border-radius: 18px; margin-top: 26px; padding: 16px 14px 12px 14px;
}}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 8px; padding: 0 4px; color: #dfe5f1;
    font-weight: 600; font-size: 14px; }}
QFrame#card {{ background: {CARD_BG}; border: 1px solid {LINE}; border-radius: 18px; }}
QFrame#quickbar {{ background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; }}

QProgressBar {{ background: rgba(255,255,255,0.10); border: none; border-radius: 3px; max-height: 6px; min-height: 6px; color: transparent; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {BLUE}, stop:1 #ffffff); border-radius: 3px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 6px 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 0 6px; }}
QScrollBar::handle {{ background: rgba(255,255,255,0.14); border-radius: 3px; }}
QScrollBar::handle:vertical {{ min-height: 30px; }}
QScrollBar::handle:horizontal {{ min-width: 30px; }}
QScrollBar::handle:hover {{ background: rgba(255,255,255,0.30); }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: 10px; }}

QMenu {{ background: {POPUP_BG}; border: 1px solid {LINE_STRONG}; border-radius: 14px; padding: 6px; }}
QMenu::item {{ padding: 7px 28px 7px 12px; border-radius: 9px; background: transparent; }}
QMenu::item:selected {{ background: rgba(255,255,255,0.10); }}
QMenu::item:disabled {{ color: {HINT}; font-size: 11px; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 6px; }}
QMenu::indicator:checked {{ image: url({i['chev_down']}); }}
QStatusBar {{ background: transparent; color: {MUTED}; }}
QStatusBar::item {{ border: none; }}
"""


def apply(app):
    f = QFont(BODY_FONT)
    f.setPixelSize(13)
    f.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(f)
    app.setStyleSheet(stylesheet())
    app.setWindowIcon(brand.app_icon())


def set_variant(widget, variant):
    widget.setProperty("variant", variant)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def set_role(label, role):
    label.setProperty("role", role)
    return label


def show_info(parent, title, text):
    box = QMessageBox(parent)
    box.setWindowTitle(title.lower())
    box.setText(text.lower())
    box.addButton("ok", QMessageBox.AcceptRole)
    box.exec()


def show_warn(parent, title, text):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Warning)
    box.setWindowTitle(title.lower())
    box.setText(text.lower())
    box.addButton("ok", QMessageBox.AcceptRole)
    box.exec()


def ask_yes_no(parent, title, text, default_no=False, yes_label="yes", no_label="no"):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle(title.lower())
    box.setText(text.lower())
    b_yes = box.addButton(yes_label.lower(), QMessageBox.YesRole)
    b_no = box.addButton(no_label.lower(), QMessageBox.NoRole)
    box.setDefaultButton(b_no if default_no else b_yes)
    box.exec()
    return box.clickedButton() is b_yes


def ask_text(parent, title, label, text=""):
    dlg = QInputDialog(parent)
    dlg.setWindowTitle(title.lower())
    dlg.setLabelText(label.lower())
    dlg.setTextValue(text)
    dlg.setOkButtonText("ok")
    dlg.setCancelButtonText("cancel")
    ok = dlg.exec() == QInputDialog.Accepted
    return dlg.textValue(), ok


def dark_titlebar(widget):
    try:
        hwnd = wintypes.HWND(int(widget.winId()))
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
        dwm.DwmSetWindowAttribute.restype = ctypes.c_long
        on = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), 4)
        color = ctypes.c_int(0x0037231b)
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(color), 4)
    except Exception:
        pass


def rounded_menu(menu):
    menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WA_TranslucentBackground)
    return menu


def _grain(size=256, seed=3):
    rng = np.random.default_rng(seed)
    a = rng.integers(0, 11, (size, size), dtype=np.uint8)
    v = rng.integers(0, 2, (size, size), dtype=np.uint8) * 255
    rgba = np.dstack([v, v, v, a])
    rgba[..., :3] = (rgba[..., :3].astype(np.uint16) * rgba[..., 3:4] // 255).astype(np.uint8)
    return QImage(np.ascontiguousarray(rgba).data, size, size, 4 * size, QImage.Format_RGBA8888_Premultiplied).copy()


class AppBackground(QWidget):
    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_StyledBackground, False)
        self._cache = None
        self._grain = _grain()
        self.art = None
        self.strength = 1.0
        self.focus = (0.5, 0.35)
        self.dim = 0.27

    def set_art(self, pixmap, focus=(0.5, 0.35), dim=0.27):
        if pixmap is self.art and tuple(focus) == self.focus and dim == self.dim:
            return
        self.art, self.focus, self.dim = pixmap, tuple(focus), dim
        self._cache = None
        self.update()

    def set_strength(self, strength):
        if strength != self.strength:
            self.strength = strength
            self._cache = None
            self.update()

    def resizeEvent(self, ev):
        self._cache = None
        super().resizeEvent(ev)

    def _art_layer(self, w, h, dpr):
        art = self.art
        region = QRectF(w * 0.36, 0, w * 0.64, h)
        k = max(region.width() / art.width(), region.height() / art.height())
        dw, dh = art.width() * k, art.height() * k
        fx, fy = self.focus
        dest = QRectF(region.left() - (dw - region.width()) * fx, -(dh - h) * fy, dw, dh)
        layer = QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
        layer.setDevicePixelRatio(dpr)
        layer.fill(Qt.transparent)
        p = QPainter(layer)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.drawPixmap(dest, art, QRectF(art.rect()))
        p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
        p.fillRect(QRectF(0, 0, w, h), QColor(14, 20, 36, int(255 * min(max(self.dim, 0.0), 0.95))))
        p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        fade_x = QLinearGradient(region.left(), 0, region.left() + region.width() * 0.5, 0)
        fade_x.setColorAt(0, QColor(0, 0, 0, 0))
        fade_x.setColorAt(1, QColor(0, 0, 0, 255))
        p.fillRect(QRectF(0, 0, w, h), fade_x)
        fade_y = QLinearGradient(0, h * 0.62, 0, h)
        fade_y.setColorAt(0, QColor(0, 0, 0, 255))
        fade_y.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(0, 0, w, h), fade_y)
        p.end()
        return layer

    def _render(self):
        w, h = max(1, self.width()), max(1, self.height())
        dpr = self.devicePixelRatioF()
        pm = QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
        pm.setDevicePixelRatio(dpr)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        base = QLinearGradient(0, 0, w * 0.25, h)
        base.setColorAt(0, QColor(BG_TOP))
        base.setColorAt(1, QColor(BG_BOTTOM))
        p.fillRect(self.rect(), base)
        glow = QRadialGradient(QPointF(w * 0.7, h * 0.3), max(w, h) * 0.6)
        glow.setColorAt(0, QColor(80, 100, 150, 46))
        glow.setColorAt(1, QColor(80, 100, 150, 0))
        p.fillRect(self.rect(), glow)
        if self.art is not None and not self.art.isNull() and self.art.width() > 0 and self.art.height() > 0 and self.strength > 0:
            p.setOpacity(self.strength)
            p.drawPixmap(0, 0, self._art_layer(w, h, dpr))
            p.setOpacity(1.0)
        p.drawTiledPixmap(self.rect(), QPixmap.fromImage(self._grain))
        vign = QRadialGradient(QPointF(w / 2, h / 2), max(w, h) * 0.85)
        vign.setColorAt(0.6, QColor(0, 0, 0, 0))
        vign.setColorAt(1, QColor(0, 0, 0, 90))
        p.fillRect(self.rect(), vign)
        p.end()
        return pm

    def paintEvent(self, ev):
        dpr = self.devicePixelRatioF()
        target = QSize(max(1, int(max(1, self.width()) * dpr)), max(1, int(max(1, self.height()) * dpr)))
        if self._cache is None or self._cache.size() != target:
            self._cache = self._render()
        QPainter(self).drawPixmap(0, 0, self._cache)


class GradientTitle(QWidget):
    def __init__(self, text, px=34):
        super().__init__()
        self.text = text.lower()
        self.font_ = QFont(brand.DISPLAY_FONT)
        self.font_.setPixelSize(px)
        self.font_.setWeight(QFont.DemiBold)
        self.font_.setLetterSpacing(QFont.PercentageSpacing, 97)
        self.set_text(text)

    def set_text(self, text):
        self.text = text.lower()
        fm = QFontMetricsF(self.font_)
        self.setFixedHeight(int(fm.height() + 2))
        self.setMinimumWidth(int(fm.horizontalAdvance(self.text) + 8))
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        fm = QFontMetricsF(self.font_)
        path = QPainterPath()
        path.addText(0, fm.ascent(), self.font_, self.text)
        br = path.boundingRect()
        g = QLinearGradient(br.topLeft(), QPointF(br.right(), br.bottom() + br.height()))
        g.setColorAt(0, QColor("#ffffff"))
        g.setColorAt(0.6, QColor("#e6ecf7"))
        g.setColorAt(1, QColor("#9fb0cf"))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawPath(path)


class StatTile(QFrame):
    def __init__(self, label):
        super().__init__()
        self.setObjectName("card")
        self.setMinimumHeight(96)
        self.value = GradientTitle("—", 30)
        self.caption = set_role(QLabel(label.lower()), "hint")
        self.sub = set_role(QLabel(), "muted")
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 12, 18, 12)
        v.setSpacing(2)
        v.addWidget(self.caption)
        v.addWidget(self.value)
        v.addWidget(self.sub)

    def set_value(self, value, sub=""):
        self.value.set_text(str(value).lower())
        self.sub.setText(sub.lower())


class PageHeader(QWidget):
    def __init__(self, title, subtitle, extra=None):
        super().__init__()
        left = QVBoxLayout()
        left.setSpacing(4)
        left.setContentsMargins(0, 0, 0, 0)
        left.addWidget(GradientTitle(title.lower(), 26))
        left.addWidget(set_role(QLabel(subtitle.lower()), "muted"))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 0, 2, 12)
        lay.addLayout(left)
        lay.addStretch(1)
        if extra is not None:
            lay.addWidget(extra, 0, Qt.AlignBottom)


class _Slider(QSlider):
    def wheelEvent(self, ev):
        if self.hasFocus():
            super().wheelEvent(ev)
        else:
            ev.ignore()


class SliderField(QWidget):
    valueChanged = Signal(float)

    def __init__(self, lo, hi, step, decimals=0, suffix=""):
        super().__init__()
        self.decimals, self.suffix = decimals, suffix.lower()
        self.scale = 10 ** decimals
        self.slider = _Slider(Qt.Horizontal)
        self.slider.setFocusPolicy(Qt.StrongFocus)
        self.slider.setCursor(Qt.PointingHandCursor)
        self.slider.setRange(round(lo * self.scale), round(hi * self.scale))
        self.slider.setSingleStep(max(1, round(step * self.scale)))
        self.slider.setPageStep(max(1, round(step * self.scale * 5)))
        self.chip = set_role(QLabel(), "value")
        self.chip.setAlignment(Qt.AlignCenter)
        self.chip.setMinimumWidth(68)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.chip)
        self.slider.valueChanged.connect(self._changed)
        self._sync()

    def value(self):
        v = self.slider.value() / self.scale
        return int(round(v)) if self.decimals == 0 else round(v, self.decimals)

    def setValue(self, v):
        self.slider.setValue(round(float(v) * self.scale))
        self._sync()

    def setToolTip(self, text):
        text = text.lower()
        super().setToolTip(text)
        self.slider.setToolTip(text)

    def _sync(self):
        self.chip.setText(f"{self.value():.{self.decimals}f}{self.suffix}")

    def _changed(self, _v):
        self._sync()
        self.valueChanged.emit(self.value())


def ask_new_profile(parent):
    name, ok = ask_text(parent, "new profile", "profile name:")
    name = name.strip()
    if not ok or not name or name.startswith(".") or name.endswith(".") or any(ch in name for ch in '\\/:*?"<>|'):
        return None
    try:
        Profile.create(name)
    except ValueError:
        pass
    return name


def _target_icon():
    pm = QPixmap(32, 32)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#d6deec"), 1.4))
    p.drawEllipse(QPointF(8, 8), 5.5, 5.5)
    for a, b in (((8, 0.8), (8, 3.6)), ((8, 12.4), (8, 15.2)), ((0.8, 8), (3.6, 8)), ((12.4, 8), (15.2, 8))):
        p.drawLine(QPointF(*a), QPointF(*b))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("white"))
    p.drawEllipse(QPointF(8, 8), 1.7, 1.7)
    p.end()
    return QIcon(pm)


class ProfilePill(QToolButton):
    selected = Signal(str)
    created = Signal(str)

    def __init__(self, prefix=""):
        super().__init__()
        self.setObjectName("pill")
        self.prefix = prefix.lower()
        self.current = None
        self.setPopupMode(QToolButton.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setIcon(_target_icon())
        self.setIconSize(QSize(16, 16))
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        menu = rounded_menu(QMenu(self))
        menu.aboutToShow.connect(self._fill)
        self.setMenu(menu)

    def set_current(self, name):
        self.current = name
        self.setText(f"{self.prefix}{name.lower()}")

    def _fill(self):
        m = self.menu()
        m.clear()
        m.addAction("profiles").setEnabled(False)
        for n in Profile.list_all():
            act = m.addAction(("●  " if n == self.current else "     ") + n.lower())
            act.triggered.connect(lambda _=False, n=n: self.selected.emit(n))
        m.addSeparator()
        m.addAction("＋  new profile…").triggered.connect(self._create)

    def _create(self):
        name = ask_new_profile(self.window())
        if name:
            self.created.emit(name)
            self.selected.emit(name)
