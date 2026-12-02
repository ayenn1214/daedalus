"""3D printing: open the part in your slicer, slice with PrusaSlicer's command line, and send G-code to OctoPrint or
Moonraker (Klipper / Mainsail / Fluidd) printers, with their job status.

Slicers: PrusaSlicer, OrcaSlicer, Bambu Studio, UltiMaker Cura — found in their usual install folders (or set the
program in Settings ▸ 3D printing). The part goes over as 3MF (millimetres, names kept).
Printers (Tools ▸ Shop floor ▸ 3D printing… ▸ Printers):
  octoprint   http://octopi.local  + the API key (OctoPrint ▸ Settings ▸ Application Keys)
  moonraker   http://mainsailos.local (or :7125)  + an API key if Moonraker requires one
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import LinkError, http, json_setting, multipart, set_json_setting, setting

SLICERS = {
    "prusaslicer": ("PrusaSlicer", [r"Prusa3D\PrusaSlicer\prusa-slicer.exe", r"Prusa3D\PrusaSlicer\prusa-slicer-console.exe"],
                    ["/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer", "/usr/bin/prusa-slicer"]),
    "orcaslicer": ("OrcaSlicer", [r"OrcaSlicer\orca-slicer.exe"],
                   ["/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer", "/usr/bin/orca-slicer"]),
    "bambustudio": ("Bambu Studio", [r"Bambu Studio\bambu-studio.exe"],
                    ["/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"]),
    "cura": ("UltiMaker Cura", ["UltiMaker Cura*\\UltiMaker-Cura.exe", "Ultimaker Cura*\\Ultimaker-Cura.exe"],
             ["/Applications/UltiMaker Cura.app/Contents/MacOS/UltiMaker-Cura"]),
}
KINDS = {"octoprint": "OctoPrint", "moonraker": "Moonraker (Klipper)"}


def find_slicer(key: str) -> str:
    own = str(setting(f"printing/{key}", "") or "")
    if own and Path(own).exists():
        return own
    label, win, other = SLICERS[key]
    if sys.platform == "win32":
        for root in filter(None, (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"))):
            for rel in win:
                if "*" in rel:
                    head, tail = rel.split("\\", 1)
                    for d in sorted(Path(root).glob(head), reverse=True):
                        if (d / tail).exists():
                            return str(d / tail)
                elif (Path(root) / rel).exists():
                    return str(Path(root) / rel)
        return ""
    return next((p for p in other if Path(p).exists()), "")


def slicers() -> dict:
    return {k: (SLICERS[k][0], find_slicer(k)) for k in SLICERS}


def export_for_print(doc, fmt: str = "3mf", out_dir: str | None = None) -> Path:
    if not getattr(getattr(doc, "result", None), "bodies", None):
        raise LinkError("Nothing modelled to print")
    stem = Path(doc.path).stem if getattr(doc, "path", None) else "part"
    d = Path(out_dir or tempfile.mkdtemp(prefix="print-"))
    out = d / f"{stem}.{fmt}"
    doc.export(str(out))
    return out


def open_in_slicer(path, key: str, popen=subprocess.Popen) -> str:
    exe = find_slicer(key)
    if not exe:
        raise LinkError(f"{SLICERS[key][0]} wasn't found — set its program in Settings ▸ 3D printing")
    popen([exe, str(path)])
    return exe


def slice_prusa(model, profile_ini: str, out: str | None = None, run=subprocess.run) -> Path:
    """PrusaSlicer's command line: model + an exported config bundle (.ini) → G-code."""
    exe = find_slicer("prusaslicer")
    if not exe:
        raise LinkError("PrusaSlicer wasn't found")
    if not profile_ini or not Path(profile_ini).exists():
        raise LinkError("Choose a PrusaSlicer profile (.ini — PrusaSlicer ▸ File ▸ Export ▸ Export Config)")
    console = Path(exe).with_name("prusa-slicer-console.exe")
    exe = str(console) if console.exists() else exe
    out = Path(out or Path(model).with_suffix(".gcode"))
    r = run([exe, "--export-gcode", "--load", str(profile_ini), "--output", str(out), str(model)],
            capture_output=True, text=True, timeout=600)
    if r.returncode or not out.exists():
        raise LinkError("PrusaSlicer couldn't slice it: " + ((r.stderr or r.stdout or "").strip()[-400:] or "failed"))
    return out


# ------------------------------------------------------------------ printers
def printers() -> list[dict]:
    v = json_setting("printing/printers", [])
    return v if isinstance(v, list) else []


def save_printers(lst):
    set_json_setting("printing/printers", lst)


class OctoPrint:
    def __init__(self, cfg, http_fn=http):
        self.base = cfg.get("url", "").rstrip("/")
        self.key = cfg.get("key", "")
        self._http = http_fn
        if not self.base:
            raise LinkError("The printer has no address")

    def _h(self):
        return {"X-Api-Key": self.key} if self.key else {}

    def upload(self, path, start: bool = False) -> dict:
        body, ctype = multipart({"select": "true", "print": "true" if start else "false"}, {"file": path})
        r = self._http("POST", f"{self.base}/api/files/local", body, self._h(), timeout=300, content_type=ctype)
        return {"file": Path(path).name, "started": start, "done": bool((r or {}).get("done", True))
                if isinstance(r, dict) else True}

    def status(self) -> dict:
        r = self._http("GET", f"{self.base}/api/job", headers=self._h(), timeout=10)
        r = r if isinstance(r, dict) else {}
        prog = (r.get("progress") or {})
        left = prog.get("printTimeLeft")
        return {"state": r.get("state", "?"), "file": ((r.get("job") or {}).get("file") or {}).get("name") or "",
                "progress": round(float(prog.get("completion") or 0), 1), "left_min": round(left / 60) if left else None}


class Moonraker:
    def __init__(self, cfg, http_fn=http):
        self.base = cfg.get("url", "").rstrip("/")
        self.key = cfg.get("key", "")
        self._http = http_fn
        if not self.base:
            raise LinkError("The printer has no address")

    def _h(self):
        return {"X-Api-Key": self.key} if self.key else {}

    def upload(self, path, start: bool = False) -> dict:
        body, ctype = multipart({"root": "gcodes", "print": "true" if start else "false"}, {"file": path})
        r = self._http("POST", f"{self.base}/server/files/upload", body, self._h(), timeout=300, content_type=ctype)
        return {"file": Path(path).name, "started": bool((r or {}).get("print_started", start))
                if isinstance(r, dict) else start, "done": True}

    def status(self) -> dict:
        r = self._http("GET", f"{self.base}/printer/objects/query?print_stats&display_status", headers=self._h(),
                       timeout=10)
        st = (((r or {}).get("result") or {}).get("status") or {}) if isinstance(r, dict) else {}
        ps, ds = st.get("print_stats") or {}, st.get("display_status") or {}
        return {"state": str(ps.get("state", "?")).title(), "file": ps.get("filename", ""),
                "progress": round(float(ds.get("progress") or 0) * 100, 1), "left_min": None}


def connect(cfg: dict, **kw):
    if cfg.get("kind") == "octoprint":
        return OctoPrint(cfg, **kw)
    if cfg.get("kind") == "moonraker":
        return Moonraker(cfg, **kw)
    raise LinkError(f"Unknown printer type {cfg.get('kind')}")


def describe(st: dict) -> str:
    s = f"{st.get('state')}"
    if st.get("file"):
        s += f" · {st['file']}"
    if st.get("progress"):
        s += f" · {st['progress']:g}%"
    if st.get("left_min"):
        s += f" · {st['left_min']} min left"
    return s
