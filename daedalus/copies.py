"""Find and remove every copy of Daedalus on this computer: Help ▸ Remove copies of Daedalus…, or
python -m daedalus --remove-copies [--list] [--all] [--include-checkouts] [--include-downloads] [--yes].

A copy is any folder holding the Daedalus program (daedalus/__init__.py with a version — DaedalusSetup installs,
install.ps1 / zip extractions, git checkouts, old Strata CAD folders), a pip-installed daedalus package, or a
downloaded zip / DaedalusSetup installer. Folders go to the Recycle Bin (Windows) so a mistake can be undone;
DaedalusSetup installs run their own uninstaller. Shortcuts that point into a removed copy go too.

This copy (the one running) is only removed with all=True, and then through the full uninstaller
(daedalus.uninstall), which also takes Daedalus out of the AI apps and clears its settings.
Never touched: your parts, drawings, DIMS data, Documents/Daedalus, ~/.daedalus.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".venv", "venv", "site-packages", "AppData", "Library",
             "$Recycle.Bin", "System Volume Information", "Windows", ".cache", ".npm", ".cargo", ".rustup",
             ".conda", "anaconda3", "miniconda3", ".vscode", ".gradle", ".m2", "OneDriveTemp", "proc", "sys",
             "dev", "snap", "usr", "bin", "lib", "lib64", "opt", "etc", "var", "tmp", "Applications", "Volumes"}
DRIVE_SKIP = {"Users", "ProgramData", "Program Files", "Program Files (x86)", "PerfLogs", "Recovery"}
VER_RE = re.compile(r"__version__\s*=\s*[\"']([^\"']+)[\"']")
DOWNLOAD_RE = re.compile(r"^(daedalus(-main)?|strata(-main)?)( ?\(\d+\))?\.zip$|^DaedalusSetup-[\d.]+\.exe$|"
                         r"^Daedalus-[\d.]+(-win64|-portable)?\.zip$", re.I)


@dataclass
class Copy:
    path: str
    kind: str                       # setup | folder | checkout | pip | download | strata
    version: str = ""
    size: int = 0
    modified: float = 0.0
    current: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return {"setup": "Installed (DaedalusSetup)", "folder": "Program folder", "checkout": "Git checkout",
                "pip": "pip package", "download": "Downloaded installer / zip",
                "strata": "Strata CAD (old name)"}.get(self.kind, self.kind)

    def to_dict(self) -> dict:
        return {"path": self.path, "kind": self.kind, "label": self.label, "version": self.version,
                "size_mb": round(self.size / 1e6, 1), "modified": time.strftime("%Y-%m-%d", time.localtime(
                    self.modified)) if self.modified else "", "current": self.current}


def current_root() -> Path:
    from .updater import root
    return root().resolve()


def _version(pkg: Path) -> str:
    try:
        m = VER_RE.search((pkg / "__init__.py").read_text(encoding="utf-8", errors="replace")[:4000])
        return m.group(1) if m else ""
    except OSError:
        return ""


def _is_program(d: Path) -> tuple[str, str] | None:
    """(kind, version) when d is a Daedalus program folder."""
    pkg = d / "daedalus"
    if (pkg / "__init__.py").is_file() and ((pkg / "core").is_dir() or (pkg / "ui").is_dir()):
        v = _version(pkg)
        if not v:
            return None
        if (d / ".git").exists():
            return "checkout", v
        if any(d.glob("unins*.exe")) and (d / "Daedalus.exe").exists():
            return "setup", v
        return "folder", v
    spkg = d / "strata"
    if (spkg / "__init__.py").is_file() and (spkg / "core").is_dir() and not (d / "daedalus").exists():
        return "strata", _version(spkg) or "?"
    return None


def _size(p: Path, limit: int = 60000) -> int:
    if p.is_file():
        try:
            return p.stat().st_size
        except OSError:
            return 0
    total, n = 0, 0
    for dp, dns, fns in os.walk(p):
        for f in fns:
            try:
                total += os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                pass
            n += 1
            if n > limit:
                return total
    return total


def _mtime(p: Path) -> float:
    try:
        q = p / "daedalus" / "__init__.py" if p.is_dir() else p
        return (q if q.exists() else p).stat().st_mtime
    except OSError:
        return 0.0


def default_roots() -> list[tuple[Path, int]]:
    """(folder, depth) to search: the user's folders, program folders and drive roots — not the whole disk."""
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    out = [(home, 5)]
    for env in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        if os.environ.get(env):
            out.append((Path(os.environ[env]), 5))
    if sys.platform == "win32":
        la = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        out += [(la / "Programs", 2)]
        for env in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
            if os.environ.get(env):
                out.append((Path(os.environ[env]), 2))
        import string
        for letter in string.ascii_uppercase[2:]:
            r = Path(f"{letter}:\\")
            if r.exists():
                out.append((r, 3))
    else:
        out += [(Path("/opt"), 2)]
    seen, res = set(), []
    for p, dep in out:
        try:
            k = str(p.resolve()).lower()
        except OSError:
            continue
        if k not in seen and p.exists():
            seen.add(k)
            res.append((p, dep))
    return res


