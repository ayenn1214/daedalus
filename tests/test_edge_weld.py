import json

import pytest

from daedalus.core import weldsym as WS
from daedalus.core.document import Document
from daedalus.core.weldments import weld_edge_info, weld_table, _segments


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def tee(d, separate=False):
    if not separate:
        d.add("sketch", {"plane": "XY", "entities": [{"type": "rect", "x": 0, "y": 0, "w": 200, "h": 100}]})
        d.add("extrude", {"sketch": "Sketch1", "depth": 10})
    d.add("sketch", {"plane": "XY", "offset": 10, "entities": [{"type": "rect", "x": 0, "y": 0, "w": 200, "h": 10}]})
    d.add("extrude", {"sketch": d.last_of("sketch"), "depth": 80})
    return d.result.bodies[d.active_object]


def test_inside_corner_fillet_solid():
    d = Document()
    b = tee(d)
    info = weld_edge_info(b, "at(0,5,10)|at(0,-5,10)")
    assert info["kinds"] == ["inside", "inside"] and info["thickness"] == 10 and info["min_fillet"] == 5
    f = d.add("edge_weld", {"edges": "at(0,5,10)|at(0,-5,10)", "size": 6, "process": "GMAW"})
    assert not d.result.errors
    assert d.result.bodies[d.active_object].volume - b.volume == pytest.approx(6 * 6 / 2 * 400, rel=1e-3)
    rows = weld_table(d)
    assert len(rows) == 2 and rows[0]["symbol"]["process"] == "GMAW"
    assert d.result.cutlists[f.name][0]["length"] == 400
    d.edit(f.name, {"length": 50, "pitch": 100})
    assert d.result.cutlists[f.name][0]["length"] == 300           # 0, 100 and the end weld, x2 edges
    assert "50-100" in f.summary()


def test_outside_edge_both_sides_and_cosmetic_groove():
    d = Document()
    b = tee(d, separate=True)
    assert weld_edge_info(b, "at(0,5,10)")["kinds"] == ["outside"]
    d.add("edge_weld", {"edges": "at(0,5,10)", "size": 6, "side": "both"})
    nb = d.result.bodies[d.active_object]
    bb = nb.bounding_box()
    assert bb.min.Y == pytest.approx(-11) and bb.max.Y == pytest.approx(11) and bb.min.Z == pytest.approx(10)
    v = nb.volume
    d.add("edge_weld", {"edges": "at(0,-5,90)", "type": "flare_v", "size": 8})
    assert not d.result.errors and d.result.bodies[d.active_object].volume == pytest.approx(v)


