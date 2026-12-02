"""Macros: record what you do to a part as a Python script, replay it on any part, bind it to a key.

Recording watches the document's own operations — every feature added, edited, deleted or renamed, objects,
layers, mates, materials, studies, imports — whether they came from the ribbon, the Inspector, a dialog or Icarus.
The script calls the same methods:

    doc.add("extrude", {"sketch": "Sketch1", "depth": 10.0}, name="Extrude1")
    doc.set_material("Aluminum 6061-T6")

Replaying runs the script with doc (the open part), dims (the inventory), ui (the window), run(tool, args) (any
Icarus tool) and plugins, as one undo step.
Macros live in Documents/Daedalus/macros/*.py. Qt-free.
"""
from __future__ import annotations

import functools
import inspect
import json
import os
import re
import time
from pathlib import Path

SKIP_KW = {"checkpoint", "rebuild"}
ALWAYS = {"add", "edit", "delete", "rename", "suppress", "unsuppress", "set_material", "set_units", "set_variable",
          "add_equation", "set_dimension", "import_file", "insert_part", "insert_part_file", "set_export_options",
          "configuration", "set_drawing"}
NEVER = {"apply_frame", "checkpoint", "undo", "redo", "save", "export", "snapshot_to", "subscribe"}


def macro_dir() -> Path:
    return Path(os.environ.get("DAEDALUS_MACROS") or
                Path(os.path.expanduser("~")) / "Documents" / "Daedalus" / "macros")


def recordable(doc_cls) -> list[str]:
    """Public Document methods that change the part: those taking checkpoint=, plus a few named ones."""
    out = []
    for name, fn in inspect.getmembers(doc_cls, predicate=inspect.isfunction):
        if name.startswith("_") or name in NEVER:
            continue
        try:
            params = inspect.signature(fn).parameters
        except (TypeError, ValueError):
            continue
        if "checkpoint" in params or name in ALWAYS:
            out.append(name)
    return sorted(out)


def _lit(v) -> str:
    """A Python literal for a recorded argument (numpy numbers → float, paths → str, odd objects → repr)."""
    try:
        import numpy as np
        if isinstance(v, np.generic):
            v = v.item()
        elif isinstance(v, np.ndarray):
            v = v.tolist()
    except ImportError:
        pass
    if isinstance(v, Path):
        v = str(v)
    if isinstance(v, (dict, list, tuple)):
        try:
            return repr(json.loads(json.dumps(v)) if not isinstance(v, tuple) else tuple(json.loads(json.dumps(v))))
        except (TypeError, ValueError):
            pass
    if isinstance(v, (str, int, float, bool, type(None), dict, list, tuple)):
        return repr(v)
    return repr(str(v))


def call_line(method: str, args: tuple, kwargs: dict) -> str:
    parts = [_lit(a) for a in args] + [f"{k}={_lit(v)}" for k, v in kwargs.items() if k not in SKIP_KW]
    return f"doc.{method}({', '.join(parts)})"


class Recorder:
    """Wraps a Document instance's mutating methods while recording; only outermost calls are written."""

    def __init__(self, doc):
        self.doc = doc
        self.lines: list[str] = []
        self.active = False
        self._depth = 0
        self._orig: dict = {}
        self.started = 0.0

    def start(self):
        if self.active:
            return
        self.lines, self.active, self.started = [], True, time.time()
        for name in recordable(type(self.doc)):
            orig = getattr(self.doc, name)
            self._orig[name] = orig
            setattr(self.doc, name, self._wrap(name, orig))

    def _wrap(self, name, orig):
        @functools.wraps(orig)
        def w(*a, **kw):
            outer = self._depth == 0
            self._depth += 1
            try:
                r = orig(*a, **kw)
            finally:
                self._depth -= 1
            if outer and self.active:
                self.lines.append(call_line(name, a, kw))
            return r
        return w

    def stop(self) -> list[str]:
        for name, orig in self._orig.items():
            try:
                delattr(self.doc, name)          # back to the class method
            except AttributeError:
                setattr(self.doc, name, orig)
        self._orig.clear()
        self.active = False
        return list(self.lines)

    def script(self, name: str = "Macro") -> str:
        return render(name, self.lines)


def render(name: str, lines: list[str]) -> str:
    body = "\n".join(lines) if lines else "pass  # nothing was recorded"
    return (f'"""{name} — a Daedalus macro recorded {time.strftime("%Y-%m-%d %H:%M")}.\n\n'
            "Available: doc (the open part), dims (the inventory), ui (the window), run(tool, args) (any Icarus "
            'tool), plugins.\n"""\n' + body + "\n")


def safe_name(name: str) -> str:
    n = re.sub(r"[^A-Za-z0-9 _\-]+", "", name).strip() or "Macro"
    return n[:60]


def save(name: str, text: str, folder: Path | None = None) -> Path:
    d = Path(folder) if folder else macro_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{safe_name(name)}.py"
    p.write_text(text, encoding="utf-8")
    return p


def list_macros(folder: Path | None = None) -> list[Path]:
    d = Path(folder) if folder else macro_dir()
    return sorted(d.glob("*.py")) if d.is_dir() else []


def namespace(doc=None, inv=None, window=None, executor=None) -> dict:
    from . import plugins

    def run(tool, args=None):
        if executor is None:
            raise RuntimeError("No tool runner here")
        out, err = executor.run(tool, dict(args or {}))
        if err:
            raise RuntimeError(out)
        try:
            return json.loads(out)
        except (TypeError, ValueError):
            return out
    return {"doc": doc, "dims": inv, "ui": window, "run": run, "plugins": plugins, "__name__": "__macro__"}


def run_text(text: str, doc=None, inv=None, window=None, executor=None, filename="<macro>") -> dict:
    """Run a macro as one undo step (when doc is given). Returns the namespace it ran in."""
    ns = namespace(doc, inv, window, executor)
    code = compile(text, filename, "exec")
    if doc is not None and hasattr(doc, "checkpoint"):
        doc.checkpoint()
        doc._suspend_cp = getattr(doc, "_suspend_cp", 0) + 1
        try:
            exec(code, ns)
        finally:
            doc._suspend_cp -= 1
            try:
                doc._emit()
            except Exception:  # noqa: BLE001
                pass
    else:
        exec(code, ns)
    return ns


def run_file(path, **kw) -> dict:
    p = Path(path)
    return run_text(p.read_text(encoding="utf-8"), filename=str(p), **kw)


# ------------------------------------------------------------------ key bindings: {"Name.py": "Ctrl+Alt+1"}
def bindings() -> dict:
    from .plugins import setting
    try:
        v = json.loads(setting("macros/keys", "{}") or "{}")
        return v if isinstance(v, dict) else {}
    except (TypeError, ValueError):
        return {}


def bind(file_name: str, keys: str):
    from .plugins import set_setting
    b = bindings()
    if keys:
        b = {k: v for k, v in b.items() if v != keys}     # one macro per key
        b[file_name] = keys
    else:
        b.pop(file_name, None)
    set_setting("macros/keys", json.dumps(b))
