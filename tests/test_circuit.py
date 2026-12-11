import json
import math
import zipfile

import pytest

from daedalus.circuit import pcb as PCB
from daedalus.circuit.model import Circuit, get_circuit, parse_value, put_circuit
from daedalus.circuit.sim import SimError, simulate
from daedalus.core.document import Document


def link(c, *pairs):
    for a, b in pairs:
        c.connect(a, b)


def led_driver():
    c = Circuit("Driver")
    c.add_part("vdc", 0, 0, value="5V")
    c.add_part("resistor", 4, 4, value="10k")
    c.add_part("npn", 10, 0)
    c.add_part("led_green", 14, 6)
    c.add_part("resistor", 10, 8, value="220")
    c.add_part("gnd", 0, -6)
    link(c, ("V1.1", "R1.1"), ("R1.2", "Q1.B"), ("Q1.E", "#GND1.1"), ("V1.2", "#GND1.1"), ("V1.1", "R2.1"),
         ("R2.2", "D1.1"), ("D1.2", "Q1.C"))
    return c


def test_values():
    assert [parse_value(v) for v in ("4k7", "100n", "2.2uF", "1meg", "5V", "8Ω", "220")] == \
        pytest.approx([4700, 1e-7, 2.2e-6, 1e6, 5, 8, 220])


def test_nets_t_junction_labels_and_crossings():
    c = Circuit()
    c.add_part("resistor", 0, 0)                 # pins (-2,0) (2,0)
    c.add_part("resistor", 0, 6)                 # pins (-2,6) (2,6)
    c.add_part("resistor", 10, 0)
    c.add_wire([[2, 0], [6, 0]])
    c.add_wire([[4, -3], [4, 3]])                # crosses the first wire: no connection
    c.add_wire([[2, 6], [2, 0]])                 # ends on R1.2 → joins it
    c.add_label("SIG", 8, 0)
    c.add_label("SIG", 6, 0)
    nets = c.nets()
    n = c.pin_net()
    assert n[("R1", "2")] == n[("R2", "2")] == n[("R3", "1")] == "SIG"
    assert sum(1 for k in nets if k.startswith("N")) >= 3
    c.add_wire([[4, 0], [4, 5]])                 # a wire end on the first wire's span: T-junction
    assert c.pin_net()[("R1", "2")] == "SIG"


def test_connect_avoids_other_pins_and_erc():
    c = led_driver()
    assert c.erc() == []
    c.add_part("resistor", 30, 30)
    msgs = [e["message"] for e in c.erc()]
    assert any("R3 pin 1 is not connected" in m for m in msgs)
    assert len(c.bom()) == 6 and sum(r["qty"] for r in c.bom()) == 6


def test_operating_points():
    c = led_driver()
    r = simulate(c)
    assert r["op"]["i"]["Q1"] == pytest.approx(0.0129, rel=0.05)          # LED current through the collector
    assert r["op"]["v"][c.pin_net()[("Q1", "3")]] < 0.2                     # saturated
    # divider
    d = Circuit()
    d.add_part("vdc", 0, 0, value="10V")
    d.add_part("resistor", 4, 2, value="1k")
    d.add_part("resistor", 8, 2, value="3k")
    d.add_part("gnd", 0, -4)
    link(d, ("V1.1", "R1.1"), ("R1.2", "R2.1"), ("V1.2", "#GND1.1"), ("R2.2", "#GND1.1"))
    assert simulate(d)["op"]["v"][d.pin_net()[("R1", "2")]] == pytest.approx(7.5)


