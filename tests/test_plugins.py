"""Plugins (loading, crash guard, actions, tools, features, importers / exporters, reports, events), macros
(record → script → replay, key bindings) and the Python console."""
import json
import os
import textwrap

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from daedalus import macros as MC  # noqa: E402
from daedalus import plugins as P  # noqa: E402

GOOD = '''
NAME = "Good plugin"
VERSION = "1.2"
DESCRIPTION = "Does good things"
from daedalus.core.features import Feature, Param

class Peg(Feature):
    TYPE = "peg_tst"
    LABEL = "Peg"
    DESCRIPTION = "A round peg on top"
    PARAMS = [Param("d", "float", 4.0, "Diameter"), Param("h", "float", 6.0, "Height")]
    def build(self, ctx):
        from build123d import Cylinder, Pos
        bb = ctx.require_body().bounding_box()
        ctx.apply(Pos(0, 0, bb.max.Z + self.params["h"] / 2) * Cylinder(self.params["d"] / 2, self.params["h"]),
                  "join", self.name)

SEEN = []

def register(api):
    api.add_action("Hello", lambda w: SEEN.append(("hello", w)), ribbon=True)
    api.add_tool("good_count", "Count features", lambda a, c: {"n": len(c["doc"].features) if c["doc"] else -1,
                                                              "echo": a.get("x")})
    api.add_feature(Peg)
    api.add_importer(".tst", lambda path: open(path).read().strip())
    api.add_exporter("tstx", lambda doc, path, opt: open(path, "w").write(str(len(doc.features))))
    api.add_dims_report("Count", lambda inv: {"headers": ["n"], "rows": [[len(inv.parts)]]})
    api.on("save", lambda doc, path, **_: SEEN.append(("save", path)))
    api.on("stock_change", lambda part, qty, mode, **_: SEEN.append(("stock", part["name"], mode, qty)))
'''


@pytest.fixture
def mem(monkeypatch, tmp_path):
    monkeypatch.setattr(P, "_settings", lambda: None)
    monkeypatch.setattr(P, "_mem", {})
    monkeypatch.setenv("DAEDALUS_PLUGINS", str(tmp_path / "plugins"))
    monkeypatch.setenv("DAEDALUS_MACROS", str(tmp_path / "macros"))
    reg = P.Registry()
    monkeypatch.setattr(P, "REG", reg)
    (tmp_path / "plugins").mkdir()
    yield reg
    for name in list(reg.tools):
        P._unpublish_tool(name)
    from daedalus.core.features import FEATURE_TYPES
    FEATURE_TYPES.pop("peg_tst", None)
    from daedalus.ai.tools import TOOLS
    TOOLS[:] = [t for t in TOOLS if t["name"] != "add_peg_tst"]
    from daedalus.io import formats
    for e in (".tst", ".tstx"):
        formats.IMPORT_EXT.pop(e, None)
        formats.EXPORT_EXT.pop(e, None)


def _write(tmp_path, name, src):
    p = tmp_path / "plugins" / f"{name}.py"
    p.write_text(textwrap.dedent(src))
    return p


def test_load_and_everything_a_plugin_adds(mem, tmp_path):
    _write(tmp_path, "good", GOOD)
    got = P.load_all(entry_points=False, reg=mem)
    pl = got[0]
    assert pl.loaded and pl.name == "Good plugin" and pl.version == "1.2", pl.error
    assert pl.info()["added"] == {"actions": 1, "tools": 1, "features": 1, "importers": 1, "exporters": 1,
                                  "reports": 1, "handlers": 2}
    # tool visible to Icarus + DIMS, callable through both executors
    from daedalus.ai.dims_tools import DIMS_TOOLS
    from daedalus.ai.tools import TOOLS, ToolExecutor
    assert any(t["name"] == "good_count" for t in TOOLS) and any(t["name"] == "good_count" for t in DIMS_TOOLS)
    from daedalus.core.document import Document
    d = Document()
    ex = ToolExecutor(d)
    out, err = ex.run("good_count", {"x": 3})
    assert not err and json.loads(out) == {"n": 0, "echo": 3}
    # feature: tool + build
    assert any(t["name"] == "add_peg_tst" for t in TOOLS)
    assert not ex.run("add_sketch", {"plane": "XY", "entities": [{"type": "rect", "x": 0, "y": 0, "w": 20,
                                                                    "h": 20}]})[1]
    assert not ex.run("add_extrude", {"sketch": "Sketch1", "depth": 5})[1]
    v0 = d.mass_properties()["volume_mm3"]
    _o, err = ex.run("add_peg_tst", {"d": 4, "h": 6})
    assert not err, _o
    assert d.mass_properties()["volume_mm3"] > v0 + 70
    # exporter + export event
    out = tmp_path / "x.tstx"
    d.export(out)
    assert out.read_text() == "3"
    # importer hands back a STEP path
    step = tmp_path / "s.step"
    d.export(step)
    (tmp_path / "a.tst").write_text(str(step))
    from daedalus.io.formats import import_file
    r = import_file(tmp_path / "a.tst")
    assert r is not None
    # save event
    mod = pl.module
    d.save(tmp_path / "p.daedalus")
    assert ("save", str(tmp_path / "p.daedalus")) in mod.SEEN
    # report
    from daedalus.inventory import model as M
    inv = M.Inventory()
    inv.parts.append({"id": "a", "name": "Bolt", "currentStock": 5})
    assert P.run_report("Count", inv, reg=mem) == {"headers": ["n"], "rows": [[1]]}
    assert "<table" in P.report_html("Count", P.run_report("Count", inv, reg=mem))
    # stock event (model emits through the module REG — the fixture swapped it in)
    inv.record("a", "usage", 2)
    assert ("stock", "Bolt", "usage", 2) in mod.SEEN


