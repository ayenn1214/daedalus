"""Laser / plasma / waterjet: cut profiles, true-shape nesting on raw sheets, sheet-size optimisation, cut paths.

profile(doc, obj)      the part's 2D cut profile: outer contour + holes (from its sheet-metal flat pattern, or the
                       largest flat face of a plate part), thickness
nest(parts, sheet)     places every copy on as few sheets as it can: bottom-left fill with true shapes (shapely),
                       rotations, part spacing, sheet margin; returns sheets of placements, utilisation, remnant
optimise(parts, sizes) nests on each candidate sheet size and ranks them by cost (or sheet area used)
cut_paths(result)      per sheet, the cut order — holes first, then the outline, nearest-next — with pierces,
                       cut length, rapid travel and time
to_dxf / to_gcode      the nested sheets as a DXF (one sheet per layer block, CUT / SHEET layers) or laser G-code

All sizes in mm. The 2D frame: x along the sheet length, y across its width, origin at the sheet corner.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from shapely import affinity
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

STD_SHEETS = [("48 × 96 in", 1219.2, 2438.4), ("48 × 120 in", 1219.2, 3048.0), ("60 × 120 in", 1524.0, 3048.0),
              ("60 × 144 in", 1524.0, 3657.6), ("1250 × 2500 mm", 1250.0, 2500.0),
              ("1500 × 3000 mm", 1500.0, 3000.0)]
ROTATIONS = {"none": (0,), "90": (0, 90), "4-way": (0, 90, 180, 270),
             "fine": tuple(range(0, 360, 15))}


# ---------------------------------------------------------------------------------------------------- profiles
@dataclass
class Profile:
    name: str
    outer: list                      # [(x, y), …] closed, not repeated
    holes: list = field(default_factory=list)
    thickness: float = 0.0
    qty: int = 1
    source: str = ""                 # flat pattern | flat face

    def polygon(self) -> Polygon:
        return Polygon(self.outer, self.holes).buffer(0)

    @property
    def area(self) -> float:
        return self.polygon().area

    @property
    def cut_length(self) -> float:
        pg = self.polygon()
        return pg.exterior.length + sum(r.length for r in pg.interiors)

    @property
    def pierces(self) -> int:
        return 1 + len(self.holes)


def _sample_wire(w, tol=0.25):
    pts = []
    for e in w.order_edges() if hasattr(w, "order_edges") else w.edges():
        n = 1 if e.geom_type.name == "LINE" else max(8, int(e.length / max(tol * 8, 0.5)))
        for i in range(n):
            p = e.position_at(i / n)
            pts.append((p.X, p.Y, p.Z))
    return pts


def profile(doc, obj: str, qty: int = 1) -> Profile:
    """The part's cut profile, normalised so its bounding box starts at (0, 0)."""
    # sheet metal: the flat pattern
    for f in doc.features:
        if getattr(f, "obj", None) == obj and not f.suppressed and f.name in doc.result.flats:
            fl = doc.result.flats[f.name]
            outs = fl.get("outline") or []
            if outs:
                o = max(outs, key=lambda o: Polygon(o["outer"]).area)
                pr = Profile(obj, [tuple(p) for p in o["outer"]], [[tuple(p) for p in h] for h in o.get("holes", [])],
                             float(fl.get("thickness") or 0), qty, "flat pattern")
                return _normalise(pr)
    # plate part: its largest flat face, holes included
    body = doc.result.bodies.get(obj)
    if body is None:
        raise ValueError(f"{obj} has no solid to cut")
    import numpy as np
    planes = [f for f in body.faces() if f.geom_type.name == "PLANE"]
    if not planes:
        raise ValueError(f"{obj} has no flat face — not a sheet / plate part")
    top = max(planes, key=lambda f: f.area)
    n = top.normal_at(top.center())
    ax = np.array((n.X, n.Y, n.Z))
    u = np.cross(ax, [0, 0, 1] if abs(ax[2]) < 0.9 else [1, 0, 0])
    u /= np.linalg.norm(u) or 1
    v = np.cross(ax, u)
    proj = [vv.X * ax[0] + vv.Y * ax[1] + vv.Z * ax[2] for vv in body.vertices()]
    thick = max(proj) - min(proj) if proj else 0.0
    rings = []
    for w in top.wires():
        p3 = np.array(_sample_wire(w))
        if len(p3) >= 3:
            rings.append([(float(a), float(b)) for a, b in zip(p3 @ u, p3 @ v)])
    if not rings:
        raise ValueError(f"{obj}: couldn't read its outline")
    rings.sort(key=lambda r: Polygon(r).area, reverse=True)
    pr = Profile(obj, rings[0], rings[1:], float(thick), qty, "flat face")
    if thick > 0.25 * min(_dims(pr)) + 1e-9:
        raise ValueError(f"{obj} is {thick:.1f} mm thick — not a sheet / plate part")
    return _normalise(pr)


