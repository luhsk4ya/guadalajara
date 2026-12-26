from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QImage, QImageReader


def read_image(path, fit=None):
    r = QImageReader(str(path))
    r.setAutoTransform(True)
    if fit:
        s = r.size()
        if s.isValid() and (s.width() > fit or s.height() > fit):
            r.setScaledSize(s.scaled(QSize(fit, fit), Qt.KeepAspectRatio))
    img = r.read()
    if img.isNull():
        return img
    return img.convertToFormat(QImage.Format_ARGB32_Premultiplied)


class ImageCache:
    def __init__(self, size=8, workers=2):
        self.size = size
        self.pool = ThreadPoolExecutor(workers, thread_name_prefix="img")
        self.futures = OrderedDict()

    def get(self, path):
        try:
            fut = self._submit(path)
            self.futures.move_to_end(str(path))
            return fut.result()
        except Exception:
            return QImage()

    def prefetch(self, paths):
        for p in paths:
            self._submit(p)

    def forget(self, path):
        self.futures.pop(str(path), None)

    def clear(self):
        for f in self.futures.values():
            f.cancel()
        self.futures.clear()

    def shutdown(self):
        self.clear()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def _submit(self, path):
        key = str(path)
        fut = self.futures.get(key)
        if fut is None or fut.cancelled():
            fut = self.futures[key] = self.pool.submit(read_image, key)
        while len(self.futures) > self.size:
            _k, old = self.futures.popitem(last=False)
            old.cancel()
        return fut


class AsyncThumbs(QObject):
    ready = Signal(str, QImage, int)

    def __init__(self, fit, workers=3):
        super().__init__()
        self.fit = fit
        self.generation = 0
        self._closed = False
        self.pool = ThreadPoolExecutor(workers, thread_name_prefix="thumb")

    def new_generation(self):
        self.generation += 1
        return self.generation

    def request(self, path):
        if self._closed:
            return
        gen = self.generation
        fut = self.pool.submit(read_image, path, self.fit)
        fut.add_done_callback(lambda f, p=str(path), g=gen: self._done(p, f, g))

    def shutdown(self):
        self._closed = True
        self.generation += 1
        self.pool.shutdown(wait=False, cancel_futures=True)

    def _done(self, path, fut, gen):
        if self._closed or fut.cancelled() or fut.exception() is not None:
            return
        try:
            self.ready.emit(path, fut.result(), gen)
        except RuntimeError:
            pass
