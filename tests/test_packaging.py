"""Windows packaging: the installer script, the launcher, the release workflow, and the updater's installer path."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from daedalus import updater as U

ROOT = Path(__file__).resolve().parents[1]
PK = ROOT / "packaging"


def test_files_and_workflow():
    for f in ("build_windows.ps1", "daedalus.iss", "launcher.c", "launcher.rc.in", "daedalus.ico"):
        assert (PK / f).exists(), f
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "windows-release.yml").read_text())
    on = wf.get("on") or wf.get(True)
    assert on["release"]["types"] == ["published"] and "workflow_dispatch" in on
    steps = wf["jobs"]["build"]["steps"]
    assert any("build_windows.ps1" in (s.get("run") or "") for s in steps)
    assert any("gh release upload" in (s.get("run") or "") for s in steps)
    iss = (PK / "daedalus.iss").read_text()
    assert "PrivilegesRequired=lowest" in iss and "OutputBaseFilename=DaedalusSetup-{#AppVersion}" in iss
    assert '"--only inventory"' in iss and "Daedalus.Part" in iss and "-AgentOnly" in iss
    ps = (PK / "build_windows.ps1").read_text()
    assert "daedalus-app.pth" in ps and "nuget.org/api/v2/package/python" in ps and "Smoke test" in ps


def test_launcher_builds_for_windows(tmp_path):
    zig = pytest.importorskip("ziglang")  # noqa: F841
    pefile = pytest.importorskip("pefile")
    rc = (PK / "launcher.rc.in").read_text().replace("@VER_COMMA@", "3,0,44").replace("@VER@", "3.0.44")
    (tmp_path / "launcher.rc").write_text(rc)
    for f in ("launcher.c", "daedalus.ico"):
        shutil.copy(PK / f, tmp_path / f)
    for name, extra in (("Daedalus.exe", ["-Wl,--subsystem,windows"]), ("Daedalus-cli.exe", ["-DDAEDALUS_CONSOLE"])):
        r = subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu", "-municode",
                            "-Os", "-s", "launcher.c", "launcher.rc", "-lshlwapi", *extra, "-o", name],
                           cwd=tmp_path, capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stderr[-1500:]
        pe = pefile.PE(str(tmp_path / name))
        assert pe.OPTIONAL_HEADER.Subsystem == (2 if name == "Daedalus.exe" else 3)
        info = {k.decode(): v.decode() for fi in pe.FileInfo[0] if fi.Key == b"StringFileInfo"
                for st in fi.StringTable for k, v in st.entries.items()}
        assert info["ProductVersion"] == "3.0.44"


def test_updater_finds_the_installer(monkeypatch, tmp_path):
    def fake_get(url, token=None, raw=False, timeout=20):
        if url.endswith("/releases/latest"):
            return {"tag_name": "v3.0.44", "body": "", "html_url": "u", "assets": [
                {"name": "Daedalus-3.0.44-win64.zip", "browser_download_url": "https://x/zip"},
                {"name": "DaedalusSetup-3.0.44.exe", "browser_download_url": "https://x/DaedalusSetup-3.0.44.exe"}]}
        if raw:
            return b'__version__ = "3.0.44"'
        raise AssertionError(url)
    monkeypatch.setattr(U, "_get", fake_get)
    info = U.latest()
    assert info["setup"] == "https://x/DaedalusSetup-3.0.44.exe" and info["version"] == "3.0.44"
    assert U.writable()
    (tmp_path / "daedalus").mkdir()
    assert U.writable(tmp_path)
    assert not U.writable(tmp_path / "nope")
    monkeypatch.setattr(U, "_get", lambda *a, **k: b"MZ fake installer")
    p = U.download_setup(info)
    assert p.name == "DaedalusSetup-3.0.44.exe" and p.read_bytes().startswith(b"MZ")
    with pytest.raises(U.UpdateError, match="no installer"):
        U.download_setup({"setup": ""})
    assert "runtime" in re.search(r"keep = \{([^}]+)\}", (ROOT / "daedalus" / "updater.py").read_text()).group(1)