def _dims(pr):
    x0, y0, x1, y1 = Polygon(pr.outer).bounds
    return x1 - x0, y1 - y0


def _normalise(pr: Profile) -> Profile:
    x0, y0, _x1, _y1 = Polygon(pr.outer).bounds
    pr.outer = [(x - x0, y - y0) for x, y in pr.outer]
    pr.holes = [[(x - x0, y - y0) for x, y in h] for h in pr.holes]
    return pr


def sheet_parts(doc, thickness: float | None = None, tol: float = 0.05) -> list[str]:
    """Objects that can be cut from sheet (optionally of one thickness)."""
    out = []
    for o in doc.objects:
        try:
            pr = profile(doc, o.name)
        except Exception:  # noqa: BLE001
            continue
        if thickness is None or abs(pr.thickness - thickness) <= max(0.1, tol * thickness):
            out.append(o.name)
    return out


# ---------------------------------------------------------------------------------------------------- nesting
@dataclass
class Sheet:
    name: str
    width: float                     # across (y)
    length: float                    # along (x)
    cost: float | None = None        # per sheet
    stock_id: str | None = None      # DIMS raw item
    on_hand: float | None = None


def _place_poly(pg, rot, x, y):
    g = affinity.rotate(pg, rot, origin=(0, 0)) if rot else pg
    x0, y0, _x1, _y1 = g.bounds
    return affinity.translate(g, x - x0, y - y0)


def nest(parts: list[Profile], sheet: Sheet, spacing: float = 5.0, margin: float = 10.0,
         rotations: str = "4-way", max_sheets: int = 200, deadline_s: float = 30.0) -> dict:
    """Bottom-left true-shape nesting. Parts are placed biggest first; each copy goes at the lowest-x (along the
    sheet), then lowest-y spot where its outline (grown by half the spacing) clears every placed part, then slides
    left / down to close gaps. A part that won't fit an empty sheet is reported, not placed."""
    t0 = time.monotonic()
    rots = ROTATIONS.get(rotations, (0, 90))
    usable = box(margin, margin, sheet.length - margin, sheet.width - margin)
    todo = []
    for pi, pr in enumerate(parts):
        base = pr.polygon()
        grown = base.buffer(spacing / 2, join_style=2) if spacing > 0 else base
        shapes = {}
        for r in rots:
            g = affinity.rotate(grown, r, origin=(0, 0)) if r else grown
            x0, y0, x1, y1 = g.bounds
            shapes[r] = (g, x1 - x0, y1 - y0)
        todo += [(pi, k) for k in range(max(0, int(pr.qty)))]
        pr._shapes = shapes  # noqa: SLF001
    todo.sort(key=lambda t: -parts[t[0]].area)
    sheets, unplaced = [], []
    too_big = {pi for pi, pr in enumerate(parts)
               if not any(w <= usable.bounds[2] - usable.bounds[0] + 1e-6 and h <= usable.bounds[3] - usable.bounds[1]
                          + 1e-6 and usable.contains(_place_poly(g, 0, margin, margin))
                          for g, w, h in pr._shapes.values())}  # noqa: SLF001
    queue = [t for t in todo if t[0] not in too_big]
    unplaced += [t for t in todo if t[0] in too_big]
    while queue and len(sheets) < max_sheets:
        placed, polys, rest = [], [], []
        for pi, k in queue:
            if time.monotonic() - t0 > deadline_s:
                rest.append((pi, k))
                continue
            spot = _find_spot(parts[pi]._shapes, polys, usable, margin)  # noqa: SLF001
            if spot is None:
                rest.append((pi, k))
                continue
            r, g = spot
            polys.append(g)
            placed.append({"part": pi, "copy": k, "rot": r, "grown": g})
        if not placed:
            unplaced += rest
            break
        sheets.append(placed)
        queue = rest
    unplaced += queue
    # real (un-grown) shapes at the placed positions
    out_sheets = []
    for pl in sheets:
        items = []
        for it in pl:
            pr = parts[it["part"]]
            gx0, gy0, _a, _b = it["grown"].bounds
            r = it["rot"]
            real = affinity.rotate(pr.polygon(), r, origin=(0, 0)) if r else pr.polygon()
            grown0 = pr._shapes[r][0]  # noqa: SLF001
            dx, dy = gx0 - grown0.bounds[0], gy0 - grown0.bounds[1]
            real = affinity.translate(real, dx, dy)
            items.append({"part": it["part"], "name": pr.name, "copy": it["copy"], "rot": r, "dx": dx, "dy": dy,
                          "shape": real})
        used_x = max(i["shape"].bounds[2] for i in items) + spacing / 2
        area = sum(i["shape"].area for i in items)
        out_sheets.append({"items": items, "used_length": min(sheet.length, used_x + margin),
                           "util": area / (sheet.width * sheet.length),
                           "util_used": area / (sheet.width * min(sheet.length, used_x + margin))})
    for pr in parts:
        pr.__dict__.pop("_shapes", None)
    n = len(out_sheets)
    part_area = sum(i["shape"].area for s in out_sheets for i in s["items"])
    remnant = sheet.length - out_sheets[-1]["used_length"] if out_sheets else 0.0
    return {"sheet": sheet, "sheets": out_sheets, "count": n, "placed": sum(len(s["items"]) for s in out_sheets),
            "unplaced": [{"part": parts[pi].name, "copy": k} for pi, k in unplaced],
            "too_big": sorted({parts[pi].name for pi in too_big}),
            "util": part_area / (n * sheet.width * sheet.length) if n else 0.0,
            "remnant": {"length": max(0.0, remnant), "width": sheet.width} if n else None,
            "cost": (sheet.cost * n) if (sheet.cost is not None and n) else None,
            "spacing": spacing, "margin": margin, "rotations": rotations,
            "seconds": round(time.monotonic() - t0, 2), "timed_out": time.monotonic() - t0 > deadline_s}


