"""Nest on sheet: laser cut profiles placed on raw sheet, sheet-size optimisation, cut order, DXF / G-code."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QSpinBox,
                               QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..manufacturing import nest as N
from . import theme

PALETTE = ["#4f8ef7", "#3fb68b", "#e0a43a", "#c76df0", "#e5534b", "#2fb3c7", "#8fa33a", "#d4708e"]


class SheetView(QWidget):
    """One nested sheet: parts in their own colour, holes cut out, the remnant hatched, optional cut order."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result, self.index, self.paths, self.show_order = None, 0, None, False
        self.setMinimumSize(420, 260)

    def set(self, result, index=0, paths=None):
        self.result, self.index, self.paths = result, index, paths
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.BG) if hasattr(theme, "BG") else QColor("#1e1f22"))
        r = self.result
        if not r or not r["sheets"]:
            p.setPen(QColor("#888"))
            p.drawText(self.rect(), Qt.AlignCenter, "Nest to see the sheet")
            return
        sh, s = r["sheet"], r["sheets"][min(self.index, len(r["sheets"]) - 1)]
        pad = 16
        k = min((self.width() - 2 * pad) / sh.length, (self.height() - 2 * pad - 18) / sh.width)
        ox, oy = (self.width() - sh.length * k) / 2, pad + (self.height() - 2 * pad - 18 - sh.width * k) / 2

        def pt(x, y):
            return QPointF(ox + x * k, oy + (sh.width - y) * k)            # y up on screen
        p.setPen(QPen(QColor("#9aa0a6"), 1))
        p.setBrush(QColor("#d9dce1"))
        p.drawRect(QRectF(pt(0, sh.width), pt(sh.length, 0)))
        if s["used_length"] < sh.length - 1:                            # remnant
            p.setBrush(QBrush(QColor("#b9bdc4"), Qt.BDiagPattern))
            p.setPen(Qt.NoPen)
            p.drawRect(QRectF(pt(s["used_length"], sh.width), pt(sh.length, 0)))
        names = sorted({i["name"] for i in s["items"]})
        for it in s["items"]:
            g = it["shape"]
            path = QPainterPath()
            path.setFillRule(Qt.OddEvenFill)
            for ring in [g.exterior, *g.interiors]:
                cs = list(ring.coords)
                path.moveTo(pt(*cs[0]))
                for c in cs[1:]:
                    path.lineTo(pt(*c))
                path.closeSubpath()
            col = QColor(PALETTE[(it["part"]) % len(PALETTE)])
            p.setPen(QPen(col.darker(160), 1))
            col.setAlpha(210)
            p.setBrush(col)
            p.drawPath(path)
        if self.show_order and self.paths:
            cp = self.paths[min(self.index, len(self.paths) - 1)]
            p.setPen(QPen(QColor("#e5534b"), 1, Qt.DashLine))
            last = pt(0, 0)
            for n, c in enumerate(cp["cuts"], 1):
                a = pt(*c["lead"])
                p.drawLine(last, a)
                last = pt(*c["pts"][0])
                if n <= 400:
                    p.drawText(a + QPointF(2, -2), str(n))
        p.setPen(QColor("#c9ccd1"))
        p.drawText(QRectF(0, self.height() - 20, self.width(), 18), Qt.AlignCenter,
                   f"Sheet {self.index + 1} of {len(r['sheets'])} · {sh.name} · {len(s['items'])} parts · "
                   f"{s['util'] * 100:.0f}% of the sheet · {s['util_used'] * 100:.0f}% of the length used"
                   + ("" if len(names) < 2 else f" · {', '.join(names)}"))


class _Bus(QObject):
    done = Signal(object)


