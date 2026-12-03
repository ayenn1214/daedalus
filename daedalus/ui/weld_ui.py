"""Weld dialog: pick edges in the 3D view, then fill in the weld with a live AWS A2.4 symbol, presets, a guide
for every field and what the picked edges are (length, inside / outside corner, plate thickness, D1.1 minimum
fillet). Also used for weld symbols on drawings (symbol only)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QRadioButton, QScrollArea, QSpinBox, QTextBrowser, QVBoxLayout, QWidget)

from ..core import units as U
from ..core import weldsym as W
from .units_ui import UnitSpin

PRESETS = [
    ("— Preset —", {}),
    ("Fillet, arrow side", {"type": "fillet", "side": "arrow", "size": 5}),
    ("Fillet, both sides", {"type": "fillet", "side": "both", "size": 6}),
    ("Fillet all around (tube to plate)", {"type": "fillet", "side": "arrow", "size": 5, "all_around": True}),
    ("Intermittent fillet 50-150", {"type": "fillet", "side": "arrow", "size": 5, "length": 50, "pitch": 150}),
    ("Staggered intermittent, both sides", {"type": "fillet", "side": "both", "size": 5, "length": 50,
                                            "pitch": 150, "stagger": True}),
    ("Field fillet weld", {"type": "fillet", "side": "arrow", "size": 6, "field": True}),
    ("Single-V groove 60°, CJP", {"type": "v", "side": "arrow", "size": 10, "angle": 60, "root": 2}),
    ("Double-V groove 60°", {"type": "v", "side": "both", "size": 8, "angle": 60, "root": 2}),
    ("Bevel groove 45° with backing", {"type": "bevel", "side": "arrow", "size": 10, "angle": 45, "root": 6,
                                       "backing": "backing"}),
    ("Square groove, melt-thru", {"type": "square", "side": "arrow", "size": 3, "root": 1, "melt_thru": True}),
    ("J groove 20°", {"type": "j", "side": "arrow", "size": 12, "angle": 20, "root": 2}),
    ("U groove 20°", {"type": "u", "side": "arrow", "size": 12, "angle": 20, "root": 2}),
    ("Plug weld Ø12", {"type": "plug", "side": "arrow", "size": 12, "count": 4}),
    ("Spot welds", {"type": "spot", "side": "none", "size": 6, "length": 0, "pitch": 50, "count": 6,
                    "process": "RSW"}),
    ("Seam weld", {"type": "seam", "side": "none", "size": 5, "process": "RSEW"}),
    ("Flush ground fillet", {"type": "fillet", "side": "arrow", "size": 6, "contour": "flush", "finish": "G"}),
]

NUMS = [("size", "Size", 0, 100, "mm"), ("leg2", "Second leg", 0, 100, "mm"), ("size2", "Other-side size", 0, 100, "mm"),
        ("throat", "Weld size (E)", 0, 100, "mm"), ("length", "Length", 0, 100000, "mm"),
        ("pitch", "Pitch", 0, 100000, "mm"), ("angle", "Groove angle", 0, 180, "°"),
        ("root", "Root opening", 0, 100, "mm")]


class SymbolPreview(QWidget):
    """Draws the weld symbol primitives, scaled to fit."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.spec = W.default_spec()
        self.setMinimumSize(340, 190)

    def set_spec(self, spec):
        self.spec = dict(spec)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        p.fillRect(self.rect(), pal.base())
        fg = pal.text().color()
        prims = W.symbol(self.spec, (4.0, -4.0), (12.0, 6.0), ref_len=34.0)
        xs, ys = [], []
        for q in prims:
            for key in ("a", "b", "c", "p"):
                if key in q:
                    xs.append(q[key][0])
                    ys.append(q[key][1])
            for pt in q.get("pts", []):
                xs.append(pt[0])
                ys.append(pt[1])
        xs += [72]
        ys += [-8, 20]
        x0, x1, y0, y1 = min(xs) - 3, max(xs) + 3, min(ys) - 3, max(ys) + 3
        s = min(self.width() / (x1 - x0), self.height() / (y1 - y0))
        ox = (self.width() - (x1 - x0) * s) / 2
        oy = (self.height() - (y1 - y0) * s) / 2

        def m(pt):
            return QPointF(ox + (pt[0] - x0) * s, self.height() - oy - (pt[1] - y0) * s)
        pen = QPen(fg, max(1.2, s * 0.18))
        p.setPen(pen)
        f = QFont(self.font())
        for q in prims:
            t = q["t"]
            if t == "line":
                p.drawLine(m(q["a"]), m(q["b"]))
            elif t == "poly":
                path = QPainterPath(m(q["pts"][0]))
                for pt in q["pts"][1:]:
                    path.lineTo(m(pt))
                if q.get("closed"):
                    path.closeSubpath()
                p.setBrush(QBrush(fg) if q.get("fill") else Qt.NoBrush)
                p.drawPath(path)
                p.setBrush(Qt.NoBrush)
            elif t == "circle":
                c, r = m(q["c"]), q["r"] * s
                p.drawEllipse(c, r, r)
            elif t == "arc":
                c, r = q["c"], q["r"]
                rect = QRectF(m((c[0] - r, c[1] + r)), m((c[0] + r, c[1] - r)))
                a0, a1 = q["a0"], q["a1"]
                p.drawArc(rect, int(a0 * 16), int(((a1 - a0) % 360 or 360) * 16))
            elif t == "text":
                f.setPixelSize(max(9, int(q["h"] * s)))
                p.setFont(f)
                c = m(q["p"])
                w = p.fontMetrics().horizontalAdvance(q["s"])
                hh = p.fontMetrics().ascent()
                x = c.x() - (w / 2 if q.get("align") == "center" else (w if q.get("align") == "right" else 0))
                p.drawText(QPointF(x, c.y() + hh / 2 - 1), q["s"])
        # side labels
        f.setPixelSize(10)
        p.setFont(f)
        p.setPen(QColor(128, 128, 128))
        p.drawText(m((60, 10)), "other side")
        p.drawText(m((60, 1.5)), "arrow side")
        p.end()


