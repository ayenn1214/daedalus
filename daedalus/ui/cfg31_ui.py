"""Configure menu (3.1): derived configurations, configuration options (BOM, part number, display state, colours,
mass override), design table editor with Excel round-trip, Configuration Publisher, order, rebuild-all with
previews, purge, save a copy with some configurations, Defeature, SpeedPak; and document tools: advanced mass
properties, custom properties (form), sensors, templates, auto-naming, file search, where used, Pack and Go,
structured BOM."""
from __future__ import annotations

import os
import tempfile

from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QInputDialog, QMenu, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from .forms import ask, guarded, show_result


def _cfgs(win):
    return win.doc.config_names()


def _after(win, msg=""):
    win.doc.dirty = True
    try:
        win.doc._emit()
    except Exception:  # noqa: BLE001
        pass
    if msg:
        win.statusBar().showMessage(msg, 8000)


def build(win):
    mb = win.menuBar()
    before = next((a for a in mb.actions() if a.text().replace("&", "") in ("Assembly", "Tools", "Help")), None)
    m = QMenu("Con&figure", mb)
    mb.insertMenu(before, m) if before else mb.addMenu(m)
    win.configure_menu = m

    def act(menu, text, fn):
        a = QAction(text, win)
        a.triggered.connect(lambda _=False: fn(win))
        menu.addAction(a)

    act(m, "Design table…", design_table)
    act(m, "Derived configuration…", derived)
    act(m, "Configuration options (BOM, part number, display)…", options)
    act(m, "Configuration Publisher…", publisher)
    act(m, "Configure from the Publisher form…", publish_configure)
    act(m, "Sort configurations…", order)
    act(m, "Rebuild all configurations (with previews)…", rebuild_all)
    act(m, "Purge cached configuration data", purge)
    act(m, "Save a copy with some configurations…", save_copy)
    act(m, "Defeature configuration…", defeature)
    act(m, "SpeedPak configuration…", speedpak)
    m.addSeparator()
    act(m, "Mass properties (inertia, override)…", mass)
    act(m, "Custom properties…", properties)
    act(m, "Property form setup…", property_form)
    act(m, "Sensors…", sensors)
    act(m, "Bill of materials (parts / top level / indented)…", bom)
    m.addSeparator()
    act(m, "Save as template…", save_template)
    act(m, "Auto-naming…", naming)
    act(m, "Search files…", search_files)
    act(m, "Where used…", where_used)
    act(m, "Pack and Go…", pack_and_go)
    return m


