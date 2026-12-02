"""Assemblies 3.1: display states, driven patterns, collision moves, clearance, mates, copies, references,
Mate Controller, selection, envelopes, fasteners, assembly cuts, visualization."""
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from daedalus.core import Document  # noqa: E402
from daedalus.core.features import FeatureError  # noqa: E402


def plate_with_holes():
    d = Document()
    d.set_object("Object1", new_name="Plate")
    d.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 200, "h": 100}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 10})
    d.add("hole", {"face": "top", "diameter": 6.6, "positions": [[-80, -30], [80, -30], [80, 30], [-80, 30]]})
    return d


def add_pin(d, name="Pin", pose=(-80, -30, 10, 0, 0, 0), r=3.0, h=20):
    d.add_object(name, "#d9822b", pose=list(pose))
    d.add("sketch", {"entities": [{"type": "circle", "x": 0, "y": 0, "r": r}]})
    sk = d.features[-1].name
    d.add("extrude", {"sketch": sk, "depth": h})
    return name


def block(d, name, pose, w=20):
    d.add_object(name, "#4e79a7", pose=list(pose))
    d.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": w, "h": w}]})
    d.add("extrude", {"sketch": d.features[-1].name, "depth": w})


def test_display_states_and_visualization():
    d = plate_with_holes()
    add_pin(d)
    d.add_display_state("Exploded look")
    d.set_display_state("Exploded look", {"Pin": {"visible": False, "transparency": 0.5}})
    assert not d.obj("Pin").visible and d.obj("Pin").transparency == 0.5
    d.activate_display_state("Default")
    assert d.obj("Pin").visible and d.obj("Pin").transparency == 0
    rows = d.visualize("mass")
    assert rows[0]["object"] == "Plate" and d.ext["active_display_state"] == "Visualization"
    assert d.obj("Plate").color != d.obj("Pin").color
    d.activate_display_state("Default")
    d2 = Document()
    d2._load_dict(d.to_dict())
    assert set(d2.display_states()) == {"Default", "Exploded look", "Visualization"}


def test_hole_and_sketch_driven_patterns():
    d = plate_with_holes()
    add_pin(d)
    holes = d.holes_on("Plate")
    assert len(holes) == 4 and holes[0]["dia"] == pytest.approx(6.6)
    p = d.add_component_pattern("holes", ["Pin"], source="Plate")
    assert len(p["instances"]) == 3
    centers = sorted(tuple(np.round(d.obj(n).pose[:2], 3)) for n in p["instances"])
    assert centers == [(-80, 30), (80, -30), (80, 30)]
    d.set_component_pattern(p["name"], skip=[0])
    assert len(d.comp_pattern(p["name"])["instances"]) == 2
    d.add("sketch", {"plane": "top", "geometry": {"points": {"p1": [-80, -30], "p2": [0, 0], "p3": [40, 10]},
                                                  "curves": [], "constraints": []}}, obj="Plate")
    sk = d.features[-1].name
    add_pin(d, "Pin2", pose=(-80, -30, 10, 0, 0, 0))
    q = d.add_component_pattern("sketch", ["Pin2"], source="Plate", sketch=sk)
    assert sorted(tuple(np.round(d.obj(n).pose[:2], 3)) for n in q["instances"]) == [(0, 0), (40, 10)]


def test_curve_and_chain_patterns():
    d = Document()
    d.set_object("Object1", new_name="Track")
    d.add("sketch", {"geometry": {"points": {"a": [0, 0], "b": [300, 0]},
                                  "curves": [{"id": "l1", "type": "line", "a": "a", "b": "b"}], "constraints": []}})
    add_pin(d, "Link", pose=(0, 0, 0, 0, 0, 0), r=4, h=5)
    p = d.add_component_pattern("curve", ["Link"], source="Track", path="Sketch1", count=4, spacing=100)
    xs = sorted(round(d.obj(n).pose[0], 3) for n in p["instances"])
    assert xs == [100, 200, 300]
    d2 = Document()
    d2.set_object("Object1", new_name="Loop")
    d2.add("sketch", {"geometry": {"points": {"a": [0, 0], "b": [200, 0], "c": [200, 100], "d": [0, 100]},
                                   "curves": [{"id": f"l{i}", "type": "line", "a": a, "b": b} for i, (a, b) in
                                              enumerate((("a", "b"), ("b", "c"), ("c", "d"), ("d", "a")))],
                                   "constraints": []}})
    add_pin(d2, "Link", pose=(0, 0, 0, 0, 0, 0), r=4, h=5)
    c = d2.add_component_pattern("chain", ["Link"], source="Loop", path="Sketch1", spacing=50, alternate=True)
    assert len(c["instances"]) == 600 // 50 - 1