def test_opamp_regulator_mosfet():
    c = Circuit()
    c.add_part("vdc", 0, 0, value="1V")
    c.add_part("opamp", 8, 0)
    c.add_part("vdc", -10, 10, value="12V", ref="VP")
    c.add_part("vdc", -14, 10, value="12V", ref="VN")
    c.add_part("resistor", 14, -6, value="10k")
    c.add_part("resistor", 8, -10, rot=90, value="10k")
    c.add_part("gnd", 0, -14)
    link(c, ("V1.1", "U1.IN+"), ("V1.2", "#GND1.1"), ("VP.1", "U1.V+"), ("VP.2", "#GND1.1"), ("VN.1", "#GND1.1"),
         ("VN.2", "U1.V-"), ("U1.OUT", "R1.2"), ("R1.1", "U1.IN-"), ("R2.2", "U1.IN-"), ("R2.1", "#GND1.1"))
    assert simulate(c)["op"]["v"][c.pin_net()[("U1", "1")]] == pytest.approx(2.0, abs=1e-3)
    r = Circuit()
    r.add_part("battery", 0, 0, value="9V")
    r.add_part("reg_7805", 8, 4)
    r.add_part("resistor", 16, 0, rot=90, value="100")
    r.add_part("gnd", 0, -6)
    link(r, ("BT1.1", "U1.IN"), ("U1.GND", "#GND1.1"), ("BT1.2", "#GND1.1"), ("U1.OUT", "R1.2"), ("R1.1", "#GND1.1"))
    assert simulate(r)["op"]["v"][r.pin_net()[("U1", "3")]] == pytest.approx(5.0, abs=0.01)
    m = Circuit()
    m.add_part("vdc", 0, 0, value="12V")
    m.add_part("motor_dc", 8, 6)
    m.add_part("nmos", 10, 0)
    m.add_part("vdc", -6, 0, value="5V", ref="VG")
    m.add_part("gnd", 0, -6)
    link(m, ("V1.1", "M1.1"), ("M1.2", "Q1.D"), ("Q1.S", "#GND1.1"), ("V1.2", "#GND1.1"), ("VG.1", "Q1.G"),
         ("VG.2", "#GND1.1"))
    assert simulate(m)["op"]["i"]["M1"] == pytest.approx(6.0, rel=0.02)


def rc():
    c = Circuit()
    c.add_part("vpulse", 0, 0, value="PULSE(0 5 10m)")
    c.add_part("resistor", 4, 2, value="1k")
    c.add_part("capacitor", 8, 0, rot=90, value="1u")
    c.add_part("gnd", 0, -4)
    link(c, ("V1.1", "R1.1"), ("R1.2", "C1.2"), ("C1.1", "#GND1.1"), ("V1.2", "#GND1.1"))
    return c


def test_transient_and_ac():
    c = rc()
    r = simulate(c, "tran", tstop=5e-3, steps=500)
    n = c.pin_net()[("C1", "2")]
    assert r["v"][n][100] == pytest.approx(5 * (1 - math.exp(-1)), abs=0.03)
    c.parts[0].kind = "vsin"
    c.parts[0].value = "SIN(0 1 1k)"
    a = simulate(c, "ac", fstart=100, fstop=1e5, points=61)
    f3 = next(f for f, m in zip(a["f"], a["v"][n]) if m < 0.7071)
    assert f3 == pytest.approx(1 / (2 * math.pi * 1e3 * 1e-7) * 10, rel=0.15) or f3 == pytest.approx(159, rel=0.15)


def test_no_ground():
    c = Circuit()
    c.add_part("vdc", 0, 0)
    c.add_part("resistor", 4, 2)
    link(c, ("V1.1", "R1.1"), ("V1.2", "R1.2"))
    with pytest.raises(SimError, match="ground"):
        simulate(c)
    assert "ground" in c.erc()[-1]["message"]


def test_pcb_flow_and_gerbers(tmp_path):
    c = led_driver()
    PCB.auto_place(c)
    assert all(p.pcb for p in PCB.placed(c)) and c.board.w < 80
    assert len(PCB.ratsnest(c)) >= 5
    r = PCB.autoroute(c)
    assert not r["failed"] and not PCB.ratsnest(c)
    assert PCB.drc(c) == []
    z = tmp_path / "g.zip"
    PCB.export_gerbers(c, str(z))
    names = zipfile.ZipFile(z).namelist()
    assert {"Driver-F_Cu.gbr", "Driver-B_Cu.gbr", "Driver-Edge_Cuts.gbr", "Driver.drl"} <= set(names)
    drl = zipfile.ZipFile(z).read("Driver.drl").decode()
    assert drl.startswith("M48") and drl.rstrip().endswith("M30") and drl.count("X") == 11
    c.traces[0]["pts"] = [[0.1, 0.1], [c.board.w - 0.1, c.board.h - 0.1]]   # a track straight across everything
    assert any("Clearance" in e["message"] for e in PCB.drc(c))


