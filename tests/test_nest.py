import math
from itertools import combinations

import pytest
from build123d import Box, Cylinder, Pos

from daedalus.core.document import Document
from daedalus.manufacturing import nest as N


def _circle(cx, cy, r, n=48):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def _parts():
    L = [(0, 0), (300, 0), (300, 80), (80, 80), (80, 200), (0, 200)]
    return [N.Profile("L", L, [], 3, 12), N.Profile("Disc", _circle(60, 60, 60), [_circle(60, 60, 20, 24)], 3, 20),
            N.Profile("Plate", [(0, 0), (500, 0), (500, 250), (0, 250)], [], 3, 3)]


def test_nest_places_everything_clear_and_inside():
    sh = N.Sheet("48x96", 1219.2, 2438.4, cost=180)
    r = N.nest(_parts(), sh, spacing=5, margin=10)
    assert r["placed"] == 35 and not r["unplaced"] and r["count"] == 1
    items = r["sheets"][0]["items"]
    for a, b in combinations(items, 2):
        assert a["shape"].distance(b["shape"]) >= 5 - 0.05                       # part spacing kept
    for it in items:
        x0, y0, x1, y1 = it["shape"].bounds
        assert x0 >= 10 - 1e-3 and y0 >= 10 - 1e-3 and x1 <= sh.length - 10 + 1e-3 and y1 <= sh.width - 10 + 1e-3
        assert it["shape"].area == pytest.approx(next(p for p in _parts() if p.name == it["name"]).area, rel=1e-6)
    area = sum(p.area * p.qty for p in _parts())
    assert r["util"] == pytest.approx(area / (sh.width * sh.length), rel=1e-6)
    assert r["remnant"]["length"] > 1000 and r["cost"] == 180                     # packed toward one end


def test_nest_overflow_too_big_and_rotation():
    sh = N.Sheet("small", 400, 700)
    parts = [N.Profile("Plate", [(0, 0), (300, 0), (300, 150), (0, 150)], [], 3, 9),
             N.Profile("Huge", [(0, 0), (900, 0), (900, 100), (0, 100)], [], 3, 1)]
    r = N.nest(parts, sh, spacing=4, margin=5)
    assert r["too_big"] == ["Huge"] and r["unplaced"] == [{"part": "Huge", "copy": 0}]
    assert r["placed"] == 9 and r["count"] >= 2
    long_ = N.Profile("Bar", [(0, 0), (650, 0), (650, 40), (0, 40)], [], 3, 2)
    assert N.nest([long_], N.Sheet("t", 700, 400), rotations="none")["too_big"] == ["Bar"]
    assert N.nest([long_], N.Sheet("t", 700, 400), rotations="90")["placed"] == 2      # turned to fit


def test_optimise_and_cut_paths(tmp_path):
    sheets = [N.Sheet(n, w, l, cost=c) for (n, w, l), c in zip(N.STD_SHEETS[:3], (180, 225, 300))]
    parts = _parts()
    for p in parts:
        p.qty *= 3
    ranked = N.optimise(parts, sheets)
    assert [r["sheet"].name for r in ranked][0] == min(ranked, key=lambda r: (bool(r["unplaced"]), r["cost"]))[
        "sheet"].name
    best = ranked[0]
    paths = N.cut_paths(best, speed_mm_min=1000, pierce_s=2)
    p0 = paths[0]
    holes = sum(len(i["shape"].interiors) for i in best["sheets"][0]["items"])
    assert p0["pierces"] == len(best["sheets"][0]["items"]) + holes
    kinds = {}
    for c in p0["cuts"]:                                                          # holes before their outline
        kinds.setdefault(c["part"] + str(id(c)), c["kind"])
    seen_outer = set()
    shapes = best["sheets"][0]["items"]
    order = [c["kind"] for c in p0["cuts"]]
    assert order.count("outer") == len(shapes)
    disc_cuts = [c["kind"] for c in p0["cuts"] if c["part"] == "Disc"]
    assert all(disc_cuts[i] == "hole" for i in range(0, len(disc_cuts), 2))
    assert p0["minutes"] == pytest.approx(p0["cut_length"] / 1000 + p0["pierces"] * 2 / 60 + p0["travel"] / 20000)
    dxf = N.to_dxf(best, tmp_path / "n.dxf")
    txt = open(dxf).read()
    assert txt.count("POLYLINE") == best["count"] + sum(1 + len(i["shape"].interiors) for s in best["sheets"]
                                                        for i in s["items"])
    gc = open(N.to_gcode(best, paths, tmp_path / "n.nc", feed=1500)).read()
    assert gc.count("\nM3\n") == sum(p["pierces"] for p in paths) and "F1500" in gc and gc.strip().endswith("%")
    del seen_outer, kinds


