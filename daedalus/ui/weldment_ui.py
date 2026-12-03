"""Weldment cut list: items with quantities, lengths, end angles, mass and sub-weldments; edit item
properties, propagate one to many, exclude items, sort, export CSV, make the as-welded / as-machined
configurations and save a sketch as a custom profile."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..core import weldments as W
from ..core.features import FeatureError

COLS = [("Item", "item"), ("Qty", "qty"), ("Description", "description"), ("Part no.", "part_number"),
        ("Section", "section"), ("Length", "length"), ("Long point", "long_point"), ("Angle 1", "angle1"),
        ("Angle 2", "angle2"), ("Sub-weldment", "sub_weldment"), ("kg", "total_kg"), ("Exclude", "exclude")]
EDITABLE = {"description", "part_number"}


class CutListDialog(QDialog):
    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.setWindowTitle("Weldment cut list")
        self.resize(1040, 520)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Sort"))
        self.sort = QComboBox()
        self.sort.addItems(W.SORTS)
        self.collect = QCheckBox("Collect identical")
        self.collect.setChecked(True)
        self.excl = QCheckBox("Show excluded")
        for w in (self.sort, self.collect, self.excl):
            top.addWidget(w)
        top.addStretch(1)
        self.total = QLabel()
        top.addWidget(self.total)
        v.addLayout(top)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(self._headers())
        self.table.itemChanged.connect(self._edited)
        v.addWidget(self.table, 1)
        row = QHBoxLayout()
        for text, fn in (("Propagate…", self.propagate), ("Export CSV…", self.export),
                         ("As Welded / As Machined", self.configs), ("Save sketch as profile…", self.save_profile),
                         ("Close", self.accept)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.sort.currentTextChanged.connect(lambda _t: self.fill())
        self.collect.toggled.connect(lambda _b: self.fill())
        self.excl.toggled.connect(lambda _b: self.fill())
        self.fill()

    @staticmethod
    def _headers():
        from ..core import units as U
        out = []
        for c, key in COLS:
            if key in ("length", "long_point"):
                c = f"{c} ({U.label('length')})"
            elif key == "total_kg":
                c = f"Mass ({U.label('mass')})"
            out.append(c)
        return out

    def fill(self):
        from ..core import units as U
        self.table.setHorizontalHeaderLabels(self._headers())
        self._filling = True
        self.rows = W.cut_list_items(self.doc, collect_identical=self.collect.isChecked(),
                                     sort=self.sort.currentText(), include_excluded=self.excl.isChecked())
        t = self.table
        t.setRowCount(len(self.rows))
        for r, row in enumerate(self.rows):
            for c, (_lab, key) in enumerate(COLS):
                if key == "exclude":
                    it = QTableWidgetItem()
                    it.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                    it.setCheckState(Qt.Checked if row.get("exclude") else Qt.Unchecked)
                else:
                    val = row.get(key, "")
                    if key in ("length", "long_point") and isinstance(val, (int, float)):
                        txt = U.fmt(val, "length", show_unit=False)
                    elif key == "total_kg" and isinstance(val, (int, float)):
                        txt = U.fmt(val, "mass", show_unit=False)
                    else:
                        txt = "" if val is None else (f"{val:g}" if isinstance(val, float) else str(val))
                    it = QTableWidgetItem(txt)
                    flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
                    if key in EDITABLE:
                        flags |= Qt.ItemIsEditable
                    it.setFlags(flags)
                t.setItem(r, c, it)
        t.resizeColumnsToContents()
        kg = sum(r.get("total_kg") or 0 for r in self.rows)
        self.total.setText(f"{sum(r['qty'] for r in self.rows)} bodies · {U.fmt(kg, 'mass')}")
        self._filling = False

    def _edited(self, it):
        if getattr(self, "_filling", False):
            return
        key = COLS[it.column()][1]
        row = self.rows[it.row()]
        if key == "exclude":
            W.set_item_props(self.doc, row["key"], exclude=it.checkState() == Qt.Checked or None)
            return self.fill()
        if key in EDITABLE:
            W.set_item_props(self.doc, row["key"], **{key: it.text().strip()})

    def propagate(self):
        r = self.table.currentRow()
        if r < 0:
            return QMessageBox.information(self, "Propagate", "Pick a cell to copy first.")
        key = COLS[self.table.currentColumn()][1]
        if key not in EDITABLE:
            return QMessageBox.information(self, "Propagate", "Pick a Description or Part no. cell.")
        val = self.rows[r].get(key, "")
        sel = sorted({i.row() for i in self.table.selectedItems()})
        keys = [self.rows[i]["key"] for i in sel] if len(sel) > 1 else None
        n = W.propagate_prop(self.doc, key, val, keys)
        self.fill()
        QMessageBox.information(self, "Propagate", f"Copied to {n} item(s).")

    def export(self):
        fn, _ = QFileDialog.getSaveFileName(self, "Cut list", "cut list.csv", "CSV (*.csv)")
        if fn:
            W.cut_list_csv(self.doc, fn, collect_identical=self.collect.isChecked(), sort=self.sort.currentText())

    def configs(self):
        try:
            out = W.weldment_configurations(self.doc)
        except FeatureError as e:
            return QMessageBox.warning(self, "Configurations", str(e))
        QMessageBox.information(self, "Configurations", "As Welded suppresses: " +
                                (", ".join(out["As Welded"]) or "nothing (no machining after the weldment)"))

    def save_profile(self):
        sketches = [f.name for f in self.doc.features if f.TYPE == "sketch"]
        if not sketches:
            return QMessageBox.information(self, "Profile", "Draw the section in a 2D sketch first.")
        sk, ok = QInputDialog.getItem(self, "Save profile", "Sketch with the section:", sketches, 0, False)
        if not ok:
            return
        name, ok = QInputDialog.getText(self, "Save profile", "Profile name:", text=sk)
        if not ok or not name.strip():
            return
        try:
            outer, holes = W.profile_from_sketch(self.doc, sk)
            p = W.save_profile(name.strip(), outer, holes)
        except FeatureError as e:
            return QMessageBox.warning(self, "Profile", str(e))
        QMessageBox.information(self, "Profile", f"Saved {p}. Use it in a Frame: profile custom, custom_profile "
                                                 f"{name.strip()}.")


def open_cut_list(window):
    if not window.doc.result.cutlists:
        return QMessageBox.information(window, "Cut list", "No Frame, gusset or weld bead yet.")
    CutListDialog(window.doc, window).exec()
