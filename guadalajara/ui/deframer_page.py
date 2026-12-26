from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QLabel, QListView, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from ..deframer import DeframeWorker, video_info
from ..profile import IMG_EXT, VIDEO_EXT, Profile
from .imgload import AsyncThumbs
from .theme import ACCENT, ProfilePill, ask_yes_no, set_role, set_variant, show_info, show_warn

THUMB = 176


def _placeholder():
    pm = QPixmap(THUMB, THUMB * 9 // 16)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 14))
    p.drawRoundedRect(QRectF(pm.rect()), 6, 6)
    p.end()
    return QIcon(pm)


class DropZone(QWidget):
    dropped = Signal(str)
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setMinimumHeight(150)
        self.setCursor(Qt.PointingHandCursor)
        self.hot = False
        self.title = "drop a video here"
        self.sub = "or click to browse · mp4, mkv, avi, mov, webm"

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setBrush(QColor(255, 255, 255, 12 if self.hot else 6))
        pen = QPen(QColor(ACCENT[1]) if self.hot else QColor(255, 255, 255, 50), 1.4, Qt.DashLine)
        pen.setDashPattern([5, 4])
        p.setPen(pen)
        p.drawRoundedRect(r, 18, 18)
        cx, cy = r.center().x(), r.center().y() - 22
        p.setPen(QPen(QColor(255, 255, 255, 220 if self.hot else 170), 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(cx - 15, cy - 11, 30, 22), 4, 4)
        for dx in (-9, -3, 3, 9):
            p.drawPoint(int(cx + dx), int(cy - 7))
            p.drawPoint(int(cx + dx), int(cy + 7))
        p.drawLine(int(cx - 2), int(cy - 3), int(cx - 2), int(cy + 3))
        p.drawLine(int(cx - 2), int(cy - 3), int(cx + 4), int(cy))
        p.drawLine(int(cx - 2), int(cy + 3), int(cx + 4), int(cy))
        f = self.font()
        f.setPixelSize(15)
        f.setWeight(f.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor("#ffffff") if self.hot else QColor("#e6e6e6"))
        p.drawText(QRectF(r.left(), cy + 18, r.width(), 22), Qt.AlignCenter, self.title.lower())
        f.setPixelSize(12)
        f.setWeight(f.Weight.Normal)
        p.setFont(f)
        p.setPen(QColor("#7a7a7a"))
        p.drawText(QRectF(r.left(), cy + 40, r.width(), 20), Qt.AlignCenter, self.sub.lower())

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.clicked.emit()

    def _set_hot(self, on):
        self.hot = on
        self.update()

    def dragEnterEvent(self, ev):
        if any(Path(u.toLocalFile()).suffix.lower() in VIDEO_EXT for u in ev.mimeData().urls()):
            ev.acceptProposedAction()
            self._set_hot(True)

    def dragLeaveEvent(self, ev):
        self._set_hot(False)

    def dropEvent(self, ev):
        self._set_hot(False)
        for u in ev.mimeData().urls():
            if Path(u.toLocalFile()).suffix.lower() in VIDEO_EXT:
                self.dropped.emit(u.toLocalFile())
                return


class DeframerPage(QWidget):
    send_to_annotation = Signal(str, list)

    def __init__(self):
        super().__init__()
        self.profile = None
        self.video = None
        self.info = None
        self.worker = None
        self._items = {}
        self._blank = _placeholder()
        self.thumbs = AsyncThumbs(THUMB)
        self.thumbs.ready.connect(self._thumb_ready)

        self.pill = ProfilePill("linked to  ")
        self.pill.setToolTip("profile that receives frames from this deframer")
        self.pill.selected.connect(self.link_profile)
        self.link = QWidget()
        ll = QVBoxLayout(self.link)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(6)
        ll.addWidget(set_role(QLabel("linked profile"), "hint"), 0, Qt.AlignRight)
        ll.addWidget(self.pill, 0, Qt.AlignRight)

        self.drop = DropZone()
        self.drop.dropped.connect(self.set_video)
        self.drop.clicked.connect(self.pick_video)
        self.vinfo = set_role(QLabel("no video"), "muted")
        self.vinfo.setWordWrap(True)
        self.keep = QSpinBox()
        self.keep.setRange(1, 100000)
        self.ratio = set_role(QLabel(), "hint")
        self.keep.valueChanged.connect(self._settings_changed)
        self.similar = QDoubleSpinBox()
        self.similar.setRange(0, 50)
        self.similar.setSingleStep(0.5)
        self.similar.setToolTip("0 = off. otherwise skips a frame if it differs too little from the last kept frame "
                                "(mean grayscale diff, ~2-5 recommended for static scenes)")
        self.similar.valueChanged.connect(self._settings_changed)
        self.b_run = QPushButton("extract video")
        set_variant(self.b_run, "primary")
        self.b_run.clicked.connect(self.run)
        self.b_stop = QPushButton("stop")
        self.b_stop.setEnabled(False)
        self.b_stop.clicked.connect(lambda: self.worker and self.worker.stop())
        self.bar = QProgressBar()

        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.addRow(set_role(QLabel("video"), "section"), self.vinfo)
        kr = QHBoxLayout()
        kr.addWidget(self.keep)
        kr.addWidget(self.ratio, 1)
        form.addRow(set_role(QLabel("frames to keep"), "section"), kr)
        form.addRow(set_role(QLabel("near-duplicates"), "section"), self.similar)
        runr = QHBoxLayout()
        runr.addWidget(self.b_run)
        runr.addWidget(self.b_stop)
        settings = QFrame()
        settings.setObjectName("card")
        sl = QVBoxLayout(settings)
        sl.setContentsMargins(18, 16, 18, 16)
        sl.addLayout(form)
        sl.addStretch(1)
        sl.addLayout(runr)
        sl.addWidget(self.bar)

        self.grid = QListWidget()
        self.grid.setObjectName("frames")
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setIconSize(QSize(THUMB, THUMB))
        self.grid.setGridSize(QSize(THUMB + 18, THUMB * 9 // 16 + 38))
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setSpacing(4)
        self.grid.setSelectionMode(QAbstractItemView.MultiSelection)
        self.grid.itemSelectionChanged.connect(self._update_count)
        self.count = set_role(QLabel(), "muted")
        b_del = QPushButton("delete selected")
        b_del.setToolTip("delete")
        b_del.clicked.connect(self.delete_selected)
        b_all = QPushButton("all")
        b_all.clicked.connect(self.grid.selectAll)
        b_none = QPushButton("none")
        b_none.clicked.connect(self.grid.clearSelection)
        b_inv = QPushButton("invert")
        b_inv.clicked.connect(self._invert)
        self.b_send = QPushButton("send to profile and annotate  →")
        set_variant(self.b_send, "primary")
        self.b_send.setProperty("size", "lg")
        self.b_send.clicked.connect(self.send)
        tools = QHBoxLayout()
        tools.addWidget(self.count)
        tools.addStretch(1)
        for b in (b_all, b_none, b_inv, b_del):
            tools.addWidget(b)
        tools.addSpacing(10)
        tools.addWidget(self.b_send)

        top = QHBoxLayout()
        top.setSpacing(14)
        top.addWidget(self.drop, 3)
        top.addWidget(settings, 2)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addLayout(top)
        lay.addWidget(set_role(QLabel("click frames to discard (highlighted in red), then press delete."), "hint"))
        lay.addWidget(self.grid, 1)
        lay.addLayout(tools)
        s = QShortcut(QKeySequence("Delete"), self.grid)
        s.setContext(Qt.WidgetWithChildrenShortcut)
        s.activated.connect(self.delete_selected)

    def stop_worker(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(3000)

    def shutdown(self):
        self.stop_worker()
        self.thumbs.shutdown()

    def link_profile(self, name):
        self.stop_worker()
        self.profile = Profile.load(name)
        self.pill.set_current(name)
        d = self.profile.data["deframer"]
        for w, v in ((self.keep, d["keep"]), (self.similar, d["similar"])):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        self.video = self.info = None
        self.vinfo.setText("no video")
        self.drop.title = "drop a video here"
        self.drop.sub = "or click to browse · mp4, mkv, avi, mov, webm"
        self.drop.update()
        self.ratio.clear()
        last = d.get("last_video")
        if last and Path(last).exists():
            self.set_video(last, remember=False)
        self._clear_grid()
        if self.profile.staging_dir.exists():
            self.grid.setUpdatesEnabled(False)
            for f in sorted(self.profile.staging_dir.rglob("*")):
                if f.is_file() and f.suffix.lower() in IMG_EXT:
                    self._add_thumb(str(f), count=False)
            self.grid.setUpdatesEnabled(True)
        self._update_count()

    def _clear_grid(self):
        self.grid.clear()
        self._items.clear()
        self.thumbs.new_generation()

    def _relink_keep_frames(self, name):
        self.profile = Profile.load(name)
        self.pill.set_current(name)
        self._update_count()

    def _settings_changed(self):
        if self.profile:
            self.profile.data["deframer"].update(keep=self.keep.value(), similar=self.similar.value())
            self.profile.save()
        self._update_ratio()

    def _staging(self):
        return self.profile.staging_dir / Path(self.video).stem

    def pick_video(self):
        f, _ = QFileDialog.getOpenFileName(self, "video", "", "videos (" + " ".join(f"*{e}" for e in VIDEO_EXT) + ")")
        if f:
            self.set_video(f)

    def set_video(self, path, remember=True):
        info = video_info(path)
        if not info:
            show_warn(self, "video", "could not open this video.")
            return
        self.video, self.info = path, info
        if remember and self.profile:
            self.profile.data["deframer"]["last_video"] = str(path)
            self.profile.save()
        dur = info["frames"] / info["fps"] if info["fps"] and info["frames"] > 0 else 0
        self.drop.title = Path(path).name.lower()
        self.drop.sub = "drop another video to replace it"
        self.drop.update()
        f_txt = f"{info['frames']} frames" if info["frames"] > 0 else "unknown frame count"
        d_txt = f"{dur:.0f} s" if dur > 0 else "unknown duration"
        self.vinfo.setText(f"{f_txt} · {info['width']}×{info['height']} · {info['fps']:.1f} fps · {d_txt}")
        self._update_ratio()

    def _update_ratio(self):
        if self.info:
            total = self.info["frames"]
            if total > 0:
                k = min(self.keep.value(), total)
                self.ratio.setText(f"of {total} → 1 every {total / k:.1f}")
            else:
                self.ratio.setText("computed during extraction")

    def run(self):
        if self.worker and self.worker.isRunning():
            return
        if not self.video or not self.profile:
            show_info(self, "video", "drop or choose a video first.")
            return
        out = self._staging()
        for i in reversed(range(self.grid.count())):
            if Path(self.grid.item(i).data(Qt.UserRole)).parent == out:
                self._items.pop(self.grid.item(i).data(Qt.UserRole), None)
                self.grid.takeItem(i)
        self.bar.setValue(0)
        self.worker = DeframeWorker(self.video, out, self.keep.value(), self.similar.value())
        self.worker.progress.connect(lambda a, b: (self.bar.setMaximum(b), self.bar.setValue(a)))
        self.worker.frame_saved.connect(self._add_thumb)
        self.worker.done.connect(self._done)
        self.b_run.setEnabled(False)
        self.b_stop.setEnabled(True)
        self.worker.start()

    def _done(self, n, msg):
        self.b_run.setEnabled(True)
        self.b_stop.setEnabled(False)
        self.vinfo.setText(self.vinfo.text().split("\n")[0] + f"\n✔ {msg.lower()}: {n} frames extracted")
        self._update_count()

    def _add_thumb(self, path, count=True):
        num = Path(path).stem.rsplit("_f", 1)[-1].lstrip("0") or "0"
        it = QListWidgetItem(self._blank, f"#{num}")
        it.setData(Qt.UserRole, path)
        it.setToolTip(path.lower())
        self.grid.addItem(it)
        self._items[path] = it
        self.thumbs.request(path)
        if count:
            self._update_count()

    def _thumb_ready(self, path, img, gen):
        it = self._items.get(path)
        if gen != self.thumbs.generation or it is None or img.isNull():
            return
        pm = QPixmap.fromImage(img)
        icon = QIcon(pm)
        icon.addPixmap(pm, QIcon.Selected)
        it.setIcon(icon)

    def _invert(self):
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            it.setSelected(not it.isSelected())

    def _update_count(self):
        n, s = self.grid.count(), len(self.grid.selectedItems())
        self.count.setText(f"{n} frames · {s} discarded · {n - s} kept")
        self.b_send.setEnabled(n > 0 and self.profile is not None)
        if self.profile:
            self.b_send.setText(f"send to '{self.profile.name.lower()}' and annotate  →")

    def delete_selected(self):
        items = self.grid.selectedItems()
        if not items:
            return
        self.grid.setUpdatesEnabled(False)
        for it in items:
            Path(it.data(Qt.UserRole)).unlink(missing_ok=True)
            self._items.pop(it.data(Qt.UserRole), None)
            self.grid.takeItem(self.grid.row(it))
        self.grid.setUpdatesEnabled(True)
        self._update_count()

    def send(self):
        if not self.profile:
            return
        if not self.profile.data["classes"]:
            others = [n for n in Profile.list_all() if n != self.profile.name and Profile.load(n).data["classes"]]
            box = QMessageBox(self)
            box.setWindowTitle("profile without classes")
            box.setText(f"linked profile '{self.profile.name.lower()}' has no classes."
                        + (f"\n\ndid you want to send to '{others[0].lower()}' instead?" if others else ""))
            other = box.addButton(f"send to '{others[0].lower()}'", QMessageBox.AcceptRole) if others else None
            choose = box.addButton("choose another profile…", QMessageBox.ActionRole)
            keep = box.addButton(f"keep '{self.profile.name.lower()}'", QMessageBox.DestructiveRole)
            box.addButton("cancel", QMessageBox.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if other is not None and clicked is other:
                self._relink_keep_frames(others[0])
            elif clicked is choose:
                self.pill.showMenu()
                return
            elif clicked is not keep:
                return
        if self.grid.selectedItems():
            if ask_yes_no(self, "selected frames",
                          f"{len(self.grid.selectedItems())} frame(s) are marked to discard. "
                          "delete them before sending?"):
                self.delete_selected()
        paths = []
        for i in range(self.grid.count()):
            src = Path(self.grid.item(i).data(Qt.UserRole))
            if src.exists():
                paths.append(self.profile.move_image_file(src))
        self._clear_grid()
        if self.profile.staging_dir.exists():
            for d in sorted(self.profile.staging_dir.glob("*"), reverse=True):
                if d.is_dir() and not any(d.iterdir()):
                    try:
                        d.rmdir()
                    except OSError:
                        pass
        self._update_count()
        if paths:
            self.send_to_annotation.emit(self.profile.name, paths)
