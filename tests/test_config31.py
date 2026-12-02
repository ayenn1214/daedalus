"""Configurations and fundamentals 3.1."""
import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from daedalus.core import Document  # noqa: E402
from daedalus.core.features import FeatureError  # noqa: E402


def box(w=40, h=20, d=10):
    doc = Document()
    doc.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": w, "h": h}]})
    doc.add("extrude", {"sketch": "Sketch1", "depth": d})
    doc.add("fillet", {"edges": "all", "radius": 1}) if False else None
    return doc


def vol(d):
    return d.result.body.volume


def test_derived_configurations_inherit():
    d = box()
    d.add_configuration("Long", activate=False)
    d.set_configuration("Long", params={"Extrude1.depth": 30})
    d.add_derived_configuration("Long", "Long-Wide")
    assert vol(d) == pytest.approx(40 * 20 * 30)
    d.set_configuration("Long-Wide", params={"Sketch1.entities": [{"type": "rect", "x": 0, "y": 0, "w": 80, "h": 20}]})
    assert vol(d) == pytest.approx(80 * 20 * 30)
    d.set_configuration("Long", params={"Extrude1.depth": 50})
    d.activate_configuration("Long-Wide")
    assert vol(d) == pytest.approx(80 * 20 * 50)
    assert d.derived_tree()["Long"] == ["Long-Wide"]
    cols, rows = d.config_table()
    assert "$PARENT" in cols and next(r for r in rows if r["Configuration"] == "Long-Wide")["$PARENT"] == "Long"


def test_design_table_extras_and_publisher():
    d = box()
    d.add_object("Lid", "#888888")
    d.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 10, "h": 10}]}, obj="Lid")
    d.add("extrude", {"sketch": d.features[-1].name, "depth": 2}, obj="Lid")
    d.import_config_table([{"Family": "A", "Extrude1.depth": 15, "$PARTNUMBER": "M10-0001", "$COLOR@Lid": 255,
                            "$PRP@Finish": "Anodize", "$COMMENT": "ignored", "Bogus": 1},
                           {"Family": "", "Extrude1.depth": 99}])
    assert "A" in d.config_names() and len(d.config_names()) == 2
    d.activate_configuration("A")
    assert d.config_part_number("A") == "M10-0001" and d.obj("Lid").color == "#ff0000"
    assert d.properties()["Finish"] == "Anodize"
    assert any("Bogus" in p for p in d.ext["design_table_problems"])
    d.activate_configuration("Default")
    assert d.obj("Lid").color == "#888888"
    d.set_publisher([{"label": "Thickness", "target": "Extrude1.depth", "kind": "number", "min": 5, "max": 50}])
    assert d.publish_configure({"Thickness": 15}) == "A"
    n = d.publish_configure({"Thickness": 22})
    assert vol(d) == pytest.approx(40 * 20 * 22 + 10 * 10 * 2) and n in d.config_names()
    with pytest.raises(FeatureError):
        d.publish_configure({"Thickness": 99})


def test_order_rebuild_purge_save_copy(tmp_path):
    d = box()
    for n in ("b2", "a10", "a2"):
        d.add_configuration(n, activate=False)
    d.set_config_order("numeric")
    assert d.config_order()[:3] == ["a2", "a10", "b2"] or d.config_order()[0] == "a2"
    rows = d.rebuild_all_configurations(previews=str(tmp_path / "prev"), size=64)
    assert len(rows) == 4 and all(r.get("preview") for r in rows)
    assert d.purge_configuration_data()["purged_configurations"] == 4
    p = d.save_copy(tmp_path / "copy.daedalus", ["a2"])
    data = json.loads(open(p).read())
    assert [c["name"] for c in data["configurations"]] == ["a2"]


def test_defeature_and_speedpak():
    d = box()
    d.add("hole", {"face": "top", "diameter": 3, "positions": [[0, 0]]})
    d.add("chamfer", {"edges": "top", "distance": 1}) if "chamfer" in __import__("daedalus.core.features", fromlist=["x"]).FEATURE_TYPES else None
    off = d.defeature(hole_below=5, remove=("chamfer", "fillet"))
    assert "Hole1" in off
    d.activate_configuration("Defeatured")
    assert vol(d) == pytest.approx(40 * 20 * 10)
    a = Document()
    a.set_object("Object1", new_name="Shell")
    a.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 200, "h": 200},
                                  {"type": "rect", "x": 0, "y": 0, "w": 180, "h": 180, "mode": "subtract"}]})
    a.add("extrude", {"sketch": "Sketch1", "depth": 100})
    a.add_object("Core", pose=[0, 0, 40, 0, 0, 0])
    a.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 20, "h": 20}]})
    a.add("extrude", {"sketch": a.features[-1].name, "depth": 20})
    assert a.speedpak() == ["Core"]


