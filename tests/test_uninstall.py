"""Uninstall: what it plans, what it removes, what it never touches."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from daedalus import uninstall as U  # noqa: E402


def _setup(tmp_path, monkeypatch, checkout=False, setup=False):
    home = tmp_path / "home"
    (home / ".daedalus" / "meshcache").mkdir(parents=True)
    (home / ".daedalus" / "rhino").mkdir()
    (home / ".daedalus" / "fusion-link.json").write_text("{}")
    (home / ".daedalus" / "shop.json").write_text("{}")
    (home / "Documents" / "Daedalus" / "plugins").mkdir(parents=True)
    (home / "Documents" / "DIMS").mkdir(parents=True)
    (home / "Documents" / "bracket.daedalus").write_text("{}")
    root = tmp_path / "Daedalus"
    (root / "daedalus").mkdir(parents=True)
    if checkout:
        (root / ".git").mkdir()
    if setup:
        (root / "unins000.exe").write_text("")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("DAEDALUS_HOME", raising=False)
    monkeypatch.setattr(U, "app_root", lambda: root)
    monkeypatch.setattr(U, "_links", lambda: ["Claude Desktop"])
    monkeypatch.setattr(U, "_clear_settings", lambda: None)
    monkeypatch.setattr(U, "_registry", lambda: None)
    return home, root


def test_plan_and_run_keeps_user_data(tmp_path, monkeypatch):
    home, root = _setup(tmp_path, monkeypatch)
    steps = U.plan()
    text = U.describe(steps)
    assert "Rhino link script" in text and "Cache: meshcache" in text and "Daedalus settings" in text
    assert "Your Daedalus files" not in text and f"Program folder {root}" in text
    launched = []
    U.run(steps, popen=lambda cmd, **kw: launched.append(cmd))
    assert all(s.done for s in steps), [(s.what, s.error) for s in steps]
    assert not (home / ".daedalus" / "meshcache").exists() and not (home / ".daedalus" / "rhino").exists()
    assert not (home / ".daedalus" / "fusion-link.json").exists()
    assert (home / ".daedalus" / "shop.json").exists() and (home / "Documents" / "Daedalus" / "plugins").exists()
    assert (home / "Documents" / "DIMS").exists() and (home / "Documents" / "bracket.daedalus").exists()
    script = launched[0][-1]
    assert str(root) in open(script).read()                 # the program folder goes after Daedalus quits
    assert root.exists()


def test_delete_data_and_keep_settings(tmp_path, monkeypatch):
    home, root = _setup(tmp_path, monkeypatch)
    steps = U.plan(keep_settings=True, delete_data=True, remove_program=False)
    assert not any(s.group in ("settings", "program") for s in steps)
    U.run(steps)
    assert not (home / "Documents" / "Daedalus").exists() and not (home / ".daedalus").exists()
    assert (home / "Documents" / "DIMS").exists() and (home / "Documents" / "bracket.daedalus").exists()


def test_checkout_and_setup_installs(tmp_path, monkeypatch):
    _h, root = _setup(tmp_path, monkeypatch, checkout=True)
    p = [s for s in U.plan() if s.group == "program"][0]
    assert p.action == "skip" and "git checkout" in p.what
    U.run([p])
    assert root.exists()
    _h, root2 = _setup(tmp_path / "b", monkeypatch, setup=True)
    steps = U.plan()
    prog = [s for s in steps if s.group == "program"][0]
    assert prog.action == "uninstaller" and prog.path.endswith("unins000.exe")
    assert not any(s.group == "windows" for s in steps)     # the setup uninstaller does shortcuts / file type
    ran = []
    U.run([prog], popen=lambda cmd, **kw: ran.append(cmd))
    assert ran == [[prog.path]]


def test_cli(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch, checkout=True)
    monkeypatch.setattr("builtins.input", lambda _p: "n")
    assert U.cli([]) == 1 and "Nothing changed" in capsys.readouterr().out
    assert U.cli(["--yes", "--keep-settings"]) == 0


def _prog(root, ver="3.1.0", git=False, setup=False, strata=False):
    pkg = root / ("strata" if strata else "daedalus")
    (pkg / "core").mkdir(parents=True)
    (pkg / "__init__.py").write_text(f'__version__ = "{ver}"\n')
    (pkg / "core" / "x.py").write_text("x" * 5000)
    if git:
        (root / ".git").mkdir()
    if setup:
        (root / "unins000.exe").write_text("")
        (root / "Daedalus.exe").write_text("")
    return root


def test_find_and_remove_copies(tmp_path, monkeypatch, capsys):
    from daedalus import copies as C
    home = tmp_path / "home"
    me = _prog(home / "Daedalus", "3.1.6")
    _prog(home / "Downloads" / "daedalus-main" / "daedalus-main", "3.1.2")
    _prog(home / "Downloads" / "daedalus-main (1)" / "daedalus-main", "2.9.0")
    _prog(home / "code" / "daedalus", "3.1.6", git=True)
    _prog(home / "old" / "strata-main", strata=True)
    _prog(tmp_path / "Programs" / "Daedalus", "3.0.44", setup=True)
    (home / "Downloads" / "daedalus-main.zip").write_bytes(b"zip")
    (home / "Downloads" / "DaedalusSetup-3.1.5.exe").write_bytes(b"exe")
    (home / "Downloads" / "notes.zip").write_bytes(b"zip")
    (home / "node_modules" / "daedalus").mkdir(parents=True)                    # skipped folders
    _prog(home / "node_modules" / "pkg", "9.9.9")
    sp = tmp_path / "site-packages"
    _prog(sp, "3.0.1")
    (sp / "daedalus-3.0.1.dist-info").mkdir()
    monkeypatch.setattr(C, "current_root", lambda: me.resolve())
    monkeypatch.setattr(C, "_site_dirs", lambda: [sp])
    monkeypatch.setattr(C, "shortcuts", lambda: [lnk_old, lnk_me])
    lnk_old = home / "Daedalus old.lnk"
    lnk_me = home / "Daedalus.lnk"
    lnk_old.write_text("")
    lnk_me.write_text("")
    targets = {str(lnk_old): str(home / "Downloads" / "daedalus-main" / "daedalus-main" / ".venv" / "pythonw.exe"),
               str(lnk_me): str(me / ".venv" / "pythonw.exe")}
    roots = [(home, 5), (tmp_path / "Programs", 2)]
    found = C.find(roots=roots)
    kinds = {(Path(c.path).name, c.kind, c.version) for c in found}
    assert ("Daedalus", "folder", "3.1.6") in kinds and ("daedalus", "checkout", "3.1.6") in kinds
    assert ("strata-main", "strata", "3.1.0") in kinds and ("daedalus", "pip", "3.0.1") in kinds
    assert ("daedalus-main.zip", "download", "") in kinds and ("DaedalusSetup-3.1.5.exe", "download", "3.1.5") in kinds
    assert ("Daedalus", "setup", "3.0.44") in kinds and len(found) == 9
    assert found[0].current and found[0].path == str(me) and found[0].size > 5000
    assert not any("node_modules" in c.path or c.path.endswith("notes.zip") for c in found)
    pick = C.default_selection(found)
    assert {c.kind for c in pick} == {"folder", "strata", "pip", "setup"} and len(pick) == 5
    launched = []
    res = C.remove(pick + [found[0]], popen=launched.append, shortcut_target=lambda p: targets[str(p)])
    assert not (home / "Downloads" / "daedalus-main" / "daedalus-main").exists()
    assert not (home / "old" / "strata-main").exists() and not (sp / "daedalus").exists()
    assert not (sp / "daedalus-3.0.1.dist-info").exists()
    assert launched and launched[0][0].endswith("unins000.exe")
    assert me.exists() and (home / "code" / "daedalus").exists() and (home / "Downloads" / "daedalus-main.zip").exists()
    cur = [r for r in res if r["path"] == str(me)][0]
    assert not cur["ok"] and "Uninstall" in cur["error"]
    assert not lnk_old.exists() and lnk_me.exists()                             # only shortcuts into removed copies
    assert any(r["kind"] == "shortcut" and r["ok"] for r in res)
    monkeypatch.setattr(C, "find", lambda: [found[0]])
    assert C.cli(["--list"]) == 0 and "this copy" in capsys.readouterr().out


def test_copies_dialog(tmp_path, monkeypatch):
    from daedalus import copies as C
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from daedalus.ui.copies_ui import CopiesDialog
    a = C.Copy(str(tmp_path / "me"), "folder", "3.1.6", 10_000_000, current=True)
    b = C.Copy(str(tmp_path / "old"), "folder", "3.0.1", 5_000_000)
    g = C.Copy(str(tmp_path / "git"), "checkout", "3.1.6", 1_000_000)
    z = C.Copy(str(tmp_path / "d.zip"), "download", "", 1000)
    d = CopiesDialog(autostart=False)
    d.set_copies([a, b, g, z])
    assert d.chosen() == [b] and "Found 4 copies" in d.status.text()
    d.inc_git.setChecked(True)
    d.inc_dl.setChecked(True)
    assert d.chosen() == [b, g, z]
    d.table.item(0, 0).setCheckState(Qt.Checked)                              # this copy can't be ticked
    assert a not in d.chosen()
    d.select_none()
    assert d.chosen() == [] and "0 selected" in d.count.text()


def test_taskbar_icon_and_identity(tmp_path, monkeypatch):
    import struct
    import sys
    from PySide6.QtGui import QGuiApplication, QImage
    QGuiApplication.instance() or QGuiApplication([])
    from daedalus import winshell as W
    p = W.write_ico(tmp_path / "d.ico")
    b = p.read_bytes()
    _r, typ, n = struct.unpack("<HHH", b[:6])
    assert typ == 1 and n == len(W.ICON_SIZES) == 7
    sizes = []
    for i in range(n):
        w, h, _c, _z, _pl, bpp, ln, off = struct.unpack("<BBBBHHII", b[6 + 16 * i:22 + 16 * i])
        assert b[off:off + 8] == b"\x89PNG\r\n\x1a\n" and bpp == 32 and off + ln <= len(b)
        sizes.append(w or 256)
    assert sizes == list(W.ICON_SIZES)
    assert not QImage(str(p)).isNull()                                         # Qt reads it back
    assert W._multi_size(p)
    old = tmp_path / "old.ico"                                                 # a single-size icon is replaced
    QImage(32, 32, QImage.Format_ARGB32).save(str(old), "ICO")
    assert not W._multi_size(old)
    cmd = W.relaunch_command("--only drawing")
    assert "daedalus" in cmd.lower() and cmd.endswith("--only drawing")
    if sys.platform != "win32":
        assert W.set_identity(object()) is False and W.set_app_id() is False
