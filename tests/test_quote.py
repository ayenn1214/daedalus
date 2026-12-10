import pytest
from build123d import Box, Cylinder, Pos

from daedalus.core.document import Document
from daedalus.manufacturing import gcode_sim as G
from daedalus.manufacturing import quote as Q


def _mat():
    return Document().material_of(None)


def test_sheet_geometry_and_quote():
    plate = Box(200, 100, 3) - Pos(80, 30, 0) * Cylinder(5, 10) - Pos(-80, 30, 0) * Cylinder(5, 10)
    g = Q.part_geometry(plate)
    assert g["sheet"] and g["thickness"] == pytest.approx(3) and g["pierces"] == 3
    assert g["cut_length"] == pytest.approx(600 + 2 * 3.14159265 * 10, rel=1e-6)
    a, b = Q.calc_sheet(g, _mat(), qty=1), Q.calc_sheet(g, _mat(), qty=100)
    assert b["unit"] < a["unit"] and b["setup_min"] == a["setup_min"]   # setup spread over the batch


def test_cnc_quote_and_cam_time():
    blk = Box(60, 40, 20) - Cylinder(10, 30)
    g = Q.part_geometry(blk)
    assert not g["sheet"] and len(g["holes"]) == 1
    q = Q.calc_cnc(g, _mat())
    assert q["time_source"] == "rate model" and q["total"] > q["subtotal"] > 0
    q2 = Q.calc_cnc(g, _mat(), cycle_min=3.0)
    assert q2["time_source"] == "CAM cycle time" and q2["rough_min"] == 3.0
    units = [u for _n, u in Q.qty_breaks(g, _mat())]
    assert units == sorted(units, reverse=True)


def test_shop_schedule(tmp_path):
    s = Q.Shop(tmp_path / "shop.json")
    m = s.add_machine("Haas", "cnc", 85, 8)
    b1 = s.book(m["id"], "A", 10, "2026-01-05")
    b2 = s.book(m["id"], "B", 4, "2026-01-05")
    used = s.allocation(m)
    assert used["2026-01-05"] == 8 and used["2026-01-06"] == 6
    assert s.finish_date(b1) == "2026-01-06" and s.finish_date(b2) == "2026-01-06"
    assert s.next_free(m, 1, "2026-01-05") == "2026-01-06"
    s2 = Q.Shop(tmp_path / "shop.json")
    assert len(s2.bookings) == 2
    s2.remove_machine(m["id"])
    assert not s2.bookings


def test_gcode_sim_arcs_and_cycles():
    p = G.parse("G21 G90\nG0 Z5\nG1 Z-1 F100\nG2 X10 Y0 I5 J0\nG98 G81 X20 Y0 Z-5 R1 F50\nX30\nG80\n"
                "G20\nG0 X1\n")
    st = G.stats(p)
    assert st["feed_mm"] > 6 + 3.14 * 5 - 0.1
    xs = [b[0] for _k, _a, b, _f, _n in p["segments"]]
    assert 30 in xs and pytest.approx(25.4) in xs                      # inch move converted to mm


def test_siemens_post(tmp_path):
    from daedalus.manufacturing import cam
    d = Document()
    d.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 40, "h": 30}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 10})
    d.add("hole", {"face": "top", "positions": [[0, 0]], "diameter": 6, "depth": 5})
    d.cam_setup(post="siemens")
    for t in ("facing", "drill"):
        d.cam_add_op(t)
    d.export_gcode(tmp_path / "p.mpf")
    g = (tmp_path / "p.mpf").read_text()
    assert g.startswith(";") and "G71" in g and "G83" not in g and "M30" in g
    assert not any(line.startswith("(") for line in g.splitlines())
    assert "siemens" in cam.POSTS
    q = Q.quote_object(d, qty=2)
    assert q["process"] == "cnc" and q["qty"] == 2


def _drilled(post, **edit):
    d = Document()
    d.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 60, "h": 40}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 30})
    d.add("hole", {"face": "top", "positions": [[-10, 0], [10, 0]], "diameter": 6, "depth": 25})
    d.cam_setup(post=post)
    d.cam_add_op("drill")
    if edit:
        d.cam_edit_op(0, **edit)
    from daedalus.manufacturing import cam
    d.cam_plan()
    return cam.gcode(d.last_cam, post), d


@pytest.mark.parametrize("cyc,expect", [("G81", "G81"), ("G82", "G82"), ("G83", "G83"), ("G73", "G73"),
                                         ("G85", "G85"), ("G86", "G86"), ("G89", "G89"), ("G76", "G76")])
def test_canned_cycles_fanuc(cyc, expect):
    g, d = _drilled("fanuc", cycle=cyc, dwell=0.5, retract="r")
    line = next(l for l in g.splitlines() if f" {expect} " in l)
    assert "G99" in line and " R" in line and " Z" in line
    if cyc in ("G82", "G89"):
        assert " P500" in line                                  # Fanuc dwell in ms
    if cyc in ("G83", "G73"):
        assert " Q" in line
    assert "G80" in g
    t = d.last_cam["time_s"]
    assert t > 0