def test_round_all_around_and_side_rules():
    d = Document()
    d.add("sketch", {"plane": "XY", "entities": [{"type": "rect", "x": 0, "y": 0, "w": 200, "h": 200}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 10})
    d.add("sketch", {"plane": "XY", "offset": 10, "entities": [{"type": "circle", "x": 0, "y": 0, "r": 30}]})
    d.add("extrude", {"sketch": "Sketch2", "depth": 60})
    v0 = d.result.bodies[d.active_object].volume
    f = d.add("edge_weld", {"edges": "at(30,0,10)", "size": 5, "all_around": True})
    assert not d.result.errors and d.result.bodies[d.active_object].volume > v0 + 2000
    d.edit(f.name, {"type": "stud", "side": "other"})
    assert "isn't used" in d.result.errors[f.name]


def test_segments_aws_ends():
    assert _segments(200, 0, 0) == [(0.0, 200)]
    assert _segments(200, 40, 100) == [(0, 40), (100, 140), (160, 200)]          # weld at each end
    IN = 25.4
    r = _segments(144 * IN, IN, 20 * IN)                                        # 12 ft, 1-20
    assert len(r) == 9 and r[-1] == pytest.approx((143 * IN, 144 * IN)) and r[-2][0] == pytest.approx(140 * IN)
    assert len(_segments(141 * IN, IN, 20 * IN)) == 8                            # last one already at the end
    st = _segments(144 * IN, IN, 20 * IN, 10 * IN, ends=False)                  # staggered other side
    assert st[0][0] == pytest.approx(10 * IN) and len(st) == 7


def test_twelve_foot_intermittent_in_inches():
    from daedalus.core import units as U
    from daedalus.core.weldments import weld_estimate
    IN = 25.4
    d = Document()
    d.set_units(name="IPS", length_format="fractional", units={"mass": "kg"})
    try:
        d.add("sketch", {"plane": "XY", "entities": [{"type": "rect", "x": 0, "y": 0, "w": 144 * IN, "h": 4 * IN}]})
        d.add("extrude", {"sketch": "Sketch1", "depth": 0.5 * IN})
        d.add("sketch", {"plane": "XY", "offset": 0.5 * IN,
                         "entities": [{"type": "rect", "x": 0, "y": 0, "w": 144 * IN, "h": 0.5 * IN}]})
        d.add("extrude", {"sketch": "Sketch2", "depth": 4 * IN})
        b = d.result.bodies[d.active_object]
        spec = {"size": 0.25 * IN, "length": IN, "pitch": 20 * IN}
        f = d.add("edge_weld", {"edges": f"at(0,{0.25 * IN},{0.5 * IN})", **spec})
        assert not d.result.errors
        assert d.result.bodies[d.active_object].volume - b.volume == pytest.approx((0.25 * IN) ** 2 / 2 * 9 * IN,
                                                                                  rel=0.02)
        assert d.result.cutlists[f.name][0]["length"] == pytest.approx(9 * IN, abs=0.1)
        assert "1/4" in f.summary() and "1-20" in f.summary()
        assert WS.min_fillet(12.7) == pytest.approx(3 / 16 * IN) and WS.nice(5) == pytest.approx(3 / 16 * IN)
        assert WS.num(38.1) == "1-1/2"
        est = weld_estimate(dict(spec, side="both", stagger=True), [144 * IN])
        assert est["segments"] == 16 and U.fmt(est["kg"], "mass").endswith("kg")
    finally:
        U.set_active({"name": U.DEFAULT})


@pytest.mark.parametrize("kind", list(WS.WELD_TYPES))
def test_symbol_every_type(kind):
    for side in WS.WELD_TYPES[kind][2]:
        spec = dict(WS.default_spec(), type=kind, side=side, size=6, length=50, pitch=150, angle=60, root=2,
                    count=4, contour="convex", finish="G", all_around=True, field=True, melt_thru=True,
                    backing="backing", process="GMAW", spec="WPS-1")
        prims = WS.symbol(spec, (0, 0), (12, 10))
        assert any(p["t"] == "text" and p["s"] == "GMAW WPS-1" for p in prims)
        assert WS.to_drawing(prims)[0]["layer"] == "WELD"


def test_drawing_symbol_and_annotation():
    from daedalus.drawing.annot31 import explode_weld
    out = explode_weld({"p": [100, 100], "at": [115, 112], "type": "groove", "size": "6", "both_sides": True,
                        "contour": "flat"})
    assert out and all(p["layer"] == "WELD" for p in out)
    assert WS.call_out(dict(WS.default_spec(), type="fillet", size=6, side="both", length=50, pitch=150,
                            stagger=True)) == "Fillet 6, both sides, 50-150 staggered"


def test_ai_tool():
    from daedalus.ai.tools31 import run31
    d = Document()
    tee(d)
    info = json.loads(run31(d, "weldment", {"action": "edge_info", "edges": "at(0,5,10)"}))
    assert info["min_fillet"] == 5
    r = json.loads(run31(d, "weldment", {"action": "weld_edges", "edges": "at(0,5,10)",
                                          "props": {"size": 5, "field": True}}))
    assert r["ok"] and r["welds"][0]["symbol"]["field"]


def test_dialog(qapp):
    from daedalus.ui.weld_ui import WeldDialog, PRESETS
    dlg = WeldDialog(None, edges="at(0,5,10)", info_fn=lambda e, f: {"edges": 1, "length": 200, "kinds": ["inside"],
                                                                     "thickness": 10, "min_fillet": 5})
    dlg.preset.setCurrentIndex([n for n, _ in PRESETS].index("Single-V groove 60°, CJP"))
    v = dlg.values()
    assert v["type"] == "v" and v["angle"] == 60 and v["edges"] == "at(0,5,10)"
    dlg.type.setCurrentIndex(dlg.type.findData("stud"))
    assert dlg.spec()["side"] == "arrow"
    dlg.type.setCurrentIndex(dlg.type.findData("fillet"))
    dlg.w["size"].setValue(3)
    assert "minimum" in dlg.warn.text()
    dlg._suggest()
    assert dlg.w["size"].value() == 5
    dlg.preview.grab()


def _plate():
    d = Document()
    d.add("sketch", {"plane": "XY", "entities": [{"type": "rect", "x": -50, "y": 0, "w": 100, "h": 200}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 12})
    return d, d.result.bodies[d.active_object]


def test_groove_prep_and_bead():
    import math
    d, b = _plate()
    f = d.add("edge_weld", {"edges": "at(0,0,12)", "type": "v", "size": 12, "angle": 60, "root": 2, "show": "prep"})
    nb = d.result.bodies[d.active_object]
    assert not d.result.errors and nb.volume - b.volume == pytest.approx(-0.5 * 144 * math.tan(math.radians(30)) * 200,
                                                                         rel=0.03)
    d.edit(f.name, {"show": "welded", "contour": "flush"})
    nb = d.result.bodies[d.active_object]
    assert nb.bounding_box().max.Z == pytest.approx(12) and nb.bounding_box().max.X == pytest.approx(2 + 12 * math.tan(
        math.radians(30)), abs=0.05)
    d.edit(f.name, {"contour": "none"})
    assert d.result.bodies[d.active_object].bounding_box().max.Z > 13.5           # crown
    d.edit(f.name, {"type": "square", "melt_thru": True})
    assert d.result.bodies[d.active_object].bounding_box().min.Z < -0.5           # root reinforcement
    d.edit(f.name, {"type": "bevel", "side": "both", "size": 6, "melt_thru": False, "show": "prep"})
    assert not d.result.errors and d.result.bodies[d.active_object].volume < b.volume - 2 * 0.5 * 36 * 200 * 0.5


def test_fillet_contour_and_groove_on_inside_corner():
    d = Document()
    b = tee(d)
    f = d.add("edge_weld", {"edges": "at(0,5,10)", "size": 6, "contour": "convex"})
    v_convex = d.result.bodies[d.active_object].volume - b.volume
    d.edit(f.name, {"contour": "concave"})
    v_concave = d.result.bodies[d.active_object].volume - b.volume
    assert v_convex > 18 * 200 > v_concave
    d.edit(f.name, {"type": "v"})
    assert "outside edge" in d.result.errors[f.name]