def test_mirror_opposite_hand_or_not():
    d = plate_with_holes()
    block(d, "B", (50, 0, 10, 0, 0, 0))
    m = d.add_component_pattern("mirror", ["B"], plane="YZ", opposite_hand=False)
    inst = d.obj(m["instances"][0])
    assert not inst.mirrored and inst.pose[0] == pytest.approx(-50)
    d.set_component_pattern(m["name"], opposite_hand=True)
    assert d.obj(d.comp_pattern(m["name"])["instances"][0]).mirrored


def test_move_stops_at_collision_and_clearance():
    d = plate_with_holes()
    block(d, "A", (0, 0, 10, 0, 0, 0))
    block(d, "B", (60, 0, 10, 0, 0, 0))
    r = d.move_component("A", delta=(100, 0, 0))
    assert r["hit"] == "B" and 0.35 < r["moved"] < 0.45
    assert d.clearance("A", "B") == pytest.approx(0, abs=0.5)
    near = d.clearance_check(["A", "B"], minimum=1.0)
    assert near and near[0]["a"] in ("A", "B")
    r2 = d.move_component("A", delta=(0, 0, 50), collision="ignore")
    assert r2["moved"] == 1.0


def test_hole_alignment():
    d = plate_with_holes()
    d.add_object("Top", pose=[0.3, 0, 10, 0, 0, 0])
    d.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 200, "h": 100}]})
    d.add("extrude", {"sketch": d.features[-1].name, "depth": 10})
    d.add("hole", {"face": "top", "diameter": 6.6, "positions": [[-80, -30]]})
    bad = d.hole_alignment(tolerance=1.0)
    assert bad and bad[0]["issue"] == "misaligned" and bad[0]["offset"] == pytest.approx(0.3, abs=1e-3)


def test_new_mates_profile_center_coupler_universal():
    d = plate_with_holes()
    block(d, "A", (30, 40, 25, 0, 0, 0.3))
    d.add_mate("profile_center", {"obj": "Plate", "ref": {"face": "top"}}, {"obj": "A", "ref": {"face": "bottom"}})
    assert d.result.assembly.ok
    assert d.obj("A").pose[:3] == pytest.approx([0, 0, 10], abs=1e-3)
    d2 = plate_with_holes()
    add_pin(d2, "S1", (0, 0, 50, 0, 0, 0))
    add_pin(d2, "S2", (40, 0, 50, 0, 0, 0))
    m = d2.add_mate("linear_coupler", {"obj": "S1", "ref": {"axis": "any"}}, {"obj": "S2", "ref": {"axis": "any"}},
                    value=2.0)
    assert m.type == "linear_coupler"
    u = d2.add_mate("universal_joint", {"obj": "Plate", "ref": {"axis_near": [-80, -30, 5]}},
                    {"obj": "S1", "ref": {"axis": "any"}}, value=40)
    assert u.name in [x.name for x in d2.mates]


def test_diagnose_copy_and_reorder():
    d = plate_with_holes()
    add_pin(d)
    d.add_mate("concentric", {"obj": "Plate", "ref": {"axis_near": [-80, -30, 5]}}, {"obj": "Pin", "ref": {"axis": "any"}})
    assert d.diagnose_mates()["ok"]
    made = d.copy_components(["Pin"], offset=(0, 0, 0))
    assert made and d.obj(made[0]).instance_of == "Pin"
    assert sum(1 for m in d.mates if made[0] in m.objects()) == 1
    d.reorder_objects([made[0]], 0)
    assert d.objects[0].name == made[0]


def test_mate_controller_positions_and_configs():
    d = plate_with_holes()
    block(d, "A", (0, 0, 30, 0, 0, 0))
    d.add_mate("parallel", {"obj": "Plate", "ref": {"face": "top"}}, {"obj": "A", "ref": {"face": "bottom"}})
    m = d.add_mate("distance", {"obj": "Plate", "ref": {"face": "top"}}, {"obj": "A", "ref": {"face": "bottom"}},
                   value=5)
    d.add_mate_position("Low")
    d.add_mate_position("High", {m.name: 50})
    d.apply_mate_position("High")
    assert d.obj("A").pose[2] == pytest.approx(60, abs=1e-3)
    frames = d.animate_positions(["Low", "High"], steps=4)
    assert len(frames) == 5 and frames[0]["A"][2] == pytest.approx(15, abs=1e-3)
    d.positions_to_configurations()
    d.activate_configuration("Low")
    assert d.obj("A").pose[2] == pytest.approx(15, abs=1e-3)


