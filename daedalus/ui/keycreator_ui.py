"""Tools ▸ Other CAD and CAM ▸ KeyCreator… — send the part to KeyCreator, open what KeyCreator exported, watch the
exchange folder."""
from __future__ import annotations

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from ..links import LinkError
from ..links import keycreator as KC


class KeyCreatorDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.setWindowTitle("KeyCreator")
        v = QVBoxLayout(self)
        exe = KC.find_exe() or ("not found — set it in Settings ▸ KeyCreator (or .step opens with your default "
                                "program)")
        v.addWidget(QLabel(
            f"<b>KeyCreator</b>: {exe}<br>"
            f"Exchange folder: {KC.exchange()}<br><br>"
            "Send writes STEP to <i>to KeyCreator</i> and opens it there. In KeyCreator, export STEP / IGES into "
            "<i>from KeyCreator</i> and Daedalus opens it."))
        row = QHBoxLayout()
        for text, fn in (("Send this part", self.send), ("Open newest from KeyCreator", self.receive),
                         ("Open exchange folder", self.folder)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.watch = QCheckBox("Watch: open each file KeyCreator exports into the folder")
        self.watch.setChecked(getattr(window, "_kc_timer", None) is not None)
        self.watch.toggled.connect(lambda on: set_watch(window, on))
        v.addWidget(self.watch)
        self.status = QLabel("")
        v.addWidget(self.status)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        v.addWidget(close)

    def send(self):
        doc = getattr(self.win, "doc", None)
        try:
            out = KC.send(doc)
        except (LinkError, OSError) as e:
            return QMessageBox.warning(self, "KeyCreator", str(e))
        except Exception as e:  # noqa: BLE001
            return QMessageBox.warning(self, "KeyCreator", f"Couldn't write the STEP: {e}")
        self.status.setText(f"Sent {out.name}")

    def receive(self):
        if not hasattr(self.win, "open_path"):
            return QMessageBox.information(self, "KeyCreator", "Open the 3D workspace first.")
        try:
            p = KC.newest()
        except LinkError as e:
            return QMessageBox.information(self, "KeyCreator", str(e))
        self.win.open_path(str(p))
        self.status.setText(f"Opened {p.name}")

    def folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(KC.exchange())))


def set_watch(window, on: bool):
    t = getattr(window, "_kc_timer", None)
    if not on:
        if t is not None:
            t.stop()
            t.deleteLater()
        window._kc_timer = None
        return
    if t is not None or not hasattr(window, "open_path"):
        return
    w = KC.Watcher()
    t = QTimer(window)

    def tick():
        for p in w.poll():
            window.statusBar().showMessage(f"From KeyCreator: {p.name}", 8000)
            window.open_path(str(p))
    t.timeout.connect(tick)
    t.start(1500)
    window._kc_timer = t


def open_keycreator(window):
    KeyCreatorDialog(window).exec()