def test_auto_cycle_and_other_posts():
    g, d = _drilled("fanuc")
    assert " G83 " in g                                         # 25 deep with Ø6 → peck
    g, _ = _drilled("haas", cycle="G82", dwell=0.5)
    assert " P0.5" in g
    g, _ = _drilled("linuxcnc", cycle="G76")
    code = "\n".join(l for l in g.splitlines() if not l.startswith("("))
    assert " G86 " in code and " G76 " not in code
    g, _ = _drilled("grbl", cycle="G83")
    assert "G83" not in g and g.count("G1 Z") > 4
    g, _ = _drilled("siemens", cycle="G83")
    assert "MCALL CYCLE83(" in g and g.count("MCALL") == 2
    sim = G.parse(g)
    assert sim["segments"] and not sim["warnings"]
    with pytest.raises(Exception):
        _drilled("fanuc", cycle="G99")


def test_simulator_reads_cycles():
    for post in ("fanuc", "haas", "linuxcnc"):
        for cyc in ("G81", "G83", "G73", "G85", "G89"):
            g, d = _drilled(post, cycle=cyc, dwell=0.2)
            p = G.parse(g)
            zs = [b[2] for _k, _a, b, _f, _n in p["segments"]]
            assert min(zs) < -20, (post, cyc)                  # reaches the hole bottom


def test_auto_cam_two_setups(tmp_path):
    from daedalus.manufacturing import autocam as A
    d = Document()
    d.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 80, "h": 50}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 20})
    d.add("sketch", {"plane": "top", "entities": [{"type": "rect", "x": 0, "y": 0, "w": 30, "h": 20}]})
    d.add("extrude", {"sketch": "Sketch2", "depth": 6, "operation": "cut"})
    d.add("hole", {"face": "top", "positions": [[-30, 15], [30, 15]], "diameter": 6.6, "depth": 25})
    d.add("hole", {"face": "bottom", "positions": [[25, 0]], "diameter": 10, "depth": 8})
    n = d.active_object
    rec = A.recommend(d.placed_bodies()[n])
    assert rec["best"]["orient"] == "+Z" and rec["second"]["orient"] == "-Z"
    a = rec["best"]
    assert len(a["holes"]) == 2 and len(a["hidden_holes"]) == 1 and a["floors"]
    r = A.build(d, n, {"orient": "+Z", "drills": "6.6, 10", "endmills": "12, 6"})
    types = [o["type"] for o in r["ops"]]
    assert types[0] == "facing" and "pocket" in types and "profile" in types
    assert any("other side" in w for w in r["warnings"])
    drill = [o for o in r["summary"]["operations"] if "6.6" in o["tool"]]
    assert drill and drill[0]["holes"] == 2
    p = tmp_path / "s1.nc"
    d.export_gcode(p)
    sim = G.parse(p.read_text())
    assert sim["segments"]
    r2 = A.build(d, n, {"orient": "-Z", "second": True, "drills": "6.6, 10", "endmills": "12, 6",
                        "profile": False})
    holes2 = sum(o["holes"] for o in r2["summary"]["operations"] if "drill" in o["tool"] and "spot" not in o["tool"])
    assert holes2 == 1                                           # only the hole from the other side


def _raw_inv():
    from daedalus.inventory import model as M
    from daedalus.inventory import raw as RAW
    inv = M.Inventory()
    inv.userName = "Ankur"
    RAW.set_enabled(inv, True)
    inv.parts = [
        M.new_part(id="pl", type="material", name="6061 PLATE 1/2", unit="lb", currentStock=40, unitCost=4.5,
                   reorderPoint=20, raw={"form": "plate", "material": "Aluminum 6061-T6", "thickness": 25.4}),
        M.new_part(id="sh", type="material", name="6061 SHEET 3MM", unit="sheet", currentStock=1, unitCost=180,
                   raw={"form": "sheet", "grade": "6061-T6", "thickness": 3.0, "width": 1219.2, "length": 2438.4}),
        M.new_part(id="bar", type="material", name="6061 FLAT 2x1", unit="ft", currentStock=10, unitCost=12,
                   raw={"form": "flat bar", "material": "Aluminum 6061-T6", "width": 50.8, "thickness": 25.4}),
        M.new_part(id="thin", type="material", name="6061 PLATE 1/4", unit="lb", currentStock=99,
                   raw={"form": "plate", "material": "Aluminum 6061-T6", "thickness": 6.35}),
        M.new_part(id="st", type="material", name="A36 PLATE", unit="lb", currentStock=500,
                   raw={"form": "plate", "material": "Steel ASTM A36", "thickness": 25.4}),
        M.new_part(id="fa", type="fastener", name="BOLT")]
    return inv


