"""Uninstall Daedalus: Help ▸ Uninstall Daedalus…, or  python -m daedalus --uninstall [--yes] [--keep-settings]
[--delete-data].

Installed with DaedalusSetup → its own uninstaller runs (unins000.exe: program files, shortcuts, file association).
Installed with install.ps1 / from source → Daedalus removes what it set up itself:
  links    Daedalus taken out of Claude Desktop, ChatGPT / Codex, Gemini CLI, Claude Code, LM Studio, Cursor,
           Windsurf and VS Code settings (their other settings untouched); the Fusion add-in; the Rhino link script
  windows  Desktop and Start-menu shortcuts; the .daedalus file association (this user)
  caches   mesh / CAD Link caches and crash reports
  settings Daedalus's settings (keys and sign-ins included) — unless --keep-settings
  data     only with --delete-data: plugins, macros, exchange folders (Documents/Daedalus) and your sheet formats,
           handbooks and shop rates (~/.daedalus)
  program  the Daedalus folder (and its .venv) — deleted once Daedalus has closed; never a git checkout
Never touched: your parts (.daedalus files), drawings, DIMS data (the team database or its local file / backups),
Documents/DIMS, Ollama and its models.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Step:
    group: str
    what: str
    path: str = ""
    action: str = "delete"          # delete | links | registry | settings | uninstaller | later
    done: bool = False
    error: str = ""
    extra: dict = field(default_factory=dict)


def app_root() -> Path:
    from .updater import root
    return root()


def is_checkout(root: Path | None = None) -> bool:
    return (Path(root or app_root()) / ".git").exists()


def setup_uninstaller(root: Path | None = None) -> Path | None:
    r = Path(root or app_root())
    found = sorted(r.glob("unins*.exe"))
    return found[-1] if found else None


def _home() -> Path:
    return Path(os.environ.get("DAEDALUS_HOME") or Path.home() / ".daedalus")


def _docs() -> Path:
    return Path(os.path.expanduser("~")) / "Documents"


def _shortcuts() -> list[Path]:
    out = []
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        programs = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        desktop = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"
        try:
            import ctypes.wintypes
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0:   # CSIDL_DESKTOPDIRECTORY
                desktop = Path(buf.value)
        except Exception:  # noqa: BLE001
            pass
        out += [desktop / "Daedalus.lnk", programs / "Daedalus.lnk", programs / "Daedalus"]
    else:
        apps = Path.home() / ".local" / "share" / "applications"
        out += [apps / "daedalus.desktop", Path.home() / "Desktop" / "daedalus.desktop"]
    return [p for p in out if p.exists()]


def plan(keep_settings: bool = False, delete_data: bool = False, remove_program: bool = True,
         root: Path | None = None) -> list[Step]:
    root = Path(root or app_root())
    steps: list[Step] = []
    unins = setup_uninstaller(root)
    steps.append(Step("links", "Take Daedalus out of Claude Desktop and the connected AI apps", action="links"))
    try:
        from .fusion.install import addins_folder
        fa = addins_folder() / "DaedalusLink"
        if fa.exists():
            steps.append(Step("links", "Fusion add-in (DaedalusLink)", str(fa)))
    except Exception:  # noqa: BLE001
        pass
    rh = _home() / "rhino"
    if rh.exists():
        steps.append(Step("links", "Rhino link script", str(rh)))
    for name in ("meshcache", "sw-cache", "crashes"):
        p = _home() / name
        if p.exists():
            steps.append(Step("caches", f"Cache: {name}", str(p)))
    for p in _home().glob("*-link*.json"):
        steps.append(Step("caches", f"Link file {p.name}", str(p)))
    if unins is None:
        for p in _shortcuts():
            steps.append(Step("windows", f"Shortcut {p.name}", str(p)))
        if sys.platform == "win32":
            steps.append(Step("windows", ".daedalus file association (this user)", action="registry"))
    if not keep_settings:
        steps.append(Step("settings", "Daedalus settings (keys and sign-ins included)", action="settings"))
    if delete_data:
        for p in (_docs() / "Daedalus", _home()):
            if p.exists():
                steps.append(Step("data", f"Your Daedalus files: {p}", str(p)))
    if remove_program:
        if unins is not None:
            steps.append(Step("program", "Daedalus program (DaedalusSetup's uninstaller)", str(unins),
                              action="uninstaller"))
        elif is_checkout(root):
            steps.append(Step("program", f"Program folder {root} — a git checkout, left as it is", str(root),
                              action="skip"))
        else:
            steps.append(Step("program", f"Program folder {root} (after Daedalus closes)", str(root), action="later"))
    return steps


def _rm(p: Path):
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    elif p.exists() or p.is_symlink():
        p.unlink()


def _links() -> list[str]:
    out = []
    try:
        from . import claude_link
        out += [f"Claude Desktop: {x}" for x in claude_link.disconnect()]
    except Exception as e:  # noqa: BLE001
        out.append(f"Claude Desktop: {e}")
    try:
        from . import ai_apps
        for key, name, _what, _fmt in ai_apps.APPS:
            try:
                if ai_apps.status(key):
                    ai_apps.disconnect(key)
                    out.append(name)
            except Exception as e:  # noqa: BLE001
                out.append(f"{name}: {e}")
    except Exception as e:  # noqa: BLE001
        out.append(f"AI apps: {e}")
    return out


def _registry():
    import winreg
    for key in (r"Software\Classes\Daedalus.Part\shell\open\command", r"Software\Classes\Daedalus.Part\shell\open",
                r"Software\Classes\Daedalus.Part\shell", r"Software\Classes\Daedalus.Part\DefaultIcon",
                r"Software\Classes\Daedalus.Part"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            pass
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\.daedalus", 0, winreg.KEY_ALL_ACCESS)
        v, _t = winreg.QueryValueEx(k, "")
        winreg.CloseKey(k)
        if v == "Daedalus.Part":
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\.daedalus")
    except FileNotFoundError:
        pass


def _clear_settings():
    from PySide6.QtCore import QSettings
    s = QSettings("Daedalus", "Daedalus")
    s.clear()
    s.sync()
    for org in ("Strata", "Holocron"):                 # names older versions used
        o = QSettings(org, org)
        if o.allKeys():
            o.clear()
            o.sync()


def delete_later_script(folder: Path, pid: int | None = None) -> tuple[list[str], Path]:
    """A small script that waits for this process to end, then deletes the folder (a running program can't
    delete its own files on Windows)."""
    pid = pid or os.getpid()
    d = Path(tempfile.mkdtemp(prefix="daedalus-uninstall-"))
    if sys.platform == "win32":
        s = d / "remove.cmd"
        s.write_text(
            "@echo off\r\n"
            f":wait\r\ntasklist /FI \"PID eq {pid}\" 2>NUL | find \"{pid}\" >NUL && (timeout /t 1 /nobreak >NUL & "
            "goto wait)\r\n"
            f"rmdir /s /q \"{folder}\"\r\n"
            "(goto) 2>nul & del \"%~f0\"\r\n", encoding="ascii", errors="replace")
        return ["cmd.exe", "/c", str(s)], s
    s = d / "remove.sh"
    s.write_text(f"#!/bin/sh\nwhile kill -0 {pid} 2>/dev/null; do sleep 1; done\nrm -rf '{folder}'\nrm -f \"$0\"\n")
    s.chmod(0o755)
    return ["/bin/sh", str(s)], s


def run(steps: list[Step], popen=subprocess.Popen) -> list[Step]:
    """Carry out a plan. The program folder (or the setup uninstaller) is left to a process that runs after
    Daedalus quits — call this, then quit."""
    for st in steps:
        try:
            if st.action == "delete":
                _rm(Path(st.path))
            elif st.action == "links":
                st.extra["apps"] = _links()
            elif st.action == "registry":
                _registry()
            elif st.action == "settings":
                _clear_settings()
            elif st.action == "uninstaller":
                popen([st.path])                       # Inno Setup asks for confirmation itself
            elif st.action == "later":
                cmd, _s = delete_later_script(Path(st.path))
                kw = {"creationflags": 0x00000008 | 0x00000200} if sys.platform == "win32" else \
                    {"start_new_session": True}
                popen(cmd, **kw)
            elif st.action == "skip":
                continue
            st.done = True
        except Exception as e:  # noqa: BLE001
            st.error = f"{e.__class__.__name__}: {e}"
    return steps


def describe(steps: list[Step]) -> str:
    groups = {"links": "AI apps and CAD links", "caches": "Caches", "windows": "Shortcuts and file type",
              "settings": "Settings", "data": "Your Daedalus files", "program": "Program"}
    lines = []
    for g, title in groups.items():
        items = [s for s in steps if s.group == g]
        if items:
            lines.append(title)
            lines += [f"  • {s.what}" for s in items]
    lines.append("Kept: your parts, drawings, DIMS data and Documents/DIMS, Ollama and its models.")
    return "\n".join(lines)


def cli(argv: list[str]) -> int:
    keep = "--keep-settings" in argv
    data = "--delete-data" in argv
    steps = plan(keep_settings=keep, delete_data=data)
    print("Uninstall Daedalus:\n" + describe(steps))
    if "--yes" not in argv:
        try:
            if input("\nGo ahead? [y/N] ").strip().lower() not in ("y", "yes"):
                print("Nothing changed.")
                return 1
        except EOFError:
            return 1
    for s in run(steps):
        print(("✓ " if s.done else "✗ ") + s.what + (f" — {s.error}" if s.error else "")
              + (f" ({', '.join(s.extra['apps'])})" if s.extra.get("apps") else ""))
    print("Done." + (" The program folder is removed in a moment." if any(s.action == "later" and s.done
                                                                         for s in steps) else ""))
    return 0 if all(s.done or s.action == "skip" for s in steps) else 2