class WeldDialog(QDialog):
    """mode 'feature' (edges, bead options) or 'symbol' (drawing annotation)."""

    def __init__(self, parent=None, spec=None, edges: str = "", info: dict | None = None, mode: str = "feature",
                 extra: dict | None = None, info_fn=None, doc=None):
        super().__init__(parent)
        self.mode, self.info, self.info_fn, self.doc = mode, info or {}, info_fn, doc
        self.setWindowTitle("Weld" if mode == "feature" else "Weld symbol")
        self.resize(980, 640)
        fresh = not spec
        spec = {**W.default_spec(), **(spec or {})}
        if fresh:
            spec["size"] = W.nice(spec["size"])
        extra = extra or {}
        self.w: dict = {}
        top = QHBoxLayout()
        top.addWidget(QLabel("Preset"))
        self.preset = QComboBox()
        for name, _v in PRESETS:
            self.preset.addItem(name)
        self.preset.currentIndexChanged.connect(self._preset)
        top.addWidget(self.preset, 1)
        guide_btn = QPushButton("Symbol chart…")
        guide_btn.clicked.connect(self._chart)
        top.addWidget(guide_btn)
        units = QHBoxLayout()
        units.addWidget(QLabel("Units:"))
        self.ucombo = {}
        for q, lab in (("length", "length"), ("mass", "mass")):
            cb = QComboBox()
            cb.addItems(U.units_of(q))
            cb.setCurrentText(U.active().unit(q))
            cb.setToolTip(f"Display / entry unit for {lab} in this document (Settings ▸ Units sets every "
                          "measurement type)")
            cb.setEnabled(doc is not None)
            cb.currentTextChanged.connect(lambda u, q=q: self._set_unit(q, u))
            units.addWidget(QLabel(lab))
            units.addWidget(cb)
            self.ucombo[q] = cb
        self.frac = QCheckBox("Fractions")
        self.frac.setToolTip("Inch lengths as fractions (1/4, 1-1/2) instead of decimals")
        self.frac.setChecked(U.active().length_format != "decimal")
        self.frac.setEnabled(doc is not None)
        self.frac.toggled.connect(self._set_frac)
        units.addWidget(self.frac)
        more = QPushButton("All units…")
        more.setEnabled(doc is not None)
        more.clicked.connect(self._all_units)
        units.addWidget(more)
        units.addStretch(1)

        left = QWidget()
        lv = QVBoxLayout(left)
        g = QGroupBox("Weld")
        fl = QFormLayout(g)
        self.type = QComboBox()
        for k, (label, _fam, _s) in W.WELD_TYPES.items():
            self.type.addItem(label, k)
        self.type.setCurrentIndex(max(0, self.type.findData(spec["type"])))
        self.type.currentIndexChanged.connect(self._changed)
        fl.addRow("Type", self.type)
        self._watch(self.type, "type")
        sides = QWidget()
        sh = QHBoxLayout(sides)
        sh.setContentsMargins(0, 0, 0, 0)
        self.sides = QButtonGroup(self)
        for k, label in W.SIDES.items():
            rb = QRadioButton(label.replace(" significance", ""))
            rb.setProperty("key", k)
            self.sides.addButton(rb)
            sh.addWidget(rb)
            self._watch(rb, "side")
            if k == spec["side"]:
                rb.setChecked(True)
        self.sides.buttonToggled.connect(lambda *_: self._changed())
        fl.addRow("Location", sides)
        lv.addWidget(g)

        g = QGroupBox("Size and length")
        grid = QGridLayout(g)
        for i, (k, label, lo, hi, unit) in enumerate(NUMS):
            if unit == "mm":
                sb = UnitSpin("length")
                sb.setRange(lo, hi)
            else:
                sb = QDoubleSpinBox()
                sb.setRange(lo, hi)
                sb.setDecimals(1)
                sb.setSuffix(" " + unit)
            sb.setSpecialValueText("—" if k not in ("size",) else "")
            sb.setValue(float(spec.get(k) or 0))
            sb.valueChanged.connect(self._changed)
            self.w[k] = sb
            self._watch(sb, k)
            grid.addWidget(QLabel(label), i // 2, (i % 2) * 2)
            grid.addWidget(sb, i // 2, (i % 2) * 2 + 1)
        r = len(NUMS) // 2
        self.count = QSpinBox()
        self.count.setRange(0, 9999)
        self.count.setSpecialValueText("—")
        self.count.setValue(int(spec.get("count") or 0))
        self.count.valueChanged.connect(self._changed)
        self._watch(self.count, "count")
        grid.addWidget(QLabel("Number of welds"), r, 0)
        grid.addWidget(self.count, r, 1)
        self.stagger = QCheckBox("Staggered")
        self.stagger.setChecked(bool(spec.get("stagger")))
        self.stagger.toggled.connect(self._changed)
        self._watch(self.stagger, "stagger")
        grid.addWidget(self.stagger, r, 2, 1, 2)
        self.suggest = QPushButton("Suggest size")
        self.suggest.clicked.connect(self._suggest)
        self._watch(self.suggest, "size")
        grid.addWidget(self.suggest, r + 1, 0, 1, 2)
        lv.addWidget(g)

        g = QGroupBox("Finish and supplementary")
        grid = QGridLayout(g)
        self.contour = QComboBox()
        self.contour.addItems(list(W.CONTOURS))
        self.contour.setCurrentText(spec.get("contour", "none"))
        self.finish = QComboBox()
        for k, v in W.FINISHES.items():
            self.finish.addItem(f"{k} — {v}" if k else "none", k)
        self.finish.setCurrentIndex(max(0, self.finish.findData(spec.get("finish", ""))))
        self.backing = QComboBox()
        self.backing.addItems(list(W.BACKINGS))
        self.backing.setCurrentText(spec.get("backing", "none"))
        for wdg, key, row, lab in ((self.contour, "contour", 0, "Contour"), (self.finish, "finish", 1, "Finish"),
                                   (self.backing, "backing", 2, "Backing")):
            wdg.currentIndexChanged.connect(self._changed)
            self._watch(wdg, key)
            grid.addWidget(QLabel(lab), row, 0)
            grid.addWidget(wdg, row, 1)
        self.flags = {}
        for i, (k, label) in enumerate((("all_around", "Weld all around"), ("field", "Field weld"),
                                        ("melt_thru", "Melt-thru"))):
            cb = QCheckBox(label)
            cb.setChecked(bool(spec.get(k)))
            cb.toggled.connect(self._changed)
            self._watch(cb, k)
            self.flags[k] = cb
            grid.addWidget(cb, i, 2)
        lv.addWidget(g)

        g = QGroupBox("Tail")
        fl = QFormLayout(g)
        self.process = QComboBox()
        self.process.setEditable(True)
        self.process.addItems(list(W.PROCESSES))
        self.process.setCurrentText(spec.get("process", ""))
        self.process.currentTextChanged.connect(self._changed)
        self._watch(self.process, "process")
        self.spec_e = QLineEdit(spec.get("spec", ""))
        self.spec_e.setPlaceholderText("WPS-001, AWS D1.1…")
        self.spec_e.textChanged.connect(self._changed)
        self._watch(self.spec_e, "spec")
        fl.addRow("Process", self.process)
        fl.addRow("Specification", self.spec_e)
        lv.addWidget(g)

        if mode == "feature":
            g = QGroupBox("Edges and bead")
            fl = QFormLayout(g)
            self.edges = QLineEdit(edges)
            self.edges.setPlaceholderText("Pick edges in the 3D view first, or type a selector")
            self.edges.editingFinished.connect(self._refresh_info)
            self._watch(self.edges, "edges")
            self.solid = QCheckBox("Model the weld (bead, joint prep, crown)")
            self.solid.setChecked(bool(extra.get("solid", True)))
            self._watch(self.solid, "solid")
            self.solid.toggled.connect(self._changed)
            self.flip = QCheckBox("Flip (outside edge: swap climb and seat faces)")
            self.flip.setChecked(bool(extra.get("flip", False)))
            self.flip.toggled.connect(self._refresh_info)
            self._watch(self.flip, "flip")
            fl.addRow("Edges", self.edges)
            self.show_cb = QComboBox()
            self.show_cb.addItem("Welded — bead with contour / crown", "welded")
            self.show_cb.addItem("Joint prep — material removed, before welding", "prep")
            self.show_cb.setCurrentIndex(max(0, self.show_cb.findData(extra.get("show", "welded"))))
            self._watch(self.show_cb, "show")
            fl.addRow(self.solid)
            fl.addRow("Show", self.show_cb)
            fl.addRow(self.flip)
            lv.addWidget(g)
        lv.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(left)
        sc.setMinimumWidth(470)

        right = QVBoxLayout()
        self.preview = SymbolPreview()
        right.addWidget(self.preview, 3)
        self.callout = QLabel()
        self.callout.setWordWrap(True)
        self.callout.setStyleSheet("font-weight:600")
        right.addWidget(self.callout)
        self.info_l = QLabel()
        self.info_l.setWordWrap(True)
        self.info_l.setTextFormat(Qt.RichText)
        right.addWidget(self.info_l)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("color:#c0392b")
        right.addWidget(self.warn)
        self.guide = QTextBrowser()
        self.guide.setOpenExternalLinks(False)
        right.addWidget(self.guide, 2)

        body = QHBoxLayout()
        body.addWidget(sc, 5)
        body.addLayout(right, 4)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        self.ok_btn = bb.button(QDialogButtonBox.Ok)
        v = QVBoxLayout(self)
        v.addLayout(top)
        v.addLayout(units)
        v.addLayout(body, 1)
        v.addWidget(bb)
        self._show_guide("type")
        self._refresh_info()
        self._changed()

    # --------------------------------------------------------- helpers
    def _watch(self, wdg, key):
        wdg.setProperty("guide", key)
        wdg.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.FocusIn, QEvent.Enter):
            key = obj.property("guide")
            if key:
                self._show_guide(key)
        return False

    def _show_guide(self, key):
        self.guide.setHtml(f"<p>{W.GUIDE.get(key, '')}</p><hr><p style='color:gray'>{W.ELEMENTS}</p>")

    def _chart(self):
        rows = []
        for k, (label, _fam, sides) in W.WELD_TYPES.items():
            cells = "".join(f"<td align=center>{'✓' if s in sides else '<span style=color:gray>not used</span>'}"
                            f"</td>" for s in W.SIDES)
            rows.append(f"<tr><td>{label}</td>{cells}</tr>")
        head = "".join(f"<th>{v}</th>" for v in W.SIDES.values())
        html = (f"<h3>Basic weld symbols and their location (AWS A2.4)</h3><table border=1 cellspacing=0 "
                f"cellpadding=4><tr><th>Weld</th>{head}</tr>{''.join(rows)}</table><h3>Elements</h3>"
                f"<p>{W.ELEMENTS}</p><h3>Fields</h3>" + "".join(f"<p>{v}</p>" for v in W.GUIDE.values()))
        d = QDialog(self)
        d.setWindowTitle("Weld symbol chart")
        d.resize(760, 640)
        tb = QTextBrowser(d)
        tb.setHtml(html)
        QVBoxLayout(d).addWidget(tb)
        d.show()

    def _set_unit(self, q, u):
        if self.doc is None or not u:
            return
        try:
            self.doc.set_units(units={q: u})
        except Exception as e:  # noqa: BLE001
            self.warn.setText(str(e))
            return
        self._units_changed()

    def _set_frac(self, on):
        if self.doc is None:
            return
        if on and U.active().unit("length") not in ("in", "ft"):
            self.ucombo["length"].setCurrentText("in")
        self.doc.set_units(length_format="fractional" if on else "decimal")
        self._units_changed()

    def _all_units(self):
        from .units_ui import UnitsDialog
        UnitsDialog(self.doc, getattr(self.parent(), "settings", None), self).exec()
        for q, cb in self.ucombo.items():
            cb.blockSignals(True)
            cb.setCurrentText(U.active().unit(q))
            cb.blockSignals(False)
        self.frac.blockSignals(True)
        self.frac.setChecked(U.active().length_format != "decimal")
        self.frac.blockSignals(False)
        self._units_changed()

    def _units_changed(self):
        for sb in self.w.values():
            if isinstance(sb, UnitSpin):
                sb.refresh_units()
        par = self.parent()
        if par is not None and hasattr(par, "refresh_units"):
            try:
                par.refresh_units()
            except Exception:  # noqa: BLE001
                pass
        self._refresh_info()

    def _preset(self, i):
        if i <= 0:
            return
        vals = {**W.default_spec(), **PRESETS[i][1]}
        for k in ("size", "leg2", "size2", "throat", "length", "pitch", "root"):
            if vals.get(k):
                vals[k] = W.nice(float(vals[k]))           # 5 mm → 3/16 in when the document is in inches
        if vals.get("type") == "fillet" and self.info.get("min_fillet") and "size" in PRESETS[i][1]:
            vals["size"] = max(float(vals["size"]), self.info["min_fillet"])
        self.set_spec(vals)
        self.preset.blockSignals(True)
        self.preset.setCurrentIndex(0)
        self.preset.blockSignals(False)

    def set_spec(self, s):
        self._busy = True
        self.type.setCurrentIndex(max(0, self.type.findData(s["type"])))
        for b in self.sides.buttons():
            b.setChecked(b.property("key") == s["side"])
        for k, sb in self.w.items():
            sb.setValue(float(s.get(k) or 0))
        self.count.setValue(int(s.get("count") or 0))
        self.stagger.setChecked(bool(s.get("stagger")))
        self.contour.setCurrentText(s.get("contour", "none"))
        self.finish.setCurrentIndex(max(0, self.finish.findData(s.get("finish", ""))))
        self.backing.setCurrentText(s.get("backing", "none"))
        for k, cb in self.flags.items():
            cb.setChecked(bool(s.get(k)))
        self.process.setCurrentText(s.get("process", ""))
        self.spec_e.setText(s.get("spec", ""))
        self._busy = False
        self._changed()

    def spec(self) -> dict:
        b = self.sides.checkedButton()
        s = {"type": self.type.currentData(), "side": b.property("key") if b else "arrow",
             **{k: sb.value() for k, sb in self.w.items()}, "count": self.count.value(),
             "stagger": self.stagger.isChecked(), "contour": self.contour.currentText(),
             "finish": self.finish.currentData() or "", "backing": self.backing.currentText(),
             "process": self.process.currentText().strip(), "spec": self.spec_e.text().strip()}
        s.update({k: cb.isChecked() for k, cb in self.flags.items()})
        return s

    def values(self) -> dict:
        v = self.spec()
        if self.mode == "feature":
            v.update(edges=self.edges.text().strip(), solid=self.solid.isChecked(), flip=self.flip.isChecked(),
                     show=self.show_cb.currentData())
        return v

    def _refresh_info(self):
        if self.mode != "feature":
            self.info_l.setText("")
            return
        if self.info_fn and self.edges.text().strip():
            try:
                self.info = self.info_fn(self.edges.text().strip(), self.flip.isChecked()) or {}
            except Exception as e:  # noqa: BLE001
                self.info = {"error": str(e)}
        i = self.info
        if not self.edges.text().strip():
            self.info_l.setText("<i>No edges yet — close this, switch to Edge select mode, pick the edges, then "
                                "Weld again (or type a selector).</i>")
        elif i.get("error"):
            self.info_l.setText(f"<span style='color:#c0392b'>{i['error']}</span>")
        elif i:
            kinds = i.get("kinds", [])
            ins, outs = kinds.count("inside"), kinds.count("outside")
            corner = ", ".join(x for x in (f"{ins} inside corner" if ins else "",
                                           f"{outs} outside edge" if outs else "") if x)
            t = (f"; plate {U.fmt(i['thickness'])} → D1.1 min fillet <b>{U.fmt(W.min_fillet(i['thickness']))}</b>"
                 if i.get("thickness") else "")
            self.info_l.setText(f"{i.get('edges', 0)} edge(s), {U.fmt(i.get('length', 0))} ({corner}){t}")
        self._changed()

    def _suggest(self):
        k = self.type.currentData()
        t = self.info.get("thickness")
        if not t:
            self.warn.setText("Can't tell the plate thickness from these edges — enter the size.")
            return
        if k == "fillet":
            self.w["size"].setValue(W.min_fillet(t))
        elif W.WELD_TYPES[k][1] == "groove":
            self.w["size"].setValue(t)
            if not self.w["angle"].value():
                self.w["angle"].setValue({"v": 60, "bevel": 45, "u": 20, "j": 20}.get(k, 0))
        elif k == "plug":
            self.w["size"].setValue(W.nice(t + 8))

    def _changed(self, *_):
        if getattr(self, "_busy", False) or not hasattr(self, "preview"):
            return
        k = self.type.currentData()
        fam = W.WELD_TYPES[k][1]
        ok_sides = W.WELD_TYPES[k][2]
        for b in self.sides.buttons():
            b.setEnabled(b.property("key") in ok_sides)
        b = self.sides.checkedButton()
        if not b or b.property("key") not in ok_sides:
            for bb in self.sides.buttons():
                if bb.property("key") == ok_sides[0]:
                    bb.setChecked(True)
        s = self.spec()
        groove = fam == "groove"
        self.w["leg2"].setEnabled(k == "fillet")
        self.w["size2"].setEnabled(s["side"] == "both")
        self.w["throat"].setEnabled(groove)
        self.w["angle"].setEnabled(groove or k == "plug")
        self.w["root"].setEnabled(groove or k == "plug")
        self.count.setEnabled(fam in ("spot", "seam", "stud", "plug"))
        self.stagger.setEnabled(s["side"] == "both" and s["pitch"] > 0)
        self.flags["melt_thru"].setEnabled(s["side"] != "both")
        if self.mode == "feature":
            modelled = k == "fillet" or k in ("square", "v", "bevel", "u", "j")
            self.solid.setEnabled(modelled)
            self.flip.setEnabled(modelled)
            self.show_cb.setEnabled(modelled and self.solid.isChecked() and k != "fillet")
        self.preview.set_spec(s)
        self.callout.setText(W.call_out(s))
        if self.mode == "feature" and self.info.get("lengths"):
            from ..core.weldments import weld_estimate
            est = weld_estimate(s, self.info["lengths"])
            self.callout.setText(f"{W.call_out(s)}<br><span style='font-weight:400'>{est['segments']} weld(s), "
                                 f"{U.fmt(est['welded'])} of bead, ≈ {U.fmt(est['kg'], 'mass')} weld metal</span>")
        warn = []
        t = self.info.get("thickness")
        if k == "fillet" and t and s["size"] > t + 1e-6:
            warn.append(f"Fillet {U.fmt(s['size'])} is larger than the {U.fmt(t)} plate.")
        if k == "fillet" and t and s["size"] < W.min_fillet(t) - 1e-6:
            warn.append(f"Below the AWS D1.1 minimum ({U.fmt(W.min_fillet(t))}) for {U.fmt(t)} plate.")
        if fam == "groove" and "inside" in self.info.get("kinds", []):
            warn.append("Groove welds go on an outside edge (the plate end at a butt joint); pick that edge, or use a fillet.")
        if s["pitch"] and s["length"] and s["pitch"] < s["length"]:
            warn.append("Pitch is shorter than the segment length.")
        if s["pitch"] and not s["length"]:
            warn.append("A pitch needs a segment length.")
        if not s["size"] and k not in ("stud", "surfacing", "back"):
            warn.append("Enter a size.")
        if self.mode == "feature" and self.info.get("length") and s["length"] > self.info["length"]:
            warn.append("Segment length is longer than the edges.")
        self.warn.setText(" ".join(warn))

    def _ok(self):
        if self.mode == "feature" and not self.edges.text().strip():
            self.warn.setText("Pick or type the edges to weld.")
            return
        self.accept()


def feature_params(v: dict) -> dict:
    keys = set(W.default_spec()) | {"edges", "solid", "flip", "show"}
    return {k: v[k] for k in keys if k in v}


def weld_edges(win, name: str | None = None):
    """Weld picked edges (new) or edit weld feature `name`."""
    from PySide6.QtWidgets import QMessageBox
    from ..core.features import FeatureError
    from ..core.selectors import at_expr
    from ..core.weldments import weld_edge_info
    d = win.doc
    if name:
        f = d.get(name)
        spec, edges = dict(f.params), f.params.get("edges", "")
        obj = (getattr(d.result, "feature_obj", {}) or {}).get(name) or d.active_object
    else:
        spec, edges, obj = {}, "", d.active_object
        if win.view.entities:
            o, pts = win._picked("edge")
            if pts:
                obj = o
                if o != d.active_object and d.has_obj(o):
                    d.active_object = o
                    win.objects_panel.refresh()
                edges = at_expr(pts)

    def info_fn(expr, flip):
        body = d.result.bodies.get(obj)
        if body is None:
            return {"error": "That part has no solid yet."}
        return weld_edge_info(body, expr, flip)
    dlg = WeldDialog(win, spec=spec, edges=edges, mode="feature", extra=spec, info_fn=info_fn, doc=d)
    if not dlg.exec():
        return None
    params = feature_params(dlg.values())
    try:
        if name:
            d.edit(name, params)
            f = d.get(name)
        else:
            f = d.add("edge_weld", params)
    except FeatureError as e:
        QMessageBox.warning(win, "Weld", str(e))
        return None
    win.history.refresh(select=f.name)
    win.inspector.show_feature(f.name)
    if f.name in d.result.errors:
        win.statusBar().showMessage(f"{f.name}: {d.result.errors[f.name]}", 10000)
    else:
        win.statusBar().showMessage(f"{f.name}: {f.summary()}", 6000)
    return f


def ask_symbol(parent, spec=None, doc=None):
    """Drawing weld symbol: the same dialog, symbol only. Returns the spec or None."""
    dlg = WeldDialog(parent, spec=spec, mode="symbol", doc=doc)
    return dlg.spec() if dlg.exec() else None

