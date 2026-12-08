"""Label printers: set them up (Tools ▸ Shop floor ▸ Label printers…) and print part / bin labels from DIMS."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QMessageBox, QPushButton, QSpinBox, QVBoxLayout)

from ..links import LinkError
from ..links import labels as L

SAMPLE = {"qr": "dims:part:sample", "title": "M10-0095 VALVE, G1/2 ADAPTER", "line2": "AISI 1018 CRS, zinc plated",
          "line3": "Bin A-03  ·  Rev B"}


class PrinterEditor(QDialog):
    def __init__(self, pr: dict | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Label printer")
        pr = dict(pr or {"kind": "zebra", "connection": "network", "width_mm": 50.8, "height_mm": 25.4, "dpi": 203})
        f = QFormLayout(self)
        self.name = QLineEdit(pr.get("name", ""))
        self.kind = QComboBox()
        for k, lab in L.KINDS.items():
            self.kind.addItem(lab, k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(pr.get("kind", "zebra"))))
        self.conn = QComboBox()
        self.conn.addItem("Network (IP address, port 9100)", "network")
        self.conn.addItem("Installed Windows printer (by name)", "windows")
        self.conn.setCurrentIndex(max(0, self.conn.findData(pr.get("connection", "network"))))
        self.addr = QComboBox()
        self.addr.setEditable(True)
        try:
            from PySide6.QtPrintSupport import QPrinterInfo
            self.addr.addItems(QPrinterInfo.availablePrinterNames())
        except Exception:  # noqa: BLE001
            pass
        self.addr.setEditText(pr.get("address", ""))
        self.size = QComboBox()
        self.size.addItem("Custom", None)
        for k, v in L.SIZES.items():
            self.size.addItem(k, v)
        self.w = QDoubleSpinBox()
        self.h = QDoubleSpinBox()
        for s, v in ((self.w, pr.get("width_mm", 50.8)), (self.h, pr.get("height_mm", 25.4))):
            s.setRange(10, 300)
            s.setDecimals(1)
            s.setSuffix(" mm")
            s.setValue(float(v))
        self.size.currentIndexChanged.connect(self._size)
        self.sheet = QComboBox()
        for k, t in L.SHEET_TEMPLATES.items():
            self.sheet.addItem(f"{k} — {t['desc']}", k)
        self.sheet.setCurrentIndex(max(0, self.sheet.findData(pr.get("template", L.DEFAULT_SHEET))))
        self.sheet.currentIndexChanged.connect(self._sheet)
        self.dpi = QComboBox()
        for d in (203, 300, 600):
            self.dpi.addItem(f"{d} dpi", d)
        self.dpi.setCurrentIndex(max(0, self.dpi.findData(int(pr.get("dpi", 203)))))
        self.default = QCheckBox("Default printer")
        self.default.setChecked(bool(pr.get("default")))
        f.addRow("Name", self.name)
        f.addRow("Type", self.kind)
        f.addRow("Connection", self.conn)
        f.addRow("Address / printer", self.addr)
        f.addRow("Label sheet", self.sheet)
        f.addRow("Label size", self.size)
        wh = QHBoxLayout()
        wh.addWidget(self.w)
        wh.addWidget(QLabel("×"))
        wh.addWidget(self.h)
        f.addRow("", wh)
        f.addRow("Resolution (Zebra)", self.dpi)
        f.addRow("", self.default)
        row = QHBoxLayout()
        for text, fn in (("Print test label", self.test), ("OK", self.accept), ("Cancel", self.reject)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        f.addRow(row)
        self.form = f
        self.kind.currentIndexChanged.connect(self._kind)
        self._kind()

    def _sheet(self):
        t = L.SHEET_TEMPLATES.get(self.sheet.currentData())
        if t:
            self.w.setValue(t["w"])
            self.h.setValue(t["h"])

    def _size(self):
        v = self.size.currentData()
        if v:
            self.w.setValue(v[0])
            self.h.setValue(v[1])

    def _kind(self):
        k = self.kind.currentData()
        self.conn.setEnabled(k == "zebra")
        self.addr.setEnabled(k != "pdf")
        self.dpi.setEnabled(k == "zebra")
        sheet = k == "sheet"
        self.form.setRowVisible(self.sheet, sheet)          # sheets: the template sets the size
        self.form.setRowVisible(self.size, not sheet)
        self.form.setRowVisible(self.conn, k == "zebra")
        self.form.setRowVisible(self.dpi, k == "zebra")
        if sheet:
            self.addr.lineEdit().setPlaceholderText("Office printer (empty = PDF of the sheets)")
            self._sheet()

    def value(self) -> dict:
        k = self.kind.currentData()
        v = {"name": self.name.text().strip() or (f"Office printer — {self.sheet.currentData()}" if k == "sheet"
                                                  else L.KINDS[k]), "kind": k,
             "connection": self.conn.currentData() if k == "zebra" else "windows",
             "address": self.addr.currentText().strip(), "width_mm": self.w.value(), "height_mm": self.h.value(),
             "dpi": self.dpi.currentData(), "default": self.default.isChecked()}
        if k == "sheet":
            v["template"] = self.sheet.currentData()
        return v

    def test(self):
        try:
            msg = L.print_labels([SAMPLE], self.value())
        except (LinkError, OSError) as e:
            return QMessageBox.warning(self, "Test label", str(e))
        QMessageBox.information(self, "Test label", msg)


class PrintersDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Label printers")
        self.resize(560, 360)
        self.items = L.printers()
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Zebra printers take ZPL straight over the network; Brother, DYMO and other label printers "
                           "print through their Windows driver. Labels carry a QR code DIMS Mobile scans."))
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self.edit())
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text, fn in (("Add…", self.add), ("Edit…", self.edit), ("Remove", self.remove), ("Close", self.accept)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        q = QHBoxLayout()
        q.addWidget(QLabel("QR codes open"))
        self.qr = QLineEdit(L.qr_url())
        self.qr.setPlaceholderText("DIMS Mobile address, e.g. https://you.github.io/daedalus/shop/ — empty: plain codes")
        self.qr.setToolTip("With an address, a label's QR code is a link: any phone camera opens DIMS Mobile on the "
                           "part (projects using it, its bin, stock) or bin. Without one, only DIMS Mobile's scanner "
                           "reads it.")
        self.qr.editingFinished.connect(self._save_qr)
        here = QPushButton("This PC's DIMS Mobile")
        here.setToolTip("The address DIMS Mobile is served at from this PC (Tools ▸ DIMS Mobile)")
        here.clicked.connect(self._this_pc)
        q.addWidget(self.qr, 1)
        q.addWidget(here)
        v.addLayout(q)
        self.fill()

    def _save_qr(self):
        try:
            L.set_qr_url(self.qr.text())
        except LinkError as e:
            QMessageBox.warning(self, "Label printers", str(e))
            self.qr.setText(L.qr_url())

    def _this_pc(self):
        from ..inventory import mobile_server as MS
        srv = MS.get()
        url = srv.app_url() if srv is not None and srv.running() else f"https://{MS.lan_addresses()[0]}:{MS.HTTPS_PORT}/"
        self.qr.setText(url)
        self._save_qr()

    def fill(self):
        self.list.clear()
        for p in self.items:
            size = (f"{p.get('template')} ({L.per_sheet(p.get('template'))} per sheet)" if p.get("kind") == "sheet"
                    else f"{p['width_mm']:g}×{p['height_mm']:g} mm")
            self.list.addItem(f"{'★ ' if p.get('default') else ''}{p['name']} — {L.KINDS.get(p['kind'])} "
                              f"{p.get('address', '')}  {size}")

    def _save(self, pr, i=None):
        if pr.get("default"):
            for x in self.items:
                x["default"] = False
        if i is None:
            self.items.append(pr)
        else:
            self.items[i] = pr
        L.save_printers(self.items)
        self.fill()

    def add(self):
        d = PrinterEditor(None, self)
        if d.exec():
            self._save(d.value())

    def edit(self):
        i = self.list.currentRow()
        if i < 0:
            return
        d = PrinterEditor(self.items[i], self)
        if d.exec():
            self._save(d.value(), i)

    def remove(self):
        i = self.list.currentRow()
        if i >= 0:
            del self.items[i]
            L.save_printers(self.items)
            self.fill()


class PrintLabelsDialog(QDialog):
    def __init__(self, labels: list[dict], parent=None):
        super().__init__(parent)
        self.labels = labels
        self.setWindowTitle(f"Print {len(labels)} label{'s' if len(labels) != 1 else ''}")
        v = QVBoxLayout(self)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        v.addWidget(self.preview)
        f = QFormLayout()
        self.pr = QComboBox()
        ps = L.printers()
        for p in ps:
            self.pr.addItem(p["name"], p)
        self.pr.addItem("PDF file (Documents/DIMS/labels.pdf)", {"kind": "pdf", "name": "PDF", "width_mm": 50.8,
                                                                 "height_mm": 25.4})
        d = L.default_printer()
        if d in ps:
            self.pr.setCurrentIndex(ps.index(d))
        self.copies = QSpinBox()
        self.copies.setRange(1, 500)
        self.layout_ = QComboBox()
        self.layout_.addItem("One label per page (label size)", None)
        for k, t in L.SHEET_TEMPLATES.items():
            self.layout_.addItem(f"{k} — {t['desc']}", k)
        self.start = QSpinBox()
        self.start.setRange(1, 10)
        self.start.setToolTip("First empty label on a part-used sheet: 1 = top left, counting across then down")
        self.sheets = QLabel()
        f.addRow("Printer", self.pr)
        f.addRow("Labels", self.layout_)
        self.srow = QHBoxLayout()
        self.srow.addWidget(self.start)
        self.srow.addWidget(self.sheets, 1)
        f.addRow("Start at label", self.srow)
        f.addRow("Copies of each", self.copies)
        self.form = f
        v.addLayout(f)
        row = QHBoxLayout()
        b = QPushButton("Printers…")
        b.clicked.connect(lambda: (PrintersDialog(self).exec(), self.close()))
        row.addWidget(b)
        row.addStretch(1)
        for text, fn in (("Print", self.go), ("Cancel", self.reject)):
            x = QPushButton(text)
            x.clicked.connect(fn)
            row.addWidget(x)
        v.addLayout(row)
        self.pr.currentIndexChanged.connect(self._printer_changed)
        for w in (self.layout_, self.start, self.copies):
            (w.currentIndexChanged if isinstance(w, QComboBox) else w.valueChanged).connect(self.show_preview)
        self._printer_changed()

    def sheet(self) -> str | None:
        return self.layout_.currentData()

    def _printer_changed(self):
        p = self.pr.currentData() or {}
        k = p.get("kind")
        self.layout_.blockSignals(True)
        if k == "sheet":
            self.layout_.setCurrentIndex(max(1, self.layout_.findData(p.get("template") or L.DEFAULT_SHEET)))
        elif k != "pdf":
            self.layout_.setCurrentIndex(0)
        self.layout_.blockSignals(False)
        self.form.setRowVisible(self.layout_, k in ("sheet", "pdf", "driver"))
        self.show_preview()

    def show_preview(self, *_):
        p = self.pr.currentData() or {}
        sh = self.sheet()
        self.form.setRowVisible(self.srow, bool(sh))
        if sh:
            per = L.per_sheet(sh)
            self.start.setMaximum(per)
            n = len(L.sheet_layout(len(self.labels), sh, self.start.value(), self.copies.value()))
            self.sheets.setText(f"of {per} — {n} sheet{'s' if n != 1 else ''}")
            img = L.sheet_image(self.labels, sh, self.start.value(), 48)
            self.preview.setPixmap(QPixmap.fromImage(img).scaledToHeight(min(420, img.height()),
                                                                         Qt.SmoothTransformation))
            return
        img = L.image(self.labels[0], float(p.get("width_mm") or 50.8), float(p.get("height_mm") or 25.4), 150)
        self.preview.setPixmap(QPixmap.fromImage(img).scaledToWidth(min(420, img.width()), Qt.SmoothTransformation))

    def go(self):
        try:
            msg = L.print_labels(self.labels, self.pr.currentData(), self.copies.value(), sheet=self.sheet(),
                                 start=self.start.value() if self.sheet() else 1)
        except (LinkError, OSError) as e:
            return QMessageBox.warning(self, "Labels", str(e))
        if msg.lower().endswith(".pdf"):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(msg))
        self.accept()
        self.result_msg = msg


def open_printers(window):
    PrintersDialog(window).exec()


def print_parts(parent, inv, part_ids):
    labs = [L.part_label(inv, inv.part(i)) for i in part_ids if inv.part(i)]
    if labs:
        d = PrintLabelsDialog(labs, parent)
        d.exec()


def print_bins(parent, inv, locs=None):
    locs = locs if locs is not None else list(getattr(inv, "locations", []) or [])
    labs = [L.bin_label(inv, x) for x in locs]
    if not labs:
        return QMessageBox.information(parent, "Bin labels", "No bins (locations) yet.")
    PrintLabelsDialog(labs, parent).exec()
