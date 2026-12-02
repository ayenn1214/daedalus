"""Tools ▸ Other CAD and CAM ▸ Mastercam… — hand the part, stock, work offset and tools to Mastercam; view a posted
Mastercam program on the model."""
from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from ..links import LinkError
from ..links import mastercam as MC


class MastercamDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.setWindowTitle("Mastercam")
        v = QVBoxLayout(self)
        v.addWidget(QLabel(
            "<b>Hand off to Mastercam</b> — the part (as machined), the stock block, a tool list, the work offset "
            "and operations from this part's CAM setup, plus a printable setup sheet.<br><br>"
            "<b>Load a Mastercam program</b> — a posted NC file shows on the model at the CAM work offset, with "
            "cycle time and the play-back bar."))
        row = QHBoxLayout()
        for text, fn in (("Hand off to Mastercam…", self.export), ("Load a Mastercam program…", self.load),
                         ("Close", self.accept)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)

    def export(self):
        doc = getattr(self.win, "doc", None)
        if doc is None or not hasattr(doc, "cam"):
            return QMessageBox.information(self, "Mastercam", "Open the part in the 3D workspace first.")
        try:
            r = MC.handoff(doc)
        except (LinkError, ValueError, OSError) as e:
            return QMessageBox.warning(self, "Mastercam", str(e))
        QDesktopServices.openUrl(QUrl.fromLocalFile(r["folder"]))
        QMessageBox.information(self, "Mastercam", f"Written to {r['folder']}:\n\n{r['part']} · {r['stock']} · "
                                "tools.csv · setup.json · setup-sheet.html\n\nIn Mastercam: File ▸ Open the part "
                                "STEP, Stock Setup ▸ the stock STEP, and set the work offset from the setup sheet.")

    def load(self):
        if not hasattr(self.win, "simulate_gcode"):
            return QMessageBox.information(self, "Mastercam", "Open the 3D workspace first.")
        self.accept()
        self.win.simulate_gcode()


def open_mastercam(window):
    MastercamDialog(window).exec()
