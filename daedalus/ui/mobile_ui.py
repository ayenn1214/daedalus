"""Tools ▸ Shop floor ▸ DIMS Mobile on your phone… — serve the phone app from this PC on the Wi-Fi."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QVBoxLayout)

from ..inventory import mobile_server as MS


def qr_pixmap(text: str, size: int = 220) -> QPixmap:
    from ..links.labels import qr_matrix
    m = qr_matrix(text)
    n = len(m) + 8
    img = QImage(size, size, QImage.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    cell = size / n
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("black"))
    for r, row in enumerate(m):
        for c, dark in enumerate(row):
            if dark:
                p.drawRect(QRectF((c + 4) * cell, (r + 4) * cell, cell + 0.5, cell + 0.5))
    p.end()
    return QPixmap.fromImage(img)


def autostart_on() -> bool:
    from ..links import setting
    v = setting("mobile/autostart", False)
    return v if isinstance(v, bool) else str(v).lower() in ("true", "1")


def autostart():
    """Called at start-up: serve the phone app if that was left on."""
    if autostart_on():
        try:
            MS.start()
        except MS.MobileError:
            pass


class MobileDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("DIMS Mobile on your phone")
        v = QVBoxLayout(self)
        self.head = QLabel()
        self.head.setWordWrap(True)
        v.addWidget(self.head)
        g = QGridLayout()
        self.qr1, self.qr2 = QLabel(), QLabel()
        self.cap1, self.cap2 = QLabel(), QLabel()
        for i, (q, c) in enumerate(((self.qr1, self.cap1), (self.qr2, self.cap2))):
            q.setAlignment(Qt.AlignCenter)
            c.setAlignment(Qt.AlignCenter)
            c.setWordWrap(True)
            c.setTextInteractionFlags(Qt.TextSelectableByMouse)
            g.addWidget(q, 0, i)
            g.addWidget(c, 1, i)
        v.addLayout(g)
        self.steps = QLabel(
            "<b>Once per iPhone</b>: scan <b>1</b> with the Camera ▸ Get the certificate ▸ Allow · Settings ▸ General ▸ "
            "VPN &amp; Device Management ▸ install the Daedalus profile · Settings ▸ General ▸ About ▸ Certificate "
            "Trust Settings ▸ turn on <i>Daedalus Local CA</i>.<br><b>Then</b>: scan <b>2</b> ▸ Share ▸ Add to Home "
            "Screen ▸ sign in with your DIMS account.<br><small>The phone must be on the same Wi-Fi as this PC. The "
            "first time, Windows asks whether Daedalus may use the network — allow Private networks.</small>")
        self.steps.setWordWrap(True)
        v.addWidget(self.steps)
        self.auto = QCheckBox("Serve it whenever Daedalus is open")
        self.auto.setChecked(autostart_on())
        self.auto.toggled.connect(self._auto)
        v.addWidget(self.auto)
        row = QHBoxLayout()
        self.b_go = QPushButton()
        self.b_go.clicked.connect(self.toggle)
        row.addWidget(self.b_go)
        b = QPushButton("Copy app link")
        b.clicked.connect(lambda: QGuiApplication.clipboard().setText(MS.get().app_url()) if MS.get() else None)
        row.addWidget(b)
        row.addStretch(1)
        c = QPushButton("Close")
        c.clicked.connect(self.accept)
        row.addWidget(c)
        v.addLayout(row)
        if MS.get() is None:
            self.toggle()
        else:
            self.refresh()

    def _auto(self, on):
        from ..links import set_setting
        set_setting("mobile/autostart", bool(on))

    def toggle(self):
        if MS.get() is not None and MS.get().running:
            MS.stop()
        else:
            try:
                MS.start()
            except (MS.MobileError, OSError, ImportError) as e:
                QMessageBox.warning(self, "DIMS Mobile", str(e))
        self.refresh()

    def refresh(self):
        s = MS.get()
        on = s is not None and s.running
        self.b_go.setText("Stop serving" if on else "Serve to phones")
        for w in (self.qr1, self.qr2, self.cap1, self.cap2, self.steps):
            w.setVisible(on)
        if not on:
            self.head.setText("Not serving. The phone app comes from this PC over your Wi-Fi — nothing goes on the "
                              "internet but the app's own sign-in to the team server.")
            return
        self.head.setText(f"<b>Serving DIMS Mobile</b> from this PC ({', '.join(s.addresses)}).")
        self.qr1.setPixmap(qr_pixmap(s.start_url()))
        self.qr2.setPixmap(qr_pixmap(s.app_url()))
        self.cap1.setText(f"<b>1</b> · trust this PC<br>{s.start_url()}")
        self.cap2.setText(f"<b>2</b> · the app<br>{s.app_url()}")
        self.adjustSize()


def open_mobile(window):
    MobileDialog(window).exec()
