"""Assign parts — fasteners first — to bins straight from Locations.

AssignToBinDialog: one bin (or section): tick the parts that live in it.
FastenerBinsDialog: every fastener with a Bin column — pick bins row by row or set many at once.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)

from ..inventory import model as M


def _spec(p) -> str:
    """Size · length · head · thread for a fastener; blank for other parts."""
    bits = [p.get("size"), (f"× {p['length']}" if p.get("length") else ""), p.get("headStyle"),
            p.get("threadStandard"), p.get("grade"), p.get("fastenerMaterial")]
    return " ".join(str(b) for b in bits if b).strip()


def _len_key(v) -> float:
    """'3/4' < '1' < '1-1/2' < '2'; '25mm' and '25' read as numbers; anything else sorts last."""
    import re
    t = str(v or "").strip().lower().replace('"', "").replace("in", "").replace("mm", "").strip()
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)[ -])?(\d+)/(\d+)", t)
    if m:
        return float(m.group(1) or 0) + int(m.group(2)) / max(1, int(m.group(3)))
    try:
        return float(t)
    except ValueError:
        return 1e9


def _key(p):
    return ((p.get("size") or "~").lower(), _len_key(p.get("length")), p["name"].lower())


def _match(p, q: str) -> bool:
    if not q:
        return True
    hay = " ".join(str(x) for x in (p.get("name"), p.get("partNumber"), p.get("qbPartNumber"), _spec(p),
                                    p.get("description"))).lower()
    return all(w in hay for w in q.lower().split())


class AssignToBinDialog(QDialog):
    """Tick the parts that belong in this bin; unticking one takes it out (no bin)."""

    def __init__(self, inv, loc, parent=None, section: str | None = None):
        super().__init__(parent)
        self.inv, self.loc = inv, loc
        self.setWindowTitle(f"Assign parts — {M.Inventory.location_label(loc)}")
        self.resize(820, 600)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.section = QComboBox()
        if loc.get("sections"):
            for c in "abc":
                self.section.addItem(f"Section {c}", c)
            if section:
                self.section.setCurrentIndex(max(0, self.section.findData(section)))
            top.addWidget(QLabel("Put in"))
            top.addWidget(self.section)
        self.section.setVisible(bool(loc.get("sections")))
        self.kind = QComboBox()
        self.kind.addItem("Fasteners", "fastener")
        self.kind.addItem("All parts", "all")
        for k, lab in M.TYPES[1:]:
            self.kind.addItem(lab + "s", k)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search size, length, name, part number…")
        self.q.setClearButtonEnabled(True)
        self.free = QCheckBox("Only parts with no bin")
        top.addWidget(self.kind)
        top.addWidget(self.q, 1)
        top.addWidget(self.free)
        v.addLayout(top)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["In this bin", "Part", "Size / spec", "Now in"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.itemChanged.connect(self._ticked)
        self.table.cellDoubleClicked.connect(lambda r, _c: self._toggle(r))
        v.addWidget(self.table, 1)
        self.note = QLabel()
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Save")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.checked: dict[str, bool] = {}
        for p in inv.parts:
            self.checked[p["id"]] = (p.get("locationId") or None) == self.target()
        self._orig = dict(self.checked)
        for w in (self.kind, self.section):
            w.currentIndexChanged.connect(lambda *_: self.fill())
        self.section.currentIndexChanged.connect(self._section_changed)
        self.q.textChanged.connect(lambda *_: self.fill())
        self.free.toggled.connect(lambda *_: self.fill())
        self.fill()

    def target(self) -> str:
        sec = self.section.currentData() if self.loc.get("sections") else None
        return f"{self.loc['id']}::{sec}" if sec else self.loc["id"]

    def _section_changed(self, *_):
        t = self.target()
        if any(self.checked[k] != self._orig[k] for k in self.checked):
            return                                          # keep edits; they go to the newly picked section
        for p in self.inv.parts:
            self.checked[p["id"]] = (p.get("locationId") or None) == t
        self._orig = dict(self.checked)
        self.fill()

    def rows(self):
        k, q, t = self.kind.currentData(), self.q.text().strip(), self.target()
        out = []
        for p in self.inv.parts:
            if p.get("discontinued") and not self.checked.get(p["id"]):
                continue
            if k != "all" and p.get("type") != k and not self.checked.get(p["id"]):
                continue
            if self.free.isChecked() and p.get("locationId") and p.get("locationId") != t \
                    and not self.checked.get(p["id"]):
                continue
            if not _match(p, q):
                continue
            out.append(p)
        out.sort(key=lambda p: (not self.checked.get(p["id"]), *_key(p)))
        return out

    def fill(self):
        self.table.blockSignals(True)
        rows = self.rows()
        self.table.setRowCount(len(rows))
        t = self.target()
        for r, p in enumerate(rows):
            c = QTableWidgetItem()
            now = p.get("locationId")
            held = bool(now) and now != t and self.inv.locked_bin(now) is not None    # stuck in another locked bin
            c.setFlags((Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable) if not held
                       else Qt.ItemIsSelectable)
            c.setCheckState(Qt.Checked if self.checked.get(p["id"]) else Qt.Unchecked)
            c.setData(Qt.UserRole, p["id"])
            self.table.setItem(r, 0, c)
            self.table.setItem(r, 1, QTableWidgetItem(M.label(p)))
            self.table.setItem(r, 2, QTableWidgetItem(_spec(p)))
            it = QTableWidgetItem("" if now == t else ((self.inv.location_label_for(now) or "—")
                                                       + (" 🔒" if held else "")))
            if held:
                it.setToolTip("In a locked bin — unlock it to move this part")
            elif now and now != t:
                it.setToolTip("Ticking it moves it here")
            self.table.setItem(r, 3, it)
        self.table.blockSignals(False)
        self._summary()

    def _toggle(self, r):
        it = self.table.item(r, 0)
        if not it.flags() & Qt.ItemIsEnabled:
            return
        it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)

    def _ticked(self, it):
        if it.column() == 0:
            self.checked[it.data(Qt.UserRole)] = it.checkState() == Qt.Checked
            self._summary()

    def changes(self) -> tuple[list[str], list[str]]:
        """(parts to put in this bin, parts to take out of it)."""
        t = self.target()
        add = [pid for pid, on in self.checked.items() if on and
               (next(p for p in self.inv.parts if p["id"] == pid).get("locationId") or None) != t]
        rm = [pid for pid, on in self.checked.items() if not on and
              (next(p for p in self.inv.parts if p["id"] == pid).get("locationId") or None) == t]
        return add, rm

    def _summary(self):
        add, rm = self.changes()
        moving = [pid for pid in add if next(p for p in self.inv.parts if p["id"] == pid).get("locationId")]
        n = sum(1 for on in self.checked.values() if on)
        txt = f"{n} part{'s' if n != 1 else ''} in {self.inv.location_label_for(self.target())}"
        if add or rm:
            txt += f" · {len(add)} to add" + (f" ({len(moving)} moved from another bin)" if moving else "") \
                + (f" · {len(rm)} to take out (no bin)" if rm else "")
        self.note.setText(txt)

    def apply(self) -> int:
        add, rm = self.changes()
        return self.inv.assign_bin(add, self.target()) + self.inv.assign_bin(rm, None)


class FastenerBinsDialog(QDialog):
    """Every fastener (or part) with its bin — change bins in the table or set many at once."""

    def __init__(self, inv, parent=None, kind="fastener"):
        super().__init__(parent)
        self.inv = inv
        self.setWindowTitle("Assign fasteners to bins")
        self.resize(900, 640)
        self.opts = [("", "No bin")] + [(v, lab) for v, lab in inv.location_options()
                                         if inv.locked_bin(v) is None]                # can't move into a locked bin
        self.new: dict[str, str | None] = {}
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.kind = QComboBox()
        self.kind.addItem("Fasteners", "fastener")
        self.kind.addItem("All parts", "all")
        for k, lab in M.TYPES[1:]:
            self.kind.addItem(lab + "s", k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(kind)))
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search size, length, name, part number…")
        self.q.setClearButtonEnabled(True)
        self.free = QCheckBox("Only parts with no bin")
        top.addWidget(self.kind)
        top.addWidget(self.q, 1)
        top.addWidget(self.free)
        v.addLayout(top)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Part", "Size / spec", "On hand", "Bin"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(3, QHeaderView.Interactive)
        self.table.setColumnWidth(3, 200)
        v.addWidget(self.table, 1)
        bulk = QHBoxLayout()
        bulk.addWidget(QLabel("Selected rows →"))
        self.bulk = QComboBox()
        for val, lab in self.opts:
            self.bulk.addItem(lab, val)
        bulk.addWidget(self.bulk)
        b = QPushButton("Set bin")
        b.clicked.connect(self.set_selected)
        bulk.addWidget(b)
        bulk.addStretch(1)
        self.note = QLabel()
        bulk.addWidget(self.note)
        v.addLayout(bulk)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Save")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.kind.currentIndexChanged.connect(lambda *_: self.fill())
        self.q.textChanged.connect(lambda *_: self.fill())
        self.free.toggled.connect(lambda *_: self.fill())
        self.fill()

    def bin_of(self, p):
        return self.new.get(p["id"], p.get("locationId") or "")

    def rows(self):
        k, q = self.kind.currentData(), self.q.text().strip()
        out = [p for p in self.inv.parts if not p.get("discontinued") and (k == "all" or p.get("type") == k)
               and _match(p, q) and (not self.free.isChecked() or not (p.get("locationId") or ""))]
        out.sort(key=_key)
        return out

    def fill(self):
        rows = self.rows()
        self.table.setRowCount(len(rows))
        for r, p in enumerate(rows):
            it = QTableWidgetItem(M.label(p))
            it.setData(Qt.UserRole, p["id"])
            self.table.setItem(r, 0, it)
            self.table.setItem(r, 1, QTableWidgetItem(_spec(p)))
            self.table.setItem(r, 2, QTableWidgetItem(f"{M.num(p.get('currentStock')):g}"))
            cb = QComboBox()
            for val, lab in self.opts:
                cb.addItem(lab, val)
            cur = self.bin_of(p)
            i = cb.findData(cur)
            if i < 0 and cur:
                cb.addItem(self.inv.location_label_for(cur) or "Missing bin", cur)
                i = cb.count() - 1
            cb.setCurrentIndex(max(0, i))
            if self.inv.locked_bin(cur) is not None:
                cb.setEnabled(False)
                cb.setToolTip("In a locked bin — unlock it in Locations to move this part")
            cb.currentIndexChanged.connect(lambda _i, pid=p["id"], c=cb: self._set(pid, c.currentData()))
            self.table.setCellWidget(r, 3, cb)
        self._summary()

    def _set(self, pid, val):
        p = next(x for x in self.inv.parts if x["id"] == pid)
        if (val or "") == (p.get("locationId") or ""):
            self.new.pop(pid, None)
        else:
            self.new[pid] = val or ""
        self._summary()

    def set_selected(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        val = self.bulk.currentData()
        for r in rows:
            cb = self.table.cellWidget(r, 3)
            if cb.isEnabled():
                cb.setCurrentIndex(max(0, cb.findData(val)))
        self._summary()

    def _summary(self):
        n = len(self.new)
        self.note.setText(f"{n} change{'s' if n != 1 else ''}" if n else "No changes")

    def apply(self) -> int:
        by_bin: dict[str, list[str]] = {}
        for pid, val in self.new.items():
            by_bin.setdefault(val, []).append(pid)
        return sum(self.inv.assign_bin(ids, val or None) for val, ids in by_bin.items())
