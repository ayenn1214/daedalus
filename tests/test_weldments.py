"""Weldments: pierce points, corner overrides, trims, end caps, custom profiles, beads, cut list, drawings."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from daedalus.core import Document  # noqa: E402
from daedalus.core import weldments as W  # noqa: E402

TUBE = {"path": "3DSketch1", "profile": "square_tube", "width": 25.4, "thickness": 1.65}


def tee_frame():
    pts = {"a": [0, 0, 0], "b": [600, 0, 0], "c": [600, 400, 0], "d": [0, 400, 0], "m1": [300, 0, 0],
           "m2": [300, 400, 0], "e": [300, 0, 300]}
    cur = [("a", "m1"), ("m1", "b"), ("b", "c"), ("c", "m2"), ("m2", "d"), ("d", "a"), ("m1", "e")]
    return {"points": pts, "curves": [{"id": f"l{i}", "type": "line", "a": a, "b": b} for i, (a, b) in enumerate(cur)],
            "constraints": []}


def doc_with(**opts):
    d = Document()
    d.add("sketch3d", {"geometry": tee_frame()})
    d.add("frame", dict(TUBE, **opts))
    assert not d.result.errors, d.result.errors
    return d


def test_loop_through_a_tee_and_cut_list():
    d = doc_with()
    fr = d.result.frames["Frame1"]
    assert len(fr["runs"]) == 2 and [j["kind"] for j in fr["joints"]].count("T") == 1
    rows = W.cut_list_items(d)
    assert sum(r["qty"] for r in rows) == 5
    assert any(r["angle1"] == 45 and r["angle2"] == 45 for r in rows)


def test_simple_trim_gap_and_beads():
    d0 = doc_with()
    d = doc_with(trim="simple", weld_gap=1.0)
    assert d.result.body.volume < d0.result.body.volume
    post = next(r for r in W.cut_list_items(d) if r["long_point"] < 300)
    assert post["long_point"] == pytest.approx(300 - 12.7 - 1.0, abs=0.05)
    v = d.result.body.volume
    d.add("weld_bead", {"frame": "Frame1", "size": 4, "joints": "T", "process": "GMAW"})
    assert not d.result.errors and d.result.body.volume > v
    assert W.weld_table(d)[0]["length"] == pytest.approx(4 * 25.4, rel=0.01)
    assert any(r["item_type"] == "weld bead" for r in W.cut_list_items(d))


def test_coped_and_butt_corner_overrides():
    assert doc_with(trim="coped").result.body.volume < doc_with().result.body.volume
    d = doc_with(corners="butt", trim="simple")
    assert len(d.result.frames["Frame1"]["runs"]) == 5
    one = doc_with(corner_overrides=[{"point": [600, 400, 0], "type": "butt"}])
    assert len(one.result.frames["Frame1"]["runs"]) == 3       # loop opened at that corner, its last corner mitred
    rows = W.cut_list_items(one)
    assert sum(r["qty"] for r in rows) == 5
    assert sorted((r["angle1"], r["angle2"]) for r in rows).count((0.0, 45.0)) + \
        sorted((r["angle1"], r["angle2"]) for r in rows).count((45.0, 0.0)) == 2
    assert one.result.body.volume == pytest.approx(doc_with().result.body.volume, rel=0.01)


def test_pierce_mirror_and_end_caps():
    base = doc_with().result.body.bounding_box()
    tl = doc_with(pierce="top_left").result.body.bounding_box()
    assert (tl.min.X, tl.min.Y, tl.min.Z) != (base.min.X, base.min.Y, base.min.Z)
    v0 = doc_with().result.body.volume
    out = doc_with(end_caps=True, cap_thickness=3).result.body.volume
    inw = doc_with(end_caps=True, cap_thickness=3, cap_position="inward").result.body.volume
    internal = doc_with(end_caps=True, cap_thickness=3, cap_position="internal", cap_inset=2,
                        cap_corner="chamfer", cap_corner_size=1).result.body.volume
    assert out > inw > v0 - 1 and internal > v0
    assert doc_with(mirror_profile="vertical", pierce="left").result.body.volume > 0


def test_custom_profile_library(tmp_path, monkeypatch):
    monkeypatch.setenv("DAEDALUS_PROFILES", str(tmp_path))
    W.save_profile("tee40", [[0, 0], [40, 0], [40, 5], [22.5, 5], [22.5, 40], [17.5, 40], [17.5, 5], [0, 5]],
                   kg_per_m=2.6)
    assert W.list_profiles() == ["tee40"]
    d = doc_with(profile="custom", custom_profile="tee40")
    rows = W.cut_list_items(d)
    assert rows[0]["section"] == "tee40" and rows[0]["kg_per_m"] == 2.6
    s = Document()
    s.add("sketch", {"plane": "XY", "entities": [{"type": "rect", "x": 0, "y": 0, "w": 30, "h": 20}]})
    outer, holes = W.profile_from_sketch(s, "Sketch1")
    assert len(outer) == 4 and not holes


def test_cut_list_props_subweldments_and_configs():
    d = doc_with(sub_weldment="Base")
    rows = W.cut_list_items(d)
    W.set_item_props(d, rows[0]["key"], description="Long rail", part_number="M30-0101")
    W.propagate_prop(d, "material", "A500")
    rows2 = W.cut_list_items(d, sort="qty")
    assert any(r.get("description") == "Long rail" for r in rows2) and all(r["material"] == "A500" for r in rows2)
    assert all(r["sub_weldment"] == "Base" for r in rows2)
    W.set_item_props(d, rows[0]["key"], exclude=True)
    assert len(W.cut_list_items(d)) == len(rows) - 1
    d2 = Document()
    d2.load_dict(d.to_dict()) if hasattr(d2, "load_dict") else d2._load_dict(d.to_dict())
    assert d2.cutlist_props == d.cutlist_props
    d.add("hole", {"face": "top", "diameter": 6, "positions": [[150, 0]]})
    cfg = W.weldment_configurations(d)
    assert "Hole1" in cfg["As Welded"]


def test_drawing_cutlist_table_and_weld_symbols():
    from daedalus.drawing import render as R
    d = doc_with(trim="simple")
    d.add("weld_bead", {"frame": "Frame1", "size": 4, "joints": "T"})
    dr = d.new_drawing(views=["front", "iso"]) if "views" in d.new_drawing.__code__.co_varnames else None
    sh = dr.sheets[0]
    iso = next(v for v in sh.views if v.get("dir") == "iso")
    assert iso.get("cutlist") and iso.get("weld_symbols")
    prims = R.flatten(d, dr, sh)
    layers = {p.get("layer") for p in prims}
    assert {"CUTLIST", "WELDS", "WELD"} <= layers
    assert any(p.get("t") == "balloon" for p in prims)


def test_weldment_tool():
    from daedalus.ai.tools31 import run31
    import json
    d = doc_with()
    out = json.loads(run31(d, "weldment", {"action": "cut_list", "sort": "length"}))
    assert out["items"][0]["long_point"] >= out["items"][-1]["long_point"]


def test_gusset_shapes():
    d = doc_with()
    v = d.result.body.volume
    d.add("gusset", {"path": "3DSketch1", "leg": 60, "thickness": 5})
    tri = d.result.body.volume - v
    d2 = doc_with()
    d2.add("gusset", {"path": "3DSketch1", "leg": 60, "thickness": 5, "shape": "polygonal", "end_length": 10,
                      "corner_chamfer": 5, "side": "outer", "leg2": 40})
    assert not d2.result.errors and 0 < d2.result.body.volume - v != pytest.approx(tri)


def test_cut_list_dialog(qtbot=None):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from daedalus.ui.weldment_ui import CutListDialog
    d = doc_with()
    dlg = CutListDialog(d)
    assert dlg.table.rowCount() == len(W.cut_list_items(d))
    dlg.table.item(0, 2).setText("Rail")
    assert any(r.get("description") == "Rail" for r in W.cut_list_items(d))
    dlg.sort.setCurrentText("length")
    assert dlg.table.rowCount() > 0
