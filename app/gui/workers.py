from PySide6.QtCore import QObject, Signal, QRunnable, Slot

from app.core.google_auth import login_with_google
from app.core.scanner import scan_gmail


class WorkerSignals(QObject):
    finished = Signal(object)
    error = Signal(str)
    progress = Signal(int, int, str)


class LoginWorker(QRunnable):
    def __init__(self):
        super().__init__()
        self.signals = WorkerSignals()

    @Slot()
    def run(self):
        try:
            creds = login_with_google()
            self.signals.finished.emit(creds)
        except Exception as exc:
            self.signals.error.emit(str(exc))


class ScanWorker(QRunnable):
    def __init__(self, limit):
        super().__init__()
        self.limit = limit
        self.signals = WorkerSignals()

    @Slot()
    def run(self):
        try:
            def progress(index, total, message):
                self.signals.progress.emit(index, total, message)

            created = scan_gmail(self.limit, progress_callback=progress)
            self.signals.finished.emit(created)
        except Exception as exc:
            self.signals.error.emit(str(exc))