def test_board_feature_roundtrip():
    from daedalus.circuit.feature import board_to_model
    d = Document()
    c = led_driver()
    PCB.auto_place(c)
    PCB.autoroute(c)
    put_circuit(d, c)
    f = board_to_model(d, "Driver")
    assert f.obj == "PCB Driver" and not d.result.errors
    body = d.result.bodies["PCB Driver"]
    bb = body.bounding_box()
    assert bb.size.X == pytest.approx(c.board.w, abs=0.1) and bb.size.Z > 5
    d2 = Document()
    d2._load_dict(d.to_dict())
    assert get_circuit(d2, "Driver").parts[0].pcb and not d2.result.errors


def test_ai_tool():
    from daedalus.ai.tools31 import NAMES, run31
    assert "circuit" in NAMES
    d = Document()
    R = lambda **a: json.loads(run31(d, "circuit", a))   # noqa: E731
    assert R(action="new", circuit="T")["ok"]
    R(action="add_part", kind="vdc", x=0, y=0, value="9V")
    R(action="add_part", kind="resistor", x=4, y=2, value="1k")
    R(action="add_part", kind="led_red", x=8, y=2)
    R(action="add_part", kind="gnd", x=0, y=-4)
    out = R(action="connect", pairs=[["V1.1", "R1.1"], ["R1.2", "D1.1"], ["D1.2", "#GND1.1"], ["V1.2", "#GND1.1"]])
    assert out["erc"] == []
    s = R(action="simulate")
    assert 6e-3 < s["op"]["i"]["D1"] < 8e-3
    assert R(action="autoroute")["unrouted"] == 0
    assert R(action="drc")["drc"] == []
    assert R(action="to_3d")["object"] == "PCB T"
    assert any(p["kind"] == "opamp" for p in R(action="library", search="op-amp") if isinstance(p, dict))


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_ui(qapp, tmp_path):
    from daedalus.ui.circuit_ui import CircuitPage, export_schematic
    d = Document()
    put_circuit(d, led_driver())
    pg = CircuitPage(lambda: d)
    pg.resize(1200, 800)
    pg.refresh()
    assert pg.c.name == "Driver" and pg.erc_list.item(0).text().startswith("✓")
    pg.sch.set_tool("place", "resistor")
    from PySide6.QtCore import QPointF
    pg.sch.ox, pg.sch.oy, pg.sch.scale = 600, 400, 20
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent, Qt
    ev = QMouseEvent(QEvent.MouseButtonPress, QPointF(600 + 20 * 20, 400 - 20 * 20), QPointF(0, 0),
                     Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    pg.sch.mousePressEvent(ev)
    assert len(pg.c.parts) == 7 and get_circuit(d, "Driver").parts[-1].kind == "resistor"
    pg.undo()
    assert len(pg.c.parts) == 6
    pg.tabs.setCurrentIndex(1)
    pg.sim.run()
    assert pg.sim.table.rowCount() > 5 and pg.sch.overlay
    pg.tabs.setCurrentIndex(2)
    pg.autoroute()
    pg.drc()
    assert pg.drc_list.item(0).text().startswith("✓")
    export_schematic(pg.sch, str(tmp_path / "s.svg"))
    svg = (tmp_path / "s.svg").read_text()
    assert svg.count("<path") + svg.count("<polyline") + svg.count("<line") > 20
    pg.grab()


def test_optimize_size():
    c = led_driver()
    c.board.w, c.board.h = 80, 60
    PCB.auto_place(c, fit_board=False)
    PCB.autoroute(c)
    r = PCB.optimize_size(c)
    w, h = r["after"]
    assert r["area_saved_pct"] > 40 and max(w, h) / min(w, h) <= 2.05
    assert PCB.drc(c) == [] and not PCB.ratsnest(c)


def uno_led(code, pin="D13"):
    c = Circuit("MCU")
    u = c.add_part("arduino_uno", 0, 0)
    u.params["code"] = code
    c.add_part("resistor", 12, -4, value="220")
    c.add_part("led_red", 18, -4)
    c.add_part("gnd", 24, -10)
    link(c, (f"A1.{pin}", "R1.1"), ("R1.2", "D1.1"), ("D1.2", "#GND1.1"))
    return c


def test_mcu_blink_and_serial():
    from daedalus.circuit.mcu import EXAMPLES
    c = uno_led(EXAMPLES["Blink"])
    assert c.erc() == []
    r = simulate(c, "tran", tstop=2.0, steps=400)
    v = r["v"][c.pin_net()[("A1", "D13")]]
    assert v[50] > 4.5 and v[150] < 0.1 and v[250] > 4.5 and v[350] < 0.1
    assert max(r["i"]["D1"]) == pytest.approx(0.013, rel=0.1)
    p = Circuit()
    u = p.add_part("arduino_uno", 0, 0)
    u.params["code"] = EXAMPLES["Analog read → Serial"]
    p.add_part("potentiometer", 14, 4, value="10k", pos=0.3)
    link(p, ("A1.5V", "RV1.3"), ("RV1.1", "A1.GND1"), ("RV1.W", "A1.A0"))
    r = simulate(p, "tran", tstop=0.25, steps=50)
    assert [line for _t, line in r["mcu"]["A1"]["serial"]][:2] == ["A0 = 1.50", "A0 = 1.50"]


def test_mcu_inputs_pwm_errors():
    from daedalus.circuit.mcu import EXAMPLES, translate
    c = uno_led(EXAMPLES["Button → LED"])
    c.add_part("switch", 12, 8, closed=True)
    link(c, ("A1.D2", "SW1.1"), ("SW1.2", "#GND1.1"))
    assert simulate(c, "tran", tstop=0.03, steps=30)["i"]["D1"][-1] > 0.01
    c.part("SW1").params["closed"] = False
    assert simulate(c, "tran", tstop=0.03, steps=30)["i"]["D1"][-1] < 1e-6
    f = uno_led(EXAMPLES["Fade (PWM)"], "D9")
    v = simulate(f, "tran", tstop=0.6, steps=120)["v"][f.pin_net()[("A1", "D9")]]
    assert 0.5 < max(v[:60]) and max(v) > 3.0
    bad = uno_led("void setup(){pinMode(13,OUTPUT);} void loop(){ while(1){} }")
    assert "endless loop" in simulate(bad, "tran", tstop=0.05, steps=5)["warnings"][-1]
    py = translate("int a[3] = {1,2,3};\nvoid setup(){ for (int i=0;i<3;i++) { a[i]++; } }\nvoid loop(){ delay(1); }")
    env = {}
    exec(py, env)
    env["setup"]()
    assert env["a"] == [2, 3, 4]


def test_mcu_tool_and_dialog(qapp):
    from daedalus.ai.tools31 import run31
    from daedalus.circuit.mcu import EXAMPLES
    d = Document()
    put_circuit(d, uno_led(""))
    R = lambda **a: json.loads(run31(d, "circuit", a))   # noqa: E731
    assert not R(action="program", ref="A1", code="void setup( {")["ok"]
    assert R(action="program", ref="A1", code=EXAMPLES["Blink"])["ok"]
    out = R(action="simulate", analysis="tran", tstop=1.2, steps=120)
    assert out["mcu"]["A1"]["pin_modes"]["D13"] == "OUTPUT"
    from daedalus.ui.circuit_ui import ProgramDialog
    dlg = ProgramDialog("void setup() {}\nvoid loop() { delay(5); }")
    assert dlg.check()
    dlg.ed.setPlainText("void loop( {")
    assert not dlg.check()


# ------------------------------------------------------------------ links to the 3D model and DIMS
def _outline_doc():
    d = Document()
    d.add("sketch", {"plane": "XY", "entities": [
        {"type": "rect", "x": 30, "y": 20, "w": 60, "h": 40},
        {"type": "circle", "x": 4, "y": 4, "r": 1.6, "mode": "subtract"},
        {"type": "circle", "x": 56, "y": 4, "r": 1.6, "mode": "subtract"},
        {"type": "circle", "x": 56, "y": 36, "r": 1.6, "mode": "subtract"},
        {"type": "circle", "x": 4, "y": 36, "r": 1.6, "mode": "subtract"},
        {"type": "circle", "x": 30, "y": 32, "r": 5, "mode": "subtract"}]})
    return d


def test_outline_from_sketch_and_board(tmp_path):
    from daedalus.circuit.link3d import apply_outline, outline_from_sketch
    from daedalus.circuit.board3d import board_solid
    d = _outline_doc()
    o = outline_from_sketch(d, "Sketch1")
    assert (o["w"], o["h"]) == (60, 40) and len(o["holes"]) == 4 and len(o["cutouts"]) == 1
    assert sorted(h[2] for h in o["holes"]) == [3.2] * 4
    c = led_driver()
    apply_outline(c, o, "Sketch1")
    PCB.auto_place(c)
    assert (c.board.w, c.board.h) == (60, 40)                    # the outline keeps its size
    PCB.autoroute(c)
    assert not PCB.ratsnest(c)
    assert not [e for e in PCB.drc(c) if "off the board" in e["message"] or "Unrouted" in e["message"]]
    edge = PCB.gerbers(c)["Driver-Edge_Cuts.gbr"]
    assert edge.count("D02*") == 2                               # outline + the cut-out
    vol = board_solid(c, "board", copper=False).volume
    assert vol == pytest.approx((60 * 40 - math.pi * 25) * 1.6, rel=0.05)
    with pytest.raises(ValueError, match="shape from"):
        PCB.optimize_size(c)


def test_sync_and_mount():
    from daedalus.circuit.feature import board_to_model
    from daedalus.circuit.link3d import corner_holes, mount_board, planar_faces, sync_boards
    d = Document()
    d.add("sketch", {"plane": "XY", "entities": [{"type": "rect", "x": 0, "y": 0, "w": 120, "h": 90}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 5})
    c = led_driver()
    PCB.auto_place(c)
    corner_holes(c)
    PCB.autoroute(c)
    put_circuit(d, c)
    f = board_to_model(d, c)
    assert sync_boards(d, c) == []
    c.part("R1").pcb["x"] += 1.27
    assert sync_boards(d, c) == [f.name]
    top = planar_faces(d, "Object1")
    face = next(r for r in top if r["normal"][2] > 0.99)
    r = mount_board(d, c, "Object1", face["index"], standoff=6.0)
    bb = d.result.bodies["PCB Driver"].bounding_box()
    from daedalus.core import assembly as A
    import numpy as np
    M = A.pose_matrix(d.obj("PCB Driver").pose)
    z0 = (M @ np.array([0, 0, 0, 1.0]))[2]
    assert z0 == pytest.approx(11.0, abs=1e-6) and bb.size.Z > 1.6
    assert r["standoffs"] == "Standoffs Driver" and d.result.bodies["Standoffs Driver"].volume > 4 * 40
    rows = d.bom()
    pcb_row = next(x for x in rows if x.get("pcb"))
    assert "PCB" in pcb_row["description"] and "components" in pcb_row["description"]


def test_dims_links():
    from daedalus.circuit import dims as D
    from daedalus.inventory.model import Inventory, new_part
    inv = Inventory()
    inv.parts.append(new_part(type="purchased", name="Resistor 10k", category="Electronics", currentStock=50,
                              unitCost=0.02))
    inv.parts.append(new_part(type="purchased", name="NPN transistor 2N3904", partNumber="2N3904",
                              category="Electronics", currentStock=1, unitCost=0.15))
    c = led_driver()
    r = D.auto_link(inv, c)
    assert len(r["linked"]) == 2 and len(r["missing"]) == 3
    s = D.stock_check(inv, c, 3)
    by = {x["refs"]: x for x in s["rows"]}
    assert by["R1"]["status"] == "ok" and by["Q1"]["short"] == 2 and s["buildable"] == 0
    assert s["total_cost"] == pytest.approx(3 * 0.02 + 3 * 0.15)
    assert len(D.create_missing(inv, c)) == 3 and len(inv.parts) == 5
    out = D.send_bom(inv, c, "Blinker", 10)
    assert out["added"] == [] and len(out["linked"]) == 5
    assert D.stock_check(inv, c, 1)["rows"][0]["dims_id"]


def test_model_bom_sends_pcb_with_components():
    from daedalus.circuit.feature import board_to_model
    from daedalus.inventory.cad import send_bom
    from daedalus.inventory.model import Inventory
    d = Document()
    c = led_driver()
    PCB.auto_place(c)
    put_circuit(d, c)
    board_to_model(d, c)
    inv = Inventory()
    r = send_bom(inv, d, "Product", 2)
    pcb = next(p for p in inv.parts if p.get("isPcb"))
    assert len(pcb["components"]) == 5 and pcb["category"] == "PCB assembly"
    rows = inv.project_rows(r["projectId"])
    names = [row[0]["name"] for row in rows]
    assert any("2N3904" in n or "NPN" in n for n in names)
    assert get_circuit(d, "Driver").parts[1].params.get("dims_id")


def test_circuit_files_round_trip(tmp_path):
    from daedalus.circuit import files as CF
    from daedalus.circuit.model import circuits, new_circuit
    d = CF.CircuitDoc()
    c = new_circuit(d, "Blink")
    c.add_part("resistor", 0, 0, value="330")
    from daedalus.circuit.model import put_circuit
    put_circuit(d, c)
    assert d.dirty
    p = d.save(tmp_path / "board")                    # extension added
    assert p.suffix == ".dcircuit" and not d.dirty and d.title == "board"
    d2 = CF.CircuitDoc(p)
    assert [x.name for x in circuits(d2)] == ["Blink"] and len(circuits(d2)[0].parts) == 1
    got = CF.import_into(d2, p)                       # clash → renamed
    assert got == ["Blink (2)"] and len(circuits(d2)) == 2
    with pytest.raises(ValueError):
        CF.export_from(CF.CircuitDoc(), tmp_path / "none.dcircuit")
    (tmp_path / "bad.dcircuit").write_text('{"x": 1}')
    with pytest.raises(ValueError):
        CF.read(tmp_path / "bad.dcircuit")


def test_circuit_module_and_home(qapp, tmp_path):
    from daedalus import modules as MOD
    assert MOD.parse("pcb") == {"circuit"} and "circuit" in MOD.ALL and not MOD.needs_3d({"circuit"})
    assert "Electrical" in MOD.hidden_tabs({"3d"}) and "Electrical" not in MOD.hidden_tabs({"3d", "circuit"})
    from daedalus.ui.lite_window import LiteWindow
    w = LiteWindow({"circuit"})
    assert w.circuit_page is not None and w.circuit_page.lite and w.cdoc is not None
    labels = [b.text() for b in w.circuit_page.findChildren(__import__("PySide6.QtWidgets", fromlist=["x"]).QPushButton)]
    assert "Board → 3D model" not in labels and "Gerbers + drill…" in labels
    from daedalus.circuit.model import circuits
    assert [c.name for c in circuits(w.cdoc)] == ["Circuit1"]
    p = tmp_path / "a.dcircuit"
    w.cdoc.path = p
    assert w.save_circuits() and p.exists() and "a" in w.windowTitle()
    assert w.open_circuit(str(p)) and w.cdoc.path == p
    w.cdoc.dirty = False
    w.close()

    from daedalus.ui.main_window import MainWindow
    m = MainWindow()
    assert m.home.buttons["circuit"].isVisibleTo(m.home) and m.home.buttons["circuit_open"].isVisibleTo(m.home)
    m._home_action("circuit")
    assert m.stack.currentIndex() == m.CIRCUIT and [c.name for c in circuits(m.doc)] == ["Circuit1"]
    m.circuit_page.c.add_part("led_red", 0, 0)
    m.circuit_page._save()
    m._home_action("circuit")                          # the first one is used now → a second circuit
    assert [c.name for c in circuits(m.doc)] == ["Circuit1", "Circuit2"] and m.circuit_page.c.name == "Circuit2"
    assert m.open_circuit_file(str(p)) == ["Circuit1 (2)"]
    m.open_path(str(p))
    assert len(circuits(m.doc)) == 4
    m.doc.dirty = False
    m.close()
    m2 = MainWindow(modules={"3d"})
    assert not m2.home.buttons["circuit"].isVisibleTo(m2.home)
    m2.show_circuits()
    assert m2.stack.currentIndex() != m2.CIRCUIT
    m2.doc.dirty = False
    m2.close()


def test_icarus_circuit_copilot(qapp):
    import json
    from daedalus.ai.tools_circuit import CIRCUIT_SYSTEM, TOOL, CircuitToolExecutor
    from daedalus.ui.circuit_ui import CircuitPage
    doc = Document()
    page = CircuitPage(lambda: doc)
    page.refresh()
    ex = CircuitToolExecutor(page, lambda: doc)
    st = ex.model_state()
    assert st["open_circuit"] == "Circuit1" and st["parts"] == [] and "circuit" in CIRCUIT_SYSTEM
    out, err = ex.run("circuit", {"action": "add_part", "kind": "vdc", "x": 0, "y": 0, "value": "5V"})
    assert not err and len(page.c.parts) == 1 and len(page.undo_stack) == 1           # editor follows, undoable
    for kind, x, y, val in (("resistor", 8, 2, "220"), ("led_red", 16, 0, None), ("gnd", 0, -6, None)):
        ex.run("circuit", {"action": "add_part", "kind": kind, "x": x, "y": y, **({"value": val} if val else {})})
    refs = {p.kind: p.ref for p in page.c.parts}
    out, err = ex.run("circuit", {"action": "connect", "pairs": [[f"{refs['vdc']}.+", f"{refs['resistor']}.1"],
                                                                 [f"{refs['resistor']}.2", f"{refs['led_red']}.1"],
                                                                 [f"{refs['led_red']}.2", f"{refs['gnd']}.1"],
                                                                 [f"{refs['vdc']}.-", f"{refs['gnd']}.1"]]})
    assert not err, out
    n_undo = len(page.undo_stack)
    out, err = ex.run("circuit", {"action": "simulate", "analysis": "op"})          # read-only: no undo step
    r = json.loads(out)
    assert not err and r["ok"] and len(page.undo_stack) == n_undo and page.sch.overlay
    assert ex.run("circuit", {"action": "get"})[1] is False
    out, err = ex.run("circuit", {"action": "set_part", "ref": "NOPE", "value": "1k"})
    assert err
    wired = len(page.c.wires) + len(page.c.labels)
    page.undo()                                                                      # ↶ takes back the connect
    assert len(page.c.wires) + len(page.c.labels) < wired and len(page.c.parts) == 4
    out, err = ex.run("circuit", {"action": "new", "circuit": "Blinker"})
    assert not err and page.c.name == "Blinker" and ex.model_state()["circuits"] == ["Circuit1", "Blinker"]
    assert ex.run("other", {})[1] is True and TOOL["name"] == "circuit"
    page.toggle_icarus(True)                                                         # the panel in the editor
    assert page.icarus is not None and page.icarus.isVisibleTo(page) and page.icarus_btn.isChecked()
    assert page.icarus.custom_tools == [TOOL] and page.icarus.executor is not None
    page.toggle_icarus(False)
    assert not page.icarus.isVisibleTo(page)