class _Index:
    """The placed shapes with a spatial index: is a candidate clear of all of them?"""

    def __init__(self, polys):
        from shapely import STRtree
        self.polys = polys
        self.tree = STRtree(polys) if polys else None

    def clear(self, c) -> bool:
        """c is a candidate shrunk by 0.01 mm, so touching a neighbour is fine and any overlap is a hit."""
        return self.tree is None or len(self.tree.query(c, predicate="intersects")) == 0


def _find_spot(shapes, polys, usable, margin):
    ux0, uy0, ux1, uy1 = usable.bounds
    best = None
    bbs = [p.bounds for p in polys]
    idx = _Index(polys)
    box_ = usable.bounds
    xs = sorted({ux0} | {b[2] for b in bbs})
    ys = sorted({uy0} | {b[3] for b in bbs})
    for r, (g, w, h) in shapes.items():
        if w > ux1 - ux0 + 1e-6 or h > uy1 - uy0 + 1e-6:
            continue
        gs = g.buffer(-0.01)
        for x in xs:
            if x + w > ux1 + 1e-6 or (best is not None and x > best[0] + 1e-6):
                continue
            for y in ys:
                if y + h > uy1 + 1e-6:
                    break
                if best is not None and (x, y) >= best[:2]:
                    break
                cand = _place_poly(gs, 0, x + 0.01, y + 0.01)
                if _inside(cand, box_) and idx.clear(cand):
                    cand, x2, y2 = _slide(cand, idx, box_)
                    key = (round(x2 - 0.01, 3), round(y2 - 0.01, 3), r)
                    if best is None or key[:2] < best[:2]:
                        best = (key[0], key[1], r, cand)
                    break
    if best is None:
        return None
    x, y, r, _c = best
    return r, _place_poly(shapes[r][0], 0, x, y)


def _inside(c, b):
    x0, y0, x1, y1 = c.bounds
    return x0 >= b[0] - 1e-6 and y0 >= b[1] - 1e-6 and x1 <= b[2] + 1e-6 and y1 <= b[3] + 1e-6


def _slide(c, idx, b):
    """Move left, then down, in shrinking steps while it stays clear."""
    for step in (64, 16, 4, 1, 0.25):
        moved = True
        while moved:
            moved = False
            for dx, dy in ((-step, 0), (0, -step)):
                t = affinity.translate(c, dx, dy)
                if _inside(t, b) and idx.clear(t):
                    c, moved = t, True
    x0, y0, _x1, _y1 = c.bounds
    return c, x0, y0


def optimise(parts: list[Profile], sheets: list[Sheet], **kw) -> list[dict]:
    """Nest on each sheet size; best first — every part placed, then lowest cost (or least sheet area), then
    the longest remnant."""
    res = [nest([Profile(p.name, p.outer, p.holes, p.thickness, p.qty, p.source) for p in parts], s, **kw)
           for s in sheets]

    def key(r):
        area = r["count"] * r["sheet"].width * r["sheet"].length
        return (len(r["unplaced"]) > 0, r["cost"] if r["cost"] is not None else float("inf"), area,
                -(r["remnant"] or {}).get("length", 0))
    return sorted(res, key=key)


# ---------------------------------------------------------------------------------------------------- cut paths
def _ring_pts(ring):
    return [(float(x), float(y)) for x, y in list(ring.coords)[:-1]]