def _site_dirs() -> list[Path]:
    dirs = set()
    import site
    try:
        for p in site.getsitepackages() + [site.getusersitepackages()]:
            dirs.add(Path(p))
    except Exception:  # noqa: BLE001
        pass
    if sys.platform == "win32":
        la = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        ra = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        for base in (la / "Programs" / "Python", ra / "Python"):
            dirs.update(base.glob("Python3*/site-packages"))
            dirs.update(base.glob("Python3*/Lib/site-packages"))
        for env in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(env):
                dirs.update(Path(os.environ[env]).glob("Python3*/Lib/site-packages"))
    return [d for d in dirs if d.is_dir()]


def find(roots=None, downloads: bool = True, pip: bool = True, sizes: bool = True, progress=None,
         cancel=lambda: False) -> list[Copy]:
    """Every copy found, the running one marked current, newest first."""
    me = current_root()
    found: dict[str, Copy] = {}

    def add(c: Copy):
        k = os.path.normcase(str(Path(c.path).resolve()))
        if k not in found:
            c.current = Path(c.path).resolve() == me
            found[k] = c

    for root, depth in (roots if roots is not None else default_roots()):
        stack = [(Path(root), 0)]
        while stack:
            if cancel():
                return list(found.values())
            d, lv = stack.pop()
            if progress:
                progress(str(d))
            try:
                hit = _is_program(d)
            except OSError:
                hit = None
            if hit:
                add(Copy(str(d), hit[0], hit[1]))
                continue                                    # don't look inside a copy
            if lv >= depth:
                continue
            try:
                entries = list(os.scandir(d))
            except OSError:
                continue
            for e in entries:
                try:
                    if e.is_dir(follow_symlinks=False):
                        if e.name in SKIP_DIRS or e.name.startswith(".") or (lv == 0 and d.anchor == str(d) and
                                                                              e.name in DRIVE_SKIP):
                            continue
                        stack.append((Path(e.path), lv + 1))
                    elif downloads and DOWNLOAD_RE.match(e.name) and e.is_file():
                        add(Copy(e.path, "download", _guess_ver(e.name)))
                except OSError:
                    continue
    if pip:
        for sp in _site_dirs():
            pkg = sp / "daedalus"
            if (pkg / "__init__.py").is_file() and Path(sp).resolve() != me:
                infos = sorted(sp.glob("daedalus-*.dist-info")) + sorted(sp.glob("daedalus-*.egg-info"))
                if infos or (pkg / "core").is_dir():
                    add(Copy(str(pkg), "pip", _version(pkg), extra={"meta": [str(i) for i in infos]}))
    if me.exists() and os.path.normcase(str(me)) not in found:
        hit = _is_program(me)
        if hit:
            add(Copy(str(me), hit[0], hit[1]))
    out = list(found.values())
    for c in out:
        p = Path(c.path)
        c.modified = _mtime(p)
        if sizes:
            c.size = _size(p) + sum(_size(Path(m)) for m in c.extra.get("meta", []))
    from .updater import vtuple
    out.sort(key=lambda c: (not c.current, c.kind == "download", tuple(-x for x in vtuple(c.version)), c.path))
    return out


def _guess_ver(name: str) -> str:
    m = re.search(r"(\d+\.\d+(?:\.\d+)*)", name)
    return m.group(1) if m else ""


def default_selection(copies: list[Copy], include_checkouts=False, include_downloads=False) -> list[Copy]:
    """What 'remove the other copies' picks: everything except this copy, git checkouts and downloads."""
    return [c for c in copies if not c.current and (include_checkouts or c.kind != "checkout")
            and (include_downloads or c.kind != "download")]


# ---------------------------------------------------------------------------------------------------- remove
def recycle(p: Path) -> str:
    """Send to the Recycle Bin (Windows) / trash; delete outright when there is none. Returns 'recycled' or
    'deleted'."""
    p = Path(p)
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class SHFILEOPSTRUCTW(ctypes.Structure):
                _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                            ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort),
                            ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                            ("lpszProgressTitle", wintypes.LPCWSTR)]
            op = SHFILEOPSTRUCTW(None, 3, str(p) + "\0", None, 0x0040 | 0x0010 | 0x0400 | 0x0004, False, None,
                                 None)     # FO_DELETE: ALLOWUNDO | NOCONFIRMATION | NOERRORUI | SILENT
            r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
            if r == 0 and not p.exists():
                return "recycled"
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            from send2trash import send2trash      # optional
            send2trash(str(p))
            return "recycled"
        except Exception:  # noqa: BLE001
            pass
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    elif p.exists() or p.is_symlink():
        p.unlink()
    return "deleted"


