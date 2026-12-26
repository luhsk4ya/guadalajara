from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QIcon, QImage, QPainter, QPainterPath, QPixmap,
                           QPolygonF, QTransform)

from ..paths import ASSETS_DIR

ASSETS = ASSETS_DIR
DISPLAY_FONT = "Segoe UI Variable Display"
NAME = "guadalajara"
TAG = "vision"


def mark_path(size=100.0):
    outer = QPainterPath()
    outer.addEllipse(QRectF(4, 4, 92, 92))
    inner = QPainterPath()
    inner.addEllipse(QRectF(26, 26, 48, 48))
    ring = outer.subtracted(inner)
    wedge = QPainterPath()
    wedge.addPolygon(QPolygonF([
        QPointF(50, 46),
        QPointF(108, 46),
        QPointF(108, -4),
        QPointF(80, -4),
    ]))
    wedge.closeSubpath()
    arc = ring.subtracted(wedge)
    bar = QPainterPath()
    bar.addRect(QRectF(50, 46, 50, 20))
    bar = bar.intersected(outer)
    out = arc.united(bar)
    return QTransform.fromScale(size / 100, size / 100).map(out)


def wordmark_font(px):
    f = QFont(DISPLAY_FONT)
    f.setPixelSize(int(px))
    f.setWeight(QFont.Bold)
    f.setLetterSpacing(QFont.PercentageSpacing, 96)
    return f


def tag_font(px):
    f = QFont(DISPLAY_FONT)
    f.setPixelSize(max(1, int(px)))
    f.setWeight(QFont.DemiBold)
    f.setLetterSpacing(QFont.PercentageSpacing, 112)
    return f


def logo_path(cap=100.0, tag=True):
    font = wordmark_font(cap / 0.70)
    fm = QFontMetricsF(font)
    cap_h = fm.capHeight()
    mark = mark_path(cap_h)
    path = QPainterPath()
    path.addPath(mark)
    x = cap_h * 1.32
    word = QPainterPath()
    word.addText(x, cap_h, font, NAME)
    path.addPath(word)
    if tag:
        tf = tag_font(cap_h * 0.30)
        tx = word.boundingRect().right() + cap_h * 0.16
        t = QPainterPath()
        t.addText(tx, cap_h, tf, TAG)
        path.addPath(t)
    return path


def paint_path(painter, path, rect, color=QColor("white"), align=Qt.AlignCenter):
    br = path.boundingRect()
    if br.width() <= 0 or br.height() <= 0:
        return
    s = min(rect.width() / br.width(), rect.height() / br.height())
    w, h = br.width() * s, br.height() * s
    x = rect.left() if align & Qt.AlignLeft else rect.center().x() - w / 2
    y = rect.center().y() - h / 2
    t = QTransform()
    t.translate(x, y)
    t.scale(s, s)
    t.translate(-br.left(), -br.top())
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawPath(t.map(path))
    painter.restore()


def app_icon():
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(QPixmap.fromImage(icon_image(s)))
    return icon


def icon_image(s):
    img = QImage(s, s, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#0a0a0a"))
    p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.22, s * 0.22)
    pad = s * 0.22
    paint_path(p, mark_path(), QRectF(pad, pad, s - 2 * pad, s - 2 * pad))
    p.end()
    return img