def test_mate_references_auto_mate():
    d = plate_with_holes()
    add_pin(d, pose=(10, 10, 40, 0.2, 0, 0))
    d.add_mate_reference("Plate", "pin", {"axis_near": [-80, -30, 5]})
    d.add_mate_reference("Pin", "pin", {"axis": "any"})
    made = d.auto_mate("Pin")
    assert made and d.mate(made[0]).type == "concentric"


def test_select_envelopes_simplify_and_external_refs(tmp_path):
    d = plate_with_holes()
    add_pin(d)
    block(d, "Box", (0, 0, 10, 0, 0, 0), w=300)
    d.set_envelope("Box")
    assert "Box" not in {o for r in d.bom() for o in r["objects"]}
    assert set(d.envelope_select("Box", "crossing")) | set(d.envelope_select("Box", "inside")) >= {"Pin"}
    small = d.select_components([{"prop": "size", "op": "<", "value": 25}], save_as="small")
    assert small == ["Pin"] and d.run_search("small") == ["Pin"]
    assert d.simplify_large_assembly(below_mm=25) == ["Pin"] and not d.obj("Pin").visible
    d.simplify_large_assembly(False)
    assert d.obj("Pin").visible
    p = tmp_path / "pin.daedalus"
    d.save_component_external("Pin", p)
    refs = d.external_references()
    assert refs and refs[0]["object"] == "Pin" and refs[0]["exists"]
    d.lock_reference(refs[0]["feature"])
    assert d.external_references()[0]["locked"]
    d.break_reference(refs[0]["feature"])
    assert not d.external_references()


def test_assembly_cut_and_smart_fasteners():
    d = plate_with_holes()
    d.add_object("Top", pose=[0, 0, 10, 0, 0, 0])
    d.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 200, "h": 100}]})
    d.add("extrude", {"sketch": d.features[-1].name, "depth": 10})
    v0 = d.result.bodies["Plate"].volume + d.result.bodies["Top"].volume
    done = d.assembly_cut("hole", point=(-80, -30, 30), direction=(0, 0, -1), diameter=6.6)
    assert set(done) == {"Top", "Plate"} or set(done) == {"Top"}
    assert d.result.bodies["Plate"].volume + d.result.bodies["Top"].volume < v0
    out = d.smart_fasteners(["Plate", "Top"])
    ok = [r for r in out if not r.get("error")]
    assert ok and ok[0]["size"] == "M6" and ok[0]["length"] >= 20


def test_bad_pattern_args():
    d = plate_with_holes()
    add_pin(d)
    with pytest.raises(FeatureError):
        d.add_component_pattern("curve", ["Pin"], path="Sketch1")


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_assembly_menu_and_dialogs(qapp):
    from daedalus.ui.main_window import MainWindow
    from daedalus.ui import asm31_ui
    w = MainWindow()
    m = asm31_ui.build(w)
    texts = [a.text() for a in m.actions()]
    assert "Display states…" in texts and "MateXpert (diagnose mates)" in texts
    w.doc.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 20, "h": 20}]})
    w.doc.add("extrude", {"sketch": "Sketch1", "depth": 5})
    w.doc.add_display_state("A")
    dlg = asm31_ui.DisplayStatesDialog(w)
    assert dlg.states.count() == 2 and dlg.table.rowCount() == len(w.doc.objects)
    from daedalus.ui.forms import FormDialog
    f = FormDialog("t", [("a", "A", "float", 2.0), ("v", "V", "vec", (1, 2, 3)), ("o", "O", "objects", ["X"]),
                         ("c", "C", "choice", "b", ["a", "b"])], objects=["X", "Y"])
    assert f.values() == {"a": 2.0, "v": [1, 2, 3], "o": ["X"], "c": "b"}
    w.doc.dirty = False
    w.close()


def test_tools31_assembly():
    import json
    from daedalus.ai.tools31 import run31
    d = plate_with_holes()
    add_pin(d)
    out = json.loads(run31(d, "assembly_tools", {"action": "holes", "object": "Plate"}))
    assert len(out["holes"]) == 4
    out = json.loads(run31(d, "display_state", {"action": "add", "name": "S"}))
    assert out["active"] == "S"
    out = json.loads(run31(d, "assembly_tools", {"action": "visualize", "prop": "material"}))
    assert out["rows"]
