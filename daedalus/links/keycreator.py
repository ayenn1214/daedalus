"""KeyCreator (Kubotek): an exchange-folder link.

KeyCreator has no automation interface Daedalus can drive from outside (its API is for C++ add-ins inside
KeyCreator), so the link works through two folders and KeyCreator's own STEP / IGES import and export:

  Send     Daedalus writes the part as STEP to  <exchange>/to KeyCreator/  and opens it in KeyCreator
           (KeyCreator.exe <file>, or the program Windows has for .step).
  Receive  In KeyCreator, File ▸ Save As / Export ▸ STEP (or IGES) into  <exchange>/from KeyCreator/ ;
           Daedalus opens the newest file — or, with Watch on, opens each new one as soon as it's written.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import LinkError, data_dir, setting

EXTS = (".step", ".stp", ".iges", ".igs")
EXE_NAMES = ("KeyCreator.exe", "KeyCreatorPro.exe", "ckd.exe")


def exchange() -> Path:
    d = Path(str(setting("keycreator/folder", "") or "") or data_dir("KeyCreator exchange"))
    for sub in ("to KeyCreator", "from KeyCreator"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def outbox() -> Path:
    return exchange() / "to KeyCreator"


def inbox() -> Path:
    return exchange() / "from KeyCreator"


def find_exe() -> str:
    exe = str(setting("keycreator/exe", "") or "")
    if exe and Path(exe).exists():
        return exe
    roots = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")]
    for r in filter(None, roots):
        base = Path(r) / "Kubotek"
        if not base.is_dir():
            continue
        for d in sorted(base.iterdir(), reverse=True):          # newest version first
            for n in EXE_NAMES:
                p = d / n
                if p.exists():
                    return str(p)
    return ""


def open_in_keycreator(path: str | Path, exe: str | None = None, popen=subprocess.Popen) -> str:
    path = str(path)
    exe = exe if exe is not None else find_exe()
    if exe:
        popen([exe, path])
        return exe
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606  (opens with the program Windows has for .step)
        return "default program"
    raise LinkError("KeyCreator wasn't found — set its program in Settings ▸ KeyCreator")


def send(doc, name: str | None = None, launch: bool = True, popen=subprocess.Popen) -> Path:
    if not getattr(getattr(doc, "result", None), "bodies", None):
        raise LinkError("Nothing modelled to send")
    stem = name or (Path(doc.path).stem if getattr(doc, "path", None) else "Daedalus part")
    out = outbox() / f"{stem}.step"
    doc.export(str(out))
    if launch:
        open_in_keycreator(out, popen=popen)
    return out


def incoming() -> list[Path]:
    d = inbox()
    return sorted((p for p in d.iterdir() if p.suffix.lower() in EXTS and p.is_file()),
                  key=lambda p: p.stat().st_mtime, reverse=True)


def newest() -> Path:
    files = incoming()
    if not files:
        raise LinkError(f"Nothing from KeyCreator yet — in KeyCreator export STEP or IGES into {inbox()}")
    return files[0]


class Watcher:
    """Call poll() on a timer: returns files that appeared or changed since the last poll and have stopped growing."""

    def __init__(self):
        self.seen = {p: (p.stat().st_mtime, p.stat().st_size) for p in incoming()}
        self.pending: dict = {}

    def poll(self) -> list[Path]:
        ready = []
        for p in incoming():
            try:
                sig = (p.stat().st_mtime, p.stat().st_size)
            except OSError:
                continue
            if self.seen.get(p) == sig:
                continue
            if self.pending.get(p) == sig:          # unchanged since the last poll → finished writing
                self.seen[p] = sig
                self.pending.pop(p, None)
                ready.append(p)
            else:
                self.pending[p] = sig
        return ready
