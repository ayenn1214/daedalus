"""Menu layout (Modules menu, no duplicates, no shortcut clashes) and the beta / side-by-side test versions."""
import json
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from daedalus import updater as U


@pytest.fixture(scope="module")
def win():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from daedalus.ui.main_window import MainWindow
    w = MainWindow()
    for _ in range(3):
        app.processEvents()
    yield w
    w.doc.dirty = False
    w.close()


def _texts(menu):
    from daedalus.ui.menu_layout import norm
    return [norm(a.text()) for a in menu.actions() if not a.isSeparator()]


def _top(w, name):
    from daedalus.ui.menu_layout import norm
    for a in w.menuBar().actions():
        if norm(a.text()) == name:
            return a.menu()
    raise AssertionError(f"no {name} menu")


def test_menu_bar_order_and_modules(win):
    from daedalus.ui.menu_layout import norm
    tops = [norm(a.text()) for a in win.menuBar().actions()]
    assert tops[:6] == ["file", "edit", "view", "modules", "assembly", "configure"]
    assert "tools" in tops and tops[-1] == "help"
    mods = _texts(_top(win, "modules"))
    for want in ("drawings", "circuits", "inventory", "quote", "nest on sheet (laser cut placement)",
                 "standard parts library"):
        assert want in mods, want


def test_no_duplicates_or_clashes(win):
    from daedalus.ui import menu_layout as ML
    for a in win.menuBar().actions():
        t = _texts(a.menu())
        dup = {x for x in t if t.count(x) > 1}
        assert not dup, (a.text(), dup)
    assert {k: v for k, v in ML.shortcuts(win).items() if len(v) > 1} == {}
    # a command lives in one top menu only
    seen = {}
    for a in win.menuBar().actions():
        for t in _texts(a.menu()):
            assert t not in seen, (t, seen.get(t), a.text())
            seen[t] = a.text()


def test_help_has_channels_and_side_by_side(win):
    h = _top(win, "help")
    t = _texts(h)
    assert "update channel" in t and "try a test version side by side" in t
    ch = next(a.menu() for a in h.actions() if a.menu() and "channel" in a.text().lower())
    assert len([a for a in ch.actions() if a.isCheckable()]) == len(U.CHANNELS) == 3


def test_recent_menu_deduplicated(win, tmp_path):
    from PySide6.QtWidgets import QMenu
    p = tmp_path / "a.daedalus"
    p.write_text("{}")
    rows = [{"name": "a.daedalus", "path": str(p), "pinned": False, "exists": True}] * 4
    rows.append({"name": "a.daedalus", "path": str(tmp_path / "x" / "a.daedalus"), "pinned": False,
                 "exists": False})
    old = win.recent.entries
    win.recent.entries = lambda: rows
    try:
        m = QMenu()
        win._fill_recent_menu(m)
        files = [a.text() for a in m.actions() if not a.isSeparator()][:-2]
        assert len(files) == 2 and files[0] != files[1]      # same name, different folders → told apart
    finally:
        win.recent.entries = old


def test_beta_channel(monkeypatch):
    calls = []

    def fake(url, token=None, raw=False, timeout=20):
        calls.append(url)
        if "commits/beta" in url:
            return {"sha": "abc123", "commit": {"message": "Beta 3.2.0b1"}, "html_url": "u"}
        if url.endswith("daedalus/__init__.py"):
            return b'__version__ = "3.2.0b1"\n'
        raise AssertionError(url)
    monkeypatch.setattr(U, "_get", fake)
    info = U.latest(channel="beta")
    assert info["version"] == "3.2.0b1" and info["branch"] == "beta" and info["zip"].endswith("abc123")

    def missing(url, token=None, raw=False, timeout=20):
        raise U.UpdateError("Repository or release not found")
    monkeypatch.setattr(U, "_get", missing)
    with pytest.raises(U.UpdateError, match="beta"):
        U.latest(channel="beta")


def test_side_by_side(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert U.side_by_side_installed("beta") is None
    f = U.side_by_side_dir("beta")
    (f / "daedalus").mkdir(parents=True)
    (f / "daedalus" / "__init__.py").write_text('__version__ = "3.2.0b1"\n')
    (f / ".daedalus-update.json").write_text(json.dumps({"version": "3.2.0b1", "commit": "abc"}))
    got = U.side_by_side_installed("beta")
    assert got["version"] == "3.2.0b1" and got["folder"] == str(f)
    argv, env = U.side_by_side_command(f)
    assert argv[1:] == ["-m", "daedalus", "--no-update-check"]
    assert env["PYTHONPATH"].split(os.pathsep)[0] == str(f) and env["DAEDALUS_SIDE_BY_SIDE"] == "beta"
    seen = {}
    U.launch_side_by_side(f, popen=lambda a, cwd, env: seen.update(a=a, cwd=cwd, env=env))
    assert seen["cwd"] == str(f) and seen["env"]["DAEDALUS_SIDE_BY_SIDE"] == "beta"


def test_side_by_side_dialog_and_channel(win, monkeypatch, tmp_path):
    from daedalus.ui import update_ui
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(update_ui, "check_now", lambda *a, **k: None, raising=False)
    d = update_ui.SideBySideDialog(win)
    assert d is not None
    d.close()
    update_ui.set_channel(win, "beta")
    assert win.settings.value("update/channel") == "beta"
    update_ui.set_channel(win, "releases")
