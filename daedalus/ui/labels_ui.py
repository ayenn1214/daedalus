"""Label printers: set them up (Tools ▸ Shop floor ▸ Label printers…) and print part / bin labels from DIMS."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QFrame, QLineEdit, QListWidget, QMessageBox, QPushButton, QSpinBox, QVBoxLayout)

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
        here.setToolTip("The address DIMS Mobile is served at from this PC (Tools ▸ DIMS Mobile) — shop Wi-Fi only, "
                        "and only while this PC is on")
        here.clicked.connect(self._this_pc)
        web = QPushButton("Hosted (GitHub Pages)")
        web.setToolTip(f"{L.hosted_url()} — any phone with internet; GitHub Pages has to be on for the repo")
        web.clicked.connect(lambda: (self.qr.setText(L.hosted_url()), self._save_qr()))
        q.addWidget(self.qr, 1)
        q.addWidget(here)
        q.addWidget(web)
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
    def __init__(self, labels: list[dict], parent=None, inv=None):
        super().__init__(parent)
        self.labels = labels
        self.pick = [True] * len(labels)              # bin labels: which ones to print (all to start)
        self.inv = inv
        self.changed = False                          # bin label borders changed (saved on the bins)
        self.shown = 0                                # which label the single-label preview shows
        self.setWindowTitle(f"Print {len(labels)} label{'s' if len(labels) != 1 else ''}")
        v = QVBoxLayout(self)
        if not L.qr_url():                            # QR codes would be plain codes: a phone camera can't open them
            warn = QFrame()
            warn.setStyleSheet("QFrame { background: #FFF4D6; border: 1px solid #E8C35A; border-radius: 6px; }"
                               "QLabel { border: none; background: transparent; }")
            wl = QVBoxLayout(warn)
            t = QLabel("<b>These QR codes aren't links yet.</b> DIMS Mobile's own scanner reads them, but a phone "
                       "camera won't open anything. Pick where the QR codes should open DIMS Mobile:")
            t.setWordWrap(True)
            wl.addWidget(t)
            row = QHBoxLayout()
            for text, url_fn, tip in (
                    ("Hosted (GitHub Pages)", L.hosted_url,
                     "Any phone with internet. GitHub Pages has to be on for the repo: Settings ▸ Pages ▸ main /docs"),
                    ("This PC's DIMS Mobile", self._pc_url, "Shop Wi-Fi only, and only while this PC is on")):
                b = QPushButton(text)
                b.setToolTip(tip)
                b.clicked.connect(lambda _=False, f=url_fn, w=warn: self._use_qr_url(f(), w))
                row.addWidget(b)
            row.addStretch(1)
            wl.addLayout(row)
            v.addWidget(warn)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        v.addWidget(self.preview)
        self.bins = None
        if any(lab.get("bin_id") for lab in labels):     # bin labels: border, and W (out of sequence) for bordered bins
            from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem
            hint = QLabel("Tick the bins to print. Border prints a frame on the bin's label; a bordered bin can leave "
                          "the numbering as a W bin (A2-W01). Border and W bin are saved on the bin.")
            hint.setWordWrap(True)
            v.addWidget(hint)
            fr = QHBoxLayout()
            self.find = QLineEdit()
            self.find.setPlaceholderText("Filter bins: serial, rack, shelf or a part (e.g. A2, 3/8, washer)")
            self.find.setClearButtonEnabled(True)
            self.find.textChanged.connect(self._filter)
            self.rack = QComboBox()
            self.rack.addItem("All racks", None)
            racks = sorted({str(x.get("rack")) for x in getattr(inv, "locations", []) or [] if x.get("rack")})
            for r in racks:
                self.rack.addItem(r, r)
            self.rack.currentIndexChanged.connect(self._filter)
            fr.addWidget(self.find, 1)
            fr.addWidget(self.rack)
            for text, on in (("Tick shown", True), ("Untick shown", False)):
                b = QPushButton(text)
                b.clicked.connect(lambda _=False, o=on: self.pick_shown(o))
                fr.addWidget(b)
            v.addLayout(fr)
            self.bins = QTableWidget(len(labels), 4)
            self.bins.setHorizontalHeaderLabels(["Print", "In the bin", "Border", "W bin"])
            self.bins.verticalHeader().hide()
            self.bins.setSelectionBehavior(QAbstractItemView.SelectRows)
            self.bins.setEditTriggers(QAbstractItemView.NoEditTriggers)
            hh = self.bins.horizontalHeader()
            hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
            hh.setSectionResizeMode(1, QHeaderView.Stretch)
            for c in (2, 3):
                hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
            self.bins.setMinimumHeight(220)
            self._fill_bins()
            self.bins.itemChanged.connect(self._bin_item_changed)
            self.bins.currentCellChanged.connect(lambda r, *_: self._show_label(r))
            v.addWidget(self.bins)
            br = QHBoxLayout()
            for text, on in (("Border on all", True), ("Border on none", False)):
                b = QPushButton(text)
                b.clicked.connect(lambda _=False, o=on: self.set_borders(o))
                br.addWidget(b)
            br.addStretch(1)
            v.addLayout(br)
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

    # ---- QR address
    @staticmethod
    def _pc_url() -> str:
        from ..inventory import mobile_server as MS
        srv = MS.get()
        return srv.app_url() if srv is not None and srv.running() else f"https://{MS.lan_addresses()[0]}:{MS.HTTPS_PORT}/"

    def _use_qr_url(self, url: str, banner=None):
        try:
            L.set_qr_url(url)
        except LinkError as e:
            return QMessageBox.warning(self, "Labels", str(e))
        L.relink(self.labels)
        if banner is not None:
            banner.hide()
        self.show_preview()

    # ---- bin label borders and W bins
    def _loc(self, i: int):
        bid = self.labels[i].get("bin_id")
        return next((x for x in getattr(self.inv, "locations", []) or [] if x.get("id") == bid), None)

    def _refresh_label(self, i: int):
        loc = self._loc(i)
        if loc is not None and self.inv is not None:
            new = L.bin_label(self.inv, loc)
            self.labels[i].clear()
            self.labels[i].update(new)

    def _bin_loc(self, i):
        return self._loc(i) or {}

    def _fill_bins(self):
        from PySide6.QtWidgets import QTableWidgetItem
        self.bins.blockSignals(True)
        for i, lab in enumerate(self.labels):
            name = QTableWidgetItem(lab.get("title") or "?")
            name.setData(Qt.UserRole, i)
            name.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            name.setCheckState(Qt.Checked if self.pick[i] else Qt.Unchecked)
            self.bins.setItem(i, 0, name)
            parts = [L.plain(t).split(":", 1)[-1].strip() for t in lab.get("items") or []]
            parts = [t for t in parts if t and t != "—"]
            what = QTableWidgetItem(", ".join(parts) if parts else "Empty")
            what.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            self.bins.setItem(i, 1, what)
            for c, on, ok in ((2, lab.get("border"), not lab.get("w_bin")), (3, lab.get("w_bin"), lab.get("border"))):
                it = QTableWidgetItem()
                fl = Qt.ItemIsUserCheckable | Qt.ItemIsSelectable
                if ok:
                    fl |= Qt.ItemIsEnabled
                it.setFlags(fl)
                it.setCheckState(Qt.Checked if on else Qt.Unchecked)
                it.setToolTip("A W bin always has a border" if c == 2 and not ok else
                              "Tick Border first — only bordered bins can be W bins" if c == 3 and not ok else
                              "Out of sequence: its own W number on the shelf" if c == 3 else "Frame on the label")
                self.bins.setItem(i, c, it)
        self.bins.blockSignals(False)
        self._filter()
        self._count()

    # ---- which bins print
    def chosen(self) -> list[dict]:
        if self.bins is None:
            return self.labels
        return [lab for i, lab in enumerate(self.labels) if self.pick[i]]

    def _count(self):
        n = len(self.chosen())
        self.setWindowTitle(f"Print {n} label{'s' if n != 1 else ''}"
                            + (f" (of {len(self.labels)} bins)" if self.bins is not None else ""))

    def _matches(self, i: int) -> bool:
        loc = self._bin_loc(i)
        rk = self.rack.currentData()
        if rk and str(loc.get("rack")) != rk:
            return False
        q = self.find.text().strip().lower()
        if not q:
            return True
        lab = self.labels[i]
        hay = " ".join([lab.get("title") or "", str(loc.get("rack") or ""), f"shelf {loc.get('shelf')}",
                        loc.get("name") or ""] + [L.plain(t) for t in lab.get("items") or []]).lower()
        return all(w in hay for w in q.split())

    def _filter(self, *_):
        if self.bins is None:
            return
        for i in range(len(self.labels)):
            self.bins.setRowHidden(i, not self._matches(i))

    def pick_shown(self, on: bool):
        for i in range(len(self.labels)):
            if not self.bins.isRowHidden(i):
                self.pick[i] = on
        self._fill_bins()
        self.show_preview()

    def set_picked(self, ids, only: bool = True):
        """Tick the bins with these location ids (and untick the rest when only)."""
        ids = set(ids)
        for i, lab in enumerate(self.labels):
            if lab.get("bin_id") in ids:
                self.pick[i] = True
            elif only:
                self.pick[i] = False
        if self.bins is not None:
            self._fill_bins()
        self.show_preview()

    def set_border(self, i: int, on: bool):
        lab = self.labels[i]
        if bool(lab.get("border")) == on or (lab.get("w_bin") and not on):
            return
        loc = self._loc(i)
        if loc is not None:
            if on:
                loc["labelBorder"] = True
            else:
                loc.pop("labelBorder", None)
            self.changed = True
            self._refresh_label(i)
        else:
            lab["border"] = on

    def set_w(self, i: int, on: bool):
        loc = self._loc(i)
        if loc is None or self.inv is None or bool(loc.get("wBin")) == on:
            return
        try:
            self.inv.set_w_bin(loc["id"], on)
        except ValueError as e:
            return QMessageBox.warning(self, "W bin", str(e))
        self.changed = True
        self._refresh_label(i)

    def set_borders(self, on: bool):
        if self.bins is None:
            return
        for i in range(len(self.labels)):
            self.set_border(i, on)
        self._fill_bins()
        self.show_preview()

    def _bin_item_changed(self, it):
        r, c = it.row(), it.column()
        on = it.checkState() == Qt.Checked
        if c == 0:
            self.pick[r] = on
            self._count()
            self.shown = r
            return self.show_preview()
        (self.set_border if c == 2 else self.set_w)(r, on)
        self._fill_bins()
        self.shown = r
        self.show_preview()

    def _show_label(self, row):
        if row is not None and row >= 0:
            self.shown = row
            self.show_preview()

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
        labs = self.chosen()
        if sh:
            per = L.per_sheet(sh)
            self.start.setMaximum(per)
            n = len(L.sheet_layout(len(labs), sh, self.start.value(), self.copies.value())) if labs else 0
            self.sheets.setText(f"of {per} — {n} sheet{'s' if n != 1 else ''}")
            img = L.sheet_image(labs, sh, self.start.value(), 48)
            self.preview.setPixmap(QPixmap.fromImage(img).scaledToHeight(min(420, img.height()),
                                                                         Qt.SmoothTransformation))
            return
        img = L.image(self.labels[min(self.shown, len(self.labels) - 1)], float(p.get("width_mm") or 50.8),
                      float(p.get("height_mm") or 25.4), 150)
        self.preview.setPixmap(QPixmap.fromImage(img).scaledToWidth(min(420, img.width()), Qt.SmoothTransformation))

    def go(self):
        labs = self.chosen()
        if not labs:
            return QMessageBox.information(self, "Labels", "Tick at least one bin to print.")
        try:
            msg = L.print_labels(labs, self.pr.currentData(), self.copies.value(), sheet=self.sheet(),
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


def print_bins(parent, inv, locs=None, pick=None):
    """Bin labels: every bin is listed — tick the ones to print. pick = location ids to start ticked (else all)."""
    locs = locs if locs is not None else list(getattr(inv, "locations", []) or [])
    if hasattr(inv, "sorted_locations") and locs is getattr(inv, "locations", None):
        locs = inv.sorted_locations()
    labs = [L.bin_label(inv, x) for x in locs]
    if not labs:
        return QMessageBox.information(parent, "Bin labels", "No bins (locations) yet.")
    d = PrintLabelsDialog(labs, parent, inv=inv)
    if pick is not None:
        d.set_picked(pick)
    d.exec()
    if d.changed and hasattr(parent, "commit"):           # borders are saved on the bins, printed or not
        n = sum(1 for x in locs if x.get("labelBorder") or x.get("wBin"))
        w = sum(1 for x in locs if x.get("wBin"))
        parent.commit(f"Bin labels saved — {n} bordered, {w} W bin{'s' if w != 1 else ''}")
    return d
