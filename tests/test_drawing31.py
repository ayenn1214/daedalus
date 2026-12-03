"""Drawings 3.1: hole / bend / general / design tables, symbols, clouds, notes, balloon stacks and magnetic lines,
crop / rotate / relative / alternate / shaded views, format painter, spell check, print to scale, PDF."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from daedalus.core import Document  # noqa: E402
from daedalus.core.features import FeatureError  # noqa: E402
from daedalus.drawing import render as R  # noqa: E402


def plate():
    d = Document()
    d.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 200, "h": 100}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 10})
    d.add("hole", {"face": "top", "diameter": 8, "positions": [[-80, -30], [80, -30], [80, 30], [-80, 30]]})
    d.add("hole", {"face": "top", "diameter": 12, "positions": [[0, 0]]})
    dr = d.new_drawing(views=["top", "front", "iso"])
    return d, dr


def prims(d, dr):
    return R.explode(R.flatten(d, dr, dr.sheets[0]), dr.options)


def test_hole_table_center_marks_centerlines_dowels():
    d, dr = plate()
    out = d.add_hole_table("top")
    assert out["holes"] == 5 and out["rows"][1][0] == "A1" and out["rows"][1][3] == "Ø12.00"
    assert {r[0] for r in out["rows"][1:]} == {"A1", "B1", "B2", "B3", "B4"}
    assert d.add_center_marks("top") == 5
    assert d.add_centerlines("top") >= 2
    assert d.add_dowel_symbols("top", 12) == 1
    p = prims(d, dr)
    assert any(q.get("layer") == "TABLE" and q["t"] == "text" and q["text"] == "HOLE TABLE" for q in p)
    assert any(q.get("layer") == "CENTER" for q in p)


def test_symbols_clouds_notes_tables(tmp_path):
    d, dr = plate()
    d.add_symbol("weld", p=[100, 100], at=[115, 112], type="fillet", size="6", all_around=True, field=True,
                 process="GMAW", both_sides=True, contour="convex")
    d.add_symbol("datum_target", p=[60, 60], label="A1", size="Ø6", kind="area", w=6, h=6)
    d.add_revision_cloud([[50, 50], [90, 80]], note="REV B")
    d.add_symbol("note", p=[30, 40], text="break sharp edges\nall over", border="hexagon",
                 leader=[[20, 20], [25, 30]], upper=True)
    t = d.add_table([["A", "B"], ["1", "2"]], title="TEST")
    with pytest.raises(FeatureError):
        d.add_symbol("weld", p=[0, 0], type="laser")
    p = prims(d, dr)
    texts = {q["text"] for q in p if q["t"] == "text"}
    assert {"GMAW", "A1", "Ø6", "REV B", "BREAK SHARP EDGES", "TEST"} <= texts
    assert sum(1 for q in p if q["t"] == "arc" and q.get("layer") == "REV") > 10
    x = d.table_to_excel(0, tmp_path / "t.xlsx")
    assert os.path.exists(x)


def test_bend_and_design_tables():
    d, dr = plate()
    d.add_configuration("Thick", activate=False)
    d.set_configuration("Thick", params={"Extrude1.depth": 20})
    tab = d.add_design_table()
    assert tab["cells"][0][0] == "Configuration" and len(tab["cells"]) == 3
    with pytest.raises(FeatureError):
        d.add_bend_table()


def test_balloons_stack_magnetic_layout():
    d, dr = plate()
    sh = dr.sheets[0]
    for i in range(3):
        d.add_drawing_item({"t": "balloon", "p": [50 + i * 20, 50], "at": [60 + i * 20, 70], "text": str(i + 1)})
    n = d.align_balloons([40, 120], [140, 120])
    assert n == 3 and all(it["at"][1] == 120 for it in sh.items if it["t"] == "balloon")
    st = d.stack_balloons(None, "up")
    assert st["stack"] == ["2", "3"] and sum(1 for it in sh.items if it["t"] == "balloon") == 1
    st["shape"], st["qty"] = "hexagon", "2X"
    p = prims(d, dr)
    assert any(q["t"] == "text" and q["text"] == "2X" for q in p)
    from daedalus.drawing.render import balloon_spots
    v = sh.views[0]
    pts = [[v["x"], v["y"]], [v["x"] + 5, v["y"] + 5]]
    for lay in ("square", "circle", "top", "left"):
        assert len(balloon_spots(v, pts, lay)) == 2


def test_crop_rotate_relative_alternate_shaded():
    d, dr = plate()
    top = next(v for v in dr.sheets[0].views if v["dir"] == "top")
    n0 = sum(1 for q in R.flatten(d, dr, dr.sheets[0]) if q.get("view") == top["id"])
    d.crop_view("top", [[-50, -60], [50, -60], [50, 60], [-50, 60]])
    n1 = sum(1 for q in R.flatten(d, dr, dr.sheets[0]) if q.get("view") == top["id"])
    assert n1 < n0
    d.crop_view("top", None)
    d.rotate_view("top", 90)
    bb = top["_bbox"]
    xs = [q["a"][0] for q in R.flatten(d, dr, dr.sheets[0]) if q.get("view") == top["id"] and q["t"] == "line"]
    assert max(xs) - min(xs) == pytest.approx((bb[3] - bb[1]) * top["scale"], rel=0.05)
    v = d.add_relative_view([1, 1, 0])
    assert v["dir"] == "custom" and v["_prims"]
    d2 = Document()
    d2.set_object("Object1", new_name="Base")
    d2.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 100, "h": 50}]})
    d2.add("extrude", {"sketch": "Sketch1", "depth": 10})
    d2.add_object("Arm", pose=[0, 0, 10, 0, 0, 0])
    d2.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 60, "h": 10}]}, obj="Arm")
    d2.add("extrude", {"sketch": d2.features[-1].name, "depth": 5}, obj="Arm")
    dr2 = d2.new_drawing(views=["front"])
    d2.add_alternate_position("front", {"Arm": [0, 0, 40, 0, 0, 0]})
    fv = dr2.sheets[0].views[0]
    assert fv["_alt"] and any(q.get("style") == "phantom" for q in R.flatten(d2, dr2, dr2.sheets[0]))
    img = d.add_shaded_view("iso", size=60)
    assert os.path.exists(img["path"])


def test_inspection_chamfer_arc_dims_and_painter_spell():
    d, dr = plate()
    d.add_drawing_item({"t": "dim", "kind": "h", "p1": [50, 50], "p2": [90, 50], "at": [70, 60],
                        "inspect": {"label": "1", "rate": "100%"}})
    d.add_drawing_item({"t": "dim", "kind": "chamfer", "p1": [10, 10], "p2": [12, 12], "at": [20, 20], "_unit": 1})
    d.add_drawing_item({"t": "dim", "kind": "arc", "c": [100, 100], "r": 10, "a0": 0, "a1": 90, "_unit": 1})
    p = prims(d, dr)
    texts = [q["text"] for q in p if q["t"] == "text"]
    assert any("X 45°" in t for t in texts) and any(t.startswith("⌒15.7") for t in texts) and "100%" in texts
    d.add_drawing_item({"t": "text", "p": [10, 10], "text": "Deburr all edgse", "h": 5, "layer": "NOTES"})
    d.add_drawing_item({"t": "text", "p": [10, 20], "text": "other", "h": 2})
    sh = dr.sheets[0]
    n = d.format_painter(len(sh.items) - 2, [len(sh.items) - 1])
    assert n == 1 and sh.items[-1]["h"] == 5
    bad = [w["word"] for w in d.spell_check()]
    assert "edgse" in bad and "Deburr" not in bad


def test_print_to_scale(tmp_path):
    d, dr = plate()
    p = d.export_drawing(tmp_path / "a.pdf", print_scale=1.0, paper="A4")
    assert os.path.getsize(p) > 1000
    p2 = d.export_drawing(tmp_path / "b.pdf", print_scale="fit", paper="Letter (A)")
    assert os.path.getsize(p2) > 1000
    from pypdf import PdfReader
    assert len(PdfReader(str(p)).pages) >= 2          # A3 sheet at 1:1 on A4 tiles
    assert len(PdfReader(str(p2)).pages) == 1


def test_drawing_tool_and_menu():
    import json
    from daedalus.ai.tools31 import run31
    d, dr = plate()
    out = json.loads(run31(d, "drawing_tools", {"action": "hole_table", "view": "top"}))
    assert out["holes"] == 5
    out = json.loads(run31(d, "drawing_tools", {"action": "symbol", "symbol": "weld", "props": {"p": [1, 1]}}))
    assert out["ok"]
    from PySide6.QtWidgets import QApplication, QMenu, QWidget
    QApplication.instance() or QApplication([])
    from daedalus.ui import drawing31_ui

    class Page(QWidget):
        doc = d

    m = QMenu()
    am, vm = drawing31_ui.extend(Page(), m)
    assert len(am.actions()) > 15 and len(vm.actions()) == 6
