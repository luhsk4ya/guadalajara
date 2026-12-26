import atexit
import multiprocessing
import os
import sys
import tempfile
import threading
import traceback
from pathlib import Path

from guadalajara.paths import APP_DIR, LOG_PATH


def _open_log():
    for path in (LOG_PATH, Path(tempfile.gettempdir()) / "guadalajara.log"):
        try:
            f = open(path, "w", encoding="utf-8", buffering=1)
            return f, path
        except OSError:
            continue
    return None, LOG_PATH


def _console_less_logging():
    if sys.stdout is not None and sys.stderr is not None:
        return
    log, log_path = _open_log()
    if log is None:
        return
    atexit.register(lambda: log.closed or log.close())
    if sys.stdout is None:
        sys.stdout = log
    if sys.stderr is None:
        sys.stderr = log

    def hook(exc_type, exc, tb):
        if not log.closed:
            traceback.print_exception(exc_type, exc, tb, file=log)
            log.flush()
        try:
            from PySide6.QtWidgets import QApplication
            from guadalajara.ui.theme import show_warn
            if QApplication.instance():
                show_warn(None, "guadalajara",
                          f"{exc_type.__name__.lower()} : {str(exc).lower()}\n\ndetails in {str(log_path).lower()}")
        except Exception:
            pass

    def thread_hook(args):
        if not log.closed:
            traceback.print_exception(args.exc_type, args.exc_value, args.exc_traceback, file=log)
            log.flush()

    sys.excepthook = hook
    threading.excepthook = thread_hook


def main():
    multiprocessing.freeze_support()
    _console_less_logging()
    os.chdir(APP_DIR)

    from PySide6.QtWidgets import QApplication
    from guadalajara.ui import theme
    from guadalajara.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("guadalajara")
    app.setStyle("Fusion")
    theme.apply(app)

    profile = None
    if "--profile" in sys.argv:
        idx = sys.argv.index("--profile")
        if idx + 1 < len(sys.argv) and sys.argv[idx + 1] and not sys.argv[idx + 1].startswith("-"):
            profile = sys.argv[idx + 1]

    win = MainWindow(start_profile=profile)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