def test_mass_properties_ex_and_override():
    d = box(40, 20, 10)
    mp = d.mass_properties_ex()
    m = mp["mass_kg"]
    Ixx = m * (20 ** 2 + 10 ** 2) / 12
    assert mp["inertia_at_com_kg_mm2"][0][0] == pytest.approx(Ixx, rel=1e-4)
    cs = d.mass_properties_ex({"origin": [0, 0, 0]})
    assert cs["inertia_at_cs_kg_mm2"][0][0] == pytest.approx(Ixx + m * 5 ** 2, rel=1e-4)
    d.set_config_options("Default", mass_override={"mass_kg": 2.0, "center_of_mass": [1, 2, 3]})
    ov = d.mass_properties_ex()
    assert ov["mass_kg"] == 2.0 and ov["center_of_mass"] == [1, 2, 3] and ov["overridden"]


def test_properties_form_sensors_templates_naming(tmp_path, monkeypatch):
    monkeypatch.setenv("DAEDALUS_TEMPLATES", str(tmp_path / "tpl"))
    d = box()
    d.set_properties({"Description": "Bracket", "PartNumber": "M10-0200"})
    assert d.properties()["Description"] == "Bracket" and d.config_part_number() == "M10-0200"
    d.set_property_form([{"name": "Finish", "kind": "list", "choices": ["Paint"]}])
    assert d.property_form()[0]["name"] == "Finish"
    d.add_sensor("heavy", "mass", ">", 0.001)
    d.add_sensor("depth", "dimension", "<", 5, target="Extrude1.depth")
    res = {r["name"]: r for r in d.check_sensors()}
    assert res["heavy"]["alert"] and not res["depth"]["alert"]
    d.set_naming("{prefix}-{n:04d}", "M10", 7)
    assert d.next_file_name() == "M10-0007" and d.next_file_name() == "M10-0008"
    assert d.subtype() == "Part"
    d.save_template("Shop")
    assert Document.list_templates() == ["Shop"]
    t = Document.from_template("Shop")
    assert t.ext["props"]["Description"] == "Bracket" and not t.features


def test_search_where_used_pack_and_go(tmp_path):
    part = box()
    part.set_properties({"Description": "Spacer"})
    pp = tmp_path / "src" / "spacer.daedalus"
    pp.parent.mkdir()
    part.save(pp)
    asm = Document()
    asm.insert_part_file(pp, link=True)
    ap = tmp_path / "src" / "asm.daedalus"
    asm.save(ap)
    hits = Document.search_files(tmp_path, "spacer")
    assert {h["name"] for h in hits} >= {"spacer"}
    assert Document.search_files(tmp_path, Description="Spacer")[0]["name"] == "spacer"
    wu = Document.where_used(tmp_path, pp)
    assert wu and wu[0]["file"].endswith("asm.daedalus")
    out = asm.pack_and_go(tmp_path / "out", prefix="X-", zip_name="kit")
    assert {os.path.basename(f) for f in out["files"]} == {"X-asm.daedalus", "X-spacer.daedalus"}
    data = json.loads((tmp_path / "out" / "X-asm.daedalus").read_text())
    assert any(str(f["params"].get("link", "")).endswith("X-spacer.daedalus") for f in data["features"])
    assert os.path.exists(out["zip"])


def test_bom_types_with_subassemblies():
    a = Document()
    a.set_object("Object1", new_name="Base")
    a.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 50, "h": 50}]})
    a.add("extrude", {"sketch": "Sketch1", "depth": 5})
    for n in ("P1", "P2"):
        a.add_object(n, pose=[0, 0, 10, 0, 0, 0])
        a.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 5, "h": 5}]}, obj=n)
        a.add("extrude", {"sketch": a.features[-1].name, "depth": 5}, obj=n)
    a.make_subassembly("Sub", ["P1", "P2"])
    top = a.bom_structured("top")
    ind = a.bom_structured("indented")
    assert len(top) == 2 and len(ind) == 4 and ind[2]["level"] == 2
    a.set_subassembly_bom("Sub", "promote")
    assert len(a.bom_structured("top")) == 3


def test_configure_menu_and_design_table_dialog():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from daedalus.ui.main_window import MainWindow
    from daedalus.ui import cfg31_ui
    w = MainWindow()
    m = cfg31_ui.build(w)
    assert "Design table…" in [a.text() for a in m.actions()]
    w.doc.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 20, "h": 20}]})
    w.doc.add("extrude", {"sketch": "Sketch1", "depth": 5})
    w.doc.add_configuration("Thin", activate=False)
    w.doc.set_configuration("Thin", params={"Extrude1.depth": 2})
    dlg = cfg31_ui.DesignTableDialog(w)
    assert dlg.table.rowCount() == 2 and "Extrude1.depth" in dlg.cols
    dlg.table.item(1, dlg.cols.index("Extrude1.depth")).setText("3")
    dlg.apply()
    assert w.doc.config("Thin")["params"]["Extrude1.depth"] == 3
    w.doc.dirty = False
    w.close()