def cut_paths(result: dict, speed_mm_min: float = 3000.0, pierce_s: float = 2.0, rapid_mm_min: float = 20000.0,
              lead_in: float = 3.0) -> list[dict]:
    """Per sheet: the cut order (each part's holes before its outline; parts nearest-next from the sheet origin),
    with a lead-in point for every contour, cut length, pierces, rapid travel and time."""
    out = []
    for s in result["sheets"]:
        items = list(s["items"])
        pos, order, cuts, travel = (0.0, 0.0), [], [], 0.0
        while items:
            i = min(range(len(items)), key=lambda k: math.dist(pos, items[k]["shape"].representative_point().coords[0]))
            it = items.pop(i)
            order.append(it)
            sh = it["shape"]
            rings = [("hole", r) for r in sh.interiors] + [("outer", sh.exterior)]
            for kind, r in rings:
                pts = _ring_pts(r)
                j = min(range(len(pts)), key=lambda k: math.dist(pos, pts[k]))
                pts = pts[j:] + pts[:j]
                start = pts[0]
                c = sh.centroid.coords[0] if kind == "outer" else Polygon(r).centroid.coords[0]
                d = math.dist(start, c) or 1.0
                sgn = 1 if kind == "outer" else -1                  # lead in from scrap: outside / inside the hole
                lead = (start[0] + sgn * (start[0] - c[0]) / d * lead_in, start[1] + sgn * (start[1] - c[1]) / d * lead_in)
                travel += math.dist(pos, lead)
                cuts.append({"part": it["name"], "kind": kind, "lead": lead, "pts": pts + [pts[0]]})
                pos = pts[0]
        length = sum(math.dist(a, b) for c in cuts for a, b in zip(c["pts"], c["pts"][1:])) + lead_in * len(cuts)
        minutes = length / speed_mm_min + len(cuts) * pierce_s / 60 + travel / rapid_mm_min
        out.append({"cuts": cuts, "order": [o["name"] for o in order], "cut_length": length, "pierces": len(cuts),
                    "travel": travel, "minutes": minutes})
    return out


def to_dxf(result: dict, path) -> str:
    """R12 DXF: each sheet is drawn side by side (gap 100 mm) — SHEET layer outline, CUT layer contours."""
    from pathlib import Path
    L = ["0", "SECTION", "2", "ENTITIES"]

    def poly(pts, layer, close=True):
        L.extend(["0", "POLYLINE", "8", layer, "66", "1", "70", "1" if close else "0"])
        for x, y in pts:
            L.extend(["0", "VERTEX", "8", layer, "10", f"{x:.4f}", "20", f"{y:.4f}"])
        L.extend(["0", "SEQEND", "8", layer])
    sh = result["sheet"]
    for k, s in enumerate(result["sheets"]):
        oy = k * (sh.width + 100)
        poly([(0, oy), (sh.length, oy), (sh.length, oy + sh.width), (0, oy + sh.width)], "SHEET")
        for it in s["items"]:
            g = affinity.translate(it["shape"], 0, oy)
            poly(_ring_pts(g.exterior), "CUT")
            for r in g.interiors:
                poly(_ring_pts(r), "CUT")
        L.extend(["0", "TEXT", "8", "SHEET", "10", "0", "20", f"{oy + sh.width + 10:.1f}", "40", "20",
                  "1", f"Sheet {k + 1}/{result['count']} {sh.name} util {s['util'] * 100:.0f}%"])
    L.extend(["0", "ENDSEC", "0", "EOF"])
    p = Path(path)
    p.write_text("\n".join(L) + "\n")
    return str(p)


def to_gcode(result: dict, paths: list[dict], path, feed: float = 3000.0, sheet_index: int | None = None,
             on="M3", off="M5") -> str:
    """Laser G-code: G0 to each lead-in, laser on, G1 lead-in and the contour, laser off. One program per sheet
    (M0 pause between sheets to load the next) unless sheet_index picks one."""
    from pathlib import Path
    L = ["%", "(DAEDALUS NEST)", f"(SHEET {result['sheet'].name}  {result['count']} SHEET(S))", "G21 G90 G17",
         "G0 X0 Y0"]
    for k, sp in enumerate(paths):
        if sheet_index is not None and k != sheet_index:
            continue
        L.append(f"(SHEET {k + 1}: {sp['pierces']} PIERCES, {sp['cut_length'] / 1000:.2f} M CUT)")
        for c in sp["cuts"]:
            lx, ly = c["lead"]
            L.append(f"G0 X{lx:.3f} Y{ly:.3f}")
            L.append(on)
            x, y = c["pts"][0]
            L.append(f"G1 X{x:.3f} Y{y:.3f} F{feed:.0f}")
            for x, y in c["pts"][1:]:
                L.append(f"G1 X{x:.3f} Y{y:.3f}")
            L.append(off)
        L.append("G0 X0 Y0")
        if sheet_index is None and k < len(paths) - 1:
            L.append("M0 (LOAD NEXT SHEET)")
    L += ["M30", "%"]
    p = Path(path)
    p.write_text("\n".join(L) + "\n")
    return str(p)