def test_profiles_from_the_model():
    doc = Document()
    from daedalus.ai.tools import ToolExecutor
    ex = ToolExecutor(doc)
    ex.run("add_object", {"name": "Gusset"})
    ex.run("add_sketch", {"plane": "XY", "entities": [
        {"type": "polygon", "points": [[0, 0], [200, 0], [0, 150]]}, {"type": "circle", "x": 40, "y": 40, "r": 8,
                                                                       "mode": "subtract"}]})
    ex.run("add_extrude", {"sketch": doc.features[-1].name, "depth": 6})
    ex.run("add_object", {"name": "Block"})
    ex.run("add_sketch", {"plane": "XY", "entities": [{"type": "rect", "x": 0, "y": 0, "w": 50, "h": 40}]})
    ex.run("add_extrude", {"sketch": doc.features[-1].name, "depth": 30})
    pr = N.profile(doc, "Gusset", 4)
    assert pr.thickness == pytest.approx(6) and pr.qty == 4 and len(pr.holes) == 1 and pr.source == "flat face"
    assert pr.area == pytest.approx(200 * 150 / 2 - math.pi * 64, rel=0.01)
    assert min(x for x, _ in pr.outer) == pytest.approx(0) and min(y for _, y in pr.outer) == pytest.approx(0)
    with pytest.raises(ValueError):
        N.profile(doc, "Block")                                                  # too thick to be sheet
    assert N.sheet_parts(doc) == ["Gusset"] and N.sheet_parts(doc, thickness=3) == []


def test_nest_dialog(monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    from daedalus.ai.tools import ToolExecutor
    from daedalus.inventory import model as M
    from daedalus.inventory import raw as RAW
    from daedalus.ui.nest_ui import NestDialog
    doc = Document()
    doc.material = "Aluminum 6061-T6"
    ex = ToolExecutor(doc)
    for nm, w in (("A", 300), ("B", 120)):
        ex.run("add_object", {"name": nm})
        ex.run("add_sketch", {"plane": "XY", "entities": [{"type": "rect", "x": 0, "y": 0, "w": w, "h": 100}]})
        ex.run("add_extrude", {"sketch": doc.features[-1].name, "depth": 3})
    inv = M.Inventory()
    RAW.set_enabled(inv, True)
    inv.parts = [M.new_part(id="sh", type="material", name="6061 3MM 4X8", unit="sheet", currentStock=5,
                            unitCost=200, raw={"form": "sheet", "material": "Aluminum 6061-T6", "thickness": 3,
                                               "width": 1219.2, "length": 2438.4})]
    commits = []

    class Pg:
        pass
    pg = Pg()
    pg.inv, pg.commit = inv, commits.append
    d = NestDialog(doc, obj="A", qty=20, inv_page=pg)
    assert d.parts.rowCount() == 2 and d.sheet.currentData().stock_id == "sh" and d.cost.value() == 200
    d.parts.cellWidget(1, 1).setValue(30)
    assert sum(p.qty for p in d.chosen()) == 50
    res = N.nest(d.chosen(), d.current_sheet(), **d._kw())
    d.show_result(res)
    assert d.result["placed"] == 50 and "sheet use" in d.summary.text() and d.use.isEnabled()
    d.view.resize(600, 300)
    d.view.show_order = True
    img = d.view.grab()
    assert not img.isNull()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    d.use_stock()
    assert inv.part("sh")["currentStock"] == 5 - res["count"] and commits
    app.processEvents()
