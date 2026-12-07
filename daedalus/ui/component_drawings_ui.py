"""Drawings for all components: one detail drawing per subassembly and per distinct part of the assembly."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from ..errors import FeatureError

SIZES_ISO = ["Auto", "A4", "A3", "A2", "A1", "A0"]
SIZES_ANSI = ["Auto", "Letter (A)", "Tabloid (B)", "ANSI C", "ANSI D", "ANSI E"]
KIND_TXT = {"subassembly": "Subassembly", "part": "Part", "standard": "Standard / purchased"}


class ComponentDrawingsDialog(QDialog):
    """Pick the components, sheet and views; makes the drawings in one undo step."""

    def __init__(self, doc, parent=None, scope: str | None = None):
        super().__init__(parent)
        self.doc = doc
        self.scope = scope                          # a subassembly: it and the parts under it
        self.result_info = None
        self.setWindowTitle("Drawings for all components" + (f" — {scope}" if scope else ""))
        self.resize(760, 620)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("One detail drawing per subassembly and per distinct part (copies and pattern instances "
                           "share one, with QTY in the title block). Parts are drawn in their own frame; "
                           "subassemblies as placed, with balloons and their own parts list."))
        v.itemAt(0).widget().setWordWrap(True)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Make", "Drawing no.", "Component", "Type", "Qty", ""])
        self.tree.setRootIsDecorated(True)
        h = self.tree.header()
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        for c in (0, 1, 3, 4, 5):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        v.addWidget(self.tree, 1)
        sel = QHBoxLayout()
        for text, fn in (("All", lambda: self._check_all(True)), ("None", lambda: self._check_all(False)),
                         ("Only new", self._only_new)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            sel.addWidget(b)
        sel.addStretch(1)
        self.count = QLabel()
        sel.addWidget(self.count)
        v.addLayout(sel)

        f = QFormLayout()
        self.std_parts = QCheckBox("Include standard / purchased parts (fasteners, bought-out)")
        self.std_parts.toggled.connect(self.populate)
        f.addRow("", self.std_parts)
        self.standard = QComboBox()
        self.standard.addItems(["ISO", "ANSI"])
        self.units = QComboBox()
        self.units.addItems(["mm", "in"])
        try:
            if (getattr(doc, "units", "mm") or "mm") in ("in", "inch"):
                self.units.setCurrentText("in")
                self.standard.setCurrentText("ANSI")
        except Exception:  # noqa: BLE001
            pass
        self.size = QComboBox()
        self.standard.currentTextChanged.connect(self._sizes)
        self._sizes()
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        for w in (QLabel("Standard"), self.standard, QLabel("Units"), self.units, QLabel("Sheet"), self.size):
            rl.addWidget(w)
        rl.addStretch(1)
        f.addRow("Format", row)
        vrow = QWidget()
        vl = QHBoxLayout(vrow)
        vl.setContentsMargins(0, 0, 0, 0)
        self.views = {}
        for n, on in (("front", True), ("top", True), ("right", True), ("iso", True), ("left", False),
                      ("back", False), ("bottom", False)):
            c = QCheckBox(n)
            c.setChecked(on)
            self.views[n] = c
            vl.addWidget(c)
        vl.addStretch(1)
        f.addRow("Views", vrow)
        self.one = QCheckBox("One drawing, a sheet per component (otherwise a drawing each)")
        self.flat = QCheckBox("Add a flat-pattern sheet to sheet-metal parts")
        self.flat.setChecked(True)
        self.replace = QCheckBox("Remake drawings that already exist (otherwise they're kept)")
        for w in (self.one, self.flat, self.replace):
            f.addRow("", w)
        prow = QWidget()
        pl = QHBoxLayout(prow)
        pl.setContentsMargins(0, 0, 0, 0)
        self.pdf = QCheckBox("Export PDFs to")
        self.pdf_dir = QLineEdit()
        start = getattr(doc, "path", None)
        from pathlib import Path
        self.pdf_dir.setText(str(Path(start).parent / "Drawings") if start else str(Path.home() / "Drawings"))
        br = QPushButton("…")
        br.setFixedWidth(28)
        br.clicked.connect(self._browse)
        for w in (self.pdf, self.pdf_dir, br):
            pl.addWidget(w)
        f.addRow("", prow)
        v.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Make drawings")
        bb.accepted.connect(self.run)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.tree.itemChanged.connect(lambda *_: self._counted())
        self.populate()

    # ------------------------------------------------------------------ rows
    def _sizes(self):
        cur = self.size.currentText()
        self.size.clear()
        self.size.addItems(SIZES_ANSI if self.standard.currentText() == "ANSI" else SIZES_ISO)
        if cur and self.size.findText(cur) >= 0:
            self.size.setCurrentText(cur)

    def _in_scope(self, rows):
        if not self.scope:
            return rows
        mem = set(self.doc.subassembly_members(self.scope))
        return [r for r in rows if r["name"] == self.scope and r["kind"] == "subassembly"
                or set(r["objects"]) <= mem]

    def populate(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        self.rows = self._in_scope(self.doc.component_drawings(standard_parts=self.std_parts.isChecked()))
        stack = []
        for r in self.rows:
            it = QTreeWidgetItem(["", r.get("number") or "—", str(r["name"]), KIND_TXT.get(r["kind"], r["kind"]),
                                  str(r["qty"]), "exists" if r["exists"] else ""])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Unchecked if r["exists"] else Qt.Checked)
            it.setData(0, Qt.UserRole, r["drawing"])
            it.setToolTip(2, ", ".join(r["objects"])[:300])
            lvl = max(1, int(r.get("level", 1)))
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            (stack[-1][1].addChild(it) if stack else self.tree.addTopLevelItem(it))
            if r["kind"] == "subassembly":
                stack.append((lvl, it))
        self.tree.expandAll()
        self.tree.blockSignals(False)
        self._counted()

    def _items(self):
        from PySide6.QtWidgets import QTreeWidgetItemIterator
        out, itr = [], QTreeWidgetItemIterator(self.tree)
        while itr.value():
            out.append(itr.value())
            itr += 1
        return out

    def _check_all(self, on):
        for it in self._items():
            it.setCheckState(0, Qt.Checked if on else Qt.Unchecked)

    def _only_new(self):
        for it in self._items():
            it.setCheckState(0, Qt.Unchecked if it.text(5) else Qt.Checked)

    def chosen(self) -> list[str]:
        return [it.data(0, Qt.UserRole) for it in self._items() if it.checkState(0) == Qt.Checked]

    def _counted(self):
        n = len(self.chosen())
        self.count.setText(f"{n} of {len(self.rows)} selected")

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "PDF folder", self.pdf_dir.text())
        if d:
            self.pdf_dir.setText(d)
            self.pdf.setChecked(True)

    # ------------------------------------------------------------------ make
    def options(self) -> dict:
        kinds = {r["kind"] for r in self.rows}
        return dict(kinds=sorted(kinds) or ["part"], standard_parts=self.std_parts.isChecked(),
                    size="auto" if self.size.currentText() == "Auto" else self.size.currentText(),
                    views=tuple(n for n in ("front", "top", "right", "left", "back", "bottom", "iso")
                                if self.views[n].isChecked()),
                    standard=self.standard.currentText(), units=self.units.currentText(),
                    one_drawing=self.one.isChecked(), flat_patterns=self.flat.isChecked(),
                    replace=self.replace.isChecked(),
                    only=self.chosen(), pdf_dir=self.pdf_dir.text().strip() if self.pdf.isChecked() else None)

    def run(self):
        o = self.options()
        if not o["only"]:
            return QMessageBox.information(self, "Component drawings", "Tick at least one component.")
        if not o["views"]:
            return QMessageBox.information(self, "Component drawings", "Pick at least one view.")
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.result_info = self.doc.generate_drawings(**o)
        except FeatureError as e:
            QGuiApplication.restoreOverrideCursor()
            return QMessageBox.warning(self, "Component drawings", str(e))
        except Exception as e:  # noqa: BLE001
            QGuiApplication.restoreOverrideCursor()
            return QMessageBox.warning(self, "Component drawings", f"{type(e).__name__}: {e}")
        QGuiApplication.restoreOverrideCursor()
        self.accept()


def summary(info: dict) -> str:
    made, skipped = info.get("made", []), info.get("skipped", [])
    s = f"Made {len(made)} drawing{'s' if len(made) != 1 else ''}"
    if skipped:
        s += f", kept {len(skipped)} that already exist"
    if info.get("pdfs"):
        s += f", {len(info['pdfs'])} PDF{'s' if len(info['pdfs']) != 1 else ''}"
    return s