# ---------------------------------------------------------------- design table
class DesignTableDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.doc = win, win.doc
        self.setWindowTitle("Design table")
        self.resize(900, 420)
        v = QVBoxLayout(self)
        self.table = QTableWidget()
        v.addWidget(self.table, 1)
        row = QHBoxLayout()
        for text, fn in (("Add row", self.add_row), ("Add column…", self.add_col), ("Apply", self.apply),
                         ("Edit in Excel", self.excel), ("Reload from Excel", self.reload_excel),
                         ("Export…", self.export), ("Import…", self.import_), ("Close", self.accept)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self._xlsx = None
        self.fill()

    def fill(self):
        cols, rows = self.doc.config_table()
        self.cols = cols
        t = self.table
        t.setColumnCount(len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, k in enumerate(cols):
                t.setItem(r, c, QTableWidgetItem("" if row.get(k) is None else str(row.get(k))))
        t.resizeColumnsToContents()

    def rows(self):
        out = []
        for r in range(self.table.rowCount()):
            row = {}
            for c in range(self.table.columnCount()):
                it = self.table.item(r, c)
                hdr = self.table.horizontalHeaderItem(c).text()
                row[hdr] = it.text() if it else ""
            out.append(row)
        return out

    def add_row(self):
        self.table.insertRow(self.table.rowCount())

    def add_col(self):
        feats = [f"{f.name}.{p.name}" for f in self.doc.features for p in f.PARAMS if p.kind in ("float", "int")]
        opts = feats + [f"$STATE@{f.name}" for f in self.doc.features] + [f"$VAR:{k}" for k in self.doc.variables] + \
            ["$MATERIAL", "$PARTNUMBER", "$PARENT", "$DISPLAYSTATE"] + [f"$COLOR@{o.name}" for o in self.doc.objects]
        k, ok = QInputDialog.getItem(self, "Column", "Parameter:", opts, 0, True)
        if ok and k:
            c = self.table.columnCount()
            self.table.insertColumn(c)
            self.table.setHorizontalHeaderItem(c, QTableWidgetItem(k))

    def apply(self):
        rows = [r for r in self.rows() if r.get("Configuration") and r["Configuration"] != "Default"]
        if guarded(self, "Design table", lambda: self.doc.import_config_table(rows)) is not None:
            probs = self.doc.ext.get("design_table_problems") or []
            if probs:
                QMessageBox.warning(self, "Design table", "\n".join(probs[:20]))
            self.fill()
            _after(self.win, "Design table applied")

    def excel(self):
        self._xlsx = os.path.join(tempfile.mkdtemp(prefix="daedalus-dt-"), "Design Table.xlsx")
        self.doc.export_config_table(self._xlsx)
        QDesktopServices.openUrl(QUrl.fromLocalFile(self._xlsx))
        self.win.statusBar().showMessage("Edit and save it in Excel, then press Reload from Excel", 15000)

    def reload_excel(self):
        if not self._xlsx:
            return QMessageBox.information(self, "Design table", "Press Edit in Excel first.")
        if guarded(self, "Design table", lambda: self.doc.read_config_table(self._xlsx)) is not None:
            self.fill()
            _after(self.win, "Design table read back from Excel")

    def export(self):
        fn, _ = QFileDialog.getSaveFileName(self, "Design table", "design table.xlsx", "Excel (*.xlsx);;CSV (*.csv)")
        if fn:
            self.doc.export_config_table(fn)

    def import_(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Design table", "", "Excel / CSV (*.xlsx *.csv)")
        if fn and guarded(self, "Design table", lambda: self.doc.read_config_table(fn)) is not None:
            self.fill()
            _after(self.win)


def design_table(win):
    DesignTableDialog(win).exec()


# ---------------------------------------------------------------- configurations
def derived(win):
    v = ask(win, "Derived configuration", [("parent", "Parent", "choice", win.doc.active_config, _cfgs(win)),
                                           ("name", "Name", "text", "")])
    if v and v["name"]:
        if guarded(win, "Derived configuration", lambda: win.doc.add_derived_configuration(v["parent"], v["name"])):
            _after(win, f"{v['name']} (derived from {v['parent']})")


def options(win):
    d = win.doc
    states = [""] + list(d.display_states())
    v = ask(win, "Configuration options", [
        ("name", "Configuration", "choice", d.active_config, _cfgs(win)),
        ("pn_source", "BOM part number", "choice", "document", ["document", "configuration", "custom"]),
        ("part_number", "Custom part number", "text", ""),
        ("bom_children", "As a subassembly, its parts", "choice", "show", ["show", "hide", "promote"]),
        ("display_state", "Display state", "choice", "", states),
        ("mass", "Override mass (kg, 0 = none)", "float", 0.0)])
    if v:
        guarded(win, "Configuration options", lambda: d.set_config_options(
            v["name"], v["part_number"] or None, v["pn_source"], v["bom_children"], v["display_state"], None,
            {"mass_kg": v["mass"]} if v["mass"] else {}))
        _after(win, f"Part number: {d.config_part_number(v['name'])}")


def publisher(win):
    d = win.doc
    fields = list(d.publisher())
    while True:
        items = ["Add a number field…", "Add a list field…", "Add a checkbox (suppress a feature)…", "Done"] + \
            [f"Remove: {f.get('label') or f['target']}" for f in fields]
        it, ok = QInputDialog.getItem(win, "Configuration Publisher", f"{len(fields)} field(s):", items, 0, False)
        if not ok or it == "Done":
            break
        if it.startswith("Remove: "):
            fields = [f for f in fields if (f.get("label") or f["target"]) != it[8:]]
            continue
        targets = [f"{f.name}.{p.name}" for f in d.features for p in f.PARAMS if p.kind in ("float", "int")]
        if "checkbox" in it:
            targets = [f"$STATE@{f.name}" for f in d.features]
        spec = [("label", "Label", "text", ""), ("target", "Drives", "choice", targets[0] if targets else "", targets)]
        if "number" in it:
            spec += [("min", "Min", "float", 0.0), ("max", "Max", "float", 100.0)]
        if "list" in it:
            spec += [("choices", "Choices (comma separated)", "text", "")]
        v = ask(win, "Publisher field", spec)
        if v:
            kind = "number" if "number" in it else ("list" if "list" in it else "checkbox")
            f = {"label": v["label"] or v["target"], "target": v["target"], "kind": kind}
            if kind == "number":
                f.update(min=v["min"], max=v["max"])
            if kind == "list":
                f["choices"] = [c.strip() for c in v["choices"].split(",") if c.strip()]
            fields.append(f)
    guarded(win, "Configuration Publisher", lambda: d.set_publisher(fields))


def publish_configure(win):
    d = win.doc
    fields = d.publisher()
    if not fields:
        return QMessageBox.information(win, "Configure", "This part has no Publisher form yet.")
    spec = []
    for f in fields:
        lab = f.get("label") or f["target"]
        if f.get("kind") == "list":
            spec.append((lab, lab, "choice", f["choices"][0], f["choices"]))
        elif f.get("kind") == "checkbox":
            spec.append((lab, lab, "bool", True))
        else:
            spec.append((lab, f"{lab} ({f.get('min', '')} – {f.get('max', '')})", "float", f.get("min") or 0))
    v = ask(win, "Configure", spec)
    if v:
        n = guarded(win, "Configure", lambda: d.publish_configure(v))
        if n:
            _after(win, f"Configuration {n}")


def order(win):
    it, ok = QInputDialog.getItem(win, "Sort configurations", "Order:", ["history", "alpha", "numeric"], 0, False)
    if ok:
        win.doc.set_config_order(it)
        _after(win, " · ".join(win.doc.config_order()))


def rebuild_all(win):
    folder = QFileDialog.getExistingDirectory(win, "Folder for previews (cancel = no previews)")
    rows = guarded(win, "Rebuild", lambda: win.doc.rebuild_all_configurations(folder or None))
    if rows is not None:
        show_result(win, "All configurations", rows)


def purge(win):
    show_result(win, "Purge", win.doc.purge_configuration_data())


def save_copy(win):
    v = ask(win, "Save a copy", [("configs", "Configurations to keep", "objects", [win.doc.active_config]),
                                 ("path", "File", "savefile", "copy.daedalus")], objects=_cfgs(win))
    if v and v["path"]:
        guarded(win, "Save copy", lambda: win.doc.save_copy(v["path"], v["configs"]))


def defeature(win):
    v = ask(win, "Defeature", [("name", "Configuration", "text", "Defeatured"),
                               ("fillet", "Fillets", "bool", True), ("chamfer", "Chamfers", "bool", True),
                               ("thread", "Cosmetic threads", "bool", True), ("draft", "Drafts", "bool", False),
                               ("hole_below", "Holes smaller than (mm)", "float", 0.0)])
    if v:
        rem = tuple(k for k in ("fillet", "chamfer", "thread", "draft") if v[k])
        off = guarded(win, "Defeature", lambda: win.doc.defeature(v["name"], rem, v["hole_below"]))
        if off is not None:
            _after(win, f"{v['name']}: {len(off)} feature(s) suppressed")


def speedpak(win):
    v = ask(win, "SpeedPak", [("name", "Configuration", "text", "SpeedPak"),
                              ("keep", "Also keep parts bigger than (mm)", "float", 0.0)])
    if v:
        off = guarded(win, "SpeedPak", lambda: win.doc.speedpak(v["name"], v["keep"]))
        if off is not None:
            _after(win, f"{v['name']}: {len(off)} inside component(s) left out")


# ---------------------------------------------------------------- document tools
def mass(win):
    v = ask(win, "Mass properties", [("origin", "About a coordinate system at", "vec", (0, 0, 0)),
                                     ("x", "Its X axis", "vec", (1, 0, 0)), ("y", "Its Y axis", "vec", (0, 1, 0))])
    if v:
        mp = guarded(win, "Mass properties", lambda: win.doc.mass_properties_ex({"origin": v["origin"], "x": v["x"],
                                                                                 "y": v["y"]}))
        if mp is not None:
            show_result(win, "Mass properties", mp)


def properties(win):
    d = win.doc
    form = d.property_form()
    cur = d.properties()
    spec = []
    for f in form:
        k = f["name"]
        kind = f.get("kind", "text")
        if kind == "list":
            spec.append((k, k, "choice", cur.get(k, (f.get("choices") or [""])[0]), f.get("choices") or [""]))
        elif kind == "checkbox":
            spec.append((k, k, "bool", str(cur.get(k, "")).lower() in ("true", "yes", "1")))
        elif kind == "number":
            spec.append((k, k, "float", float(cur.get(k) or 0)))
        else:
            spec.append((k, k, "text", cur.get(k, "")))
    spec.append(("_config", "Store on configuration (blank = whole document)", "choice", "", [""] + _cfgs(win)[1:]))
    v = ask(win, "Custom properties", spec)
    if v:
        cfg = v.pop("_config") or None
        d.set_properties({k: (str(x) if not isinstance(x, str) else x) for k, x in v.items()}, cfg)
        _after(win, "Properties saved")


def property_form(win):
    d = win.doc
    text, ok = QInputDialog.getMultiLineText(
        win, "Property form", "One field per line: name | kind (text, number, list, checkbox, date) | choices,…",
        "\n".join(f"{f['name']} | {f.get('kind', 'text')}" + (f" | {','.join(f.get('choices') or [])}"
                                                               if f.get("choices") else "") for f in d.property_form()))
    if ok:
        fields = []
        for line in text.splitlines():
            parts = [p.strip() for p in line.split("|")]
            if parts and parts[0]:
                f = {"name": parts[0], "kind": parts[1] if len(parts) > 1 and parts[1] else "text"}
                if len(parts) > 2:
                    f["choices"] = [c.strip() for c in parts[2].split(",") if c.strip()]
                fields.append(f)
        guarded(win, "Property form", lambda: d.set_property_form(fields))


def sensors(win):
    d = win.doc
    it, ok = QInputDialog.getItem(win, "Sensors", "", ["Check sensors", "Add a sensor…"], 0, False)
    if not ok:
        return
    if it.startswith("Add"):
        from ..core.config31 import SENSOR_KINDS
        v = ask(win, "Sensor", [("name", "Name", "text", ""), ("kind", "Watch", "choice", "mass", list(SENSOR_KINDS)),
                                ("op", "Alert when", "choice", ">", ["<", ">", "<=", ">=", "=", "!="]),
                                ("limit", "Limit", "float", 0.0),
                                ("target", "Feature.param / component", "text", ""),
                                ("b", "Second component (clearance)", "text", "")])
        if v and v["name"]:
            guarded(win, "Sensor", lambda: d.add_sensor(v["name"], v["kind"], v["op"], v["limit"], v["target"] or None,
                                                        v["b"] or None))
    show_result(win, "Sensors", d.check_sensors())


def bom(win):
    it, ok = QInputDialog.getItem(win, "Bill of materials", "Type:", ["parts", "top", "indented"], 0, False)
    if ok:
        rows = guarded(win, "BOM", lambda: win.doc.bom_structured(it))
        if rows is not None:
            show_result(win, f"BOM — {it}", [{k: r.get(k) for k in ("item", "level", "part", "description", "material",
                                                                     "qty", "mass_kg")} for r in rows])


def save_template(win):
    name, ok = QInputDialog.getText(win, "Save as template", "Template name:")
    if ok and name.strip():
        p = guarded(win, "Template", lambda: win.doc.save_template(name.strip()))
        if p:
            _after(win, f"Template saved: {p}")


def naming(win):
    nm = win.doc.ext.get("naming") or {}
    v = ask(win, "Auto-naming", [("pattern", "Pattern ({prefix}, {n:04d}, {date}, {config}, {subtype})", "text",
                                  nm.get("pattern", "{prefix}-{n:04d}")),
                                 ("prefix", "Prefix", "text", nm.get("prefix", "P")),
                                 ("start", "Next number", "int", nm.get("next", 1))])
    if v:
        win.doc.set_naming(v["pattern"], v["prefix"], v["start"])
        _after(win, f"Next file name: {win.doc.next_file_name(consume=False)} · sub-type {win.doc.subtype()}")


def search_files(win):
    v = ask(win, "Search files", [("folder", "Folder", "text", os.path.expanduser("~/Documents")),
                                  ("query", "Contains", "text", "")])
    if v:
        show_result(win, "Files", guarded(win, "Search", lambda: win.doc.search_files(v["folder"], v["query"])) or [])


def where_used(win):
    v = ask(win, "Where used", [("folder", "Look in folder", "text", os.path.expanduser("~/Documents")),
                                ("file", "Part file", "file", str(getattr(win.doc, "path", "") or ""))])
    if v:
        show_result(win, "Where used", guarded(win, "Where used", lambda: win.doc.where_used(v["folder"],
                                                                                         v["file"])) or [])


def pack_and_go(win):
    v = ask(win, "Pack and Go", [("dest", "Copy to folder", "text", os.path.expanduser("~/Documents/Pack and Go")),
                                 ("prefix", "Prefix", "text", ""), ("suffix", "Suffix", "text", ""),
                                 ("zip", "Also zip as (name, blank = no zip)", "text", ""),
                                 ("pdf", "Drawings as PDF", "bool", True)])
    if v:
        r = guarded(win, "Pack and Go", lambda: win.doc.pack_and_go(v["dest"], v["prefix"], v["suffix"],
                                                                    v["zip"] or None, v["pdf"]))
        if r:
            show_result(win, "Pack and Go", r)
