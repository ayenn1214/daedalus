"""Every-feature (ordinate) dimensioning: a pin-lock flat like a shop drawing — corner ordinates, slot / arc
centres, radius and slot callouts, thickness only on the side view; arcs no longer inflate a view's extents."""
import re

import pytest

from daedalus.core.document import Document

IN = 25.4


@pytest.fixture(scope="module")
def plate(tmp_path_factory):
    from build123d import (Align, Axis, BuildPart, BuildSketch, Circle, Locations, Mode, Rectangle,
                           SlotCenterToCenter, export_step, extrude, fillet)
    W, H, T = 1.75 * IN, 1.5 * IN, 0.125 * IN
    with BuildPart() as bp:
        with BuildSketch():
            Rectangle(W, H, align=(Align.MIN, Align.MIN))
        extrude(amount=T)
        fillet(bp.edges().filter_by(Axis.Z).filter_by_position(Axis.Y, H - 0.1, H + 0.1), 0.375 * IN)
        fillet(bp.edges().filter_by(Axis.Z).filter_by_position(Axis.Y, -0.1, 0.1), 0.188 * IN)
        with BuildSketch():
            with Locations((0.875 * IN, 0.125 * IN)):
                Circle(0.438 * IN)
            with Locations((0.875 * IN, 0.0625 * IN)):
                Rectangle(0.876 * IN, 0.125 * IN)
        extrude(amount=T, mode=Mode.SUBTRACT)
        for x in (0.25, 1.5):
            with BuildSketch():
                with Locations((x * IN, (0.875 + 1.188) / 2 * IN)):
                    SlotCenterToCenter(0.313 * IN, 0.25 * IN, rotation=90)
            extrude(amount=T, mode=Mode.SUBTRACT)
    p = tmp_path_factory.mktemp("plate") / "c10.step"
    export_step(bp.part, str(p))
    d = Document()
    d.import_file(str(p))
    d.new_drawing("D1", "A3", views=("front", "top", "right", "iso"), units="in", standard="ANSI")
    return d


def _texts(d, scheme):
    from daedalus.drawing import render, views as V
    d.set_drawing("D1", options={"dim_scheme": scheme, "decimals": 3, "leading_zero": False})
    dr = d.drawing("D1")
    V.regenerate(d, dr)
    out = {}
    for v in dr.sheets[0].views:
        out[v["dir"]] = [render.dim_value(a, dr.options) for a in v["_auto"] if a.get("t") == "dim"]
        out[v["dir"] + ":ord"] = sorted((a["axis"], render.dim_value(a, dr.options)) for a in v["_auto"]
                                        if a.get("kind") == "ordinate")
    return out, dr


def test_overall_size_ignores_full_arc_circles(plate):
    out, _dr = _texts(plate, "overall")
    assert "1.5" in out["top"] and "1.75" in out["top"]       # was 1.813: the cut-out arc counted as a circle
    assert not any(re.fullmatch(r"1\.813", t) for t in out["top"])


def test_every_feature(plate):
    out, dr = _texts(plate, "ordinate")
    top = out["top:ord"]
    assert [v for a, v in top if a == "x"] == sorted(["0", ".25", ".875", "1.5", "1.75"])
    assert [v for a, v in top if a == "y"] == sorted(["0", ".125", ".875", "1.188", "1.5"])
    calls = [t for t in out["top"] if "R" in t or "SLOT" in t]
    assert "2X R.375" in calls and "2X R.188" in calls and "R.438" in calls
    assert "2X .25 X .313 SLOT THRU" in calls
    side = out["front:ord"] + out["right:ord"]
    assert sorted(v for _a, v in side) == sorted(["0", ".125"])      # thickness once, nothing repeated
    top_view = next(v for v in dr.sheets[0].views if v["dir"] == "top")
    assert top_view["_primary"] and sum(1 for a in top_view["_auto"] if a.get("style") == "center") >= 6


def test_align_views(plate):
    from daedalus.drawing import views as V
    dr = plate.drawing("D1")
    sh = dr.sheets[0]
    top = next(v for v in sh.views if v["dir"] == "top")
    right = next(v for v in sh.views if v["dir"] == "right")
    right["y"] += 37.0                                         # knocked out of line
    plate.align_drawing_view(right["id"], "top", "horizontal", "origin", "D1")
    assert abs(V.anchor(right, "origin")[1] - V.anchor(top, "origin")[1]) < 1e-6
    plate.align_drawing_view(right["id"], "top", "vertical", "center", "D1")
    assert abs(V.anchor(right, "center")[0] - V.anchor(top, "center")[0]) < 1e-6
    W, H = sh.dims()
    plate.align_drawing_view("top", "sheet", "horizontal", "center", "D1")
    assert abs(V.anchor(top, "center")[1] - H / 2) < 1e-6
    from daedalus.ai.tools import ToolExecutor
    out, err = ToolExecutor(plate).run("align_drawing_view", {"view": "right", "to": "top", "direction": "vertical",
                                                             "by": "origin", "drawing": "D1"})
    assert not err and abs(V.anchor(right, "origin")[0] - V.anchor(top, "origin")[0]) < 1e-6
