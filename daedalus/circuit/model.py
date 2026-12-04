"""A circuit: placed parts, wires, net labels and the board they go on.

Schematic coordinates are grid units (1 = 2.54 mm), y up. Nets come from geometry: wire ends and pins that touch,
points that land on a wire (T-junctions), and net labels / power ports with the same name. Wires that merely cross
do not connect. Circuits are stored in the document (doc.ext["circuits"]).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from . import parts as P

SI = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "meg": 1e6, "M": 1e6,
      "g": 1e9, "G": 1e9, "t": 1e12, "T": 1e12}


def parse_value(text, default: float = 0.0) -> float:
    """'4k7' → 4700, '100n' → 1e-7, '2.2uF' → 2.2e-6, '1meg' → 1e6, '5V' → 5, '8Ω' → 8."""
    if isinstance(text, (int, float)):
        return float(text)
    s = str(text or "").strip().replace("Ω", "").replace("ohm", "").replace("µ", "u")
    m = re.match(r"^\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*(meg|[fpnumkKMgGtT])?(\d*)", s)
    if not m:
        return default
    v = float(m.group(1))
    suf = m.group(2)
    if suf:
        mult = SI[suf]
        if m.group(3):                                    # 4k7 style
            v = float(f"{m.group(1)}.{m.group(3)}") if "." not in m.group(1) else v
        v *= mult
    return v


def fmt_value(v: float, unit: str = "") -> str:
    a = abs(v)
    for s, f in (("G", 1e9), ("M", 1e6), ("k", 1e3), ("", 1), ("m", 1e-3), ("µ", 1e-6), ("n", 1e-9), ("p", 1e-12)):
        if a >= f * 0.999 or s == "p":
            return f"{v / f:.4g}{s}{unit}"
    return f"{v:g}{unit}"


@dataclass
class Part:
    ref: str
    kind: str
    x: float
    y: float
    rot: int = 0                 # degrees CCW: 0, 90, 180, 270
    mirror: bool = False
    value: str = ""
    params: dict = field(default_factory=dict)
    pcb: dict = field(default_factory=dict)     # {x, y, rot, side: top|bottom} in board mm

    @property
    def defn(self) -> P.PartDef:
        return P.get(self.kind)

    def xf(self, px, py):
        if self.mirror:
            px = -px
        r = math.radians(self.rot)
        c, s = round(math.cos(r)), round(math.sin(r))
        return (self.x + px * c - py * s, self.y + px * s + py * c)

    def pin_points(self) -> list[tuple[str, str, float, float, str]]:
        return [(num, name, *self.xf(px, py), kind) for num, name, px, py, kind in self.defn.pins]

    def prm(self) -> dict:
        return {**self.defn.params, **(self.params or {})}

    def to_dict(self):
        return {"ref": self.ref, "kind": self.kind, "x": self.x, "y": self.y, "rot": self.rot, "mirror": self.mirror,
                "value": self.value, "params": self.params, "pcb": self.pcb}

    @classmethod
    def from_dict(cls, d):
        return cls(d["ref"], d["kind"], float(d["x"]), float(d["y"]), int(d.get("rot", 0)), bool(d.get("mirror")),
                   d.get("value", ""), dict(d.get("params") or {}), dict(d.get("pcb") or {}))


@dataclass
class Board:
    w: float = 80.0
    h: float = 60.0
    thickness: float = 1.6
    layers: int = 2
    clearance: float = 0.25
    track: float = 0.4
    via_drill: float = 0.6
    via_dia: float = 1.1
    corner_r: float = 2.0
    holes: list = field(default_factory=list)       # mounting holes [x, y, d]
    outline: list = field(default_factory=list)     # custom shape [[x, y], ...] (board mm, from a sketch); [] = rectangle
    cutouts: list = field(default_factory=list)     # internal cut-outs [[[x, y], ...], ...]
    source: str = ""                                # sketch the outline came from

    def shape(self):
        """The board as a shapely polygon (custom outline with cut-outs, or the rounded rectangle)."""
        from shapely.geometry import Polygon, box
        if self.outline and len(self.outline) >= 3:
            g = Polygon(self.outline, [c for c in self.cutouts if len(c) >= 3])
            return g if g.is_valid else g.buffer(0)
        g = box(0, 0, self.w, self.h)
        r = min(self.corner_r, self.w / 2 - 0.01, self.h / 2 - 0.01)
        return g.buffer(-r, join_style=1).buffer(r, 16) if r > 0 else g

    def to_dict(self):
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d):
        b = cls()
        for k, v in (d or {}).items():
            if hasattr(b, k):
                setattr(b, k, v)
        return b


@dataclass
class Circuit:
    name: str = "Circuit1"
    parts: list = field(default_factory=list)
    wires: list = field(default_factory=list)         # [[[x, y], [x, y], ...], ...]
    labels: list = field(default_factory=list)        # [{"name", "x", "y"}]
    notes: list = field(default_factory=list)         # [{"text", "x", "y"}]
    board: Board = field(default_factory=Board)
    traces: list = field(default_factory=list)        # [{"net", "layer", "width", "pts": [[x, y], ...]}]
    vias: list = field(default_factory=list)          # [{"net", "x", "y", "drill", "dia"}]
    sim: dict = field(default_factory=dict)           # last analysis settings

    # ------------------------------------------------------------ persistence
    def to_dict(self):
        return {"name": self.name, "parts": [p.to_dict() for p in self.parts], "wires": self.wires,
                "labels": self.labels, "notes": self.notes, "board": self.board.to_dict(), "traces": self.traces,
                "vias": self.vias, "sim": self.sim}

    @classmethod
    def from_dict(cls, d):
        return cls(d.get("name", "Circuit"), [Part.from_dict(p) for p in d.get("parts", [])],
                   [[list(map(float, pt)) for pt in w] for w in d.get("wires", [])], list(d.get("labels", [])),
                   list(d.get("notes", [])), Board.from_dict(d.get("board")), list(d.get("traces", [])),
                   list(d.get("vias", [])), dict(d.get("sim") or {}))

    # ------------------------------------------------------------ editing
    def part(self, ref: str) -> Part:
        for p in self.parts:
            if p.ref == ref:
                return p
        raise KeyError(f"No part {ref} in {self.name}")

    def next_ref(self, prefix: str) -> str:
        used = {p.ref for p in self.parts}
        if prefix.startswith("#"):
            i = 1
            while f"{prefix}{i}" in used:
                i += 1
            return f"{prefix}{i}"
        nums = [int(m.group(1)) for p in self.parts if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", p.ref))]
        return f"{prefix}{max(nums, default=0) + 1}"

    def add_part(self, kind: str, x: float, y: float, rot: int = 0, value: str | None = None, ref: str | None = None,
                 mirror: bool = False, **params) -> Part:
        d = P.get(kind)
        p = Part(ref or self.next_ref(d.prefix), kind, float(x), float(y), int(rot) % 360, mirror,
                 d.value if value is None else str(value), {k: v for k, v in params.items() if v is not None})
        if any(q.ref == p.ref for q in self.parts):
            raise ValueError(f"{p.ref} already exists")
        self.parts.append(p)
        return p

    def remove_part(self, ref: str):
        self.parts = [p for p in self.parts if p.ref != ref]

    def add_wire(self, pts):
        pts = [[float(a), float(b)] for a, b in pts]
        if len(pts) >= 2:
            self.wires.append(pts)
        return pts

    def pin_pos(self, ref: str, pin: str) -> tuple[float, float]:
        p = self.part(ref)
        for num, name, x, y, _k in p.pin_points():
            if pin in (num, name):
                return (x, y)
        raise KeyError(f"{ref} has no pin {pin} (pins: {', '.join(n for n, *_ in p.defn.pins)})")

    def connect(self, a: str, b: str):
        """Wire 'R1.2' to 'Q1.B'. Picks an L-shaped route (or a detour) that doesn't touch any other pin or wire."""
        ra, pa = a.split(".", 1)
        rb, pb = b.split(".", 1)
        x1, y1 = self.pin_pos(ra, pa)
        x2, y2 = self.pin_pos(rb, pb)
        start, end = (x1, y1), (x2, y2)
        others = [(x, y) for p in self.parts for _n, _nm, x, y, _k in p.pin_points()
                  if (abs(x - x1) > 1e-6 or abs(y - y1) > 1e-6) and (abs(x - x2) > 1e-6 or abs(y - y2) > 1e-6)]
        def touches(w):                                      # a wire already on the start's or end's net
            return any(_on_seg(px, py, w[i][0], w[i][1], w[i + 1][0], w[i + 1][1])
                       for px, py in (start, end) for i in range(len(w) - 1))
        segs = [(w[i], w[i + 1]) for w in self.wires if not touches(w) for i in range(len(w) - 1)]

        def clear(route):
            for (ax, ay), (bx, by) in zip(route, route[1:]):
                for ox, oy in others:
                    if _on_seg(ox, oy, ax, ay, bx, by):
                        return False
                for (cx, cy), (dx, dy) in segs:          # don't run along / onto an existing wire
                    for px, py in ((cx, cy), (dx, dy)):
                        if (px, py) not in (start, end) and _on_seg(px, py, ax, ay, bx, by):
                            return False
            for vx, vy in route[1:-1]:                       # a corner on a wire would join it (T-junction)
                for (cx, cy), (dx, dy) in segs:
                    if _on_seg(vx, vy, cx, cy, dx, dy):
                        return False
            return True
        cands = []
        if x1 == x2 or y1 == y2:
            cands.append([start, end])
        cands += [[start, (x2, y1), end], [start, (x1, y2), end]]
        for k in (1, 2, 3, 4, 6, 8):
            for dy in (k, -k):
                ym = max(y1, y2) + dy if dy > 0 else min(y1, y2) + dy
                cands.append([start, (x1, ym), (x2, ym), end])
            for dx in (k, -k):
                xm = max(x1, x2) + dx if dx > 0 else min(x1, x2) + dx
                cands.append([start, (xm, y1), (xm, y2), end])
        for r in cands:
            r = [list(pt) for i, pt in enumerate(r) if i == 0 or pt != r[i - 1]]
            if clear(r):
                return self.add_wire(r)
        # no clean route: join the two pins with net labels of the same name
        name = next((lb["name"] for lb in self.labels for px, py in (start, end)
                     if abs(lb["x"] - px) < 1e-6 and abs(lb["y"] - py) < 1e-6), f"{ra}_{pa}".replace("#", ""))
        for px, py in (start, end):
            if not any(lb["name"] == name and abs(lb["x"] - px) < 1e-6 and abs(lb["y"] - py) < 1e-6 for lb in self.labels):
                self.add_label(name, px, py)
        return []

    def add_label(self, name: str, x: float, y: float):
        self.labels.append({"name": name, "x": float(x), "y": float(y)})

    def annotate(self):
        """Renumber references by prefix, top-left to bottom-right."""
        groups: dict[str, list[Part]] = {}
        for p in self.parts:
            groups.setdefault(p.defn.prefix, []).append(p)
        for pre, ps in groups.items():
            ps.sort(key=lambda p: (-round(p.y), p.x))
            for i, p in enumerate(ps):
                p.ref = f"{pre}{i + 1}"

    # ------------------------------------------------------------ connectivity
    def nets(self) -> dict[str, list[tuple[str, str]]]:
        """{net name: [(ref, pin number), ...]} — every pin is in exactly one net."""
        return self._connectivity()[0]

    def pin_net(self) -> dict[tuple[str, str], str]:
        return self._connectivity()[1]

    def _connectivity(self):
        key = lambda x, y: (round(x * 1000), round(y * 1000))   # noqa: E731
        parent: dict = {}

        def find(a):
            parent.setdefault(a, a)
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        segs = []
        for w in self.wires:
            for (x1, y1), (x2, y2) in zip(w, w[1:]):
                union(key(x1, y1), key(x2, y2))
                segs.append((x1, y1, x2, y2))
        points = []                                     # (key, x, y)
        pins = []
        for p in self.parts:
            for num, _name, x, y, _k in p.pin_points():
                k = key(x, y)
                find(k)
                pins.append((p, num, k))
                points.append((k, x, y))
        for w in self.wires:
            for x, y in (w[0], w[-1]):
                points.append((key(x, y), x, y))
        for lb in self.labels:
            points.append((key(lb["x"], lb["y"]), lb["x"], lb["y"]))
        for k, x, y in points:                          # T-junctions: a point on a wire's span
            for x1, y1, x2, y2 in segs:
                if _on_seg(x, y, x1, y1, x2, y2):
                    union(k, key(x1, y1))
        named: dict[str, tuple] = {}
        for lb in self.labels:
            k = key(lb["x"], lb["y"])
            find(k)
            n = lb["name"]
            if n in named:
                union(k, named[n])
            else:
                named[n] = k
        names_of = {(p.ref, num): name for p in self.parts for num, name, *_ in p.defn.pins}
        for p, num, k in pins:                          # power ports and ground join by name
            m = p.defn.model
            n = "GND" if m == "GND" else (p.prm().get("net") if m == "NET" else None)
            if m == "MCU" and names_of.get((p.ref, num)) == "GND":
                n = "GND"                                # a board's GND pins are the 0 V reference
            if n:
                if n in named:
                    union(k, named[n])
                else:
                    named[n] = k
        names: dict = {}
        for n, k in named.items():
            names.setdefault(find(k), n)
        nets: dict[str, list] = {}
        pin_net: dict = {}
        auto = 0
        root_name: dict = {}
        mcu_name = {}                                   # unnamed nets on a microcontroller pin take its name
        for p, num, k in pins:
            if p.defn.model == "MCU":
                nm = names_of.get((p.ref, num), num).split("/")[0]
                mcu_name.setdefault(find(k), f"{p.ref}.{nm}")
        for p, num, k in sorted(pins, key=lambda t: (t[0].ref, t[1])):
            r = find(k)
            if r not in root_name:
                if r in names:
                    root_name[r] = names[r]
                elif r in mcu_name:
                    root_name[r] = mcu_name[r]
                else:
                    auto += 1
                    root_name[r] = f"N{auto:03d}"
            nm = root_name[r]
            if p.defn.model in ("GND", "NET"):
                nets.setdefault(nm, [])
                pin_net[(p.ref, num)] = nm
                continue
            nets.setdefault(nm, []).append((p.ref, num))
            pin_net[(p.ref, num)] = nm
        return nets, pin_net

    # ------------------------------------------------------------ checks and lists
    def erc(self) -> list[dict]:
        """Electrical rule check: [{level error|warning, ref, message}]."""
        out = []
        seen = {}
        for p in self.parts:
            if p.ref in seen:
                out.append({"level": "error", "ref": p.ref, "message": f"Duplicate reference {p.ref}"})
            seen[p.ref] = p
        nets, pin_net = self._connectivity()
        count = {n: len(v) for n, v in nets.items()}
        power_names = {"GND"} | {p.prm().get("net") for p in self.parts if p.defn.model == "NET"}
        for p in self.parts:
            if p.defn.model in ("GND", "NET"):
                continue
            if p.defn.category == "Modules":             # unused pins on a module board are normal
                continue
            for num, name, *_ in p.pin_points():
                n = pin_net.get((p.ref, num))
                if count.get(n, 0) <= 1 and n not in power_names:
                    kind = [k for (nn, _nm, _x, _y, k) in p.defn.pins if nn == num][0]
                    lvl = "error" if kind in ("power_in",) else "warning"
                    out.append({"level": lvl, "ref": p.ref, "message": f"{p.ref} pin {name} is not connected"})
            if p.defn.model in ("R", "C", "L", "V", "I") and p.defn.model != "V" and \
                    parse_value(p.value, -1) <= 0 and not p.prm().get("r"):
                out.append({"level": "error", "ref": p.ref, "message": f"{p.ref}: value '{p.value}' isn't a number"})
        drivers: dict[str, list] = {}
        for p in self.parts:
            for num, name, _x, _y, k in p.pin_points():
                if k == "power_out" and p.defn.model not in ("V", "I"):
                    drivers.setdefault(pin_net.get((p.ref, num)), []).append(f"{p.ref}.{name}")
                if k == "output":
                    drivers.setdefault(pin_net.get((p.ref, num)), []).append(f"{p.ref}.{name}")
        for n, ds in drivers.items():
            if len(ds) > 1:
                out.append({"level": "error", "ref": ds[0].split(".")[0],
                            "message": f"Net {n}: outputs {', '.join(ds)} drive each other"})
        if any(p.defn.model in ("V", "I") for p in self.parts) and "GND" not in nets:
            out.append({"level": "warning", "ref": "", "message": "No ground symbol: simulation needs a 0 V reference"})
        return out

    def bom(self) -> list[dict]:
        rows: dict[tuple, dict] = {}
        for p in sorted(self.parts, key=lambda q: _ref_key(q.ref)):
            if p.defn.model in ("GND", "NET"):
                continue
            k = (p.kind, p.value)
            label, value, desc = p.defn.label, p.value, p.defn.description
            if p.kind in ("vdc", "vsin", "vpulse", "idc"):      # a simulation source is the board's supply input
                label, value, desc = "Supply input terminal", "2-way 5.08 mm", f"Power in ({p.value} in simulation)"
                k = ("supply_in", value)
            r = rows.setdefault(k, {"refs": [], "qty": 0, "part": label, "value": value,
                                    "footprint": p.defn.footprint, "description": desc})
            r["refs"].append(p.ref)
            r["qty"] += 1
        return [dict(r, refs=", ".join(r["refs"])) for r in rows.values()]

    def spice(self) -> str:
        """SPICE netlist (ngspice / LTspice compatible) of the simulatable parts."""
        from .sim import spice_lines
        return spice_lines(self)

    def bounds(self):
        xs, ys = [], []
        for p in self.parts:
            for _n, _nm, x, y, _k in p.pin_points():
                xs.append(x)
                ys.append(y)
            xs.append(p.x)
            ys.append(p.y)
        for w in self.wires:
            for x, y in w:
                xs.append(x)
                ys.append(y)
        if not xs:
            return (-10, -10, 10, 10)
        return (min(xs) - 3, min(ys) - 3, max(xs) + 3, max(ys) + 3)


