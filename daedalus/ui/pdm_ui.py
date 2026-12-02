"""Tools ▸ Other CAD and CAM ▸ PDM vault… — the open part in SolidWorks PDM / Autodesk Vault: status, check out,
check in, undo check out, get latest."""
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QHBoxLayout, QInputDialog, QLabel, QMessageBox, QPushButton, QVBoxLayout

from ..links import LinkError
from ..links import pdm as PDM


class PdmDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.setWindowTitle("PDM vault")
        self.resize(560, 220)
        v = QVBoxLayout(self)
        self.head = QLabel("")
        self.head.setWordWrap(True)
        v.addWidget(self.head)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        row = QHBoxLayout()
        for text, fn in (("Check out", self.check_out), ("Check in…", self.check_in),
                         ("Undo check out", self.undo), ("Get latest", self.latest), ("Settings…", self.settings),
                         ("Close", self.accept)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.api = None
        self.refresh()

    def path(self):
        doc = getattr(self.win, "doc", None)
        return getattr(doc, "path", None)

    def refresh(self):
        p = self.path()
        try:
            self.api = PDM.connect()
        except LinkError as e:
            self.head.setText(str(e))
            return
        self.head.setText(f"<b>{PDM.KINDS[self.api.kind]}</b>" + (" · check-ins also go to the vault"
                                                                  if PDM.enabled() else ""))
        if not p:
            return self.status.setText("Save the part first.")
        try:
            self.status.setText(f"{p.name}: {self.api.status(p)['text']}")
        except LinkError as e:
            self.status.setText(str(e))

    def _do(self, fn, msg):
        p = self.path()
        if not p or self.api is None:
            return
        try:
            r = fn(p)
        except LinkError as e:
            return QMessageBox.warning(self, "PDM", str(e))
        self.win.statusBar().showMessage(msg if not r else f"{msg}: {', '.join(r)}", 8000)
        self.refresh()

    def check_out(self):
        self._do(self.api.check_out, "Checked out")

    def check_in(self):
        c, ok = QInputDialog.getText(self, "Check in", "Comment:")
        if ok:
            doc = self.win.doc
            if doc.dirty:
                doc.save(doc.path)
            self._do(lambda p: self.api.check_in([str(p)], c), "Checked in")

    def undo(self):
        if QMessageBox.question(self, "Undo check out", "Throw away local changes and undo the check out?") == \
                QMessageBox.Yes:
            self._do(self.api.undo_check_out, "Check out undone")

    def latest(self):
        self._do(self.api.get_latest, "Latest version fetched")

    def settings(self):
        if hasattr(self.win, "show_settings"):
            self.win.show_settings("pdm")
        self.refresh()


def open_pdm(window):
    PdmDialog(window).exec()
