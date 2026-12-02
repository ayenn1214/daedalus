"""Tracking numbers on DIMS part orders (Parts On Order ▸ Tracking)."""
from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QMessageBox, QPushButton, QVBoxLayout)

from ..inventory import shipping as SH


class TrackingDialog(QDialog):
    def __init__(self, page, order):
        super().__init__(page)
        self.page, self.o = page, order
        inv = page.inv
        part = (inv.part(order.get("partId")) or {}).get("name", "(deleted part)")
        self.setWindowTitle("Tracking")
        self.resize(560, 360)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(f"<b>{part}</b> ×{order.get('qty')} · {order.get('vendorName') or '—'}"
                           + (f" · PO {order['poNumber']}" if order.get("poNumber") else "")))
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self.open())
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.num = QLineEdit()
        self.num.setPlaceholderText("Tracking number")
        self.num.textChanged.connect(self._guess)
        self.car = QComboBox()
        for k, lab in SH.CARRIERS.items():
            self.car.addItem(lab, k)
        add = QPushButton("Add")
        add.clicked.connect(self.add)
        row.addWidget(self.num, 1)
        row.addWidget(self.car)
        row.addWidget(add)
        v.addLayout(row)
        self.whole_po = QCheckBox("Add to every open order on this PO")
        self.whole_po.setChecked(bool(order.get("poNumber")))
        self.whole_po.setEnabled(bool(order.get("poNumber")))
        v.addWidget(self.whole_po)
        row = QHBoxLayout()
        for text, fn in (("Open tracking page", self.open), ("Check status", self.check), ("Remove", self.remove),
                         ("Close", self.accept)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.fill()

    def _guess(self, t):
        c = SH.detect(t)[0]
        self.car.setCurrentIndex(max(0, self.car.findData(c)))

    def fill(self):
        self.list.clear()
        for t in self.o.get("tracking") or []:
            s = f"{SH.CARRIERS.get(t['carrier'], t['carrier'])}  {t['number']}"
            if t.get("status"):
                s += f"  —  {t['status']}"
            if t.get("eta"):
                s += f"  ·  expected {t['eta']}"
            self.list.addItem(s)

    def cur(self):
        i = self.list.currentRow()
        tr = self.o.get("tracking") or []
        return tr[i] if 0 <= i < len(tr) else (tr[0] if len(tr) == 1 else None)

    def add(self):
        n, car = self.num.text(), self.car.currentData()
        try:
            if self.whole_po.isChecked() and self.o.get("poNumber"):
                SH.add_tracking_to_po(self.page.inv, self.o["poNumber"], n, car)
                SH.add_tracking(self.o, n, car)
            else:
                SH.add_tracking(self.o, n, car)
        except SH.ShippingError as e:
            return QMessageBox.warning(self, "Tracking", str(e))
        self.num.clear()
        self.page.commit("Tracking number added")
        self.fill()

    def open(self):
        t = self.cur()
        if t:
            QDesktopServices.openUrl(QUrl(SH.track_url(t["carrier"], t["number"])))

    def check(self):
        t = self.cur()
        if not t:
            return
        try:
            SH.refresh(t)
        except SH.ShippingError as e:
            return QMessageBox.information(self, "Tracking", str(e))
        self.page.commit(f"Tracking: {t['status'] or 'checked'}")
        self.fill()

    def remove(self):
        t = self.cur()
        if t:
            SH.remove_tracking(self.o, t["number"])
            self.page.commit("Tracking number removed")
            self.fill()


def open_tracking(page, order):
    TrackingDialog(page, order).exec()
