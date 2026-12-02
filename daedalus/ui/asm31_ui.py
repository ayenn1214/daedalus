"""Assembly menu (3.1): display states, driven patterns, move with collisions, clearance / hole checks,
MateXpert, copy with mates, replace, external references, Mate Controller, selection, large-assembly mode,
envelopes, smart fasteners, assembly cuts, visualization."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (QColorDialog, QDialog, QHBoxLayout, QInputDialog, QListWidget, QMenu, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .forms import ask, guarded, show_result

VIS = ["mass", "volume", "cost", "material", "quantity", "density", "surface_area"]


def _objs(win):
    return [o.name for o in win.doc.objects]


def _cur(win):
    return getattr(win.doc, "active_object", None) or (win.doc.objects[0].name if win.doc.objects else "")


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
    help_a = next((a for a in mb.actions() if a.text().replace("&", "") in ("Tools", "Help")), None)
    m = QMenu("&Assembly", mb)
    mb.insertMenu(help_a, m) if help_a else mb.addMenu(m)
    win.assembly_menu = m

    def act(menu, text, fn):
        a = QAction(text, win)
        a.triggered.connect(lambda _=False: fn(win))
        menu.addAction(a)

    act(m, "Display states…", display_states)
    act(m, "Visualize by property…", visualize)
    m.addSeparator()
    pm = m.addMenu("Component pattern")
    act(pm, "Pattern-driven (fill holes)…", lambda w: driven_pattern(w, "holes"))
    act(pm, "Sketch-driven…", lambda w: driven_pattern(w, "sketch"))
    act(pm, "Curve-driven…", lambda w: driven_pattern(w, "curve"))
    act(pm, "Chain…", lambda w: driven_pattern(w, "chain"))
    act(pm, "Mirror components…", mirror)
    act(m, "Copy with mates…", copy_with_mates)
    act(m, "Replace component…", replace)
    act(m, "Smart fasteners…", smart_fasteners)
    act(m, "Assembly cut / hole…", assembly_cut)
    m.addSeparator()
    act(m, "Move with collision detection…", move)
    act(m, "Clearance verification…", clearance)
    act(m, "Hole alignment…", hole_alignment)
    act(m, "MateXpert (diagnose mates)", matexpert)
    act(m, "Mate Controller…", mate_controller)
    act(m, "Add mate reference…", mate_reference)
    m.addSeparator()
    act(m, "Advanced component selection…", select)
    act(m, "Large assembly mode", large_mode)
    act(m, "Envelope on / off", envelope)
    act(m, "External references…", references)
    act(m, "Save component to its own file…", save_external)
    act(m, "Reorder components…", reorder)
    return m


# ---------------------------------------------------------------- display states
class DisplayStatesDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.doc = win, win.doc
        self.setWindowTitle("Display states")
        self.resize(620, 420)
        v = QVBoxLayout(self)
        h = QHBoxLayout()
        self.states = QListWidget()
        self.states.setMaximumWidth(180)
        self.states.currentTextChanged.connect(lambda _t: self.fill())
        h.addWidget(self.states)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Component", "Visible", "Colour", "Transparency"])
        self.table.itemChanged.connect(self._edit)
        self.table.cellDoubleClicked.connect(self._color)
        h.addWidget(self.table, 1)
        v.addLayout(h)
        row = QHBoxLayout()
        for text, fn in (("New…", self.new), ("Activate", self.activate), ("Delete", self.delete),
                         ("Close", self.accept)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.reload()

    def reload(self):
        self.states.clear()
        act = self.doc.ext.get("active_display_state")
        for n in self.doc.display_states():
            self.states.addItem(n + ("  ●" if n == act else ""))
        if self.states.count():
            self.states.setCurrentRow(0)
        self.fill()

    def cur(self):
        it = self.states.currentItem()
        return it.text().replace("  ●", "") if it else None

    def fill(self):
        self._busy = True
        st = self.doc.display_states().get(self.cur() or "", {})
        objs = [o.name for o in self.doc.objects]
        self.table.setRowCount(len(objs))
        for r, n in enumerate(objs):
            d = st.get(n, {})
            o = self.doc.obj(n)
            self.table.setItem(r, 0, QTableWidgetItem(n))
            vis = QTableWidgetItem()
            vis.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            vis.setCheckState(Qt.Checked if d.get("visible", o.visible) else Qt.Unchecked)
            self.table.setItem(r, 1, vis)
            c = QTableWidgetItem(d.get("color", o.color))
            c.setBackground(QColor(d.get("color", o.color)))
            self.table.setItem(r, 2, c)
            self.table.setItem(r, 3, QTableWidgetItem(f"{d.get('transparency', o.transparency):g}"))
        self._busy = False

    def _edit(self, it):
        if getattr(self, "_busy", False) or not self.cur():
            return
        n = self.table.item(it.row(), 0).text()
        if it.column() == 1:
            props = {"visible": it.checkState() == Qt.Checked}
        elif it.column() == 3:
            try:
                props = {"transparency": max(0.0, min(1.0, float(it.text())))}
            except ValueError:
                return
        else:
            return
        guarded(self, "Display state", lambda: self.doc.set_display_state(self.cur(), {n: props}))
        _after(self.win)

    def _color(self, r, c):
        if c != 2 or not self.cur():
            return
        n = self.table.item(r, 0).text()
        col = QColorDialog.getColor(QColor(self.table.item(r, 2).text()), self)
        if col.isValid():
            self.doc.set_display_state(self.cur(), {n: {"color": col.name()}})
            self.fill()
            _after(self.win)

    def new(self):
        name, ok = QInputDialog.getText(self, "Display state", "Name:")
        if ok and name.strip():
            guarded(self, "Display state", lambda: self.doc.add_display_state(name.strip()))
            self.reload()
            _after(self.win)

    def activate(self):
        if self.cur():
            self.doc.activate_display_state(self.cur())
            self.reload()
            _after(self.win, f"Display state {self.cur()}")

    def delete(self):
        if self.cur():
            self.doc.delete_display_state(self.cur())
            self.reload()


def display_states(win):
    DisplayStatesDialog(win).exec()


def visualize(win):
    v = ask(win, "Visualize", [("prop", "Colour by", "choice", "mass", VIS)])
    if v:
        rows = guarded(win, "Visualize", lambda: win.doc.visualize(v["prop"]))
        _after(win, "Colours saved as the Visualization display state")
        if rows:
            show_result(win, f"Components by {v['prop']}", rows)


# ---------------------------------------------------------------- patterns, copies
def driven_pattern(win, kind):
    objs = _objs(win)
    fields = [("seeds", "Components to pattern", "objects", [_cur(win)]),
              ("source", "Driving component", "object", objs[0] if objs else "")]
    if kind == "holes":
        fields += [("diameter", "Hole diameter (0 = any)", "float", 0.0), ("tol", "Tolerance", "float", 0.2)]
    elif kind == "sketch":
        fields += [("sketch", "Sketch (its points / circle centres)", "text", "")]
    else:
        fields += [("path", "Path sketch", "text", ""), ("count", "Count (0 = fill, chain)", "int",
                                                          0 if kind == "chain" else 3),
                   ("spacing", "Spacing / pitch (0 = spread)", "float", 0.0), ("align", "Align to the curve", "bool",
                                                                               True)]
        if kind == "chain":
            fields.append(("alternate", "Alternate links (turned 90°)", "bool", False))
    v = ask(win, f"{kind.title()} pattern", fields, objs)
    if v:
        seeds = v.pop("seeds")
        p = guarded(win, "Pattern", lambda: win.doc.add_component_pattern(kind, seeds, **v))
        if p:
            _after(win, f"{p['name']}: {len(p['instances'])} instances")


def mirror(win):
    v = ask(win, "Mirror components", [("seeds", "Components", "objects", [_cur(win)]),
                                       ("plane", "Plane", "choice", "YZ", ["YZ", "XZ", "XY"]),
                                       ("opposite_hand", "Opposite-hand version (mirrored geometry)", "bool", True)],
            _objs(win))
    if v:
        seeds = v.pop("seeds")
        p = guarded(win, "Mirror", lambda: win.doc.add_component_pattern("mirror", seeds, **v))
        if p:
            _after(win, f"{p['name']}")


def copy_with_mates(win):
    v = ask(win, "Copy with mates", [("objects", "Components", "objects", [_cur(win)]),
                                     ("offset", "Offset (mm)", "vec", (0, 0, 0)),
                                     ("with_mates", "Copy the mates", "bool", True)], _objs(win))
    if v:
        made = guarded(win, "Copy", lambda: win.doc.copy_components(v["objects"], v["offset"], v["with_mates"]))
        if made:
            _after(win, "Copied: " + ", ".join(made))


def replace(win):
    v = ask(win, "Replace component", [("object", "Component", "object", _cur(win)),
                                       ("path", "With part file", "file", "")], _objs(win))
    if v and v["path"]:
        r = guarded(win, "Replace", lambda: win.doc.replace_component(v["object"], v["path"]))
        if r:
            show_result(win, "Replaced — mates", r["mates"])
            _after(win)


def smart_fasteners(win):
    v = ask(win, "Smart fasteners", [("objects", "Components with the holes (none = all)", "objects", []),
                                     ("kind", "Fastener", "choice", "socket head cap screw",
                                      ["socket head cap screw", "hex bolt", "flat head screw"]),
                                     ("nut", "Nut", "bool", True), ("washer", "Washer", "bool", False)], _objs(win))
    if v:
        r = guarded(win, "Smart fasteners", lambda: win.doc.smart_fasteners(v["objects"] or None, v["kind"], v["nut"],
                                                                            v["washer"]))
        if r is not None:
            show_result(win, "Fasteners", r)
            _after(win)


def assembly_cut(win):
    v = ask(win, "Assembly cut", [("shape", "Shape", "choice", "hole", ["hole", "box"]),
                                  ("point", "Start point (mm)", "vec", (0, 0, 0)),
                                  ("direction", "Direction", "vec", (0, 0, -1)),
                                  ("diameter", "Diameter (hole)", "float", 10.0),
                                  ("w", "Width (box)", "float", 10.0), ("h", "Height (box)", "float", 10.0),
                                  ("depth", "Depth (0 = through all)", "float", 0.0),
                                  ("objects", "Only these components (none = all touched)", "objects", [])],
            _objs(win))
    if v:
        r = guarded(win, "Assembly cut", lambda: win.doc.assembly_cut(v["shape"], v["objects"] or None, v["point"],
                                                                      v["direction"], v["diameter"], v["depth"],
                                                                      (v["w"], v["h"])))
        if r:
            _after(win, "Cut " + ", ".join(r))


# ---------------------------------------------------------------- motion and checks
def move(win):
    v = ask(win, "Move component", [("object", "Component", "object", _cur(win)),
                                    ("delta", "Move by (mm)", "vec", (0, 0, 0)),
                                    ("axis", "Rotate about axis", "vec", (0, 0, 1)),
                                    ("angle", "Angle (°)", "float", 0.0),
                                    ("collision", "On contact", "choice", "stop", ["stop", "ignore"])], _objs(win))
    if v:
        r = guarded(win, "Move", lambda: win.doc.move_component(v["object"], v["delta"], v["axis"] if v["angle"]
                                                                else None, v["angle"], None, v["collision"]))
        if r:
            _after(win, (f"Stopped at {r['moved'] * 100:.0f}% — touching {r['hit']}" if r["hit"] else "Moved"))


def clearance(win):
    v = ask(win, "Clearance verification", [("objects", "Components (none = all)", "objects", []),
                                            ("minimum", "Minimum clearance (mm)", "float", 1.0)], _objs(win))
    if v:
        r = guarded(win, "Clearance", lambda: win.doc.clearance_check(v["objects"] or None, v["minimum"]))
        if r is not None:
            show_result(win, f"Closer than {v['minimum']:g} mm", r)


def hole_alignment(win):
    v = ask(win, "Hole alignment", [("tolerance", "Look for holes within (mm)", "float", 0.5)])
    if v:
        r = guarded(win, "Hole alignment", lambda: win.doc.hole_alignment(v["tolerance"]))
        if r is not None:
            show_result(win, "Hole alignment", r or [{"result": "All holes line up"}])


def matexpert(win):
    r = guarded(win, "MateXpert", win.doc.diagnose_mates)
    if r is not None:
        show_result(win, "MateXpert", r)


def mate_controller(win):
    d = win.doc
    names = list(d.mate_positions())
    items = ["Add a position from the mates now…"] + [f"Apply: {n}" for n in names] + \
        (["Animate through all", "Make configurations from the positions"] if len(names) > 1 else [])
    it, ok = QInputDialog.getItem(win, "Mate Controller", "Positions:", items, 0, False)
    if not ok:
        return
    if it.startswith("Add"):
        n, ok = QInputDialog.getText(win, "Mate Controller", "Position name:")
        if ok and n.strip():
            guarded(win, "Mate Controller", lambda: d.add_mate_position(n.strip()))
    elif it.startswith("Apply: "):
        guarded(win, "Mate Controller", lambda: d.apply_mate_position(it[7:]))
        _after(win)
    elif it.startswith("Animate"):
        frames = guarded(win, "Mate Controller", lambda: d.animate_positions(names, 20))
        if frames:
            from PySide6.QtCore import QTimer
            seq = iter(frames)

            def step():
                f = next(seq, None)
                if f is None:
                    return
                for o in d.objects:
                    if o.name in f:
                        o.pose = f[o.name]
                _after(win)
                QTimer.singleShot(40, step)
            step()
    else:
        made = d.positions_to_configurations()
        _after(win, "Configurations: " + ", ".join(made))


def mate_reference(win):
    v = ask(win, "Mate reference", [("object", "Component", "object", _cur(win)), ("name", "Reference name", "text", ""),
                                    ("kind", "Reference", "choice", "axis", ["axis", "top face", "bottom face"]),
                                    ("near", "Near (axis, mm, local)", "vec", (0, 0, 0))], _objs(win))
    if v and v["name"]:
        ref = {"axis_near": v["near"]} if v["kind"] == "axis" else {"face": v["kind"].split()[0]}
        if guarded(win, "Mate reference", lambda: win.doc.add_mate_reference(v["object"], v["name"], ref)):
            if QMessageBox.question(win, "Mate reference", "Auto-mate it to a matching reference now?") == \
                    QMessageBox.Yes:
                made = guarded(win, "Auto-mate", lambda: win.doc.auto_mate(v["object"]))
                _after(win, f"Mates: {', '.join(made or []) or 'none matched'}")


# ---------------------------------------------------------------- selection and housekeeping
def select(win):
    from ..core.asm31 import SELECT_PROPS
    v = ask(win, "Advanced component selection", [
        ("prop", "Property", "choice", "mass", list(SELECT_PROPS)),
        ("op", "Condition", "choice", ">", ["=", "!=", "<", ">", "<=", ">=", "contains", "startswith"]),
        ("value", "Value", "text", ""), ("save_as", "Save the search as (optional)", "text", ""),
        ("action", "Then", "choice", "select", ["select", "hide", "show", "isolate"])])
    if not v:
        return
    val = v["value"]
    try:
        val = float(val)
    except ValueError:
        val = {"true": True, "false": False}.get(val.lower(), val)
    hits = guarded(win, "Select", lambda: win.doc.select_components([{"prop": v["prop"], "op": v["op"], "value": val}],
                                                                    save_as=v["save_as"] or None))
    if hits is None:
        return
    if v["action"] in ("hide", "show"):
        for n in hits:
            win.doc.obj(n).visible = v["action"] == "show"
        _after(win)
    elif v["action"] == "isolate" and hasattr(win.view, "set_isolated"):
        win.view.set_isolated(set(hits))
    elif hasattr(win, "select_objects"):
        win.select_objects(hits)
    win.statusBar().showMessage(f"{len(hits)} component(s): {', '.join(hits[:12])}", 10000)


def large_mode(win):
    on = not win.doc.ext.get("simplified")
    if on:
        v = ask(win, "Large assembly mode", [("below", "Hide parts smaller than (mm)", "float", 25.0),
                                             ("hw", "Hide hardware / library parts", "bool", True)])
        if not v:
            return
        hidden = win.doc.simplify_large_assembly(True, v["below"], v["hw"])
        _after(win, f"Large assembly mode: {len(hidden)} hidden")
    else:
        shown = win.doc.simplify_large_assembly(False)
        _after(win, f"Large assembly mode off: {len(shown)} shown")


def envelope(win):
    n = _cur(win)
    o = win.doc.obj(n)
    win.doc.set_envelope(n, not o.envelope)
    _after(win, f"{n} is {'an envelope' if o.envelope else 'a normal component'}")


def references(win):
    show_result(win, "External references", win.doc.external_references() or [{"result": "No linked components"}])


def save_external(win):
    v = ask(win, "Save component to file", [("object", "Component", "object", _cur(win)),
                                            ("path", "File", "savefile", f"{_cur(win)}.daedalus"),
                                            ("link", "Link the component to the file", "bool", True)], _objs(win))
    if v and v["path"]:
        if guarded(win, "Save", lambda: win.doc.save_component_external(v["object"], v["path"], v["link"])):
            _after(win, f"Saved {v['path']}")


def reorder(win):
    v = ask(win, "Reorder components", [("objects", "Components", "objects", [_cur(win)]),
                                        ("index", "Move to position (0 = top)", "int", 0)], _objs(win))
    if v and v["objects"]:
        win.doc.reorder_objects(v["objects"], v["index"])
        _after(win)
