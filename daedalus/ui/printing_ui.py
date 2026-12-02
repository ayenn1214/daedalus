"""Tools ▸ Shop floor ▸ 3D printing… — open the part in a slicer, slice with PrusaSlicer, send G-code to an OctoPrint
or Moonraker printer and watch the job."""
from __future__ import annotations

import threading

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from ..links import LinkError, set_setting, setting
from ..links import printing as PR


class PrinterEditor(QDialog):
    def __init__(self, cfg=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Printer")
        cfg = dict(cfg or {"kind": "octoprint"})
        f = QFormLayout(self)
        self.name = QLineEdit(cfg.get("name", ""))
        self.kind = QComboBox()
        for k, lab in PR.KINDS.items():
            self.kind.addItem(lab, k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(cfg.get("kind"))))
        self.url = QLineEdit(cfg.get("url", ""))
        self.url.setPlaceholderText("http://octopi.local  or  http://192.168.1.60:7125")
        self.key = QLineEdit(cfg.get("key", ""))
        self.key.setEchoMode(QLineEdit.Password)
        f.addRow("Name", self.name)
        f.addRow("Type", self.kind)
        f.addRow("Address", self.url)
        f.addRow("API key", self.key)
        row = QHBoxLayout()
        for text, fn in (("Test", self.test), ("OK", self.accept), ("Cancel", self.reject)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        f.addRow(row)

    def value(self):
        return {"name": self.name.text().strip() or self.url.text().strip(), "kind": self.kind.currentData(),
                "url": self.url.text().strip(), "key": self.key.text().strip()}

    def test(self):
        try:
            st = PR.connect(self.value()).status()
        except LinkError as e:
            return QMessageBox.warning(self, "Printer", str(e))
        QMessageBox.information(self, "Printer", PR.describe(st))


class PrintingDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.setWindowTitle("3D printing")
        self.resize(620, 420)
        v = QVBoxLayout(self)
        g = QGroupBox("Slicer")
        gl = QHBoxLayout(g)
        self.slicer = QComboBox()
        for k, (lab, exe) in PR.slicers().items():
            self.slicer.addItem(lab + ("" if exe else "  (not found)"), k)
        last = setting("printing/slicer", "prusaslicer")
        self.slicer.setCurrentIndex(max(0, self.slicer.findData(last)))
        gl.addWidget(self.slicer, 1)
        for text, fn in (("Open part in slicer", self.open_slicer), ("Slice with PrusaSlicer…", self.slice)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            gl.addWidget(b)
        v.addWidget(g)
        g2 = QGroupBox("Printer")
        pl = QVBoxLayout(g2)
        row = QHBoxLayout()
        self.pr = QComboBox()
        row.addWidget(self.pr, 1)
        for text, fn in (("Add…", self.add), ("Edit…", self.edit), ("Remove", self.remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        pl.addLayout(row)
        row = QHBoxLayout()
        self.start = QCheckBox("Start printing when it's uploaded")
        row.addWidget(self.start)
        row.addStretch(1)
        b = QPushButton("Send G-code file…")
        b.clicked.connect(lambda: self.send(None))
        row.addWidget(b)
        pl.addLayout(row)
        self.state = QLabel("")
        pl.addWidget(self.state)
        v.addWidget(g2)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        v.addWidget(self.msg)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        v.addWidget(close)
        self.items = PR.printers()
        self.fill()
        self.pr.currentIndexChanged.connect(lambda _i: self.poll())
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(5000)
        self.poll()

    def fill(self):
        self.pr.clear()
        for p in self.items:
            self.pr.addItem(f"{p['name']} — {PR.KINDS.get(p['kind'])}", p)

    def cur(self):
        return self.pr.currentData()

    def add(self):
        d = PrinterEditor(None, self)
        if d.exec():
            self.items.append(d.value())
            PR.save_printers(self.items)
            self.fill()
            self.pr.setCurrentIndex(len(self.items) - 1)

    def edit(self):
        i = self.pr.currentIndex()
        if i >= 0:
            d = PrinterEditor(self.items[i], self)
            if d.exec():
                self.items[i] = d.value()
                PR.save_printers(self.items)
                self.fill()
                self.pr.setCurrentIndex(i)

    def remove(self):
        i = self.pr.currentIndex()
        if i >= 0:
            del self.items[i]
            PR.save_printers(self.items)
            self.fill()

    def _doc(self):
        doc = getattr(self.win, "doc", None)
        if doc is None or not hasattr(doc, "export"):
            raise LinkError("Open the part in the 3D workspace first")
        return doc

    def open_slicer(self):
        key = self.slicer.currentData()
        set_setting("printing/slicer", key)
        try:
            path = PR.export_for_print(self._doc(), "3mf")
            exe = PR.open_in_slicer(path, key)
        except (LinkError, OSError) as e:
            return QMessageBox.warning(self, "3D printing", str(e))
        except Exception as e:  # noqa: BLE001
            return QMessageBox.warning(self, "3D printing", f"Couldn't export the part: {e}")
        self.msg.setText(f"Opened {path.name} in {exe}")

    def slice(self):
        ini = str(setting("printing/prusa_profile", "") or "")
        fn, _ = QFileDialog.getOpenFileName(self, "PrusaSlicer profile (File ▸ Export ▸ Export Config)", ini,
                                            "PrusaSlicer config (*.ini)")
        if not fn:
            return
        set_setting("printing/prusa_profile", fn)
        try:
            model = PR.export_for_print(self._doc(), "3mf")
            self.msg.setText("Slicing…")
            from PySide6.QtWidgets import QApplication
            QApplication.processEvents()
            g = PR.slice_prusa(model, fn)
        except LinkError as e:
            self.msg.setText("")
            return QMessageBox.warning(self, "PrusaSlicer", str(e))
        except Exception as e:  # noqa: BLE001
            self.msg.setText("")
            return QMessageBox.warning(self, "PrusaSlicer", str(e))
        self.msg.setText(f"Sliced: {g}")
        if self.cur() and QMessageBox.question(self, "PrusaSlicer", f"Sliced. Send {g.name} to "
                                               f"{self.cur()['name']}?") == QMessageBox.Yes:
            self.send(str(g))
        elif hasattr(self.win, "simulate_gcode"):
            if QMessageBox.question(self, "PrusaSlicer", "Show the toolpath on the model?") == QMessageBox.Yes:
                self.win.simulate_gcode(str(g))

    def send(self, path=None):
        cfg = self.cur()
        if cfg is None:
            return QMessageBox.information(self, "3D printing", "Add a printer first.")
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "G-code", "", "G-code (*.gcode *.gco *.g *.bgcode);;"
                                                                      "All files (*)")
            if not path:
                return
        if self.start.isChecked() and QMessageBox.question(
                self, "Start printing", f"Start printing on {cfg['name']} as soon as it's uploaded? Make sure the bed "
                "is clear.") != QMessageBox.Yes:
            return
        try:
            r = PR.connect(cfg).upload(path, self.start.isChecked())
        except LinkError as e:
            return QMessageBox.warning(self, "3D printing", str(e))
        self.msg.setText(f"Uploaded {r['file']} to {cfg['name']}" + (" — printing" if r["started"] else ""))
        self.poll()

    def poll(self):
        cfg = self.cur()
        if cfg is None or getattr(self, "_busy", False):
            return
        self._busy = True
        box = {}

        def run():
            try:
                box["t"] = PR.describe(PR.connect(cfg).status())
            except LinkError as e:
                box["t"] = str(e)
        th = threading.Thread(target=run, daemon=True)
        th.start()

        def done():
            if th.is_alive():
                return QTimer.singleShot(200, done)
            self._busy = False
            self.state.setText(f"{cfg['name']}: {box.get('t', '')}")
        done()

    def done(self, r):
        self.timer.stop()
        super().done(r)


def open_printing(window):
    PrintingDialog(window).exec()
