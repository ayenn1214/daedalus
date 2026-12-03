"""Drawing page additions (3.1): tables, symbols, clouds, notes, balloons, view operations, format painter,
spell check, print to scale. Added to the drawing page's View menu as 'Annotate and tables' / 'More views'."""
from __future__ import annotations

from PySide6.QtWidgets import QFileDialog, QInputDialog

from .forms import ask, guarded, show_result


def _sel_view(page):
    if page.canvas.sel and page.canvas.sel[0] == "view":
        return page.canvas.sel[1]
    sh = page.current_sheet()
    return sh.views[0]["id"] if sh and sh.views else None


def _names(page):
    dr, sh = page.current_drawing(), page.current_sheet()
    return (dr.name if dr else None), (sh.name if sh else None)


def _done(page, msg=""):
    page.refresh(regen=True)
    if msg:
        page.status.emit(msg)


def _run(page, title, fn, msg=""):
    r = guarded(page, title, fn)
    if r is not None:
        _done(page, msg if isinstance(msg, str) else msg(r))
    return r


def extend(page, m):
    d = page.doc
    am = m.addMenu("Annotate and tables")
    am.addAction("Hole table (selected view)…", lambda: hole_table(page))
    am.addAction("Centre marks on every hole (selected view)", lambda: _run(
        page, "Centre marks", lambda: d.add_center_marks(_sel_view(page), *_names(page)), lambda n: f"{n} centre marks"))
    am.addAction("Centrelines through hole rows (selected view)", lambda: _run(
        page, "Centrelines", lambda: d.add_centerlines(_sel_view(page), *_names(page)), lambda n: f"{n} centrelines"))
    am.addAction("Dowel pin symbols…", lambda: dowels(page))
    am.addAction("Bend table", lambda: _run(page, "Bend table", lambda: d.add_bend_table(None, None, *_names(page))))
    am.addAction("Design table", lambda: _run(page, "Design table", lambda: d.add_design_table(None, *_names(page))))
    am.addAction("General table…", lambda: general_table(page))
    am.addAction("Table to Excel…", lambda: table_excel(page))
    am.addSeparator()
    am.addAction("Weld symbol…", lambda: weld(page))
    am.addAction("Datum target…", lambda: datum_target(page))
    am.addAction("Revision cloud…", lambda: cloud(page))
    am.addAction("Note with border / leader…", lambda: note(page))
    am.addSeparator()
    am.addAction("Stack all balloons", lambda: _run(page, "Stack", lambda: d.stack_balloons(None, "right",
                                                                                         *_names(page))))
    am.addAction("Magnetic line for balloons…", lambda: magnetic(page))
    am.addAction("Balloon layout (selected view)…", lambda: layout(page))
    am.addSeparator()
    am.addAction("Format painter…", lambda: painter(page))
    am.addAction("Spell check", lambda: spell(page))
    am.addAction("Print to scale (PDF)…", lambda: print_scale(page))
    vm = m.addMenu("More views")
    vm.addAction("Crop the selected view…", lambda: crop(page))
    vm.addAction("Remove crop", lambda: _run(page, "Crop", lambda: d.crop_view(_sel_view(page), None, *_names(page))))
    vm.addAction("Rotate the selected view…", lambda: rotate(page))
    vm.addAction("Relative view (look along a direction)…", lambda: relative(page))
    vm.addAction("Alternate position (selected view)…", lambda: alternate(page))
    vm.addAction("Shaded view…", lambda: shaded(page))
    return am, vm


def hole_table(page):
    v = ask(page, "Hole table", [("origin", "Origin", "choice", "lower_left",
                                  ["lower_left", "upper_left", "lower_right", "upper_right", "center"]),
                                 ("dec", "Decimals", "int", 2)])
    if v:
        _run(page, "Hole table", lambda: page.doc.add_hole_table(_sel_view(page), v["origin"], None, *_names(page),
                                                                 decimals=v["dec"]),
             lambda r: f"{r['holes']} holes tagged")


def dowels(page):
    v = ask(page, "Dowel pins", [("dia", "Hole diameter (mm)", "float", 6.0)])
    if v:
        _run(page, "Dowels", lambda: page.doc.add_dowel_symbols(_sel_view(page), v["dia"], 0.05, *_names(page)))


def general_table(page):
    text, ok = QInputDialog.getMultiLineText(page, "General table", "One row per line, cells separated by | "
                                                                     "(first row = header):", "ITEM | NOTE\n1 | ")
    if ok and text.strip():
        rows = [[c.strip() for c in ln.split("|")] for ln in text.splitlines() if ln.strip()]
        title, _ = QInputDialog.getText(page, "General table", "Title (optional):")
        _run(page, "Table", lambda: page.doc.add_table(rows, None, title, None, *_names(page)))


