"""Uninstall: what it plans, what it removes, what it never touches."""
import os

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