def test_crash_guard_and_toggle(mem, tmp_path):
    _write(tmp_path, "bad", "def register(api):\n    raise RuntimeError('boom')\n")
    _write(tmp_path, "noreg", "X = 1\n")
    got = {p.key: p for p in P.load_all(entry_points=False, reg=mem)}
    assert not got["bad"].loaded and "boom" in got["bad"].error and "bad" in P.disabled()
    assert "No register" in got["noreg"].error
    # off plugins stay off on the next start
    mem2 = P.Registry()
    got2 = {p.key: p for p in P.load_all(entry_points=False, reg=mem2)}
    assert not got2["bad"].loaded and got2["bad"].error
    # a start that died while registering turns that plugin off
    _write(tmp_path, "ok", "def register(api):\n    api.on('save', lambda **k: None)\n")
    P.set_setting("plugins/starting", "ok")
    got3 = {p.key: p for p in P.load_all(entry_points=False, reg=P.Registry())}
    assert not got3["ok"].loaded and "closed unexpectedly" in P.errors()["ok"]
    P.set_enabled("ok", True)
    assert "ok" not in P.disabled()
    reg4 = P.Registry()
    got4 = {p.key: p for p in P.load_all(entry_points=False, reg=reg4)}
    assert got4["ok"].loaded
    P.unload("ok", reg4)
    assert not reg4.handlers.get("save")


def test_events_never_raise(mem):
    api = P.API(P.Plugin("x", "", "folder", name="x"), mem)
    api.on("export", lambda **k: 1 / 0)
    calls = []
    api.on("export", lambda doc, path: calls.append(path))
    assert P.emit("export", reg=mem, doc=None, path="p") == 1
    assert calls == ["p"] and any("export failed" in x for x in mem.log)
    with pytest.raises(P.PluginError):
        api.on("nope", print)
    with pytest.raises(P.PluginError):
        api.add_tool("get_model", "dup", lambda a, c: 1)


def test_scaffold_runs(mem, tmp_path):
    d = P.new_plugin("Shop helper", author="AN")
    assert (d / "__init__.py").exists() and d.name == "shop_helper"
    got = P.load_all(entry_points=False, reg=mem)
    assert got[0].loaded, got[0].error
    assert mem.tools["shop_helper_count_features"] and mem.reports["Parts without a supplier"]
    with pytest.raises(P.PluginError):
        P.new_plugin("Shop helper")
    assert P.cli_new([]) == 2


def test_install_and_remove(mem, tmp_path):
    src = tmp_path / "mine.py"
    src.write_text("def register(api):\n    pass\n")
    dest = P.install_file(src)
    assert dest.exists()
    import zipfile
    z = tmp_path / "pk.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("pk/__init__.py", "def register(api):\n    pass\n")
    assert (P.install_file(z) / "__init__.py").exists()
    P.load_all(entry_points=False, reg=mem)
    assert {"mine", "pk"} <= set(mem.plugins)
    P.remove("mine", mem)
    assert not dest.exists()
    with pytest.raises(P.PluginError):
        P.install_file(tmp_path / "x.txt")


def test_macro_record_replay_and_keys(mem, tmp_path):
    from daedalus.core.document import Document
    d = Document()
    r = MC.Recorder(d)
    r.start()
    d.add("sketch", {"plane": "XY", "entities": [{"type": "rect", "x": 0, "y": 0, "w": 20, "h": 10}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 5}, checkpoint=True)
    d.set_material("Aluminum 6061-T6")
    lines = r.stop()
    assert len(lines) == 3 and "checkpoint" not in lines[1]
    assert "add" not in d.__dict__                     # methods restored
    p = MC.save("Plate", r.script("Plate"))
    assert MC.list_macros() == [p]
    d2 = Document()
    MC.run_file(p, doc=d2)
    assert abs(d2.mass_properties()["volume_mm3"] - 1000) < 1e-6 and d2.material == "Aluminum 6061-T6"
    assert len(d2._undo) == 1                          # one undo step
    MC.bind(p.name, "Ctrl+Alt+1")
    MC.bind("other.py", "Ctrl+Alt+1")                  # a key runs one macro
    assert MC.bindings() == {"other.py": "Ctrl+Alt+1"}


def test_console_runs_against_the_window(mem):
    from PySide6.QtWidgets import QApplication, QMainWindow
    QApplication.instance() or QApplication([])
    from daedalus.core.document import Document
    from daedalus.ui.console_ui import Console
    w = QMainWindow()
    w.doc = Document()
    c = Console(w)
    assert c.execute("1 + 2").strip() == "3"
    c.execute("doc.add('sketch', {'plane': 'XY', 'entities': [{'type': 'rect', 'x': 0, 'y': 0, 'w': 5, 'h': 5}]})")
    assert len(w.doc.features) == 1 and len(w.doc._undo) == 1
    assert "ZeroDivisionError" in c.execute("1/0")
    out = c.execute("run('get_model', {})['units']")
    assert "mm" in out
