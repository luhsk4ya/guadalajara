from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView

PALETTE = ["#f87171", "#4ade80", "#facc15", "#60a5fa", "#fb923c",
           "#c084fc", "#22d3ee", "#f472b6", "#a3e635", "#e5e5e5"]


def class_color(i):
    return QColor(PALETTE[i % len(PALETTE)])


_CURSORS = {"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor, "tr": Qt.SizeBDiagCursor,
            "bl": Qt.SizeBDiagCursor, "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
            "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor}


class BoxItem(QGraphicsRectItem):
    EDGE = 7

    def __init__(self, rect, cls, names, pending=False, on_change=None):
        super().__init__(rect)
        self.cls, self.names, self.pending = cls, names, pending
        self.on_change = on_change
        self._resize = None
        self._orig_rect = None
        self._orig_pos = None
        self.setFlags(QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemIsMovable)
        self.setAcceptHoverEvents(True)

    def scene_rect(self):
        return self.mapRectToScene(self.rect()).normalized()

    def _scale(self):
        views = self.scene().views() if self.scene() else []
        return views[0].transform().m11() if views else 1.0

    def _edges(self, pos):
        r, t = self.rect(), self.EDGE / max(self._scale(), 1e-3)
        e = ""
        if abs(pos.y() - r.top()) < t:
            e += "t"
        elif abs(pos.y() - r.bottom()) < t:
            e += "b"
        if abs(pos.x() - r.left()) < t:
            e += "l"
        elif abs(pos.x() - r.right()) < t:
            e += "r"
        return e

    def hoverMoveEvent(self, ev):
        self.setCursor(_CURSORS.get(self._edges(ev.pos()), Qt.SizeAllCursor))
        super().hoverMoveEvent(ev)

    def mousePressEvent(self, ev):
        self._orig_rect = QRectF(self.rect())
        self._orig_pos = QPointF(self.pos())
        if ev.button() == Qt.LeftButton:
            e = self._edges(ev.pos())
            if e:
                self._resize = e
                self.scene().clearSelection()
                self.setSelected(True)
                ev.accept()
                return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._resize:
            r, p = QRectF(self.rect()), ev.pos()
            if "l" in self._resize:
                r.setLeft(p.x())
            if "r" in self._resize:
                r.setRight(p.x())
            if "t" in self._resize:
                r.setTop(p.y())
            if "b" in self._resize:
                r.setBottom(p.y())
            self.setRect(r)
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        self.setRect(self.rect().normalized())
        self._resize = None
        super().mouseReleaseEvent(ev)
        changed = (self._orig_rect is not None and self.rect() != self._orig_rect) or (
            self._orig_pos is not None and self.pos() != self._orig_pos
        )
        self._orig_rect = None
        self._orig_pos = None
        if changed and self.on_change:
            self.on_change()

    def paint(self, painter, option, widget=None):
        c = class_color(self.cls)
        pen = QPen(c, 3 if self.isSelected() else 2)
        pen.setCosmetic(True)
        if self.pending:
            pen.setStyle(Qt.DashLine)
        fill = QColor(c)
        fill.setAlpha(60 if self.isSelected() else 22)
        painter.setPen(pen)
        painter.setBrush(QBrush(fill))
        r = self.rect().normalized()
        painter.drawRect(r)
        s = max(self._scale(), 1e-3)
        name = (self.names[self.cls] if self.cls < len(self.names) else str(self.cls)).lower()
        if self.pending:
            name += " ?"
        f = QFont()
        f.setPointSizeF(max(0.5, 9 / s))
        f.setBold(True)
        painter.setFont(f)
        tw = painter.fontMetrics().horizontalAdvance(name) + 6 / s
        th = painter.fontMetrics().height()
        bg = QRectF(r.left(), r.top(), tw, th)
        painter.fillRect(bg, c)
        painter.setPen(QColor("black"))
        painter.drawText(bg, Qt.AlignCenter, name)


class Canvas(QGraphicsView):
    changed = Signal()
    box_drawn = Signal(object)
    needs_class = Signal()

    MIN_ZOOM = 0.05
    MAX_ZOOM = 40.0

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor("#070c18"))
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setMouseTracking(True)
        self.pix_item = None
        self.names = []
        self.current_cls = 0
        self.draw_only = False
        self._start = self._temp = self._pan = None
        self._z = 0

    def load(self, pixmap: QPixmap, boxes):
        self._start = self._temp = self._pan = None
        self.scene().clear()
        self.pix_item = self.scene().addPixmap(pixmap)
        self.pix_item.setZValue(-1)
        self.pix_item.setTransformationMode(Qt.SmoothTransformation)
        self.pix_item.setCacheMode(QGraphicsItem.DeviceCoordinateCache)
        self.setSceneRect(QRectF(pixmap.rect()))
        for cls, rect, pending in boxes:
            self.add_box(cls, rect, pending)
        self.fit()

    def clear_image(self):
        self._start = self._temp = self._pan = None
        self.scene().clear()
        self.pix_item = None

    def add_box(self, cls, rect, pending=False):
        it = BoxItem(rect, cls, self.names, pending, on_change=self.changed.emit)
        it.setFlag(QGraphicsItem.ItemIsMovable, not self.draw_only)
        self._z += 1
        it.setZValue(self._z)
        self.scene().addItem(it)
        return it

    def box_items(self):
        return sorted((i for i in self.scene().items() if isinstance(i, BoxItem)), key=lambda i: i.zValue())

    def boxes(self):
        return [(it.cls, it.scene_rect()) for it in self.box_items()]

    def remove(self, item):
        self.scene().removeItem(item)
        self.changed.emit()

    def set_draw_only(self, on):
        self.draw_only = on
        for it in self.box_items():
            it.setFlag(QGraphicsItem.ItemIsMovable, not on)

    def fit(self):
        if self.pix_item:
            self.fitInView(self.sceneRect(), Qt.KeepAspectRatio)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.fit()

    def _box_at(self, pos):
        for it in self.items(pos):
            if isinstance(it, BoxItem):
                return it
        return None

    def _clamp(self, p):
        r = self.sceneRect()
        return QPointF(min(max(p.x(), r.left()), r.right()), min(max(p.y(), r.top()), r.bottom()))

    def wheelEvent(self, ev):
        f = 1.15 ** (ev.angleDelta().y() / 120)
        cur = self.transform().m11()
        target = min(max(cur * f, self.MIN_ZOOM), self.MAX_ZOOM)
        if cur > 0:
            self.scale(target / cur, target / cur)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MiddleButton:
            self._pan = ev.position()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if ev.button() == Qt.RightButton:
            it = self._box_at(ev.position().toPoint())
            if it:
                self.remove(it)
            return
        if ev.button() == Qt.LeftButton and self.pix_item:
            if not self.names:
                self.needs_class.emit()
                return
            if self.draw_only or self._box_at(ev.position().toPoint()) is None:
                self.scene().clearSelection()
                self._start = self._clamp(self.mapToScene(ev.position().toPoint()))
                self._temp = QGraphicsRectItem(QRectF(self._start, self._start))
                pen = QPen(class_color(self.current_cls), 2, Qt.DashLine)
                pen.setCosmetic(True)
                self._temp.setPen(pen)
                self.scene().addItem(self._temp)
                return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._pan is not None:
            d = ev.position() - self._pan
            self._pan = ev.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            return
        if self._temp is not None:
            p = self._clamp(self.mapToScene(ev.position().toPoint()))
            self._temp.setRect(QRectF(self._start, p).normalized())
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.MiddleButton and self._pan is not None:
            self._pan = None
            self.unsetCursor()
            return
        if self._temp is not None and ev.button() == Qt.LeftButton:
            r = self._temp.rect()
            self.scene().removeItem(self._temp)
            self._temp = None
            if r.width() >= 3 and r.height() >= 3:
                it = self.add_box(self.current_cls, r)
                self.changed.emit()
                self.box_drawn.emit(it)
            return
        super().mouseReleaseEvent(ev)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Delete, Qt.Key_X):
            removed = False
            for it in self.scene().selectedItems():
                if isinstance(it, BoxItem):
                    self.scene().removeItem(it)
                    removed = True
            if removed:
                self.changed.emit()
            return
        super().keyPressEvent(ev)
