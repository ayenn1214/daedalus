"""Inventory dialogs: part, stock movement, project, location, vendor, orders, batches, duplicates, history."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QCompleter, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGridLayout, QHeaderView,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..inventory import model as M
from . import theme


def _date_edit(value: str | None, allow_empty=True):
    w = QDateEdit()
    w.setCalendarPopup(True)
    w.setDisplayFormat("yyyy-MM-dd")
    if allow_empty:
        w.setSpecialValueText("—")
        w.setMinimumDate(QDate(2000, 1, 1))
    d = M.parse_date(value)
    w.setDate(QDate(d.year, d.month, d.day) if d else (w.minimumDate() if allow_empty else QDate.currentDate()))
    return w


def _date_value(w: QDateEdit) -> str:
    if w.date() == w.minimumDate() and w.specialValueText():
        return ""
    return w.date().toString("yyyy-MM-dd")


def _qty(v=0, lo=0, hi=10_000_000):
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setValue(int(M.num(v)))
    return s


def _money(v=0.0):
    s = QDoubleSpinBox()
    s.setRange(0, 10_000_000)
    s.setDecimals(2)
    s.setValue(M.num(v))
    return s


def _currency(v="CAD"):
    c = QComboBox()
    c.addItems(["CAD", "USD"])
    c.setCurrentText(v or "CAD")
    return c


class _Base(QDialog):
    def __init__(self, title, parent=None, ok="Save"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.lay = QVBoxLayout(self)
        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Ok).setText(ok)
        self.bb.accepted.connect(self._ok)
        self.bb.rejected.connect(self.reject)

    def finish(self):
        self.lay.addWidget(self.bb)

    def _ok(self):
        try:
            if self.validate() is False:
                return
        except ValueError as e:
            QMessageBox.warning(self, self.windowTitle(), str(e))
            return
        self.accept()

    def validate(self):
        return True


# ------------------------------------------------------------------ part ---

class PartDialog(_Base):
    def __init__(self, inv: M.Inventory, part=None, parent=None, preset: dict | None = None):
        super().__init__("Edit Part" if part else "Add Part", parent, "Save Changes" if part else "Add Part")
        self.inv, self.part = inv, part
        p = part or M.new_part(**(preset or {}))
        self.resize(640, 760)
        body = QWidget()
        f = QFormLayout(body)
        self.type = QComboBox()
        from ..inventory import raw as RAW
        for k, lab in M.TYPES:                   # Raw Material only when DIMS tracks it (or the part already is one)
            if k != "material" or RAW.enabled(inv) or p.get("type") == "material":
                self.type.addItem(lab, k)
        self.type.setCurrentIndex(max(0, self.type.findData(p.get("type", "fastener"))))
        self.name = QLineEdit(p.get("name", ""))
        self.cat_combo = QComboBox()
        self.cat_combo.addItem("—", "")
        for c in M.FASTENER_CATEGORIES:
            self.cat_combo.addItem(c, c)
        cat = p.get("category") or ""
        self.cat_custom = QLineEdit(cat if cat and cat not in M.FASTENER_CATEGORIES else "")
        self.cat_custom.setPlaceholderText("Custom category (e.g. Speed Nut)")
        self.cat_combo.setCurrentIndex(self.cat_combo.findData(cat if cat in M.FASTENER_CATEGORIES else
                                                               ("Other" if cat else "")))
        self.cat_text = QLineEdit(cat)
        self.cat_text.setPlaceholderText("e.g. Bracket, Panel")
        f.addRow("Type", self.type)
        f.addRow("Name", self.name)
        self.cat_row = QWidget()
        cr = QHBoxLayout(self.cat_row)
        cr.setContentsMargins(0, 0, 0, 0)
        cr.addWidget(self.cat_combo)
        cr.addWidget(self.cat_custom)
        cr.addWidget(self.cat_text)
        f.addRow("Category", self.cat_row)
        # fastener spec
        self.fast = QGroupBox("Fastener spec (name fills in automatically)")
        g = QGridLayout(self.fast)
        self.head = QComboBox()
        self.thread_type = QComboBox()
        self.thread_type.addItems(["", *M.THREAD_TYPES])
        self.thread_type.setCurrentText(p.get("threadType") or "")
        self.std = QComboBox()
        self.std.addItems(["", *M.THREAD_STANDARDS])
        self.std.setCurrentText(p.get("threadStandard") or "")
        self.size = QComboBox()
        self.size.setEditable(True)
        self.size.addItems(["", *M.METRIC_SIZES, *M.IMPERIAL_SIZES])
        self.size.setCurrentText(p.get("size") or "")
        self.length = QLineEdit(str(p.get("length") or ""))
        self.length.setPlaceholderText("e.g. 1, 1-1/2, 20 (blank for nuts/washers)")

        def opt_combo(items, val):
            c = QComboBox()
            c.setEditable(True)
            c.addItems(["", *items])
            c.setCurrentText(val or "")
            return c
        self.grade = opt_combo(M.FASTENER_GRADES, p.get("grade"))
        self.f_mat = opt_combo(M.FASTENER_MATERIALS, p.get("fastenerMaterial"))
        self.f_fin = opt_combo(M.FASTENER_FINISHES, p.get("fastenerFinish"))
        for i, (lab, w) in enumerate((("Type", self.head), ("Thread type", self.thread_type),
                                      ("Thread standard", self.std), ("Size", self.size), ("Length", self.length),
                                      ("Grade", self.grade), ("Material", self.f_mat), ("Finish", self.f_fin))):
            g.addWidget(QLabel(lab), i // 2, (i % 2) * 2)
            g.addWidget(w, i // 2, (i % 2) * 2 + 1)
        f.addRow(self.fast)
        self.pn = QLineEdit(p.get("partNumber") or "")
        self.qb = QLineEdit(p.get("qbPartNumber") or "")
        self.qb.setPlaceholderText("QuickBooks item number")
        pnr = QHBoxLayout()
        pnr.addWidget(self.pn)
        getn = QPushButton("Next number…")
        getn.setToolTip("Reserve the next number for a prefix (C10, C20, C30, P00 …) and use it")
        getn.clicked.connect(self._next_number)
        pnr.addWidget(getn)
        f.addRow("Part number", pnr)
        self.desc = QLineEdit(p.get("description") or "")
        self.desc.setPlaceholderText("NOUN, MODIFIER, … e.g. ASSY, FRAME, 32.21 · SCREW,HHCS,1/4-20,UNC,SS,2 3/4")
        f.addRow("Description", self.desc)
        if part and (p.get("createdBy") or p.get("createdAt")):
            from ..inventory.mrp import _d
            f.addRow("Created", QLabel(f"{p.get('createdBy') or '—'} · {_d(p.get('createdAt')) or '—'}"))
        f.addRow("QuickBooks part #", self.qb)
        dr = QHBoxLayout()
        self.drawing = QLineEdit(M.local_path(p.get("drawingUrl")) or "")
        self.drawing.setToolTip("Saved for the team as ~/… when it's in your user folder (Dropbox, OneDrive…), "
                                "so it opens from each person's own folder")
        self.drawing.setPlaceholderText("Drawing / datasheet: file path or web link")
        browse = QPushButton("…")
        browse.setFixedWidth(28)
        browse.clicked.connect(self._browse)
        dr.addWidget(self.drawing)
        dr.addWidget(browse)
        f.addRow("Drawing / datasheet", dr)
        # model + revision (manufactured), picture (any part) — thumbnails and the MFG revision check use these
        def file_row(value, placeholder, filt):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            e = QLineEdit(value or "")
            e.setPlaceholderText(placeholder)
            b = QPushButton("…")
            b.setFixedWidth(28)

            def pick():
                from PySide6.QtWidgets import QFileDialog
                fn, _ = QFileDialog.getOpenFileName(self, placeholder, e.text(), filt)
                if fn:
                    e.setText(fn)
            b.clicked.connect(pick)
            h.addWidget(e)
            h.addWidget(b)
            return w, e
        self.cad_row, self.cad = file_row(M.local_path(p.get("cadFile")), "3D model: SolidWorks, STEP, STL, .daedalus …",
                                          "3D models (*.sldprt *.sldasm *.step *.stp *.stl *.obj *.iges *.igs "
                                          "*.daedalus);;All files (*)")
        self.rev = QLineEdit(p.get("revision") or "")
        self.rev.setPlaceholderText("e.g. C")
        self.rev.setMaximumWidth(80)
        self.rev_note = QLabel()
        self.rev_note.setObjectName("muted")
        self.rev_hist = [dict(r) for r in (p.get("revisionHistory") or [])]
        self.rev_new = QPushButton("+ New rev")
        self.rev_new.setToolTip("Next revision letter, with what changed — kept in the revision history")
        self.rev_new.clicked.connect(self._new_rev)
        self.rev_hist_btn = QPushButton()
        self.rev_hist_btn.clicked.connect(self._show_revs)
        self._rev_hist_label()
        rr = QHBoxLayout()
        rr.addWidget(self.rev)
        rr.addWidget(self.rev_new)
        rr.addWidget(self.rev_hist_btn)
        self.rev_fix = QPushButton("Update")
        self.rev_fix.hide()
        self.rev_fix.clicked.connect(self._fix_rev)
        self._force_checkin = False
        rr.addWidget(self.rev_note, 1)
        rr.addWidget(self.rev_fix)
        self.rev_row = QWidget()
        self.rev_row.setLayout(rr)
        rr.setContentsMargins(0, 0, 0, 0)
        f.addRow("3D model", self.cad_row)
        f.addRow("Revision", self.rev_row)
        self._cad_label = f.labelForField(self.cad_row)
        self._rev_label = f.labelForField(self.rev_row)
        if part:
            from ..inventory import analytics as A
            st = A.version_status(p)
            if st["status"] in ("changed", "newer", "mismatch", "missing"):
                self.rev_note.setText("⚠ " + "; ".join(x for x in st["detail"].split("; ")
                                                       if "not checked in" not in x))
                self.rev_note.setStyleSheet(f"color:{theme.WARN}")
                self._rev_status = st["status"]
                if st["status"] != "missing":
                    self.rev_fix.show()
                    self.rev_fix.setToolTip({
                        "changed": "The file was edited: keep this revision, or make it a new revision",
                        "newer": "Switch to the newest revision file in the folder and its revision letter",
                        "mismatch": "Set the revision to the one in the file name"}[st["status"]])
            elif p.get("revisionCheckedAt"):
                self.rev_note.setText(f"checked in {p['revisionCheckedAt']}")
        self.img_row, self.img = file_row(M.local_path(p.get("imageFile")), "Picture for the parts list (optional)",
                                          "Images (*.png *.jpg *.jpeg *.bmp *.webp);;All files (*)")
        f.addRow("Picture", self.img_row)
        from ..inventory import mrp as R
        m, fin = R.mat_of(p), R.fin_of(p)
        self.mat_box = QGroupBox("Raw material (per part)")
        mg = QGridLayout(self.mat_box)
        self.m_shape, self.m_grade = QComboBox(), QComboBox()
        for cb, items, val in ((self.m_shape, R.MATERIAL_SHAPES, m.get("shape")),
                               (self.m_grade, R.MATERIAL_GRADES, m.get("grade"))):
            cb.setEditable(True)
            cb.addItems(["", *items])
            cb.setCurrentText(val or "")
        self.m_size = QLineEdit(m.get("size") or "")
        self.m_size.setPlaceholderText('e.g. 1/4 x 2, 2 x 2 x 3/16, Ø1.25')
        self.m_qty = QDoubleSpinBox()
        self.m_qty.setRange(0, 1e6)
        self.m_qty.setDecimals(3)
        self.m_qty.setValue(M.num(m.get("qty")))
        self.m_unit = QComboBox()
        self.m_unit.addItems(R.MATERIAL_UNITS)
        self.m_unit.setCurrentText(m.get("unit") or "in")
        self.m_len = QDoubleSpinBox()
        self.m_len.setRange(0, 1e6)
        self.m_len.setSpecialValueText("—")
        self.m_len.setValue(M.num(m.get("stockLength")))
        self.m_vendor = QLineEdit(m.get("vendor") or "")
        self.m_vendor.setPlaceholderText("Material supplier")
        self.m_vendor.setCompleter(QCompleter([v["name"] for v in inv.sorted_vendors()]))
        for i, (lab, w) in enumerate((("Shape", self.m_shape), ("Grade", self.m_grade), ("Size", self.m_size),
                                      ("Qty / part", self.m_qty), ("Unit", self.m_unit), ("Stock length", self.m_len),
                                      ("Vendor", self.m_vendor))):
            mg.addWidget(QLabel(lab), i // 2, (i % 2) * 2)
            mg.addWidget(w, i // 2, (i % 2) * 2 + 1)
        f.addRow(self.mat_box)
        self.fin_box = QGroupBox("Surface finish (a separate job / PO)")
        fg = QHBoxLayout(self.fin_box)
        self.f_proc = QComboBox()
        self.f_proc.setEditable(True)
        self.f_proc.addItems(["", *R.FINISHES])
        self.f_proc.setCurrentText(fin.get("process") or "")
        self.f_spec = QLineEdit(fin.get("spec") or "")
        self.f_spec.setPlaceholderText("Colour / spec")
        self.f_vendor = QLineEdit(fin.get("vendor") or "")
        self.f_vendor.setPlaceholderText("Finisher")
        self.f_vendor.setCompleter(QCompleter([v["name"] for v in inv.sorted_vendors()]))
        for w in (self.f_proc, self.f_spec, self.f_vendor):
            fg.addWidget(w)
        f.addRow(self.fin_box)
        if p.get("stdPartId"):
            try:
                from ..stdparts import get_library
                si = get_library().get(p["stdPartId"])
                txt = f"{si['name']} · v{si.get('version', 1)} · {si.get('category') or 'standard library'}"
            except Exception:  # noqa: BLE001
                txt = f"{p['stdPartId']} (not found in the library folder)"
            self.std_lab = QLabel(txt)
            self.std_lab.setToolTip("Linked to this Daedalus standard part (Std parts ▸ Inventory tab to unlink)")
            f.addRow("Standard part", self.std_lab)
        self.notes = QPlainTextEdit(p.get("notes") or "")
        self.notes.setFixedHeight(54)
        f.addRow("Notes", self.notes)
        # weldment
        self.weld = QCheckBox("Has a bill of materials")
        self.weld.setChecked(bool(p.get("isWeldment") or p.get("isAssembly")))
        self.bom_kind = QComboBox()
        self.bom_kind.addItem("Weldment — parts welded in (not stocked separately)", "weldment")
        self.bom_kind.addItem("Assembly — kit of separately stocked parts", "assembly")
        self.bom_kind.setCurrentIndex(1 if p.get("isAssembly") and not p.get("isWeldment") else 0)
        wr = QHBoxLayout()
        wr.addWidget(self.weld)
        wr.addWidget(self.bom_kind, 1)
        f.addRow(wr)
        self.comp_box = QGroupBox("Components")
        cl = QVBoxLayout(self.comp_box)
        self.comps = QTableWidget(0, 2)
        self.comps.setHorizontalHeaderLabels(["Part", "Qty"])
        self.comps.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.comps.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.comps.verticalHeader().hide()
        self.comps.setMinimumHeight(110)
        self.comps.setMaximumHeight(220)
        cl.addWidget(self.comps)
        ch = QHBoxLayout()
        self.comp_part = QComboBox()
        self.comp_qty = _qty(1, 1)
        add = QPushButton("+ Add")
        add.clicked.connect(self._add_comp)
        rm = QPushButton("Remove")
        rm.clicked.connect(lambda: self.comps.removeRow(self.comps.currentRow()) if self.comps.currentRow() >= 0
                           else None)
        ch.addWidget(self.comp_part, 2)
        ch.addWidget(self.comp_qty)
        ch.addWidget(add)
        ch.addWidget(rm)
        cl.addLayout(ch)
        f.addRow(self.comp_box)
        for c in p.get("components") or []:
            cp = inv.part(c.get("partId"))
            if cp:
                self._comp_row(cp, c.get("qty", 1))
        # raw material: form, material, stock size
        self.raw_box = QGroupBox("Raw material")
        rf = QFormLayout(self.raw_box)
        r = p.get("raw") or {}
        self.raw_form = QComboBox()
        self.raw_form.addItems(RAW.FORMS)
        self.raw_form.setCurrentText(r.get("form") or "plate")
        self.raw_mat = QComboBox()
        self.raw_mat.setEditable(True)
        from ..core import materials as MAT
        self.raw_mat.addItem("")
        for mm in MAT.LIBRARY:
            self.raw_mat.addItem(mm.name)
        self.raw_mat.setCurrentText(r.get("material") or "")
        self.raw_mat.setToolTip("The Daedalus material — quotes match raw stock on this (or on the grade)")
        self.raw_grade = QLineEdit(r.get("grade") or "")
        self.raw_grade.setPlaceholderText("6061-T6, A36, 304 2B …")
        rf.addRow("Form", self.raw_form)
        rf.addRow("Material", self.raw_mat)
        rf.addRow("Grade", self.raw_grade)
        self.raw_dims = {}
        dg = QGridLayout()
        for i, (k, lab) in enumerate((("thickness", "Thickness"), ("width", "Width"), ("length", "Length"),
                                      ("diameter", "Diameter"), ("wall", "Wall"))):
            sb = QDoubleSpinBox()
            sb.setRange(0, 100_000)
            sb.setDecimals(3)
            sb.setSuffix(" mm")
            sb.setSpecialValueText("—")
            sb.setValue(M.num(r.get(k)))
            sb.setToolTip("Blank (—) = not fixed, e.g. plate bought by the pound")
            self.raw_dims[k] = sb
            dg.addWidget(QLabel(lab), i // 3, (i % 3) * 2)
            dg.addWidget(sb, i // 3, (i % 3) * 2 + 1)
        rf.addRow(dg)
        hint = QLabel("Stock is counted in the Unit below: lb, kg, ft, in, m, mm, sheet or pc (sheet / pc = whole "
                      "pieces of the size above). Unit cost is per that unit.")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        rf.addRow(hint)
        self.raw_form.currentTextChanged.connect(lambda *_: self._sync_raw())
        f.addRow(self.raw_box)
        # stock
        self.stock = QDoubleSpinBox()
        self.stock.setRange(-1_000_000, 10_000_000)
        self.stock.setDecimals(3)
        self.stock.setValue(M.num(p.get("currentStock")))
        self.unit = QLineEdit(p.get("unit") or "ea")
        self.rp = _qty(p.get("reorderPoint"))
        self.rq = _qty(p.get("reorderQty"))
        grid = QGridLayout()
        for i, (lab, w) in enumerate((("Current stock", self.stock), ("Unit", self.unit), ("Reorder point", self.rp),
                                      ("Reorder qty", self.rq))):
            grid.addWidget(QLabel(lab), i // 2, (i % 2) * 2)
            grid.addWidget(w, i // 2, (i % 2) * 2 + 1)
        f.addRow(grid)
        cost = QHBoxLayout()
        self.cost = _money(p.get("unitCost"))
        self.cost_cur = _currency(p.get("unitCostCurrency"))
        self.cost_hint = QLabel()
        self.cost_hint.setObjectName("muted")
        cost.addWidget(self.cost)
        cost.addWidget(self.cost_cur)
        cost.addWidget(self.cost_hint, 1)
        f.addRow("Unit cost", cost)
        self.weight = QDoubleSpinBox()
        self.weight.setRange(0, 100000)
        self.weight.setDecimals(3)
        self.weight.setSuffix(" lb")
        self.weight.setSpecialValueText("—")
        self.weight.setValue(M.num(p.get("weightLb")))
        self.weight.setToolTip("Weight of one part — zinc plating is priced by weight")
        f.addRow("Weight", self.weight)
        self.loc = QComboBox()
        self.loc.addItem("— None —", None)
        for lid, lab in inv.location_options():
            self.loc.addItem(lab, lid)
        lid = p.get("locationId")
        i = self.loc.findData(lid)
        if i < 0 and lid:
            lab = inv.location_label_for(lid)
            if lab:
                self.loc.addItem(lab, lid)
                i = self.loc.count() - 1
        self.loc.setCurrentIndex(max(0, i))
        mdl = self.loc.model()                                   # locked bins take no new parts
        cur_base = str(lid or "").split("::")[0]
        for j in range(self.loc.count()):
            lk = inv.locked_bin(self.loc.itemData(j))
            if lk is not None and lk["id"] != cur_base:
                it = mdl.item(j)
                if it is not None:
                    it.setEnabled(False)
                    it.setToolTip("Locked bin — it takes no new parts")
        f.addRow("Location", self.loc)
        # projects: which projects use it, and how many per unit
        self.proj_box = QGroupBox("Projects")
        self.proj_box.setToolTip("Projects this part goes on, with the quantity per unit of the project")
        pv = QVBoxLayout(self.proj_box)
        self.proj_rows_w = QWidget()
        self.proj_grid = QGridLayout(self.proj_rows_w)
        self.proj_grid.setContentsMargins(0, 0, 0, 0)
        self.proj_grid.setColumnStretch(0, 1)
        pv.addWidget(self.proj_rows_w)
        self.proj_rows: list = []
        active = {pr["id"] for pr in inv.active_projects()}
        self._proj_hidden = [dict(a) for a in M.Inventory.allocations(p) if a.get("projectId") not in active]
        self._proj_old = {a.get("projectId"): dict(a) for a in M.Inventory.allocations(p)}
        for a in M.Inventory.allocations(p):
            if a.get("projectId") in active:
                self.add_project_row(a.get("projectId"), a.get("qty", 1))
        prow = QHBoxLayout()
        self.proj_add = QPushButton("+ Add to project")
        self.proj_add.clicked.connect(lambda: self.add_project_row())
        self.proj_add.setEnabled(bool(active))
        prow.addWidget(self.proj_add)
        self.proj_note = QLabel("" if active else "No active projects yet.")
        self.proj_note.setObjectName("muted")
        if self._proj_hidden:
            self.proj_note.setText(f"Also on {len(self._proj_hidden)} archived project"
                                   f"{'s' if len(self._proj_hidden) != 1 else ''} (kept).")
        prow.addWidget(self.proj_note, 1)
        pv.addLayout(prow)
        f.addRow(self.proj_box)
        # suppliers
        sup_box = QGroupBox("Suppliers")
        sg = QGridLayout(sup_box)
        names = [v["name"] for v in inv.sorted_vendors()]
        self.sups = []
        for i, L in enumerate("ABC"):
            s = ((p.get("suppliers") or []) + [{}, {}, {}])[i] or {}
            nm = QLineEdit(s.get("name") or "")
            nm.setPlaceholderText(f"{['Primary', 'Secondary', 'Alternate'][i]} vendor (autocompletes)")
            nm.setCompleter(QCompleter(names))
            pr = QDoubleSpinBox()
            pr.setRange(-1, 1_000_000)
            pr.setDecimals(2)
            pr.setSpecialValueText("—")
            pr.setValue(M.num(s.get("price"), -1) if s.get("price") not in (None, "") else -1)
            cur = _currency(s.get("currency"))
            use = QPushButton("Use as cost")
            use.clicked.connect(lambda _=False, pr=pr, cur=cur: (self.cost.setValue(max(pr.value(), 0)),
                                                                self.cost_cur.setCurrentText(cur.currentText())))
            spn = QLineEdit(s.get("partNumber") or "")
            spn.setPlaceholderText("Supplier part #")
            web = QLineEdit(s.get("website") or "")
            web.setPlaceholderText("https://")
            lead = QSpinBox()
            lead.setRange(0, 3650)
            lead.setSpecialValueText("lead —")
            lead.setSuffix(" d lead")
            lead.setValue(int(M.num(s.get("leadDays"))))
            lead.setToolTip("Quoted lead time (days) from this vendor")
            sg.addWidget(nm, i * 2, 0, 1, 2)
            sg.addWidget(pr, i * 2, 2)
            sg.addWidget(cur, i * 2, 3)
            sg.addWidget(use, i * 2, 4)
            sg.addWidget(spn, i * 2 + 1, 0)
            sg.addWidget(web, i * 2 + 1, 1, 1, 3)
            sg.addWidget(lead, i * 2 + 1, 4)
            self.sups.append((nm, pr, cur, spn, web, lead, s))
        f.addRow(sup_box)
        # discontinued
        self.disc_box = QGroupBox("Discontinued")
        self.disc_box.setCheckable(True)
        self.disc_box.setChecked(bool(p.get("discontinued")))
        self.disc_box.setToolTip("Discontinued parts are never put on the reorder list; projects that still need "
                                 "them show the replacement")
        dg = QFormLayout(self.disc_box)
        self.repl = QComboBox()
        self.repl.addItem("— none —", None)
        for x in sorted(inv.parts, key=lambda x: x["name"].lower()):
            if not part or x["id"] != part["id"]:
                self.repl.addItem(x["name"], x["id"])
        self.repl.setCurrentIndex(max(0, self.repl.findData(p.get("replacementId"))))
        self.disc_note = QLineEdit(p.get("discontinuedNote") or "")
        self.disc_note.setPlaceholderText("Why / what to use instead")
        dg.addRow("Replacement", self.repl)
        dg.addRow("Note", self.disc_note)
        if p.get("discontinuedDate"):
            dg.addRow("Since", QLabel(M.fmt_date(p["discontinuedDate"])))
        f.addRow(self.disc_box)
        # rows keep their natural height; spare height collects below the last row, not between rows
        from PySide6 import QtWidgets as _W
        f.setRowWrapPolicy(QFormLayout.DontWrapRows)
        f.setVerticalSpacing(8)
        for i in range(f.rowCount()):
            for role in (QFormLayout.LabelRole, QFormLayout.FieldRole, QFormLayout.SpanningRole):
                it = f.itemAt(i, role)
                w = it.widget() if it is not None else None
                if w is not None:
                    sp = w.sizePolicy()
                    sp.setVerticalPolicy(_W.QSizePolicy.Preferred
                                         if isinstance(w, (_W.QTextEdit, _W.QPlainTextEdit)) else _W.QSizePolicy.Fixed)
                    w.setSizePolicy(sp)
        # actions sit right under the last field (the embedded profile adds Revert / Save here too)
        self.actions_w = QWidget()
        self.actions = QHBoxLayout(self.actions_w)
        self.actions.setContentsMargins(0, 10, 0, 4)
        if part:
            dl = QPushButton("Delete part")
            dl.setStyleSheet(f"color:{theme.ERROR}")
            dl.clicked.connect(self._delete)
            self.actions.addWidget(dl)
        self.actions.addStretch(1)
        self.actions_w.setSizePolicy(_W.QSizePolicy.Preferred, _W.QSizePolicy.Fixed)
        f.addRow(self.actions_w)
        filler = QWidget()
        filler.setSizePolicy(_W.QSizePolicy.Preferred, _W.QSizePolicy.Expanding)
        f.addRow(filler)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(body)
        self.body_scroll = sc
        self.lay.addWidget(sc)
        self.deleted = False
        self.finish()
        self.type.currentIndexChanged.connect(self._sync)
        self.cat_combo.currentIndexChanged.connect(self._sync_cat)
        for w in (self.head, self.thread_type, self.std):
            w.currentIndexChanged.connect(self._autoname)
        self.size.currentTextChanged.connect(self._autoname)
        self.length.textChanged.connect(self._autoname)
        self.cat_custom.textChanged.connect(self._autoname)
        self.weld.toggled.connect(self._sync)
        self.cost.valueChanged.connect(self._hint)
        self.cost_cur.currentIndexChanged.connect(self._hint)
        self._sync_cat(init_head=p.get("headStyle") or "")
        self._sync()
        self._hint()
        self._fill_comp_parts()

    def _browse(self):
        from PySide6.QtWidgets import QFileDialog
        f, _ = QFileDialog.getOpenFileName(self, "Drawing / datasheet", "", "PDF and drawings (*.pdf *.dxf *.dwg "
                                                                            "*.png *.jpg *.daedalus);;All files (*)")
        if f:
            self.drawing.setText(f)

    def _hint(self):
        self.cost_hint.setText(f"≈ {M.fmt_money(self.inv.to_cad(self.cost.value(), 'USD'))} CAD"
                               if self.cost_cur.currentText() == "USD" and self.cost.value() else "")

    def category(self):
        if self.type.currentData() != "fastener":
            return self.cat_text.text().strip()
        c = self.cat_combo.currentData()
        return self.cat_custom.text().strip() if c == "Other" and self.cat_custom.text().strip() else (c or "")

    def _sync_cat(self, *_a, init_head=None):
        cur = init_head if init_head is not None else self.head.currentText()
        self.head.blockSignals(True)
        self.head.clear()
        self.head.addItems(["", *M.type_options_for_category(self.cat_combo.currentData() or "")])
        self.head.setCurrentText(cur)
        self.head.blockSignals(False)
        self.cat_custom.setVisible(self.type.currentData() == "fastener" and self.cat_combo.currentData() == "Other")
        self._autoname()

    # ---------------------------------------------------------------- revisions
    def _ask_changed(self):
        """'same' (file re-saved, same revision) / 'new' (it's a new revision) / None."""
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        same = m.addAction(f"Same revision ({self.rev.text().strip() or '—'}) — the file was just re-saved")
        new = m.addAction(f"New revision {M.next_revision(self.rev.text())}…")
        got = m.exec(self.rev_fix.mapToGlobal(self.rev_fix.rect().bottomLeft()))
        return "same" if got is same else "new" if got is new else None

    def _fix_rev(self):
        """⚠ Update: bring the revision in line with the files (applied on Save)."""
        from ..inventory import analytics as A
        st = getattr(self, "_rev_status", "")
        files = {"cadFile": self.cad, "drawingUrl": self.drawing}
        if st == "newer":
            changed = []
            for k, ed in files.items():
                f = A._local(M.portable_path(ed.text()))
                nb = A.newest_sibling(f) if f is not None and f.exists() else None
                if nb and A.rev_key(nb[0]) > A.rev_key(A.rev_from_name(f.name) or ""):
                    ed.setText(str(nb[1]))
                    changed.append(nb[0])
            if changed:
                new = max(changed, key=A.rev_key)
                if new.upper() != self.rev.text().strip().upper():
                    self.rev.setText(new.upper())
                    self.rev_hist.append({"rev": new.upper(), "description": "Newer revision file", "date": M.today(),
                                          "by": self.inv.userName or ""})
                    self._rev_hist_label()
        elif st == "mismatch":
            revs = [A.rev_from_name(A._local(M.portable_path(ed.text())).name) for ed in files.values()
                    if A._local(M.portable_path(ed.text()))]
            revs = [r for r in revs if r]
            if revs:
                self.rev.setText(max(revs, key=A.rev_key).upper())
        elif st == "changed":
            got = self._ask_changed()
            if got is None:
                return
            if got == "new":
                before = self.rev.text()
                self._new_rev()
                if self.rev.text() == before:
                    return
        self._force_checkin = True
        self.rev_fix.hide()
        self.rev_note.setText("✓ Updated — save to keep it")
        self.rev_note.setStyleSheet(f"color:{theme.OK}")

    def _rev_hist_label(self):
        n = len(self.rev_hist)
        self.rev_hist_btn.setText(f"History ({n})" if n else "History")
        self.rev_hist_btn.setEnabled(bool(n))

    def _new_rev(self):
        from PySide6.QtWidgets import QInputDialog
        nxt = M.next_revision(self.rev.text())
        desc, ok = QInputDialog.getText(self, "New revision", f"Rev {nxt} — what changed?")
        if not ok:
            return
        self.rev.setText(nxt)
        self.rev_hist.append({"rev": nxt, "description": desc.strip(), "date": M.today(),
                              "by": self.inv.userName or ""})
        self._rev_hist_label()

    def _show_revs(self):
        from PySide6.QtWidgets import QHeaderView, QTableWidget, QTableWidgetItem
        d = QDialog(self)
        d.setWindowTitle("Revision history")
        d.resize(620, 300)
        v = QVBoxLayout(d)
        t = QTableWidget(len(self.rev_hist), 4)
        t.setHorizontalHeaderLabels(["Rev", "Description", "Date", "By"])
        t.verticalHeader().hide()
        for r, h in enumerate(reversed(self.rev_hist)):
            for c, k in enumerate(("rev", "description", "date", "by")):
                t.setItem(r, c, QTableWidgetItem(str(h.get(k) or "")))
        t.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        v.addWidget(t)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        v.addWidget(bb)
        if d.exec():                                     # edits in the table are kept
            out = []
            for r in range(t.rowCount()):
                out.append({k: (t.item(r, c).text() if t.item(r, c) else "")
                            for c, k in enumerate(("rev", "description", "date", "by"))})
            self.rev_hist = list(reversed(out))

    def _sync_raw(self):
        f = self.raw_form.currentText()
        show = {"thickness": f not in ("round bar", "round tube"), "width": f not in ("round bar", "round tube"),
                "length": True, "diameter": f in ("round bar", "round tube"), "wall": "tube" in f}
        for k, sb in self.raw_dims.items():
            sb.setEnabled(show[k])

    def _sync(self):
        self.raw_box.setVisible(self.type.currentData() == "material")
        if self.type.currentData() == "material":
            self._sync_raw()
            if self.unit.text().strip() in ("", "ea"):
                self.unit.setText("lb")
        fast = self.type.currentData() == "fastener"
        self.fast.setVisible(fast)
        self.cat_combo.setVisible(fast)
        self.cat_custom.setVisible(fast and self.cat_combo.currentData() == "Other")
        self.cat_text.setVisible(not fast)
        manu = self.type.currentData() == "manufactured"
        for w in (self.rev_row, self._rev_label):           # every part can carry a revision
            if w is not None:
                w.setVisible(True)
        self.weld.setVisible(manu)
        self.comp_box.setVisible(manu and self.weld.isChecked())
        self.bom_kind.setVisible(manu and self.weld.isChecked())
        self.mat_box.setVisible(manu and not self.weld.isChecked())
        self.fin_box.setVisible(manu)

    def _autoname(self, *_):
        if self.type.currentData() != "fastener":
            return
        n = M.fastener_name(self.size.currentText().strip(), self.std.currentText(), self.head.currentText(),
                            self.thread_type.currentText(), self.category(), self.length.text())
        if n:
            self.name.setText(n)

    def _fill_comp_parts(self):
        self.comp_part.clear()
        me = self.part["id"] if self.part else None
        for p in sorted(self.inv.parts, key=lambda x: x["name"].lower()):
            if p["id"] == me or (me and self.inv.contains_recursive(p["id"], me)):
                continue
            self.comp_part.addItem(p["name"], p["id"])

    def _comp_row(self, part, qty):
        r = self.comps.rowCount()
        self.comps.insertRow(r)
        it = QTableWidgetItem(part["name"])
        it.setData(Qt.UserRole, part["id"])
        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
        self.comps.setItem(r, 0, it)
        self.comps.setCellWidget(r, 1, _qty(qty, 1))
        self.comps.setMinimumHeight(min(220, 40 + 32 * max(self.comps.rowCount(), 2)))

    def _add_comp(self):
        pid = self.comp_part.currentData()
        if pid:
            self._comp_row(self.inv.part(pid), self.comp_qty.value())

    def _next_number(self):
        """Reserve the next number for a prefix and put it in the Part number box."""
        from ..inventory import mrp as R
        items = []
        for pre in R.all_prefixes(self.inv):
            lab = R.describe_prefix(self.inv, pre)["label"]
            items.append(f"{pre} — {lab}" if lab else pre)
        guess = R.split_number(self.pn.text())[0]
        cur = next((i for i, t in enumerate(items) if guess and t.startswith(guess + " ")), 0)
        from PySide6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getItem(self, "Next part number", "Prefix (or type a new one):", items, cur, True)
        if not ok or not text.strip():
            return
        pre = text.split(" — ")[0].strip()
        page = self.parent()
        try:
            st = getattr(page, "store", None)
            if st is not None and hasattr(st, "reserve_part_numbers"):
                got = st.reserve_part_numbers(pre, 1, None, f"for {self.name.text().strip() or 'a new part'}")
            else:
                got = R.reserve(self.inv, pre, 1, None, f"for {self.name.text().strip() or 'a new part'}")
                if st is not None:
                    st.save()
        except Exception as e:  # noqa: BLE001
            return QMessageBox.warning(self, "Part number", str(e))
        self.pn.setText(got[0]["id"])
        d = R.describe_prefix(self.inv, pre)
        if not self.part and d["type"]:
            self.type.setCurrentIndex(max(0, self.type.findData(d["type"])))
            if d["bom"]:
                self.weld.setChecked(True)
                self.bom_kind.setCurrentIndex(max(0, self.bom_kind.findData(d["bom"])))

    def _delete(self):
        if QMessageBox.question(self, "Delete", f"Delete {self.part['name']}? This cannot be undone.") == \
                QMessageBox.Yes:
            self.deleted = True
            self.accept()

    def add_project_row(self, pid=None, qty=1):
        cb = QComboBox()
        for pr in self.inv.active_projects():
            cb.addItem(pr["name"], pr["id"])
        taken = {c.currentData() for c, _q, _b in self.proj_rows}
        if pid:
            cb.setCurrentIndex(max(0, cb.findData(pid)))
        else:                                                       # the first project not already listed
            free = next((i for i in range(cb.count()) if cb.itemData(i) not in taken), 0)
            cb.setCurrentIndex(free)
        q = QDoubleSpinBox()
        q.setRange(0, 1_000_000)
        q.setDecimals(2)
        q.setValue(M.num(qty) if qty not in (None, "") else 1)
        q.setPrefix("× ")
        q.setToolTip("Quantity per unit of the project")
        rm = QPushButton("✕")
        rm.setFixedWidth(28)
        rm.setToolTip("Take it off this project")
        row = (cb, q, rm)
        rm.clicked.connect(lambda: self.remove_project_row(row))
        r = len(self.proj_rows)
        self.proj_grid.addWidget(cb, r, 0)
        self.proj_grid.addWidget(q, r, 1)
        self.proj_grid.addWidget(rm, r, 2)
        self.proj_rows.append(row)
        return row

    def remove_project_row(self, row):
        for w in row:
            self.proj_grid.removeWidget(w)
            w.deleteLater()
        self.proj_rows.remove(row)
        rows = list(self.proj_rows)                                  # re-pack the grid
        for r, (cb, q, rm) in enumerate(rows):
            self.proj_grid.addWidget(cb, r, 0)
            self.proj_grid.addWidget(q, r, 1)
            self.proj_grid.addWidget(rm, r, 2)

    def project_allocations(self) -> list[dict]:
        out, seen = [], set()
        for cb, q, _rm in self.proj_rows:
            pid = cb.currentData()
            if not pid or pid in seen:
                continue
            seen.add(pid)
            v = round(q.value(), 2)
            out.append({**self._proj_old.get(pid, {}), "projectId": pid, "qty": int(v) if v.is_integer() else v})
        return out + [a for a in self._proj_hidden if a.get("projectId") not in seen]

    def validate(self):
        if not self.name.text().strip():
            raise ValueError("Give the part a name")
        self.inv.check_bin_change(self.part or {}, self.loc.currentData())
        if self.type.currentData() == "material":
            from ..inventory import raw as RAW
            if self.unit.text().strip().lower() not in RAW.UNITS:
                raise ValueError(f"Raw material is counted in {', '.join(RAW.UNITS)} — not "
                                 f"'{self.unit.text().strip()}'")
        pids = [cb.currentData() for cb, _q, _r in self.proj_rows if cb.currentData()]
        if len(pids) != len(set(pids)):
            raise ValueError("A project is listed twice — keep one line per project")
        return True

    def values(self) -> dict:
        typ = self.type.currentData()
        sups = []
        for nm, pr, cur, spn, web, lead, old in self.sups:
            price = pr.value() if pr.value() >= 0 else ""
            sups.append({**{k: v for k, v in old.items() if k in ("priceDate",)}, "name": nm.text().strip(),
                         "price": price, "currency": cur.currentText(), "partNumber": spn.text().strip(),
                         "website": web.text().strip(), "leadDays": lead.value() or None,
                         **({"priceDate": M.today()} if price != old.get("price", "") and price != "" else {})})
        for s in sups:
            if s["name"]:
                self.inv.ensure_vendor(s["name"])
        out = {"type": typ, "name": self.name.text().strip(), "category": self.category(),
               "partNumber": self.pn.text().strip(), "qbPartNumber": self.qb.text().strip(),
               "drawingUrl": M.portable_path(self.drawing.text()), "notes": self.notes.toPlainText().strip(),
               "currentStock": (int(self.stock.value()) if float(self.stock.value()).is_integer()
                                else round(self.stock.value(), 3)), "unit": self.unit.text().strip() or "ea",
               "reorderPoint": self.rp.value(), "reorderQty": self.rq.value(), "unitCost": self.cost.value(), "weightLb": round(self.weight.value(), 4),
               "unitCostCurrency": self.cost_cur.currentText(), "locationId": self.loc.currentData(),
               "suppliers": sups, "updatedAt": M.now_ms(), "cadFile": M.portable_path(self.cad.text()),
               "imageFile": M.portable_path(self.img.text()), "discontinued": self.disc_box.isChecked(),
               "description": self.desc.text().strip(), "projectAllocations": self.project_allocations()}
        if self.disc_box.isChecked():
            out.update(replacementId=self.repl.currentData(), discontinuedNote=self.disc_note.text().strip(),
                       discontinuedDate=(self.part or {}).get("discontinuedDate") or M.today())
        out["revision"] = self.rev.text().strip().upper()
        out["revisionHistory"] = self.rev_hist
        old = self.part or {}
        if out["revision"] != (old.get("revision") or "") or out["cadFile"] != M.portable_path(old.get("cadFile")) \
                or out["drawingUrl"] != M.portable_path(old.get("drawingUrl")) or not old.get("revisionFiles") \
                or self._force_checkin:
            from ..inventory import analytics as A                # saving = these files are this revision
            tmp = A.check_in({**old, **out})
            if tmp.get("revisionFiles"):
                out["revisionFiles"], out["revisionCheckedAt"] = tmp["revisionFiles"], tmp["revisionCheckedAt"]
        if typ == "fastener":
            out.update(headStyle=self.head.currentText(), threadType=self.thread_type.currentText(),
                       threadStandard=self.std.currentText(), size=self.size.currentText().strip(),
                       length=self.length.text().strip(), grade=self.grade.currentText().strip(),
                       fastenerMaterial=self.f_mat.currentText().strip(),
                       fastenerFinish=self.f_fin.currentText().strip())
        if typ == "material":
            from ..inventory import raw as RAW
            out["unit"] = out["unit"].lower()
            out["raw"] = {"form": self.raw_form.currentText(), "material": self.raw_mat.currentText().strip(),
                          "grade": self.raw_grade.text().strip(),
                          **{k: round(sb.value(), 3) for k, sb in self.raw_dims.items() if sb.value() and sb.isEnabled()}}
            out["isMaterial"] = True
        if typ == "manufactured":
            out["material"] = {"shape": self.m_shape.currentText().strip(), "grade": self.m_grade.currentText().strip(),
                               "size": self.m_size.text().strip(), "qty": self.m_qty.value(),
                               "unit": self.m_unit.currentText(), "stockLength": self.m_len.value() or None,
                               "vendor": self.m_vendor.text().strip()} if (self.m_shape.currentText().strip() or
                                                                           self.m_size.text().strip()) else {}
            out["finish"] = {"process": self.f_proc.currentText().strip(), "spec": self.f_spec.text().strip(),
                             "vendor": self.f_vendor.text().strip()} if self.f_proc.currentText().strip() else {}
            for v_ in (out["material"].get("vendor"), out["finish"].get("vendor")):
                if v_:
                    self.inv.ensure_vendor(v_)
            out["isAssembly"] = self.weld.isChecked() and self.bom_kind.currentData() == "assembly"
            out["isWeldment"] = self.weld.isChecked() and self.bom_kind.currentData() == "weldment"
            out["components"] = [{"partId": self.comps.item(r, 0).data(Qt.UserRole),
                                  "qty": self.comps.cellWidget(r, 1).value()} for r in range(self.comps.rowCount())] \
                if self.weld.isChecked() else []
        return out


class MoveDialog(_Base):
    """Use (deduct) or receive (add) stock."""

    def __init__(self, part, mode, parent=None):
        super().__init__(f"{'Record Usage' if mode == 'usage' else 'Record Receiving'}: {part['name']}", parent,
                         "Deduct Stock" if mode == "usage" else "Add Stock")
        lab = QLabel(f"On hand: {part.get('currentStock')} {part.get('unit') or ''}")
        lab.setObjectName("muted")
        self.lay.addWidget(lab)
        f = QFormLayout()
        self.qty = _qty(1, 1)
        self.note = QLineEdit()
        self.note.setPlaceholderText("Job #, PO #, … (optional)")
        f.addRow("Quantity", self.qty)
        f.addRow("Note", self.note)
        self.lay.addLayout(f)
        self.finish()


class ProjectDialog(_Base):
    def __init__(self, proj=None, parent=None):
        super().__init__("Edit Project" if proj else "Add Project", parent, "Save Changes" if proj else "Add Project")
        p = proj or {}
        f = QFormLayout()
        self.name = QLineEdit(p.get("name", ""))
        self.name.setPlaceholderText("e.g. Line 3 Retrofit")
        self.folder = QLineEdit(M.local_path(p.get("folderPath", "")))
        self.folder.setPlaceholderText("Network path or URL")
        self.dot = QComboBox()
        self.dot.addItem("Auto (next free circle)", None)
        for n in range(1, M.Inventory.LABEL_DOTS + 1):
            self.dot.addItem(f"Circle {n}", n)
        self.dot.setCurrentIndex(max(0, self.dot.findData(int(M.num(p.get("labelDot"))) or None)))
        self.dot.setToolTip("Bin labels have 10 circles along the bottom; a bin's label fills this project's "
                            "circle when parts in the bin are used on it")
        f.addRow("Project name", self.name)
        f.addRow("Folder location", self.folder)
        f.addRow("Bin label circle", self.dot)
        self.lay.addLayout(f)
        self.finish()

    def validate(self):
        if not self.name.text().strip():
            raise ValueError("Enter a project name")

    def values(self):
        return {"name": self.name.text().strip(), "folderPath": M.portable_path(self.folder.text()),
                "labelDot": self.dot.currentData()}


class LocationDialog(_Base):
    def __init__(self, loc=None, parent=None):
        super().__init__("Edit Location" if loc else "Add Location", parent, "Save Changes" if loc else "Add Location")
        l = loc or {"rack": M.RACKS[0], "shelf": 1, "binSize": "small", "binPosition": 1}
        f = QFormLayout()
        self.rack = QComboBox()
        self.rack.setEditable(True)
        self.rack.addItems(M.RACKS)
        self.rack.setCurrentText(l.get("rack") or M.RACKS[0])
        self.shelf = QComboBox()
        for s in M.SHELVES:
            self.shelf.addItem(f"Shelf {s}", s)
        self.shelf.setCurrentIndex(max(0, self.shelf.findData(int(M.num(l.get("shelf"), 1)))))
        self.size = QComboBox()
        for b in M.BIN_SIZES:
            self.size.addItem(b["label"], b["id"])
        self.size.setCurrentIndex(max(0, self.size.findData(l.get("binSize"))))
        self.pos = QComboBox()
        self._positions(int(M.num(l.get("binPosition"), 1)))
        self.size.currentIndexChanged.connect(lambda _i: self._positions(self.pos.currentData()))
        nm = QHBoxLayout()
        self.name = QLineEdit(l.get("name") or "")
        self.name.setPlaceholderText("Custom name, or generate a serial")
        gen = QPushButton("Generate")
        gen.clicked.connect(lambda: self.name.setText(self.serial()))
        nm.addWidget(self.name)
        nm.addWidget(gen)
        self.sections = QCheckBox("Split into 3 sections (.F front / .M middle / .B back), each its own location")
        self.sections.setChecked(bool(l.get("sections")))
        self.border = QCheckBox("Border on its label")
        self.border.setToolTip("Bin labels for this bin print with a frame around the edge")
        self.border.setChecked(bool(l.get("labelBorder") or l.get("wBin")))
        self._loc = l
        self.wbin = QCheckBox("Out of sequence — W bin (no bin position; its own W number, e.g. A2-W01)")
        self.wbin.setToolTip("Only for bins with a label border. A W bin sorts after the shelf's numbered bins and "
                             "its label always prints with a border.")
        self.wbin.setChecked(bool(l.get("wBin")))
        self.border.toggled.connect(self._w_state)
        self.wbin.toggled.connect(self._w_state)
        for lab, w in (("Rack", self.rack), ("Shelf", self.shelf), ("Bin size", self.size), ("Bin position", self.pos)):
            f.addRow(lab, w)
        f.addRow("Bin name", nm)
        f.addRow(self.sections)
        f.addRow(self.border)
        f.addRow(self.wbin)
        self.lay.addLayout(f)
        self._w_state()
        self.finish()

    def _w_state(self, *_):
        if not self.border.isChecked() and self.wbin.isChecked():
            self.wbin.setChecked(False)                   # only a bordered bin can be a W bin
        self.wbin.setEnabled(self.border.isChecked())
        self.pos.setEnabled(not self.wbin.isChecked())

    def serial(self) -> str:
        if self.wbin.isChecked():
            inv = getattr(self.parent(), "inv", None)
            same = (str(self._loc.get("rack")) == self.rack.currentText()
                    and int(M.num(self._loc.get("shelf"))) == int(M.num(self.shelf.currentData())))
            w = (self._loc.get("wNumber") if self._loc.get("wBin") and same else None) or (
                inv.next_w_number(self.rack.currentText(), self.shelf.currentData(), self._loc.get("id"))
                if inv is not None else 1)
            return M.generate_bin_serial(self.rack.currentText(), self.shelf.currentData(), None, w)
        return M.generate_bin_serial(self.rack.currentText(), self.shelf.currentData(), self.pos.currentData())

    def _positions(self, keep=None):
        self.pos.clear()
        for n in M.bin_positions(self.size.currentData()):
            self.pos.addItem(f"Bin {n}", n)
        i = self.pos.findData(keep)
        self.pos.setCurrentIndex(max(0, i))

    def values(self):
        return {"rack": self.rack.currentText().strip(), "shelf": self.shelf.currentData(),
                "binSize": self.size.currentData(), "binPosition": self.pos.currentData(),
                "name": self.name.text().strip(), "sections": self.sections.isChecked(),
                "labelBorder": self.border.isChecked() or self.wbin.isChecked(), "wBin": self.wbin.isChecked()}


class VendorDialog(_Base):
    def __init__(self, v=None, parent=None):
        super().__init__("Edit Vendor" if v else "Add Vendor", parent, "Save Changes" if v else "Add Vendor")
        r = v or {}
        f = QFormLayout()
        self.name = QLineEdit(r.get("name", ""))
        self.cat = QComboBox()
        self.cat.addItems(M.VENDOR_CATEGORIES)
        cat = r.get("category") or "Other"
        if self.cat.findText(cat) < 0:
            self.cat.addItem(cat)
        self.cat.setCurrentText(cat)
        self.status = QComboBox()
        self.status.addItems(["", *M.VENDOR_STATUSES])
        if r.get("status") and self.status.findText(r["status"]) < 0:
            self.status.addItem(r["status"])
        self.status.setCurrentText(r.get("status") or "")
        self.contact = QLineEdit(r.get("contactName") or "")
        self.phone = QLineEdit(r.get("phone") or "")
        self.email = QLineEdit(r.get("email") or "")
        self.web = QLineEdit(r.get("website") or "")
        self.web.setPlaceholderText("https://")
        self.lo = QSpinBox()
        self.hi = QSpinBox()
        for s, val in ((self.lo, r.get("leadTimeMinDays")), (self.hi, r.get("leadTimeMaxDays"))):
            s.setRange(-1, 3650)
            s.setSpecialValueText("—")
            s.setValue(int(M.num(val, -1)) if val not in (None, "") else -1)
        self.notes = QPlainTextEdit(r.get("notes") or "")
        self.notes.setFixedHeight(60)
        self.extra = {k: QLineEdit(r.get(k) or "") for k in ("legalName", "contactName2", "phone2", "address",
                                                             "address2", "city", "area", "province", "postalCode",
                                                             "country", "accountNumber", "terms")}
        for lab, w in (("Vendor name", self.name), ("Legal / full name", self.extra["legalName"]),
                       ("Category", self.cat), ("Status", self.status), ("Contact name", self.contact),
                       ("Phone", self.phone), ("Contact 2", self.extra["contactName2"]),
                       ("Phone 2", self.extra["phone2"]), ("Email", self.email), ("Website", self.web),
                       ("Address", self.extra["address"]), ("Address 2", self.extra["address2"]),
                       ("City", self.extra["city"]), ("Area", self.extra["area"]),
                       ("Province / state", self.extra["province"]),
                       ("Postal code", self.extra["postalCode"]), ("Country", self.extra["country"]),
                       ("Our account #", self.extra["accountNumber"]), ("Terms", self.extra["terms"]),
                       ("Lead time min (days)", self.lo), ("Lead time max (days)", self.hi), ("Notes", self.notes)):
            f.addRow(lab, w)
        self.lay.addLayout(f)
        self.finish()

    def validate(self):
        if not self.name.text().strip():
            raise ValueError("Enter a vendor name")

    def values(self):
        return {"name": self.name.text().strip(), "category": self.cat.currentText(),
                "status": self.status.currentText(),
                "contactName": self.contact.text().strip(), "phone": self.phone.text().strip(),
                "email": self.email.text().strip(), "website": self.web.text().strip(),
                "leadTimeMinDays": self.lo.value() if self.lo.value() >= 0 else None,
                "leadTimeMaxDays": self.hi.value() if self.hi.value() >= 0 else None,
                "notes": self.notes.toPlainText().strip(), **{k: w.text().strip() for k, w in self.extra.items()}}


class OrderDialog(_Base):
    """Production order: project, qty, dates, fab/finishing windows, status."""

    def __init__(self, inv: M.Inventory, o=None, parent=None):
        new = not (o and o.get("id"))                  # a dict without an id is a preset for a new order
        super().__init__("Add Production Order" if new else "Edit Production Order", parent,
                         "Add Order" if new else "Save Changes")
        r = o or {}
        f = QFormLayout()
        self.project = QComboBox()
        for pr in inv.active_projects():
            self.project.addItem(pr["name"], pr["id"])
        if r.get("projectId"):
            i = self.project.findData(r["projectId"])
            if i < 0:
                self.project.addItem(inv.project_name(r["projectId"]) or "(deleted project)", r["projectId"])
                i = self.project.count() - 1
            self.project.setCurrentIndex(i)
        self.qty = _qty(r.get("qty", 1), 1)
        from .date_field import DateField
        self.d = {k: DateField(r.get(k) or "") for k in ("orderDate", "dueDate", "fabStart", "fabEnd", "finishStart",
                                                          "finishEnd")}
        if new and not r.get("orderDate"):
            self.d["orderDate"].set_value(M.today())
        self.status = QComboBox()
        self.status.addItems(M.ORDER_STATUSES)
        self.status.setCurrentText(r.get("status") or "Not Started")
        f.addRow("Project", self.project)
        f.addRow("Qty", self.qty)
        for k, lab in (("orderDate", "Order date"), ("dueDate", "Due date"), ("fabStart", "Fab start"),
                       ("fabEnd", "Fab end"), ("finishStart", "Finishing start"), ("finishEnd", "Finishing end")):
            f.addRow(lab, self.d[k])
        f.addRow("Status", self.status)
        self.lay.addLayout(f)
        self.finish()

    def validate(self):
        if self.project.currentData() is None:
            raise ValueError("Add a project first")

    def values(self):
        return {"projectId": self.project.currentData(), "qty": self.qty.value(),
                **{k: w.value() for k, w in self.d.items()}, "status": self.status.currentText()}


class PartOrderDialog(_Base):
    def __init__(self, inv: M.Inventory, part, qty, parent=None):
        super().__init__(f"Order: {part['name']}", parent, "Place Order")
        best = inv.best_supplier(part)
        lead = inv.lead_time(best["name"]) if best else None
        f = QFormLayout()
        self.qty = _qty(qty, 1)
        self.od = _date_edit(M.today(), allow_empty=False)
        self.ed = _date_edit(M.add_days(M.today(), lead) if lead is not None else "")
        f.addRow("Qty", self.qty)
        f.addRow("Order date", self.od)
        f.addRow("Expected date", self.ed)
        if best:
            note = QLabel(f"Best supplier: {best['name']} {M.fmt_money(best.get('price'))} {best.get('currency') or 'CAD'}"
                          + (f" · lead time {inv.lead_label(inv.lead_time_range(best['name']))}" if lead is not None
                             else ""))
            note.setObjectName("muted")
            f.addRow(note)
        self.lay.addLayout(f)
        self.finish()

    def values(self):
        return self.qty.value(), _date_value(self.od), _date_value(self.ed)


class BatchDialog(_Base):
    """Batch receive or batch order for selected reorder parts."""

    def __init__(self, inv: M.Inventory, parts, mode, parent=None):
        super().__init__(f"Batch {'Receive' if mode == 'receive' else 'Order'} ({len(parts)} parts)", parent,
                         "Receive All" if mode == "receive" else "Place Orders")
        self.mode = mode
        self.t = QTableWidget(len(parts), 2)
        self.t.setHorizontalHeaderLabels(["Part", "Qty"])
        self.t.verticalHeader().hide()
        self.t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.t.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.t.setMinimumHeight(min(420, 40 + 34 * max(len(parts), 2)))
        self.setMinimumWidth(520)
        lead = None
        for i, p in enumerate(parts):
            it = QTableWidgetItem(p["name"])
            it.setData(Qt.UserRole, p["id"])
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.t.setItem(i, 0, it)
            sq = inv.suggested_qty(p, inv.total_needed(p))
            self.t.setCellWidget(i, 1, _qty(sq, 0 if mode == "receive" else 1))
            b = inv.best_supplier(p)
            lt = inv.lead_time(b["name"]) if b else None
            if lt is not None:
                lead = max(lead or 0, lt)
        self.lay.addWidget(self.t)
        f = QFormLayout()
        if mode == "receive":
            self.note = QLineEdit()
            self.note.setPlaceholderText("Job #, PO #, … (optional)")
            f.addRow("Note", self.note)
        else:
            self.od = _date_edit(M.today(), allow_empty=False)
            self.ed = _date_edit(M.add_days(M.today(), lead) if lead is not None else "")
            f.addRow("Order date", self.od)
            f.addRow("Expected date", self.ed)
        self.lay.addLayout(f)
        self.finish()

    def items(self):
        return [(self.t.item(r, 0).data(Qt.UserRole), self.t.cellWidget(r, 1).value()) for r in range(self.t.rowCount())]


class ChooseProjectDialog(_Base):
    """Bulk-assign selected parts to a project with a qty per unit."""

    def __init__(self, inv: M.Inventory, count, parent=None):
        super().__init__(f"Assign {count} part{'s' if count != 1 else ''} to a project", parent, "Assign")
        f = QFormLayout()
        self.project = QComboBox()
        for pr in inv.active_projects():
            self.project.addItem(pr["name"], pr["id"])
        self.qty = _qty(1, 0)
        f.addRow("Project", self.project)
        f.addRow("Qty per unit", self.qty)
        self.lay.addLayout(f)
        self.finish()


class AddPartsToProjectDialog(_Base):
    def __init__(self, inv: M.Inventory, pid, parent=None):
        super().__init__(f"Manage parts for {inv.project_name(pid)}", parent, "Save")
        self.resize(560, 520)
        note = QLabel("Qty is per unit of the project — the total scales with the project's Total Qty Needed.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        self.lay.addWidget(note)
        self.all = QCheckBox("Select all parts")
        self.lay.addWidget(self.all)
        comp = inv.component_ids()
        eligible = sorted([p for p in inv.parts if p["id"] not in comp], key=lambda p: p["name"].lower())
        self.t = QTableWidget(len(eligible), 2)
        self.t.setHorizontalHeaderLabels(["Part", "Qty/unit"])
        self.t.verticalHeader().hide()
        self.t.setColumnWidth(0, 380)
        for i, p in enumerate(eligible):
            a = inv.allocation(p, pid)
            it = QTableWidgetItem(p["name"])
            it.setData(Qt.UserRole, p["id"])
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if a else Qt.Unchecked)
            self.t.setItem(i, 0, it)
            self.t.setCellWidget(i, 1, _qty(a.get("qty") if a else 1, 0))
        self.all.toggled.connect(lambda on: [self.t.item(r, 0).setCheckState(Qt.Checked if on else Qt.Unchecked)
                                             for r in range(self.t.rowCount())])
        self.lay.addWidget(self.t)
        if not eligible:
            self.lay.addWidget(QLabel("No eligible parts — add one from the Parts tab first."))
        self.finish()

    def items(self):
        return [(self.t.item(r, 0).data(Qt.UserRole), self.t.item(r, 0).checkState() == Qt.Checked,
                 self.t.cellWidget(r, 1).value()) for r in range(self.t.rowCount())]


class DuplicatesDialog(QDialog):
    """Possible duplicate groups (same name or part number) with Merge buttons."""

    def __init__(self, inv: M.Inventory, on_merge, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Possible duplicate parts")
        self.inv, self.on_merge = inv, on_merge
        self.resize(640, 460)
        self.lay = QVBoxLayout(self)
        self.list = QVBoxLayout()
        w = QWidget()
        w.setLayout(self.list)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(w)
        self.lay.addWidget(sc)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        self.lay.addWidget(close)
        self._fill()

    def _fill(self):
        while self.list.count():
            it = self.list.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        groups = self.inv.duplicate_groups()
        if not groups:
            self.list.addWidget(QLabel("No duplicates left."))
        for g in groups:
            box = QGroupBox(f"{len(g)} matching parts")
            v = QVBoxLayout(box)
            for p in g:
                h = QHBoxLayout()
                h.addWidget(QLabel(f"{p['name']}  ·  {p.get('partNumber') or '—'}  ·  stock {p.get('currentStock')}"
                                   f"  ·  {M.TYPE_LABEL.get(p.get('type'), '')}"), 1)
                b = QPushButton("Keep this, merge others")
                b.clicked.connect(lambda _=False, keep=p, grp=g: self._merge(keep, grp))
                h.addWidget(b)
                v.addLayout(h)
            self.list.addWidget(box)
        self.list.addStretch(1)

    def _merge(self, keep, group):
        for p in group:
            if p["id"] != keep["id"]:
                self.inv.merge_parts(keep["id"], p["id"])
        self.on_merge(f"Merged into {keep['name']}")
        self._fill()


class HistoryDialog(QDialog):
    def __init__(self, inv: M.Inventory, pid, parent=None):
        super().__init__(parent)
        p = inv.part(pid)
        self.setWindowTitle(f"History: {p['name'] if p else '(deleted part)'}")
        self.resize(620, 420)
        lay = QVBoxLayout(self)
        tx = [t for t in reversed(inv.transactions) if t.get("partId") == pid]
        t = QTableWidget(len(tx), 5)
        t.setHorizontalHeaderLabels(["When", "Action", "Qty", "By", "Note"])
        t.verticalHeader().hide()
        for i, x in enumerate(tx):
            vals = [dt.datetime.fromtimestamp(x["ts"] / 1000).strftime("%Y-%m-%d %H:%M"),
                    {"usage": "Used", "receiving": "Received"}.get(x.get("mode"), "Adjusted"),
                    f"{'-' if x.get('mode') == 'usage' else '+'}{x.get('qty')}", x.get("by") or "", x.get("note") or ""]
            for j, v in enumerate(vals):
                t.setItem(i, j, QTableWidgetItem(str(v)))
        t.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(t if tx else QLabel("No activity for this part yet."))
        ords = [o for o in inv.partOrders if o.get("partId") == pid]
        if ords:
            lay.addWidget(QLabel("Part orders: " + "; ".join(f"{o.get('qty')} on {M.fmt_date(o.get('orderDate'))} "
                                                             f"({o.get('status')})" for o in ords)))
        b = QPushButton("Close")
        b.clicked.connect(self.accept)
        lay.addWidget(b)


class SendBomDialog(_Base):
    """Daedalus → inventory: project name and units to build."""

    def __init__(self, inv: M.Inventory, default_name, parent=None):
        super().__init__("Send BOM to Inventory", parent, "Send")
        f = QFormLayout()
        self.name = QComboBox()
        self.name.setEditable(True)
        self.name.addItems([p["name"] for p in inv.active_projects()])
        self.name.setCurrentText(default_name)
        self.units = _qty(1, 1)
        ex = next((p for p in inv.projects if p["name"].lower() == default_name.lower()), None)
        if ex and ex.get("totalQtyNeeded") not in (None, ""):
            self.units.setValue(int(M.num(ex["totalQtyNeeded"], 1)))
        self.weld = QCheckBox("Frames become weldments with their cut-list members")
        self.weld.setChecked(True)
        f.addRow("Project", self.name)
        f.addRow("Units to build", self.units)
        f.addRow(self.weld)
        note = QLabel("New parts are added with 0 in stock; parts already in the inventory (same part number, "
                      "fastener spec or name) are linked. The quantities per assembly go on the project.")
        note.setWordWrap(True)
        note.setObjectName("muted")
        f.addRow(note)
        self.lay.addLayout(f)
        self.finish()

    def validate(self):
        if not self.name.currentText().strip():
            raise ValueError("Enter a project name")


GUIDE = """<h2>DIMS — user guide</h2>
<p>Daedalus Inventory Management System: parts, projects, orders, production and purchasing in one place. Everyone
on the team server sees the same data; changes from other PCs show up within seconds.</p>

<h3>Moving around</h3>
<ul>
<li><b>/</b> jumps to Parts and puts the cursor in search.</li>
<li><b>Shift-click</b> anything (a part, project, production order, vendor, bin, or any cell) to drop a link to it in
the chat. Clicking a link in chat opens that record.</li>
<li>Row icons (hover for the label): <b>use</b>, <b>receive</b>, <b>edit</b>, <b>unassign</b>, <b>profile</b>,
<b>history</b>. Every stock move is logged, and the toast offers <b>Undo</b>.</li>
</ul>

<h3>Dashboard</h3>
<p>Part counts by type, stock value, low stock and recent activity. The red <b>Need Reorder</b> button in the header
opens Reorder.</p>

<h3>Projects</h3>
<ul>
<li>One table per project, split into <b>MFG parts</b>, <b>Purchased parts</b>, <b>Fasteners</b> and <b>Other</b>.
Edit <b>Qty/Unit</b> in place; totals follow the units to build.</li>
<li>Weldments show as one row with their parts inside (├─ / └─). <b>▾ / ▸</b> folds one;
<b>Weldments: nested / flat</b> lists the parts at the top level instead. <b>Collapse all / Expand all</b> folds every
project.</li>
<li><b>Options and quantities are set in the order</b>: Orders ▸ + New Order ▸ pick the project ▸ <b>+ Add…</b>
lists its top-level MFG parts (weldments / assemblies and parts not in one) with a qty per unit for this order, and
its custom options. <b>Edit options…</b> there defines the project's <i>pick-one</i> groups (e.g. length 1006 / 1308 /
short) and <i>add-ons</i> (e.g. 4th beam), each adding parts per unit. Production, kits, BOM export and finishing all
use the line's configuration.</li>
<li><b>BOM / Export</b>: MFG hierarchy, fasteners, purchased parts and a buy list; copy as a table or export to
Excel. <b>Export Projects…</b> does several at once.</li>
<li><b>Profile</b> opens the project's page: a 3D preview of its linked model (<i>Link 3D model…</i> — STEP or STL;
drag to turn, wheel to zoom, Iso / Front / Top / Right) with the overall size, total weight, approx budget, longest
lead, options with what each adds, vendors with open POs, breakdown by type, assemblies with drawing revision status,
production and drawings that need a look. Weights and costs roll up through the BOM and say how complete they are. <b>Orient ▾</b> turns the model itself when it was drawn with another axis up (Y up → Z up, 90° turns, flip) —
saved with the project so the views look right; drag only looks around. Part profiles show the part's 3D model the
same way beside the form (a SolidWorks part shows the STEP / STL saved next to it).</li>
<li><b>Send BOM</b> (from the CAD side) turns the open design into a project: library fasteners and bearings are
matched by spec, modelled parts by part number.</li>
</ul>

<h3>Orders</h3>
<p>Client orders: lines are project × qty × configuration. <b>Confirm</b>, then <b>Send to production</b> to
create the production orders. History shows every change.</p>

<h3>Production</h3>
<p>One card per production order. Open it for the <b>Dates</b> card (type a date directly: <i>11/20</i>, <i>Nov 20</i>,
<i>fri</i>, <i>tomorrow</i>, <i>+10</i>, <i>2w</i>), fab and finishing POs by vendor (Yes / No / Not needed, move a line to another vendor to
split a PO), and progress. <b>+ Add Order</b> makes an internal order without a client.</p>

<h3>Finishing</h3>
<ul>
<li><b>Zinc Plating</b>: weight per part × qty × the shared $/lb rate. Type weights in place; they are kept on the
part. Change the rate at the top (everyone uses the same one).</li>
<li><b>Powder Coating</b>: priced by quote per part. The last quote is reused; history is kept, and
<b>Copy quote request</b> lists the parts still needing one.</li>
<li>Pick a project × units or a production order. Copy or export to Excel in the plater's layout.</li>
</ul>

<h3>Locations</h3>
<p>Racks, shelves and bins (with A/B/C sections). <b>Print binning list</b> gives every bin with its parts and
stock.</p>

<h3>Parts</h3>
<ul>
<li>Left: the parts list and <b>Part Numbers</b> (reserve the next number by prefix). Right: the <b>Part
Profile</b>: stock, reorder point/qty, unit cost (CAD/USD), weight, location, up to three suppliers, drawing link,
material and finish. Fastener names fill in from the spec.</li>
<li><b>BOM Workbench</b>: build and edit multi-level BOMs. <b>Where Used</b>: every assembly and project a part
is in.</li>
<li><b>Job Order &amp; Kit</b>: pick a project + units (or a single part). You get a combined order by vendor and a
kit split into <b>Fasteners</b>, <b>Purchased parts</b> (bin items, with bin coverage) and <b>Other</b>; MFG parts
go in the kit with the toggle.</li>
<li><b>Material Needs</b>: stock material to buy for the open demand.</li>
<li><b>Read drawings…</b>: pick drawing PDFs (or a folder). Part number, description, revision, weight, material,
finish, BOM and revision history are read from each title block and matched to DIMS by part number. For a part
already in DIMS, tick what to add to its profile (blank fields are ticked for you); new part numbers can be created,
and the BOM can become the weldment's parts. Also in the PDF window: File ▸ Read into DIMS….</li>
</ul>

<h3>Vendors</h3>
<p>Contacts, lead times and an on-time scorecard. <b>Import vendors…</b> and <b>Import prices…</b> load them from
Excel / CSV.</p>

<h3>Reorder</h3>
<p>Parts at or below their reorder point with a suggested qty, best supplier and cost. Place part orders (the
expected date comes from the vendor's lead time), batch order / receive, filter by project or vendor. Switch to
<b>Buy List</b> for a copyable table to paste into an order sheet, or export to Excel (all, or per project).
<b>Create PO…</b> makes a purchase order PDF for one vendor from the list (or the selected rows): your logo and
company block, Date and P.O. No., Vendor and Ship To boxes, MPN · Description · Qty · Rate · Amount, Total and your
footer notes. Edit any line or add free lines (drilling, freight …); <i>Mark as ordered</i> adds open part orders
with the PO number. <b>PO settings…</b> holds your company name, address, phone, email, website, logo, ship-to,
footer and PO numbering (prefix + next number) for the whole team — <i>Fill from a PO PDF…</i> reads them from a PO
you already have. The vendor box comes from the vendor's address (tick <i>Save to the vendor</i> to keep an edit).
The <b>Dashboard</b> shows the company profile with <b>Edit company profile…</b> and <b>Create PO…</b> — a PO for
any vendor from scratch: <i>+ Part…</i> adds inventory parts (that vendor's first, with its part number and price),
<i>+ Line</i> a free line.</p>

<h3>Time-Phased · Analytics · Activity Log</h3>
<ul>
<li><b>Time-Phased</b>: what's incoming and when, projected stock over time, and the part-order log.</li>
<li><b>Analytics</b>: usage trends, cost analysis, vendor price comparison, production history, discontinued
parts.</li>
<li><b>Activity Log</b>: every stock move and who made it.</li>
</ul>

<h3>Chat</h3>
<p>Team chat on the right, shared through the team server. Shift-click to share items (shown in colour by
status, with a hover card); <b>@name</b> mentions highlight for that person.</p>

<h3>Import / Export &amp; data</h3>
<p>Data lives on the team server (or one shared file, shown in Import / Export). Import or export the master Excel
workbook any time; a weekly Excel backup reminder appears when one is due.</p>

<h3>Updates</h3>
<p>Daedalus checks for a new release at start-up and every 2 hours while open. When one is out, an
<b>Update</b> button appears at the bottom right.</p>

<h3>Crash reports</h3>
<p>If something goes wrong, Daedalus saves a report and shows it: <b>Email report</b> sends it to
narula.ayenn@gmail.com (attach the saved file), <b>Report…</b> opens the bug form filled in. If the app closes
suddenly, the report is offered the next time it starts. Help ▸ <b>Crash reports folder…</b> opens them all.</p>"""