def test_raw_material_needs():
    from daedalus.core import materials as MAT
    from daedalus.inventory import raw as RAW
    from daedalus.inventory import mrp as R
    inv = _raw_inv()
    al = MAT.get("Aluminum 6061-T6")
    assert RAW.enabled(inv) and [p["id"] for p in RAW.items(inv)] == ["pl", "sh", "bar", "thin", "st"]
    assert R.is_material(inv.part("pl")) and RAW.matches(inv.part("sh"), "Aluminum 6061-T6")
    assert not RAW.matches(inv.part("st"), "Aluminum 6061-T6")
    blk = Box(100, 40, 20)
    q = Q.calc_cnc(Q.part_geometry(blk), al, qty=10)
    q["object"] = "Block"
    rows = {r["id"]: r for r in RAW.needs(inv, q, al)}
    assert set(rows) == {"pl", "sh", "bar", "thin"}                                # steel isn't offered
    pl = rows["pl"]                                                               # 22 mm stock from 1" plate
    each = (104 + 3) * (44 + 3) * 25.4                                            # mm³ incl. plate kerf
    assert pl["fits"] and pl["need"] == pytest.approx(each * 10 / 1e3 * al.density / 1e3 / 0.45359237, rel=1e-3)
    assert pl["left"] == pytest.approx(40 - pl["need"]) and pl["cost"] == pytest.approx(pl["need"] * 4.5, abs=0.01)
    assert not rows["thin"]["fits"] and "needs 22.0 mm" in rows["thin"]["why"]
    assert rows["bar"]["fits"] and rows["bar"]["need"] == pytest.approx((104 + 3) * 10 / 304.8, abs=1e-3)
    assert not rows["sh"]["fits"]                                                 # 3 mm sheet: too thin
    q100 = Q.calc_cnc(Q.part_geometry(blk), al, qty=100)
    q100["object"] = "Block"
    big = {r["id"]: r for r in RAW.needs(inv, q100, al)}
    assert big["pl"]["short"] > 0 and big["pl"]["left"] < 0
    # sheet / laser: sheets counted by fit on the 4×8
    plate = Box(200, 100, 3)
    qs = Q.calc_sheet(Q.part_geometry(plate), al, qty=150)
    rs = {r["id"]: r for r in RAW.needs(inv, qs, al)}
    sh = rs["sh"]
    per = max(int(1219.2 // 200.4) * int(2438.4 // 100.4), int(1219.2 // 100.4) * int(2438.4 // 200.4))
    assert sh["fits"] and sh["per"] == per and sh["need"] == -(-150 // per) and sh["short"] == sh["need"] - 1
    assert not rs["pl"]["fits"] and "the part is 3.00 mm" in rs["pl"]["why"]
    # re-price from stock, use it
    rq = RAW.with_stock_cost(q, pl["cost"], 20)
    assert rq["material_cost"] == pl["cost"] and rq["total"] == pytest.approx((rq["machine_cost"] + pl["cost"]) * 1.2)
    tx = RAW.use(inv, "pl", pl["need"], "Quote: Block ×10")
    assert inv.part("pl")["currentStock"] == pytest.approx(40 - pl["need"], abs=1e-3)
    assert inv.transactions[-1]["id"] == tx and inv.transactions[-1]["mode"] == "usage"
    RAW.set_enabled(inv, False)
    assert not RAW.enabled(inv)


def test_raw_material_quote_card(tmp_path, monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox
    QApplication.instance() or QApplication([])
    from daedalus.ui.quote_ui import QuotePage
    doc = Document()
    doc.set_material("Aluminum 6061-T6") if hasattr(doc, "set_material") else setattr(doc, "material",
                                                                                         "Aluminum 6061-T6")
    from daedalus.ai.tools import ToolExecutor
    ex = ToolExecutor(doc)
    ex.run("add_sketch", {"plane": "XY", "entities": [{"type": "rect", "x": 0, "y": 0, "w": 100, "h": 40}]})
    ex.run("add_extrude", {"sketch": doc.features[-1].name, "depth": 20})
    inv = _raw_inv()
    commits = []

    class Pg:
        def __init__(self):
            self.inv = inv

        def commit(self, msg):
            commits.append(msg)
    page = QuotePage(lambda: doc, Q.Shop(tmp_path / "shop.json"))
    page.inventory = lambda: Pg()
    page.refresh()
    page.set_process("cnc")
    page.qty.setValue(10)
    assert page.raw_card.isVisibleTo(page) and page.raw_tab.rowCount() == 4
    r = page.raw_choice()
    assert r["id"] == "pl" and "needs" in page.raw_lab.text() and page.raw_use.isEnabled()
    assert page.last["raw"]["id"] == "pl"
    before = page.last["material_cost"]
    page.raw_price.setChecked(True)
    assert page.last["material_source"] == "DIMS stock" and page.last["material_cost"] == r["cost"] != before
    assert "DIMS stock" in Q.text(page.last) and "Raw material" in Q.text(page.last)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    page.use_raw()
    assert commits and "Used" in commits[0] and inv.part("pl")["currentStock"] == pytest.approx(40 - r["need"], abs=1e-3)
    page.log_history()
    assert page.shop.history[-1]["raw"].endswith("6061 PLATE 1/2")
    from daedalus.inventory import raw as RAW
    RAW.set_enabled(inv, False)                                                   # off → card hidden
    page.recalc()
    assert not page.raw_card.isVisibleTo(page)