def _ref_key(r):
    m = re.match(r"(\D*)(\d*)", r)
    return (m.group(1), int(m.group(2) or 0))


def _on_seg(x, y, x1, y1, x2, y2, tol=1e-6):
    if (abs(x - x1) < tol and abs(y - y1) < tol) or (abs(x - x2) < tol and abs(y - y2) < tol):
        return True
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 < tol:
        return False
    t = ((x - x1) * dx + (y - y1) * dy) / L2
    if t < -tol or t > 1 + tol:
        return False
    px, py = x1 + t * dx, y1 + t * dy
    return (px - x) ** 2 + (py - y) ** 2 < 1e-6


# ------------------------------------------------------------ document storage
def circuits(doc) -> list[Circuit]:
    return [Circuit.from_dict(d) for d in (getattr(doc, "ext", {}) or {}).get("circuits", [])]


def get_circuit(doc, name: str | None = None) -> Circuit:
    cs = circuits(doc)
    if not cs:
        raise KeyError("No circuits in this document")
    if name is None:
        return cs[0]
    for c in cs:
        if c.name == name:
            return c
    raise KeyError(f"No circuit '{name}' (circuits: {', '.join(c.name for c in cs)})")


def put_circuit(doc, c: Circuit, old_name: str | None = None):
    lst = doc.ext.setdefault("circuits", [])
    for i, d in enumerate(lst):
        if d.get("name") in (old_name or c.name, c.name):
            lst[i] = c.to_dict()
            break
    else:
        lst.append(c.to_dict())
    _touch(doc)


def delete_circuit(doc, name: str):
    doc.ext["circuits"] = [d for d in doc.ext.get("circuits", []) if d.get("name") != name]
    _touch(doc)


def new_circuit(doc, name: str | None = None) -> Circuit:
    names = {c.name for c in circuits(doc)}
    if not name:
        i = 1
        while f"Circuit{i}" in names:
            i += 1
        name = f"Circuit{i}"
    if name in names:
        raise ValueError(f"A circuit named {name} already exists")
    c = Circuit(name)
    put_circuit(doc, c)
    return c


def _touch(doc):
    for attr in ("mark_dirty", "_dirty"):
        f = getattr(doc, attr, None)
        if callable(f):
            try:
                f()
            except Exception:  # noqa: BLE001
                pass
            return
    try:
        doc.dirty = True
    except Exception:  # noqa: BLE001
        pass
