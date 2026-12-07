"""Circuit files (.dcircuit): circuits on their own, without a 3D model.

A .dcircuit is JSON: {"format": "daedalus-circuit", "version": 1, "circuits": [<Circuit.to_dict()>, ...]}.
The Circuits module (light window) works on a CircuitDoc; the 3D workspace keeps circuits in the .daedalus document
and can import / export .dcircuit files.
"""
from __future__ import annotations

import json
from pathlib import Path

EXT = ".dcircuit"
FORMAT = "daedalus-circuit"
FILTER = "Daedalus circuits (*.dcircuit);;All files (*)"


class CircuitDoc:
    """Minimal document for circuits only: the same ext["circuits"] store the 3D document uses."""

    def __init__(self, path: str | Path | None = None):
        self.ext: dict = {"circuits": []}
        self.path: Path | None = None
        self.dirty = False
        if path:
            self.ext["circuits"] = read(path)
            self.path = Path(path)

    @property
    def title(self) -> str:
        return self.path.stem if self.path else "Untitled"

    def save(self, path: str | Path | None = None) -> Path:
        p = Path(path or self.path)
        if p.suffix.lower() != EXT:
            p = p.with_suffix(EXT)
        write(p, self.ext.get("circuits", []))
        self.path = p
        self.dirty = False
        return p


def read(path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and data.get("format") == FORMAT:
        return list(data.get("circuits") or [])
    if isinstance(data, dict) and "parts" in data and "name" in data:      # a single circuit dict
        return [data]
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    raise ValueError(f"{Path(path).name} is not a Daedalus circuit file")


def write(path, circuits: list[dict]) -> Path:
    p = Path(path)
    p.write_text(json.dumps({"format": FORMAT, "version": 1, "circuits": list(circuits)}, indent=1),
                 encoding="utf-8")
    return p


def export_from(doc, path, names=None) -> Path:
    """Write the document's circuits (all, or the named ones) to a .dcircuit file."""
    cs = (getattr(doc, "ext", {}) or {}).get("circuits", [])
    if names:
        cs = [c for c in cs if c.get("name") in set(names)]
    if not cs:
        raise ValueError("No circuits to export")
    return write(path, cs)


def import_into(doc, path) -> list[str]:
    """Add the circuits in a .dcircuit file to a document; names that clash get a suffix. Returns the new names."""
    lst = doc.ext.setdefault("circuits", [])
    have = {c.get("name") for c in lst}
    out = []
    for d in read(path):
        d = json.loads(json.dumps(d))
        base = d.get("name") or "Circuit"
        name, i = base, 2
        while name in have:
            name = f"{base} ({i})"
            i += 1
        d["name"] = name
        have.add(name)
        lst.append(d)
        out.append(name)
    if hasattr(doc, "dirty"):
        doc.dirty = True
    return out