def table_excel(page):
    sh = page.current_sheet()
    n = sum(1 for it in sh.items if it.get("t") == "table") if sh else 0
    if not n:
        return page.status.emit("No tables on this sheet")
    i, ok = QInputDialog.getInt(page, "Table to Excel", f"Table number (1–{n}):", 1, 1, n)
    if ok:
        fn, _ = QFileDialog.getSaveFileName(page, "Save", "table.xlsx", "Excel (*.xlsx)")
        if fn:
            guarded(page, "Excel", lambda: page.doc.table_to_excel(i - 1, fn, *_names(page)))


def _pt(label, default):
    return (label, label, "vec", tuple(default) + (0,))


def weld(page):
    from ..drawing.annot31 import WELD_GLYPHS
    v = ask(page, "Weld symbol", [("p", "Arrow at (sheet mm, x y _)", "vec", (100, 100, 0)),
                                  ("at", "Reference line at", "vec", (115, 112, 0)),
                                  ("type", "Weld", "choice", "fillet", list(WELD_GLYPHS)),
                                  ("size", "Size", "text", "6"), ("length", "Length", "text", ""),
                                  ("pitch", "Pitch", "text", ""),
                                  ("side", "Side", "choice", "arrow", ["arrow", "other", "both"]),
                                  ("contour", "Contour", "choice", "", ["", "flat", "convex", "concave"]),
                                  ("all_around", "All around", "bool", False), ("field", "Field weld", "bool", False),
                                  ("process", "Process (tail)", "text", "")])
    if v:
        props = dict(p=v["p"][:2], at=v["at"][:2], type=v["type"], size=v["size"], length=v["length"],
                     pitch=v["pitch"], contour=v["contour"], all_around=v["all_around"], field=v["field"],
                     process=v["process"], other_side=v["side"] == "other", both_sides=v["side"] == "both")
        _run(page, "Weld symbol", lambda: page.doc.add_symbol("weld", *_names(page), **props))


def datum_target(page):
    v = ask(page, "Datum target", [("p", "Target (sheet mm)", "vec", (80, 80, 0)),
                                   ("at", "Symbol at", "vec", (95, 95, 0)), ("label", "Label", "text", "A1"),
                                   ("size", "Size", "text", ""),
                                   ("kind", "Target", "choice", "point", ["point", "line", "area"]),
                                   ("w", "Width (line / area)", "float", 8.0), ("h", "Height (area)", "float", 8.0)])
    if v:
        _run(page, "Datum target", lambda: page.doc.add_symbol(
            "datum_target", *_names(page), p=v["p"][:2], at=v["at"][:2], label=v["label"], size=v["size"],
            kind=v["kind"], w=v["w"], h=v["h"]))


def cloud(page):
    v = ask(page, "Revision cloud", [("shape", "Shape", "choice", "rect", ["rect", "ellipse"]),
                                     ("a", "Corner / centre (sheet mm)", "vec", (50, 50, 0)),
                                     ("b", "Opposite corner / radii", "vec", (100, 90, 0)),
                                     ("note", "Note", "text", ""), ("r", "Arc size", "float", 3.0)])
    if v:
        _run(page, "Cloud", lambda: page.doc.add_revision_cloud([v["a"][:2], v["b"][:2]], v["shape"], v["note"],
                                                                v["r"], *_names(page)))


def note(page):
    v = ask(page, "Note", [("text", "Text", "text", ""), ("p", "At (sheet mm)", "vec", (30, 40, 0)),
                           ("border", "Border", "choice", "none",
                            ["none", "box", "circle", "triangle", "hexagon", "diamond", "flag"]),
                           ("leader", "Leader to (0 0 = none)", "vec", (0, 0, 0)),
                           ("jog", "Leader jog point (0 0 = none)", "vec", (0, 0, 0)),
                           ("upper", "Upper case", "bool", False), ("h", "Text height", "float", 3.5)])
    if v and v["text"]:
        leader = []
        if any(v["leader"][:2]):
            leader = [v["leader"][:2]] + ([v["jog"][:2]] if any(v["jog"][:2]) else [])
        _run(page, "Note", lambda: page.doc.add_symbol("note", *_names(page), p=v["p"][:2], text=v["text"].replace(
            "\\n", "\n"), border=v["border"], leader=leader, upper=v["upper"], h=v["h"]))


def magnetic(page):
    v = ask(page, "Magnetic line", [("a", "From (sheet mm)", "vec", (40, 250, 0)), ("b", "To", "vec", (200, 250, 0))])
    if v:
        _run(page, "Magnetic line", lambda: page.doc.align_balloons(v["a"][:2], v["b"][:2], None, *_names(page)),
             lambda n: f"{n} balloons on the line")