class NestDialog(QDialog):
    """Parts (cut profiles + quantities) → sheet → nest / optimise → preview, cut order, DXF / G-code, use stock."""

    def __init__(self, doc, parent=None, obj: str | None = None, qty: int = 1, inv_page=None, material=None,
                 params: dict | None = None):
        super().__init__(parent)
        self.doc, self.inv_page, self.params = doc, inv_page, dict(params or {})
        self.material = material or doc.material_of(obj)
        self.setWindowTitle("Nest on sheet — laser cut placement")
        self.resize(1250, 760)
        self.result, self.paths, self.ranked = None, None, []
        self.profiles: dict[str, N.Profile] = {}
        main = QHBoxLayout(self)
        split = QSplitter()
        main.addWidget(split)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.addWidget(QLabel("<b>Parts</b> — cut profiles from the model (flat pattern or largest flat face)"))
        self.parts = QTableWidget(0, 5)
        self.parts.setHorizontalHeaderLabels(["Part", "Qty", "Thick", "Size", "Cut / pierces"])
        self.parts.verticalHeader().setVisible(False)
        self.parts.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, 5):
            self.parts.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.parts.setEditTriggers(QAbstractItemView.NoEditTriggers)
        lv.addWidget(self.parts, 1)
        self.only_t = QCheckBox("Only parts of the same thickness")
        self.only_t.setChecked(True)
        self.only_t.toggled.connect(lambda *_: self.load_parts(obj, qty))
        lv.addWidget(self.only_t)
        f = QFormLayout()
        self.sheet = QComboBox()
        self.sheet.currentIndexChanged.connect(self._sheet_changed)
        f.addRow("Sheet", self.sheet)
        wl = QHBoxLayout()
        self.sw, self.sl = QDoubleSpinBox(), QDoubleSpinBox()
        for sb in (self.sw, self.sl):
            sb.setRange(10, 20000)
            sb.setDecimals(1)
            sb.setSuffix(" mm")
        wl.addWidget(self.sw)
        wl.addWidget(QLabel("×"))
        wl.addWidget(self.sl)
        f.addRow("Width × length", wl)
        self.cost = QDoubleSpinBox()
        self.cost.setRange(0, 1e6)
        self.cost.setPrefix("$ ")
        self.cost.setDecimals(2)
        self.cost.setToolTip("Cost of one sheet — from DIMS when the sheet is a raw-material item, else from the "
                             "material's $/kg")
        f.addRow("Cost per sheet", self.cost)
        self.spacing, self.margin = QDoubleSpinBox(), QDoubleSpinBox()
        for sb, v, tip in ((self.spacing, 5.0, "Gap between parts (kerf + web)"),
                           (self.margin, 10.0, "Clear border around the sheet edge")):
            sb.setRange(0, 200)
            sb.setDecimals(1)
            sb.setSuffix(" mm")
            sb.setValue(v)
            sb.setToolTip(tip)
        f.addRow("Part spacing", self.spacing)
        f.addRow("Edge margin", self.margin)
        self.rot = QComboBox()
        for k, lab in (("4-way", "0 / 90 / 180 / 270°"), ("90", "0 / 90°"), ("none", "No rotation (grain)"),
                       ("fine", "Every 15° (slower)")):
            self.rot.addItem(lab, k)
        f.addRow("Rotation", self.rot)
        lv.addLayout(f)
        row = QHBoxLayout()
        self.go = QPushButton("Nest")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.run_nest)
        self.opt = QPushButton("Optimise sheet size")
        self.opt.setToolTip("Nest on every sheet in the list and rank them: all parts placed, cheapest, least "
                            "sheet, longest remnant")
        self.opt.clicked.connect(self.run_optimise)
        row.addWidget(self.go)
        row.addWidget(self.opt)
        lv.addLayout(row)
        self.rank = QTableWidget(0, 5)
        self.rank.setHorizontalHeaderLabels(["Sheet", "Sheets", "Use", "Cost", "Remnant"])
        self.rank.verticalHeader().setVisible(False)
        self.rank.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.rank.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.rank.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.rank.setMaximumHeight(170)
        self.rank.itemSelectionChanged.connect(self._rank_pick)
        lv.addWidget(self.rank)
        split.addWidget(left)
        right = QWidget()
        rv = QVBoxLayout(right)
        nav = QHBoxLayout()
        self.prev, self.next = QPushButton("◀"), QPushButton("▶")
        self.prev.clicked.connect(lambda: self._page(-1))
        self.next.clicked.connect(lambda: self._page(1))
        self.order = QCheckBox("Show cut order")
        self.order.toggled.connect(self._order)
        nav.addWidget(self.prev)
        nav.addWidget(self.next)
        nav.addWidget(self.order)
        nav.addStretch(1)
        rv.addLayout(nav)
        self.view = SheetView()
        rv.addWidget(self.view, 1)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        rv.addWidget(self.summary)
        out = QHBoxLayout()
        self.dxf = QPushButton("Export DXF…")
        self.dxf.clicked.connect(self.export_dxf)
        self.gc = QPushButton("Export laser G-code…")
        self.gc.clicked.connect(self.export_gcode)
        self.use = QPushButton("Use sheets from inventory…")
        self.use.clicked.connect(self.use_stock)
        out.addWidget(self.dxf)
        out.addWidget(self.gc)
        out.addStretch(1)
        out.addWidget(self.use)
        rv.addLayout(out)
        split.addWidget(right)
        split.setSizes([470, 780])
        self.bus = _Bus()
        self.bus.done.connect(self._done)
        self.load_parts(obj, qty)
        self.load_sheets()
        self._buttons()

    # ------------------------------------------------------------------ parts
    def load_parts(self, obj=None, qty=1):
        keep = {self.parts.item(r, 0).data(Qt.UserRole): self.parts.cellWidget(r, 1).value()
                for r in range(self.parts.rowCount())}
        self.profiles.clear()
        t0 = None
        if obj:
            try:
                me = N.profile(self.doc, obj, qty)
                t0 = me.thickness
            except Exception:  # noqa: BLE001
                me = None
        names = []
        for o in self.doc.objects:
            try:
                pr = N.profile(self.doc, o.name)
            except Exception:  # noqa: BLE001
                continue
            if self.only_t.isChecked() and t0 and abs(pr.thickness - t0) > max(0.1, 0.05 * t0):
                continue
            self.profiles[o.name] = pr
            names.append(o.name)
        self.parts.setRowCount(len(names))
        for r, n in enumerate(names):
            pr = self.profiles[n]
            it = QTableWidgetItem(n + ("  · flat pattern" if pr.source == "flat pattern" else ""))
            it.setData(Qt.UserRole, n)
            self.parts.setItem(r, 0, it)
            q = QSpinBox()
            q.setRange(0, 100000)
            q.setValue(keep.get(n, qty if n == obj else 0))
            q.valueChanged.connect(lambda *_: self._buttons())
            self.parts.setCellWidget(r, 1, q)
            w, h = N._dims(pr)
            for c, t in ((2, f"{pr.thickness:.2f}"), (3, f"{w:.0f} × {h:.0f}"),
                         (4, f"{pr.cut_length / 1000:.2f} m / {pr.pierces}")):
                self.parts.setItem(r, c, QTableWidgetItem(t))
        self.thickness = t0 or (next(iter(self.profiles.values())).thickness if self.profiles else 0)

    def chosen(self) -> list[N.Profile]:
        out = []
        for r in range(self.parts.rowCount()):
            n = self.parts.item(r, 0).data(Qt.UserRole)
            q = self.parts.cellWidget(r, 1).value()
            if q > 0:
                pr = self.profiles[n]
                out.append(N.Profile(pr.name, pr.outer, pr.holes, pr.thickness, q, pr.source))
        return out

    # ------------------------------------------------------------------ sheets
    def _price_sheet(self, w, l):
        kg = w * l * (self.thickness or 1) / 1e9 * getattr(self.material, "density", 7.85) * 1000
        return round(kg * (self.material.price() if hasattr(self.material, "price") else 2.0), 2)

    def load_sheets(self):
        self.sheet.blockSignals(True)
        self.sheet.clear()
        inv = getattr(self.inv_page, "inv", None)
        if inv is not None:
            from ..inventory import raw as RAW
            if RAW.enabled(inv):
                for p in RAW.items(inv):
                    r = RAW.spec(p)
                    if r["form"] not in ("sheet", "plate") or not (r["width"] and r["length"]):
                        continue
                    if not RAW.matches(p, getattr(self.material, "name", "")):
                        continue
                    if r["thickness"] and self.thickness and abs(r["thickness"] - self.thickness) > \
                            max(0.1, 0.05 * self.thickness):
                        continue
                    unit = (p.get("unit") or "").lower()
                    each = inv.to_cad(p.get("unitCost"), p.get("unitCostCurrency")) if p.get("unitCost") else None
                    if each is not None and unit in ("lb", "kg"):
                        kg = r["width"] * r["length"] * (r["thickness"] or self.thickness) / 1e9 * \
                            RAW._density(p, self.material) * 1000
                        each = each * (kg if unit == "kg" else kg / 0.45359237)
                    sheet = N.Sheet(f"DIMS · {p['name']}", min(r["width"], r["length"]), max(r["width"], r["length"]),
                                    round(each, 2) if each is not None else None, p["id"], p.get("currentStock"))
                    self.sheet.addItem(f"{sheet.name}  ({sheet.width:g} × {sheet.length:g}, {p.get('currentStock', 0):g}"
                                       f" {unit} on hand)", sheet)
        for name, w, l in N.STD_SHEETS:
            self.sheet.addItem(name, N.Sheet(name, w, l, self._price_sheet(w, l)))
        self.sheet.addItem("Custom size", N.Sheet("Custom", 1219.2, 2438.4, self._price_sheet(1219.2, 2438.4)))
        self.sheet.blockSignals(False)
        self._sheet_changed()

    def current_sheet(self) -> N.Sheet:
        s = self.sheet.currentData()
        return N.Sheet(s.name, self.sw.value(), self.sl.value(), self.cost.value() or None, s.stock_id, s.on_hand)

    def _sheet_changed(self, *_):
        s = self.sheet.currentData()
        if s is None:
            return
        self.sw.setValue(s.width)
        self.sl.setValue(s.length)
        self.cost.setValue(s.cost or 0)
        custom = s.name == "Custom"
        self.sw.setEnabled(custom)
        self.sl.setEnabled(custom)

    # ------------------------------------------------------------------ run
    def _kw(self):
        return {"spacing": self.spacing.value(), "margin": self.margin.value(), "rotations": self.rot.currentData()}

    def _busy(self, on, msg=""):
        for w in (self.go, self.opt):
            w.setEnabled(not on)
        if on:
            self.summary.setText(msg)

    def run_nest(self):
        parts = self.chosen()
        if not parts:
            return QMessageBox.information(self, "Nest", "Give at least one part a quantity.")
        sheet, kw = self.current_sheet(), self._kw()
        self._busy(True, f"Nesting {sum(p.qty for p in parts)} parts on {sheet.name}…")
        threading.Thread(target=lambda: self.bus.done.emit(("nest", self._safe(N.nest, parts, sheet, **kw))),
                         daemon=True).start()

    def run_optimise(self):
        parts = self.chosen()
        if not parts:
            return QMessageBox.information(self, "Optimise", "Give at least one part a quantity.")
        sheets = []
        for i in range(self.sheet.count()):
            s = self.sheet.itemData(i)
            if s.name != "Custom":
                sheets.append(s)
        kw = self._kw()
        self._busy(True, f"Nesting on {len(sheets)} sheet sizes…")
        threading.Thread(target=lambda: self.bus.done.emit(("opt", self._safe(N.optimise, parts, sheets, **kw))),
                         daemon=True).start()

    @staticmethod
    def _safe(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except Exception as e:  # noqa: BLE001
            return e

    def _done(self, msg):
        kind, res = msg
        self._busy(False)
        if isinstance(res, Exception):
            self.summary.setText(f"Couldn't nest: {res}")
            return
        if kind == "opt":
            self.ranked = res
            self.rank.setRowCount(len(res))
            for i, r in enumerate(res):
                vals = [r["sheet"].name, str(r["count"]) + (f"  (+{len(r['unplaced'])} won't fit)" if r["unplaced"]
                                                            else ""),
                        f"{r['util'] * 100:.0f}%", f"${r['cost']:,.2f}" if r["cost"] is not None else "—",
                        f"{(r['remnant'] or {}).get('length', 0):.0f} mm"]
                for j, t in enumerate(vals):
                    self.rank.setItem(i, j, QTableWidgetItem(t))
            if res:
                self.rank.selectRow(0)
            return
        self.show_result(res)

    def _rank_pick(self):
        rows = self.rank.selectionModel().selectedRows()
        if rows and self.ranked:
            r = self.ranked[rows[0].row()]
            i = next((k for k in range(self.sheet.count()) if self.sheet.itemData(k).name == r["sheet"].name), -1)
            if i >= 0:
                self.sheet.blockSignals(True)
                self.sheet.setCurrentIndex(i)
                self.sheet.blockSignals(False)
                self._sheet_changed()
            self.show_result(r)

    def show_result(self, r):
        self.result = r
        from ..manufacturing import quote as Q
        p = {**Q.SHEET_DEFAULTS, **self.params}
        t = max(self.thickness or 1, 0.5)
        speed = Q.SHEET_SPEED.get(getattr(self.material, "category", ""), 2500) / t
        self.paths = N.cut_paths(r, speed_mm_min=speed, pierce_s=p.get("pierce_s", 2.0))
        self.view.set(r, 0, self.paths)
        cut = sum(x["cut_length"] for x in self.paths)
        pier = sum(x["pierces"] for x in self.paths)
        mins = sum(x["minutes"] for x in self.paths)
        n_parts = r["placed"]
        txt = (f"<b>{r['count']} sheet{'s' if r['count'] != 1 else ''}</b> of {r['sheet'].name} "
               f"({r['sheet'].width:g} × {r['sheet'].length:g} mm) · {n_parts} parts · "
               f"<b>{r['util'] * 100:.0f}%</b> sheet use · cut {cut / 1000:.1f} m · {pier} pierces · "
               f"≈ {mins:.0f} min cutting")
        if r["cost"] is not None:
            txt += f" · sheet cost ${r['cost']:,.2f} (${r['cost'] / max(1, n_parts):,.2f} a part)"
        if r["remnant"] and r["remnant"]["length"] > 50:
            txt += f" · remnant {r['remnant']['length']:.0f} × {r['remnant']['width']:.0f} mm on the last sheet"
        if r["unplaced"]:
            txt += f"<br><span style='color:#e5534b'>{len(r['unplaced'])} part(s) not placed" + (
                f" — too big for this sheet: {', '.join(r['too_big'])}" if r["too_big"] else "") + "</span>"
        if r.get("timed_out"):
            txt += "<br>Stopped at the time limit — try fewer parts or less rotation."
        self.summary.setText(txt)
        self._buttons()

    def _page(self, d):
        if self.result:
            self.view.index = max(0, min(len(self.result["sheets"]) - 1, self.view.index + d))
            self.view.update()

    def _order(self, on):
        self.view.show_order = on
        self.view.update()

    def _buttons(self):
        has = bool(self.result and self.result["sheets"])
        for w in (self.dxf, self.gc, self.prev, self.next):
            w.setEnabled(has)
        self.use.setEnabled(has and bool(self.result["sheet"].stock_id) and self.inv_page is not None)

    # ------------------------------------------------------------------ out
    def export_dxf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export nest DXF", "nest.dxf", "DXF (*.dxf)")
        if path:
            N.to_dxf(self.result, path)
            self.summary.setText(self.summary.text() + f"<br>Saved {path}")

    def export_gcode(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export laser G-code", "nest.nc", "G-code (*.nc *.gcode *.tap)")
        if path:
            from ..manufacturing import quote as Q
            t = max(self.thickness or 1, 0.5)
            N.to_gcode(self.result, self.paths, path,
                       feed=Q.SHEET_SPEED.get(getattr(self.material, "category", ""), 2500) / t)
            self.summary.setText(self.summary.text() + f"<br>Saved {path}")

    def use_stock(self):
        from ..inventory import raw as RAW
        r = self.result
        inv = getattr(self.inv_page, "inv", None)
        if inv is None or not r["sheet"].stock_id:
            return
        p = inv.part(r["sheet"].stock_id)
        unit = (p.get("unit") or "").lower()
        if unit in ("sheet", "pc"):
            qty = float(r["count"])
        elif unit in ("lb", "kg"):
            kg = r["count"] * r["sheet"].width * r["sheet"].length * (self.thickness or 1) / 1e9 * \
                RAW._density(p, self.material) * 1000
            qty = round(kg if unit == "kg" else kg / 0.45359237, 3)
        else:
            return QMessageBox.information(self, "Use sheets", f"{p['name']} is counted in {unit} — set its unit to "
                                           "sheet, pc, lb or kg to take nested sheets out of stock.")
        if QMessageBox.question(self, "Use sheets", f"Take {qty:g} {unit} of {p['name']} out of DIMS stock for this "
                                f"nest ({r['count']} sheet{'s' if r['count'] != 1 else ''})?") != QMessageBox.Yes:
            return
        RAW.use(inv, p["id"], qty, f"Nest: {r['placed']} parts on {r['count']} sheet(s)")
        if hasattr(self.inv_page, "commit"):
            self.inv_page.commit(f"Used {qty:g} {unit} of {p['name']} (nest)")
        self.summary.setText(self.summary.text() + f"<br>Took {qty:g} {unit} of {p['name']} out of stock.")