def shortcuts() -> list[Path]:
    out = []
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        dirs = [Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop",
                appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"]
        for d in dirs:
            if d.exists():
                out += [p for p in d.rglob("*.lnk") if "daedalus" in p.name.lower() or "strata" in p.name.lower()
                        or "daedalus" in p.parent.name.lower()]
    else:
        for d in (Path.home() / ".local" / "share" / "applications", Path.home() / "Desktop"):
            if d.exists():
                out += [p for p in d.glob("*.desktop") if "daedalus" in p.name.lower()]
    return out


def shortcut_target(lnk: Path) -> str:
    if lnk.suffix.lower() == ".desktop":
        try:
            txt = lnk.read_text(errors="replace")
            m = re.search(r"^(?:Path|Exec)=(.*)$", txt, re.M)
            return m.group(1) if m else ""
        except OSError:
            return ""
    try:
        ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($args[0]);"
              "Write-Output ($s.TargetPath + '|' + $s.WorkingDirectory + '|' + $s.Arguments)")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps, str(lnk)],
                           capture_output=True, text=True, timeout=15,
                           creationflags=0x08000000 if sys.platform == "win32" else 0)
        return r.stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def remove(copies: list[Copy], popen=subprocess.Popen, shortcut_target=shortcut_target) -> list[dict]:
    """Remove the given copies (never the running one — use the uninstaller for that). Returns per-copy results."""
    res = []
    gone = []
    for c in copies:
        r = {"path": c.path, "kind": c.kind, "ok": False, "how": "", "error": ""}
        try:
            if c.current:
                raise RuntimeError("this is the copy you're running — use Uninstall Daedalus for it")
            p = Path(c.path)
            if c.kind == "setup":
                unins = sorted(p.glob("unins*.exe"))
                if not unins:
                    raise RuntimeError("its uninstaller is missing")
                popen([str(unins[-1]), "/SILENT", "/NORESTART"])
                r["how"] = "its uninstaller is running"
            elif c.kind == "pip":
                for m in c.extra.get("meta", []):
                    if Path(m).exists():
                        recycle(Path(m))
                r["how"] = recycle(p)
            else:
                r["how"] = recycle(p)
            r["ok"] = True
            if c.kind != "download":
                gone.append(os.path.normcase(str(p)))
        except Exception as e:  # noqa: BLE001
            r["error"] = f"{e}"
        res.append(r)
    if gone:                                                  # shortcuts that point into a removed copy
        for lnk in shortcuts():
            t = os.path.normcase(shortcut_target(lnk) or "")
            if t and any(g in t for g in gone):
                try:
                    lnk.unlink()
                    res.append({"path": str(lnk), "kind": "shortcut", "ok": True, "how": "deleted", "error": ""})
                except OSError as e:
                    res.append({"path": str(lnk), "kind": "shortcut", "ok": False, "how": "", "error": str(e)})
    return res


def cli(argv: list[str]) -> int:
    print("Looking for copies of Daedalus…")
    copies = find()
    if not copies:
        print("None found.")
        return 0
    for i, c in enumerate(copies, 1):
        print(f"{i:>3}. {c.label:<27} v{c.version or '?':<9} {c.size / 1e6:>7.1f} MB  {c.path}"
              + ("   ← this copy" if c.current else ""))
    if "--list" in argv:
        return 0
    pick = default_selection(copies, "--include-checkouts" in argv, "--include-downloads" in argv)
    if not pick and "--all" not in argv:
        print("\nNo other copies to remove.")
        return 0
    print("\nRemove:" + "".join(f"\n  • {c.path}" for c in pick)
          + ("\n  • this copy, through Uninstall Daedalus" if "--all" in argv else ""))
    if "--yes" not in argv:
        try:
            if input("Go ahead? Folders go to the Recycle Bin. [y/N] ").strip().lower() not in ("y", "yes"):
                print("Nothing changed.")
                return 1
        except EOFError:
            return 1
    out = remove(pick)
    for r in out:
        print(("✓ " if r["ok"] else "✗ ") + r["path"] + (f" — {r['how']}" if r["how"] else "")
              + (f" — {r['error']}" if r["error"] else ""))
    if "--all" in argv:
        from .uninstall import cli as _un
        return _un(["--yes"] if "--yes" in argv else [])
    return 0 if all(r["ok"] for r in out) else 2