def layout(page):
    it, ok = QInputDialog.getItem(page, "Balloon layout", "Layout:", ["square", "circle", "top", "bottom", "left",
                                                                      "right", "auto"], 0, False)
    if ok:
        _run(page, "Balloon layout", lambda: page.doc.balloon_layout(_sel_view(page), it, *_names(page)) or True)


def painter(page):
    sh = page.current_sheet()
    if not sh or not sh.items:
        return page.status.emit("No annotations on this sheet")
    v = ask(page, "Format painter", [("src", "Copy the look of item #", "int", 0),
                                     ("to", "To items # (comma separated)", "text", "")])
    if v:
        tg = [int(x) for x in v["to"].replace(" ", "").split(",") if x.isdigit()]
        _run(page, "Format painter", lambda: page.doc.format_painter(v["src"], tg, *_names(page)),
             lambda n: f"Applied to {n} item(s)")


def spell(page):
    r = guarded(page, "Spell check", lambda: page.doc.spell_check(_names(page)[0]))
    if r is not None:
        show_result(page, "Spell check", r or [{"result": "No spelling problems found"}])


def print_scale(page):
    from ..drawing.model import SHEETS
    v = ask(page, "Print to scale", [("scale", "Scale (1 = 1:1, 0.5 = half; 0 = fit)", "float", 1.0),
                                     ("paper", "Paper", "choice", "A4", [k for k in SHEETS if SHEETS[k][0]]),
                                     ("landscape", "Landscape", "bool", True),
                                     ("path", "PDF file", "savefile", "print.pdf")])
    if v and v["path"]:
        sc = "fit" if v["scale"] <= 0 else v["scale"]
        r = guarded(page, "Print", lambda: page.doc.export_drawing(v["path"], _names(page)[0], None, print_scale=sc,
                                                                   paper=v["paper"], landscape=v["landscape"]))
        if r:
            page.status.emit(f"Saved {r}")


def crop(page):
    v = ask(page, "Crop view", [("a", "Lower-left (view mm)", "vec", (-50, -50, 0)),
                                ("b", "Upper-right (view mm)", "vec", (50, 50, 0)),
                                ("shape", "Shape", "choice", "rectangle", ["rectangle", "circle"])])
    if v:
        import math
        (x0, y0), (x1, y1) = v["a"][:2], v["b"][:2]
        if v["shape"] == "circle":
            cx, cy, r = (x0 + x1) / 2, (y0 + y1) / 2, max(abs(x1 - x0), abs(y1 - y0)) / 2
            reg = [[cx + r * math.cos(a * math.pi / 32), cy + r * math.sin(a * math.pi / 32)] for a in range(64)]
        else:
            reg = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        _run(page, "Crop", lambda: page.doc.crop_view(_sel_view(page), reg, *_names(page)))


def rotate(page):
    a, ok = QInputDialog.getDouble(page, "Rotate view", "Angle (°, counter-clockwise):", 90, -360, 360, 1)
    if ok:
        _run(page, "Rotate", lambda: page.doc.rotate_view(_sel_view(page), a, *_names(page)))


def relative(page):
    v = ask(page, "Relative view", [("front", "Look from (direction towards you)", "vec", (1, 1, 0)),
                                    ("top", "Up in the view", "vec", (0, 0, 1))])
    if v:
        _run(page, "Relative view", lambda: page.doc.add_relative_view(v["front"], v["top"], drawing=_names(page)[0],
                                                                       sheet=_names(page)[1]))


def alternate(page):
    d = page.doc
    pos = list(d.mate_positions()) if hasattr(d, "mate_positions") else []
    if pos:
        it, ok = QInputDialog.getItem(page, "Alternate position", "Mate Controller position:", pos, 0, False)
        if ok:
            _run(page, "Alternate position", lambda: d.add_alternate_position(_sel_view(page), it, *_names(page)))
        return
    v = ask(page, "Alternate position", [("obj", "Component", "object", d.objects[-1].name),
                                         ("t", "Move by (mm)", "vec", (0, 0, 50)),
                                         ("r", "Turn (rotation vector, rad)", "vec", (0, 0, 0))],
            [o.name for o in d.objects])
    if v:
        o = d.obj(v["obj"])
        pose = [o.pose[i] + v["t"][i] for i in range(3)] + [o.pose[3 + i] + v["r"][i] for i in range(3)]
        _run(page, "Alternate position", lambda: d.add_alternate_position(_sel_view(page), {v["obj"]: pose},
                                                                          *_names(page)))


def shaded(page):
    v = ask(page, "Shaded view", [("dir", "Direction", "choice", "iso", ["iso", "dimetric", "trimetric", "front", "top",
                                                                       "right"]),
                                  ("size", "Size (mm)", "float", 80.0)])
    if v:
        _run(page, "Shaded view", lambda: page.doc.add_shaded_view(v["dir"], None, v["size"], *_names(page)))
