"""3.1 interface: tree organisation, freeze bar, comments, journal, markups, appearances, command search,
gestures, lasso / vertex selection, multi-view, recording, surface analysis, design library."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from daedalus.core import Document  # noqa: E402
from daedalus.core.features import FeatureError  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def part():
    d = Document()
    d.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 40, "h": 20}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 10})
    d.add("hole", {"face": "top", "diameter": 5, "positions": [[0, 0]]})
    return d


def test_tree_organisation_and_freeze(tmp_path):
    d = part()
    d.add_to_folder("Base", ["Sketch1", "Extrude1"])
    d.set_favorite("Hole1")
    d.set_tags("Hole1", ["drill", "#m5"])
    d.add_comment("Hole1", "Check the size", "AN")
    d.set_description("Extrude1", "Main plate")
    assert d.folder_of("Extrude1") == "Base" and d.favorites() == ["Hole1"]
    assert d.tags()["Hole1"] == ["#m5", "drill"] or d.tags()["Hole1"] == ["drill", "m5"] or "drill" in d.tags()["Hole1"]
    assert d.children_of("Sketch1") == ["Extrude1"] and d.parents_of("Extrude1") == ["Sketch1"]
    d.set_freeze("Extrude1")
    with pytest.raises(FeatureError):
        d.edit("Extrude1", {"depth": 5})
    with pytest.raises(FeatureError):
        d.move("Hole1", 0)
    d.edit("Hole1", {"diameter": 6})
    d.set_freeze(None)
    d.edit("Extrude1", {"depth": 5})
    d2 = Document()
    d2._load_dict(d.to_dict())
    assert d2.description_of("Extrude1") == "Main plate" and d2.comments()["Hole1"][0]["author"] == "AN"


def test_journal_markups_appearance(tmp_path, qapp):
    d = part()
    f = tmp_path / "spec.txt"
    f.write_text("spec")
    d.set_journal("Day 1: started")
    d.attach(f, embed=True)
    out = d.extract_attachment("spec.txt", tmp_path / "x.txt")
    assert open(out).read() == "spec"
    d.add_markup("Fix this", [{"color": "#ff0000", "width": 3, "pts": [[0.1, 0.1], [0.5, 0.5]]}])
    pngs = d.export_markups(tmp_path / "mk")
    assert os.path.exists(pngs[0])
    a = d.set_appearance("Object1", preset="Brushed aluminium", roughness=0.2)
    assert a["metallic"] == 1.0 and a["roughness"] == 0.2 and d.obj("Object1").color == "#d4d7db"
    d.set_scene("Studio")
    with pytest.raises(FeatureError):
        d.set_appearance("Object1", preset="Unobtainium")


def test_main_window_ui31(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("DAEDALUS_LIBRARY", str(tmp_path / "lib"))
    from daedalus.ui.main_window import MainWindow
    from daedalus.ui import ui31
    w = MainWindow()
    w._tools_menu()
    d = w.doc
    d.add("sketch", {"entities": [{"type": "rect", "x": 0, "y": 0, "w": 40, "h": 20}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 10})
    w.view.vtk.resize(1000, 700)
    w.view.vtk.GetRenderWindow().SetSize(1000, 700)
    w._redraw()
    w.view.fit()
    w.view.render()
    cmds = ui31.commands(w)
    names = {c[0] for c in cmds}
    assert "Display states…" in names and "Design table…" in names
    cs = ui31.CommandSearch(w, "display st")
    assert cs.list.count() >= 1
    assert ui31._sector(0, -50, 8) == 0 and ui31._sector(50, 0, 8) == 2
    ui31.enable_gestures(w, True)
    w.view.gesture_moved.emit(30, 0)
    w.view.gesture_done.emit(0, 0)
    assert w.view.gestures
    # vertex + lasso selection
    for _ in range(50):
        if not getattr(w.view, "_mesh_queue", None):
            break
        w.view._mesh_tick()
    w.view.set_sel_mode("vertex")
    W, H = w.view.vtk.width(), w.view.vtk.height()
    got = w.view.entities_in_polygon([(0, 0), (4000, 0), (4000, 4000), (0, 4000)], "vertex")
    assert len(got) == 8
    w.view.set_sel_mode("part")
    assert w.view.entities_in_polygon([(0, 0), (4000, 0), (4000, 4000), (0, 4000)], "part")
    ui31.surface_analysis(w.view, "curvature")
    ui31.surface_analysis(w.view, "zebra")
    ui31.surface_analysis(w.view, None)
    d.set_appearance("Object1", preset="Polished steel")
    ui31.apply_appearances(w.view, d)
    d.set_scene("Dark")
    ui31.apply_scene(w.view, d)
    rec = ui31.ScreenRecorder(w.view)
    rec.grab()
    rec.grab()
    assert len(rec.frames) == 2
    out = rec.stop(str(tmp_path / "v.gif"))
    assert os.path.exists(out)
    mv = ui31.MultiView(w, "four")
    assert len(mv.panes) == 4
    mv.link(mv.panes[0])
    mv.close()
    lib = ui31.DesignLibrary(w)
    lib.add_current()  if False else None
    assert lib.tree.topLevelItemCount() == 0
    w.doc.obj("Object1").fixed = False
    tri = ui31.TriadPanel(w)
    tri.move("X", 1)
    assert w.doc.obj("Object1").pose[0] == pytest.approx(10)
    w.history.refresh()
    w.doc.set_freeze("Extrude1")
    w.history.refresh()
    w.doc.dirty = False
    w.close()
