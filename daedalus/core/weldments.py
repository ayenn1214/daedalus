"""Weldments: frame helpers (pierce points, corner overrides, trim / extend, end caps, custom profiles),
weld beads, the grouped cut list (sorting, collect identical, sub-weldments, bounding boxes, cut-list
properties) and the as-welded / as-machined configurations.

Custom profiles live in Documents/Daedalus/profiles as JSON:
  {"name": "C3x4.1", "outer": [[x, y], ...], "holes": [[[x, y], ...]], "kg_per_m": 6.1, "description": "..."}
(millimetres, any origin — the section is centred on its bounding box before the pierce point applies), or as
DXF files with closed polylines (the largest is the outline, the others holes).
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

from build123d import (Axis, Edge, Face, Location, Part, Plane, Polyline, Vector, Wire, extrude, loft, sweep)

from .features import FeatureError, Param, Feature, get_paths, _path_frame
from .weldsym import WELD_TYPES as _WT

PIERCE = ["center", "top_left", "top", "top_right", "left", "right", "bottom_left", "bottom", "bottom_right"]
TRIMS = ["none", "simple", "coped"]
CAP_POSITIONS = ["outward", "inward", "internal"]
CAP_CORNERS = ["none", "chamfer", "fillet"]


# ------------------------------------------------------------ profile library
def profile_dir() -> Path:
    d = os.environ.get("DAEDALUS_PROFILES")
    return Path(d) if d else Path(os.path.expanduser("~")) / "Documents" / "Daedalus" / "profiles"


def list_profiles() -> list[str]:
    d = profile_dir()
    if not d.exists():
        return []
    return sorted({p.stem for p in d.iterdir() if p.suffix.lower() in (".json", ".dxf")})


def _dxf_loops(path: Path) -> list[list[tuple]]:
    import ezdxf
    loops = []
    for e in ezdxf.readfile(str(path)).modelspace():
        if e.dxftype() == "LWPOLYLINE" and e.closed:
            loops.append([(float(x), float(y)) for x, y, *_ in e.get_points()])
        elif e.dxftype() == "CIRCLE":
            c, r = e.dxf.center, e.dxf.radius
            loops.append([(c.x + r * math.cos(a * math.pi / 32), c.y + r * math.sin(a * math.pi / 32))
                          for a in range(64)])
    return loops


def _area(loop):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(loop, loop[1:] + loop[:1]))) / 2


def load_profile(name: str) -> dict:
    d = profile_dir()
    for ext in (".json", ".dxf"):
        p = d / f"{name}{ext}"
        if p.exists():
            if ext == ".json":
                data = json.loads(p.read_text(encoding="utf-8"))
            else:
                loops = sorted(_dxf_loops(p), key=_area, reverse=True)
                if not loops:
                    raise FeatureError(f"{p.name} has no closed polylines or circles")
                data = {"name": name, "outer": loops[0], "holes": loops[1:]}
            data.setdefault("name", name)
            return data
    raise FeatureError(f"Custom profile '{name}' not found in {d}")


def save_profile(name: str, outer, holes=(), kg_per_m=None, description="") -> Path:
    d = profile_dir()
    d.mkdir(parents=True, exist_ok=True)
    data = {"name": name, "outer": [list(map(float, q)) for q in outer],
            "holes": [[list(map(float, q)) for q in h] for h in holes], "description": description}
    if kg_per_m:
        data["kg_per_m"] = float(kg_per_m)
    p = d / f"{name}.json"
    p.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return p


def profile_from_sketch(doc, sketch: str) -> tuple[list, list]:
    """(outer, holes) polygon loops of a 2D sketch's profile, in sketch coordinates — to save as a custom
    profile (arcs are faceted)."""
    from .features import BuildContext
    feat = next((f for f in doc.features if f.name == sketch), None)
    if feat is None or feat.TYPE != "sketch":
        raise FeatureError(f"'{sketch}' isn't a 2D sketch")
    ctx = BuildContext()
    try:
        feat.build(ctx)
    except Exception as e:  # noqa: BLE001
        raise FeatureError(f"'{sketch}' didn't build on its own ({e})") from e
    if sketch not in ctx.sketches:
        raise FeatureError(f"'{sketch}' has no closed profile")
    face, pl = ctx.sketches[sketch][0], Plane.XY
    if not hasattr(face, "faces") or not face.faces():
        raise FeatureError(f"'{sketch}' has no closed profile")
    f = face.faces()[0] if hasattr(face, "faces") else face

    def loop(w):
        pts = []
        for e in w.edges():
            n = 1 if e.geom_type.name == "LINE" else 16
            for i in range(n):
                q = pl.to_local_coords(e.position_at(i / n))
                pts.append((round(q.X, 6), round(q.Y, 6)))
        return pts
    return loop(f.outer_wire()), [loop(w) for w in f.inner_wires()]


def custom_face(data: dict):
    def poly(loop):
        pts = [(float(x), float(y)) for x, y in loop]
        return Face(Wire.make_polygon([Vector(x, y, 0) for x, y in pts], close=True))
    f = poly(data["outer"])
    for h in data.get("holes") or []:
        f = f - poly(h)
    bb = f.bounding_box()
    c = bb.center()
    return f.moved(Location((-c.X, -c.Y, 0)))


# ------------------------------------------------------------ section
def pierce_shift(bb, where: str) -> tuple[float, float]:
    """Offset that puts the pierce point of a centred section on the path."""
    x = {"left": bb.min.X, "right": bb.max.X}.get(where.split("_")[-1] if "_" in where else where, 0.0)
    y = 0.0
    if where.startswith("top"):
        y = bb.max.Y
    elif where.startswith("bottom"):
        y = bb.min.Y
    if where in ("top", "bottom", "center"):
        x = 0.0
    if where in ("left", "right"):
        y = 0.0
    return -x, -y


def section_face(frame):
    """The frame's section in local XY with the pierce point at the origin."""
    from .features import frame_profile
    p = frame.params
    if p.get("profile") == "custom":
        face = custom_face(load_profile(p.get("custom_profile") or ""))
    else:
        kind, w, h, t, r = frame.section()
        face = frame_profile(kind, w, h, t, r)
    m = p.get("mirror_profile", "none")
    if m == "horizontal":            # mirror across the horizontal axis (y → −y)
        face = face.mirror(Plane.XZ)
    elif m == "vertical":            # mirror across the vertical axis (x → −x)
        face = face.mirror(Plane.YZ)
    where = p.get("pierce", "center") or "center"
    if where != "center":
        dx, dy = pierce_shift(face.bounding_box(), where)
        face = face.moved(Location((dx, dy, 0)))
    return face


def outer_of(face):
    f = face.faces()[0] if hasattr(face, "faces") else face
    return Face(f.outer_wire())


def inner_of(face):
    f = face.faces()[0] if hasattr(face, "faces") else face
    iw = f.inner_wires()
    if not iw:
        return None
    return Face(max(iw, key=lambda w: Face(w).area))


# ------------------------------------------------------------ runs
def _close(a, b, tol=1e-6):
    return (a - b).length < tol


def _is_corner(e1, e2) -> bool:
    return e1.tangent_at(1).normalized().dot(e2.tangent_at(0).normalized()) < 0.9999


def _merge_collinear(es, closed):
    out = []
    for e in es:
        if out and out[-1].geom_type.name == "LINE" and e.geom_type.name == "LINE" and not _is_corner(out[-1], e):
            out[-1] = Edge.make_line(out[-1].position_at(0), e.position_at(1))
        else:
            out.append(e)
    if closed and len(out) > 2 and out[0].geom_type.name == "LINE" and out[-1].geom_type.name == "LINE" \
            and not _is_corner(out[-1], out[0]):
        out = [Edge.make_line(out[-1].position_at(0), out[0].position_at(1))] + out[1:-1]
    return out


def corner_type(pt, default: str, overrides: list) -> str:
    for o in overrides or []:
        q = o.get("point") or o.get("at")
        if q is not None and (Vector(*map(float, q)) - pt).length < max(1e-3, float(o.get("tol", 0.5))):
            return o.get("type", default)
    return default


def split_runs(wires, default: str, overrides: list) -> list:
    return split_runs2(wires, default, overrides)[0]


def split_runs2(wires, default: str, overrides: list):
    """Members to sweep: chains split at every butt corner (mitred corners sweep through). Returns (runs,
    mitres) — mitres (run, end, run, end) are mitred corners between separate runs (a loop opened at a
    single butt corner), cut on their bisector plane."""
    runs, mitres = [], []
    for w in wires:
        es = _merge_collinear(list(w.edges()), w.is_closed)
        closed = w.is_closed and len(es) > 1 and _close(es[-1].position_at(1), es[0].position_at(0))
        if closed:                                       # start a loop at a corner, not mid-member
            k = next((k for k in range(len(es)) if _is_corner(es[k - 1], es[k])), 0)
            es = es[k:] + es[:k]
        if len(es) == 1:
            runs.append(Wire(es))
            continue
        breaks = [i + 1 for i in range(len(es) - 1)
                  if corner_type(es[i].position_at(1), default, overrides) == "butt"]
        if closed:
            if corner_type(es[0].position_at(0), default, overrides) == "butt":
                breaks = [0] + breaks
            if not breaks:
                runs.append(Wire(es))
                continue
            k = breaks[0]                                # open the loop at its first butt corner
            es = es[k:] + es[:k]
            breaks = [b - k for b in breaks[1:]]
            if not breaks:                               # one butt corner on a loop: mitre the last corner
                base = len(runs)
                runs += [Wire(es[:-1]), Wire([es[-1]])]
                mitres.append((base, 1.0, base + 1, 0.0))
                continue
        cuts = [0] + breaks + [len(es)]
        for a, b in zip(cuts, cuts[1:]):
            if b > a:
                runs.append(Wire(es[a:b]))
    return runs, mitres


def half_cut(solid, origin: Vector, normal: Vector, size: float):
    """Remove the part of a solid on the +normal side of a plane."""
    from build123d import Align, Box
    pl = Plane(origin=origin, z_dir=normal)
    box = pl * Box(size, size, size, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return solid - box


def t_ends(runs) -> list[tuple[int, float, int]]:
    """(run, end 0|1, run it lands on) for every run end that lies on another run away from its ends."""
    out = []
    for i, w in enumerate(runs):
        for t in (0.0, 1.0):
            pt = w.position_at(t)
            for j, o in enumerate(runs):
                if j == i:
                    continue
                if o.distance_to(pt) < 1e-6 and min((o.position_at(0) - pt).length,
                                                    (o.position_at(1) - pt).length) > 1e-6:
                    out.append((i, t, j))
                    break
    return out


def l_ends(runs) -> list[tuple[int, float, int, float]]:
    """Butt corners: (run, end, other run, its end) where two run ends meet."""
    out = []
    for i, w in enumerate(runs):
        for t in (0.0, 1.0):
            pt = w.position_at(t)
            for j, o in enumerate(runs):
                if j <= i:
                    continue
                for u in (0.0, 1.0):
                    if _close(o.position_at(u), pt):
                        out.append((i, t, j, u))
    return out


def outward(w, t) -> Vector:
    """Unit direction out of a run at end t."""
    d = w.tangent_at(t).normalized()
    return d if t == 1.0 else -d


def extent_toward(face, plane: Plane, direction: Vector) -> float:
    """How far a section placed on `plane` reaches from the path along `direction`."""
    bb = face.bounding_box()
    best = 0.0
    for x in (bb.min.X, bb.max.X):
        for y in (bb.min.Y, bb.max.Y):
            q = plane.x_dir * x + plane.y_dir * y
            best = max(best, q.dot(direction))
    return best


def shorten(w, t: float, amount: float):
    """Trim (amount > 0) or extend (amount < 0) a run at end t along its end tangent (straight end edges)."""
    es = list(w.edges())
    e = es[-1] if t == 1.0 else es[0]
    if e.geom_type.name != "LINE":
        return w
    a, b = e.position_at(0), e.position_at(1)
    L = (b - a).length
    if amount >= L - 1e-6:
        raise FeatureError("Trim / end cap longer than the member")
    d = (b - a).normalized()
    ne = Edge.make_line(a, b - d * amount) if t == 1.0 else Edge.make_line(a + d * amount, b)
    es = es[:-1] + [ne] if t == 1.0 else [ne] + es[1:]
    return Wire(es)


def end_plane(w, t: float, rotation: float, pl0: Plane | None = None) -> Plane:
    """Section plane at a run end, z along the run (keeps the start frame's roll on straight runs)."""
    pl0 = pl0 or _path_frame(w, rotation)
    if t == 0.0:
        return pl0
    tan = w.tangent_at(1.0).normalized()
    if (tan - pl0.z_dir).length < 1e-6:
        return Plane(origin=w.position_at(1.0), x_dir=pl0.x_dir, z_dir=tan)
    up = Vector(0, 0, 1) if abs(tan.Z) < 0.99 else Vector(1, 0, 0)
    pl = Plane(origin=w.position_at(1.0), x_dir=up.cross(tan).normalized(), z_dir=tan)
    return pl.rotated((0, 0, rotation)) if rotation else pl


def cap_face(face, p):
    f = inner_of(face) if p.get("cap_position") == "internal" else outer_of(face)
    if f is None:
        raise FeatureError("Internal end caps need a hollow section")
    corner, size = p.get("cap_corner", "none"), float(p.get("cap_corner_size") or 0)
    if corner != "none" and size > 0 and f.vertices():
        try:
            f = f.chamfer_2d(size, size, f.vertices()) if corner == "chamfer" else f.fillet_2d(size, f.vertices())
        except Exception as e:  # noqa: BLE001
            raise FeatureError(f"End cap {corner} {size:g} mm too big for the cap ({e})") from e
    return f


def build_frame(frame, ctx):
    """Frame.build: members swept along the runs, with trims, end caps, cut list and joints."""
    from build123d import Transition
    p = frame.params
    wires = get_paths(ctx, p["path"])
    face = section_face(frame)
    bb = face.bounding_box()
    depth = max(bb.size.X, bb.size.Y)
    runs, mitres = split_runs2(wires, p["corners"], p.get("corner_overrides") or [])
    mitred = {(i, t) for i, t, j, u in mitres} | {(j, u) for i, t, j, u in mitres}
    planes = [_path_frame(w, p["rotation"]) for w in runs]
    tends = t_ends(runs)
    trim, gap = p.get("trim", "none") or "none", float(p.get("weld_gap") or 0.0)
    cut_runs = list(runs)
    trimmed = {}
    joints = []
    for i, t, j in tends:
        a = outward(runs[i], t)
        ext = extent_toward(face, planes[j], -a)
        amt = 0.0
        if trim == "simple":
            amt = ext + gap
        elif trim == "coped":
            amt = gap
        if amt > 1e-9:
            cut_runs[i] = shorten(cut_runs[i], t, amt)
            trimmed[(i, t)] = amt
        contact = runs[i].position_at(t) - a * ext
        joints.append({"kind": "T", "run": i, "end": t, "on": j, "at": _tup(contact), "dir": _tup(a), "ext": ext})
    extended = {}
    # butt corners: the first member runs on to cover the corner, the second stops at (or overlaps) it
    for i, t, j, u in l_ends(runs):
        if (i, t) in mitred and (j, u) in mitred:
            continue
        ai, aj = outward(runs[i], t), outward(runs[j], u)
        if abs(ai.dot(aj)) > 0.999:                       # collinear: a plain splice
            continue
        ext_i = extent_toward(face, planes[j], ai)
        if ext_i > extended.get((i, t), 0.0):
            cut_runs[i] = shorten(cut_runs[i], t, -(ext_i - extended.get((i, t), 0.0)))
            extended[(i, t)] = ext_i
        ext_j = extent_toward(face, planes[i], -aj)
        amt = (ext_j + gap) if trim == "simple" else (gap if trim == "coped" else 0.0)
        if amt > 1e-9:
            cut_runs[j] = shorten(cut_runs[j], u, amt)
            trimmed[(j, u)] = amt
        if trim == "coped":
            tends.append((j, u, i))
        contact = runs[j].position_at(u) - aj * ext_j
        joints.append({"kind": "butt", "run": j, "end": u, "on": i, "at": _tup(contact), "dir": _tup(aj),
                       "ext": ext_j})
    # end caps: open ends, not touching anything
    caps = []
    if p["end_caps"] and inner_of(face) is not None:
        for i, w in enumerate(runs):
            for t in (0.0, 1.0):
                pt = w.position_at(t)
                if w.is_closed or any(k != i and o.distance_to(pt) < 1e-6 for k, o in enumerate(runs)):
                    continue
                caps.append((i, t))
        if p.get("cap_position") == "inward":
            for i, t in caps:
                cut_runs[i] = shorten(cut_runs[i], t, p["cap_thickness"])
                trimmed[(i, t)] = trimmed.get((i, t), 0) + p["cap_thickness"]
    for i, t, j, u in mitres:                             # run on past the corner, cut on the bisector below
        cut_runs[i] = shorten(cut_runs[i], t, -depth)
        cut_runs[j] = shorten(cut_runs[j], u, -depth)
    solids, members = [], []
    for i, w in enumerate(cut_runs):
        pl = _path_frame(w, p["rotation"])
        try:
            s = sweep(pl * face, w, transition=Transition.RIGHT)
        except Exception as e:  # noqa: BLE001
            raise FeatureError(f"Member sweep failed — section may be too big for a bend ({e})") from e
        if trim == "coped":
            for (ii, t, j) in tends:
                if ii != i:
                    continue
                try:
                    tool = sweep(planes[j] * outer_of(face), runs[j], transition=Transition.RIGHT)
                    s = s - tool
                except Exception:  # noqa: BLE001
                    pass
        for (a_, ta, b_, tb) in mitres:
            if i in (a_, b_):
                c = runs[a_].position_at(ta)
                n = (outward(runs[a_], ta) - outward(runs[b_], tb)).normalized()
                s = half_cut(s, c, n if i == a_ else -n, 4 * depth + 10)
        solids.append(s)
        es = list(runs[i].edges()) if any(i in (a_, b_) for a_, _, b_, _ in mitres) else list(w.edges())
        for k, e in enumerate(es):
            lp = e.length
            angles = [0.0, 0.0]
            if len(es) > 1 or w.is_closed:
                for side, jj in ((0, k - 1), (1, k + 1)):
                    if 0 <= jj < len(es) or (w.is_closed and len(es) > 1):
                        o = es[jj % len(es)]
                        ta = e.tangent_at(0 if side == 0 else 1)
                        tb = o.tangent_at(1 if side == 0 else 0)
                        dev = math.acos(max(-1, min(1, ta.dot(tb))))
                        if dev > 1e-6:
                            lp += depth / 2 * math.tan(dev / 2)
                            angles[side] = round(math.degrees(dev / 2), 2)
            for (a_, ta, b_, tb) in mitres:
                for (me, mt, other, ot) in ((a_, ta, b_, tb), (b_, tb, a_, ta)):
                    if me == i and ((mt == 0.0 and k == 0) or (mt == 1.0 and k == len(es) - 1)):
                        dev = math.pi - math.acos(max(-1, min(1, outward(runs[me], mt).dot(outward(runs[other], ot)))))
                        lp += depth / 2 * math.tan(dev / 2)
                        angles[0 if mt == 0.0 else 1] = round(math.degrees(dev / 2), 2)
            m = {"length": round(e.length, 2), "long_point": round(lp, 2), "straight": e.geom_type.name == "LINE",
                 "angle1": angles[0], "angle2": angles[1], "run": i, "mid": _tup(e.position_at(0.5))}
            for end_t, kk in ((0.0, 0), (1.0, len(es) - 1)):     # centreline length; the run-on shows in long point
                if k == kk and (i, end_t) in extended:
                    m["length"] = round(m["length"] - extended[(i, end_t)], 2)
            if k == 0 and (i, 0.0) in trimmed or k == len(es) - 1 and (i, 1.0) in trimmed:
                m["trim"] = trim if trim != "none" else "cap"
            members.append(m)
    # legacy cut-list cope (no geometric trim): members ending on another are listed short
    if trim == "none" and p.get("cope", True):
        firsts = {}
        k = 0
        for i, w in enumerate(cut_runs):
            firsts[i] = (k, k + len(w.edges()) - 1)
            k += len(w.edges())
        for i, t, j in tends:
            idx = firsts[i][0] if t == 0.0 else firsts[i][1]
            members[idx]["length"] = round(members[idx]["length"] - depth / 2, 2)
            members[idx]["long_point"] = round(members[idx]["long_point"] - depth / 2, 2)
            members[idx]["coped"] = True
    ncap = 0
    for i, t in caps:
        w = cut_runs[i]
        cf = cap_face(face, p)
        pl = end_plane(w, t, p["rotation"])
        o = outward(w, t)
        th = p["cap_thickness"]
        if p.get("cap_position") == "internal":
            inset = float(p.get("cap_inset") or 0.0)
            pl2 = Plane(origin=pl.origin - o * inset, x_dir=pl.x_dir, z_dir=pl.z_dir)
            cap = extrude(pl2 * cf, th, dir=-o)
        else:
            cap = extrude(pl * cf, th, dir=o)
        solids.append(cap)
        ncap += 1
    if ncap:
        members.append({"length": p["cap_thickness"], "long_point": p["cap_thickness"], "straight": True,
                        "item": "end cap", "qty_caps": ncap})
    tool = solids[0]
    for s in solids[1:]:
        tool = tool + s
    ctx.apply(Part(tool.wrapped) if not isinstance(tool, Part) else tool, p["operation"], frame.name)
    # mitred corners and butt corners are joints too (weld beads, weld counts)
    for i, w in enumerate(cut_runs):
        es = list(w.edges())
        verts = [es[k].position_at(1) for k in range(len(es) - 1)]
        if w.is_closed and len(es) > 1:
            verts.append(es[0].position_at(0))
        for v in verts:
            joints.append({"kind": "miter", "run": i, "at": _tup(v)})
    kgm = frame.kg_per_m()
    sub = p.get("sub_weldment", "") or ""
    section = frame.summary()
    ctx.cutlists[frame.name] = [dict(m, section=(f"End cap t{p['cap_thickness']:g}" if m.get("item") else section),
                                     kg_per_m=None if m.get("item") else kgm, sub_weldment=sub,
                                     bbox=_member_bbox(m, bb, p))
                                for m in members for _ in range(m.get("qty_caps", 1))]
    if ctx.cutlists[frame.name]:
        ctx.cutlists[frame.name][0]["joints"] = len(tends)
    frames = getattr(ctx, "frames", None)
    if frames is not None:
        frames[frame.name] = {"runs": cut_runs, "orig": runs, "planes": planes, "face": face, "joints": joints,
                              "tends": tends, "rotation": p["rotation"], "depth": depth}


def _member_bbox(m, bb, p):
    if m.get("item") == "end cap":
        return [round(bb.size.X, 2), round(bb.size.Y, 2), m["length"]]
    return [round(bb.size.X, 2), round(bb.size.Y, 2), m["long_point"]]


def _tup(v):
    return [round(float(v.X), 4), round(float(v.Y), 4), round(float(v.Z), 4)]


# ------------------------------------------------------------ weld beads
class WeldBead(Feature):
    TYPE = "weld_bead"
    LABEL = "Weld Bead"
    DESCRIPTION = ("Weld beads on a Frame: fillet beads (solid, triangular, size = leg) around every member end "
                   "that lands on another member (T-joints), seam beads along mitred and butt corners, or "
                   "groove welds (cosmetic: symbol and length only). Drawings get weld symbols and the weld "
                   "table; the cut list and BOM get bead lengths and mass.")
    PARAMS = [
        Param("frame", "feature_ref", "", "Frame feature to weld"),
        Param("type", "choice", "fillet", "fillet | groove", ["fillet", "groove"]),
        Param("size", "float", 4.0, "Bead size (fillet leg / groove depth) (mm)", minimum=0.1),
        Param("joints", "text", "all", "'all', 'T' (member ends), 'corners' (mitre / butt) or joint numbers"),
        Param("cosmetic", "bool", False, "Cosmetic: symbol, length and mass only, no solid"),
        Param("all_around", "bool", True, "Weld all around each joint (symbol flag)"),
        Param("process", "text", "", "Process note on the symbol tail (GMAW, TIG…)"),
    ]

    def summary(self):
        return f"{self.params['type']} {self.params['size']:g} mm"

    def picked(self, joints):
        sel = (self.params.get("joints") or "all").strip().lower()
        if sel == "all":
            return list(range(len(joints)))
        if sel == "t":
            return [k for k, j in enumerate(joints) if j["kind"] == "T"]
        if sel == "corners":
            return [k for k, j in enumerate(joints) if j["kind"] != "T"]
        if sel == "ends":
            return [k for k, j in enumerate(joints) if j["kind"] in ("T", "butt")]
        return [int(s) for s in sel.replace(";", ",").split(",") if s.strip().isdigit()
                and int(s) < len(joints)]

    def build(self, ctx):
        p = self.params
        fr = getattr(ctx, "frames", {}).get(p["frame"])
        if fr is None:
            raise FeatureError(f"'{p['frame']}' isn't a Frame (or is after this bead)")
        joints = fr["joints"]
        face = fr["face"]
        outer = outer_of(face)
        per = sum(e.length for e in outer.outer_wire().edges())
        beads, rows = [], []
        s = p["size"]
        for k in self.picked(joints):
            j = joints[k]
            length = per
            if j["kind"] in ("T", "butt"):
                i, t = j["run"], j["end"]
                w = fr["orig"][i]
                a = outward(w, t)
                c = Vector(*j["at"])
                pl = end_plane(w, t, fr["rotation"], fr["planes"][i])
                pl = Plane(origin=c, x_dir=pl.x_dir, z_dir=pl.z_dir)
                if p["type"] == "fillet" and not p["cosmetic"]:
                    try:
                        from build123d import offset as _off
                        big = _off(pl * outer, s)
                        big = big.faces()[0] if hasattr(big, "faces") else big
                        back = Plane(origin=c - a * s, x_dir=pl.x_dir, z_dir=pl.z_dir)
                        cone = loft([big, back * outer])
                        core = extrude(pl * outer, s * 1.01, dir=-a)
                        beads.append(cone - core)
                    except Exception as e:  # noqa: BLE001
                        raise FeatureError(f"Bead at joint {k} failed ({e})") from e
            else:
                length = per            # seam around the section at a corner
            rows.append({"joint": k, "kind": j["kind"], "type": p["type"], "size": s, "length": round(length, 1),
                         "at": j["at"], "all_around": p["all_around"], "process": p["process"]})
        if not rows:
            raise FeatureError("No joints picked")
        if beads:
            tool = beads[0]
            for b in beads[1:]:
                tool = tool + b
            ctx.apply(Part(tool.wrapped) if not isinstance(tool, Part) else tool, "join", self.name)
        welds = getattr(ctx, "welds", None)
        if welds is not None:
            welds[self.name] = rows
        rho = 7.85e-6
        area = s * s / 2 if p["type"] == "fillet" else s * s * 0.6
        ctx.cutlists[self.name] = [{"section": f"Weld bead {p['type']} {s:g}", "item": "weld bead",
                                    "length": round(sum(r["length"] for r in rows), 1),
                                    "long_point": round(sum(r["length"] for r in rows), 1), "straight": False,
                                    "kg": round(area * sum(r["length"] for r in rows) * rho, 3),
                                    "joints": len(rows)}]


# ------------------------------------------------------------ cut list
SORTS = ["section", "length", "qty", "sub_weldment", "none"]


def cut_list_items(doc, collect_identical: bool = True, sort: str = "section", include_excluded: bool = False):
    """Cut-list items across all frames, gussets and beads: identical bodies (same section, length, end
    angles) collected with a quantity, bounding box, mass, sub-weldment, and the item's own properties."""
    props = getattr(doc, "cutlist_props", {}) or {}
    rows: dict = {}
    n = 0
    for feat, members in doc.result.cutlists.items():
        for m in members:
            n += 1
            key = (m["section"], m.get("long_point"), m.get("length"), m.get("angle1", 0), m.get("angle2", 0),
                   m.get("sub_weldment", "")) if collect_identical else (feat, n)
            r = rows.get(key)
            if r is None:
                r = rows[key] = {"feature": feat, "section": m["section"], "length": m.get("length"),
                                 "long_point": m.get("long_point"), "angle1": m.get("angle1", 0),
                                 "angle2": m.get("angle2", 0), "qty": 0, "sub_weldment": m.get("sub_weldment", ""),
                                 "bbox": m.get("bbox"), "item_type": m.get("item", "member"), "mids": []}
                if m.get("kg_per_m"):
                    r["kg_per_m"] = round(m["kg_per_m"], 4)
            r["qty"] += 1
            if m.get("mid"):
                r["mids"].append(m["mid"])
            if r.get("kg_per_m"):
                r["total_kg"] = round(r["kg_per_m"] * (r["long_point"] or 0) / 1000 * r["qty"], 3)
            elif m.get("kg"):
                r["total_kg"] = round(m["kg"] * r["qty"], 3)
    out = list(rows.values())
    for r in out:
        r["key"] = item_key(r)
        r.update({k: v for k, v in props.get(r["key"], {}).items() if k not in ("qty",)})
    if not include_excluded:
        out = [r for r in out if not r.get("exclude")]
    keyf = {"section": lambda r: (r["section"], -(r["long_point"] or 0)),
            "length": lambda r: (-(r["long_point"] or 0), r["section"]),
            "qty": lambda r: (-r["qty"], r["section"]),
            "sub_weldment": lambda r: (r["sub_weldment"], r["section"], -(r["long_point"] or 0))}.get(sort)
    if keyf:
        out.sort(key=keyf)
    for i, r in enumerate(out, 1):
        r["item"] = i
    return out


def item_key(r) -> str:
    return f"{r['section']}|{r.get('long_point')}|{r.get('angle1', 0)}|{r.get('angle2', 0)}|{r.get('sub_weldment', '')}"


def set_item_props(doc, key: str, checkpoint=True, **props):
    """Cut-list item properties (description, part number, material, exclude, BOM qty, any custom)."""
    if checkpoint and hasattr(doc, "checkpoint"):
        doc.checkpoint()
    d = getattr(doc, "cutlist_props", None)
    if d is None:
        doc.cutlist_props = d = {}
    cur = d.setdefault(key, {})
    for k, v in props.items():
        if v is None or v == "":
            cur.pop(k, None)
        else:
            cur[k] = v
    if not cur:
        d.pop(key, None)
    return cur


def propagate_prop(doc, prop: str, value, keys=None):
    """Copy one property to several cut-list items (all items when keys is None)."""
    keys = keys if keys is not None else [r["key"] for r in cut_list_items(doc, include_excluded=True)]
    for k in keys:
        set_item_props(doc, k, checkpoint=False, **{prop: value})
    return len(keys)


def cut_list_csv(doc, path, **kw) -> str:
    import csv
    rows = cut_list_items(doc, **kw)
    cols = ["item", "qty", "section", "length", "long_point", "angle1", "angle2", "sub_weldment", "total_kg",
            "description", "part_number"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(cols)
        for r in rows:
            wr.writerow([r.get(c, "") for c in cols])
    return str(path)


def weld_table(doc) -> list[dict]:
    out = []
    for feat, rows in (getattr(doc.result, "welds", {}) or {}).items():
        for r in rows:
            out.append(dict(r, feature=feat))
    return out


# ------------------------------------------------------------ configurations
MACHINING = ("hole", "extrude_cut", "cut", "chamfer", "fillet", "thread")


def weldment_configurations(doc):
    """'As Welded' (machining after the last frame / bead / gusset suppressed) and 'As Machined' (all on)."""
    weld_types = ("frame", "weld_bead", "gusset", "hss")
    idx = [i for i, f in enumerate(doc.features) if f.TYPE in weld_types]
    if not idx:
        raise FeatureError("No frame, bead or gusset in this part")
    last = max(idx)
    after = [f.name for f in doc.features[last + 1:]
             if f.TYPE in MACHINING or (f.TYPE == "extrude" and f.params.get("operation") == "cut")
             or f.TYPE in ("hole",)]
    names = doc.config_names() if hasattr(doc, "config_names") else []
    if "As Machined" not in names:
        doc.add_configuration("As Machined", "Welded and machined", activate=False)
    if "As Welded" not in names:
        doc.add_configuration("As Welded", "Weldment before machining", activate=False)
    doc.set_configuration("As Welded", suppress={n: True for n in after}, checkpoint=False)
    doc.set_configuration("As Machined", suppress={n: False for n in after}, checkpoint=False)
    return {"As Welded": after, "As Machined": []}


NEW_TYPES = (WeldBead,)  # EdgeWeld appended below


# ------------------------------------------------------------ edge welds (pick edges on any solid)
def _faces_of_edge(body, edge):
    return [f for f in body.faces() if any(edge.is_same(g) for g in f.edges())]


def _into(face, P, t, n):
    """Unit direction in `face`, perpendicular to the edge tangent t at P, pointing into the face."""
    d = t.cross(n)
    d = d.normalized() if d.length > 1e-9 else d
    eps = max(0.05, 1e-3 * max(face.bounding_box().diagonal, 1.0))
    try:
        a, b = face.distance_to(P + d * eps), face.distance_to(P - d * eps)
    except Exception:  # noqa: BLE001
        return d
    return d if a <= b else -d


def _edge_frame(body, edge, faces, u, flip=False):
    """At parameter u of an edge: (P, tangent, legs (a, b), concave?, climb face, seat face)."""
    P = edge.position_at(u)
    t = edge.tangent_at(u).normalized()
    f1, f2 = faces[0], faces[1]
    n1, n2 = f1.normal_at(P).normalized(), f2.normal_at(P).normalized()
    d1, d2 = _into(f1, P, t, n1), _into(f2, P, t, n2)
    concave = d1.dot(n2) > 1e-6
    if concave:
        return P, t, (d1, d2), True, f1, f2
    climb, seat = (f1, f2) if f1.area >= f2.area else (f2, f1)
    if flip:
        climb, seat = seat, climb
    dc = d1 if climb is f1 else d2
    ds = d2 if climb is f1 else d1
    return P, t, (dc, -ds), False, climb, seat


def _plate_thickness(body, face):
    """Distance from a planar face to the nearest parallel face facing the other way (the plate thickness)."""
    try:
        if face.geom_type.name != "PLANE":
            return None
        n = face.normal_at(face.center()).normalized()
        best = None
        for g in body.faces():
            if g is face or g.geom_type.name != "PLANE":
                continue
            m = g.normal_at(g.center()).normalized()
            if m.dot(n) < -0.999:
                d = abs((g.center() - face.center()).dot(n))
                if d > 1e-6 and (best is None or d < best):
                    best = d
        return best
    except Exception:  # noqa: BLE001
        return None


def _opposite_edge(body, edge, seat):
    """'Both sides' on an outside edge: the parallel edge of the seat face on the far side of the plate."""
    if edge.geom_type.name != "LINE":
        return None
    t = edge.tangent_at(0.5).normalized()
    P = edge.position_at(0.5)
    best, bd = None, 0.0
    for e in seat.edges():
        if e.is_same(edge) or e.geom_type.name != "LINE":
            continue
        if abs(abs(e.tangent_at(0.5).normalized().dot(t)) - 1) > 1e-6:
            continue
        d = (e.position_at(0.5) - P).length
        if d > bd:
            best, bd = e, d
    return best


def weld_edge_info(body, expr: str, flip=False) -> dict:
    """What the dialog shows: edges picked, total length, inside/outside corners, plate thickness and the
    AWS D1.1 minimum fillet for it."""
    from .selectors import select_edges
    from .weldsym import min_fillet
    edges = select_edges(body, expr)
    total, kinds, th = 0.0, [], []
    for e in edges:
        total += e.length
        fs = _faces_of_edge(body, e)
        if len(fs) < 2:
            kinds.append("open")
            continue
        _P, _t, _legs, conc, climb, seat = _edge_frame(body, e, fs, 0.5, flip)
        kinds.append("inside" if conc else "outside")
        for f in ((climb, seat) if conc else (climb,)):
            v = _plate_thickness(body, f)
            if v:
                th.append(v)
    t = min(th) if th else None
    return {"edges": len(edges), "length": round(total, 3), "lengths": [e.length for e in edges], "kinds": kinds,
            "thickness": round(t, 3) if t else None,
            "min_fillet": min_fillet(t) if t else None, "max_fillet": round(t, 2) if t else None}


def _segments(L, length, pitch, offset=0.0, ends=True):
    """(start, end) distances of weld segments along an edge of length L.
    No length: the whole edge. Length without pitch: one segment, centred. Length and pitch (intermittent, AWS
    A2.4): segments every pitch from the start, plus one at the far end (merged with the last if they touch).
    offset / ends=False: the staggered other side — centred between the arrow side's segments, no end weld."""
    if not length or length >= L - 1e-9:
        return [(0.0, L)]
    if not pitch or pitch < length:
        a = (L - length) / 2
        return [(a, a + length)]
    out, a = [], offset
    while a + length <= L + 1e-9:
        out.append((a, a + length))
        a += pitch
    if ends and out and out[-1][1] < L - 1e-9:
        e0 = L - length
        if e0 <= out[-1][1] + 1e-9:
            out[-1] = (out[-1][0], L)
        else:
            out.append((e0, L))
    return out or [((L - length) / 2, (L + length) / 2)]


def _along(edge, pts, a, b, t):
    """Profile points (at distance a) carried along the edge from a to b."""
    from build123d import Solid
    prof = Face(Wire.make_polygon(pts, close=True))
    if edge.geom_type.name == "LINE":
        return Solid.extrude(prof, t * (b - a))
    L = edge.length
    u0, u1 = a / L, b / L
    seg = edge.trim(u0, u1) if (u0 > 1e-9 or u1 < 1 - 1e-9) else edge
    return sweep(prof, path=Wire([seg]))


def _bulge(A, B, out, sag, n=6):
    """Points strictly between A and B on a parabola bowed by `sag` along `out`."""
    return [A + (B - A) * (i / n) + out * (sag * 4 * (i / n) * (1 - i / n)) for i in range(1, n)]


def _contour_sag(contour, width):
    return {"convex": 0.12, "concave": -0.12}.get(contour or "none", 0.0) * width


def _bead(body, edge, faces, s1, s2, a, b, flip, contour="none"):
    """Solid fillet bead along edge from distance a to b; the weld face follows the contour."""
    L = edge.length
    P, t, (da, db), conc, _c, _s = _edge_frame(body, edge, faces, a / L, flip)
    emb = 0.02 * min(s1, s2)
    base = P - (da + db) * emb if conc else P - db * emb
    A, B = P + da * s1, P + db * s2
    h = B - A
    o = (da + db) - h * ((da + db).dot(h) / h.dot(h))
    o = o.normalized() if o.length > 1e-9 else o
    return _along(edge, [base, A] + _bulge(A, B, o, _contour_sag(contour, h.length)) + [B], a, b, t)


GROOVE_SOLID = ("square", "v", "bevel", "u", "j")


def _groove(body, edge, faces, p, a, b, depth, flip):
    """Groove weld along an outside edge (plate end at a butt joint). The larger face is the weld face S, the
    smaller the joint face J. Returns (prep cut tool, welded bead tool)."""
    L = edge.length
    P = edge.position_at(a / L)
    t = edge.tangent_at(a / L).normalized()
    f1, f2 = faces[0], faces[1]
    S, J = (f1, f2) if f1.area >= f2.area else (f2, f1)
    if flip:
        S, J = J, S
    nS, nJ = S.normal_at(P).normalized(), J.normal_at(P).normalized()
    dS, dJ = _into(S, P, t, nS), _into(J, P, t, nJ)
    T = _plate_thickness(body, S) or depth or 10.0
    k = p["type"]
    D = min(depth or T, T)
    ang = math.radians(float(p.get("angle") or 0))
    half = ang / 2 if k in ("v", "u") else ang
    if k in ("u", "j") and not ang:
        half = math.radians(10)
    w = 0.0 if k == "square" else D * math.tan(min(half, math.radians(80)))
    root = float(p.get("root") or 0)
    r0 = min(D / 3, 3.0) if k in ("u", "j") else 0.0
    e = 0.05
    # this plate's prepared face, top → root
    side = [P + dS * w]
    if r0:
        Cc = P + dJ * (D - r0)
        side.append(Cc + dS * r0)
        side += [Cc + dS * (r0 * math.cos(q)) + dJ * (r0 * math.sin(q))
                 for q in (math.pi / 2 * i / 6 for i in range(1, 6))]
    side.append(P + dJ * D)
    prep = None
    if k != "square":
        prep = _along(edge, [P + nS * e + nJ * e, P + dS * w + nS * e] + side[1:-1] + [P + dJ * D + nJ * e],
                      a, b, t)
    # the mating plate's face: mirrored prep for V / U, square for bevel / J / square
    mirror = [P + nJ * root + (-dS) * (q - P).dot(dS) + dJ * (q - P).dot(dJ)
              for q in side] if k in ("v", "u") else [P + nJ * root, P + dJ * D + nJ * root]
    if k not in ("v", "u"):
        mirror = mirror[::-1]
    contour = p.get("contour") or "none"
    toe = 0.0 if contour in ("flush", "concave") else min(1.5, 0.15 * D + 0.5)
    TL = P + dS * (w + toe)
    TR = mirror[0] + (-dS) * toe if k in ("v", "u") else P + nJ * (root + toe)
    width = (TL - TR).length
    sag = {"flush": 0.0, "concave": -0.08 * width}.get(contour, min(3.0, 0.12 * width + 0.5))
    low = [q for q in mirror[::-1]] if k in ("v", "u") else mirror
    pts = [TL] + side + low + [TR]
    pts += _bulge(TR, TL, nS, sag)
    pts = [q for i, q in enumerate(pts) if i == 0 or (q - pts[i - 1]).length > 1e-6]
    bead = _along(edge, pts, a, b, t)
    if p.get("melt_thru") and D >= T - 1e-6:
        Pb = P + dJ * T
        A, B = Pb + nJ * (root + 1.0), Pb - dS * 1.0
        bead = bead + _along(edge, [A, B] + _bulge(B, A, -nS, 1.0), a, b, t)
    return prep, bead


class EdgeWeld(Feature):
    TYPE = "edge_weld"
    LABEL = "Weld"
    DESCRIPTION = ("Weld on picked edges of any solid, with a full AWS A2.4 weld symbol: fillet (solid bead in "
                   "an inside corner, or standing on the mating face along an outside edge; contour shapes the "
                   "bead face), grooves (square, V, bevel, U, J cut the joint prep and fill it with bead and "
                   "crown — show 'prep' for the plate before welding; melt-thru adds root reinforcement; flare), plug/slot, spot, seam, stud, back, surfacing, edge; arrow / other / both "
                   "sides; size, unequal leg, throat, length-pitch, stagger, groove angle, root opening, contour, "
                   "finish, all around, field weld, melt-thru, backing, process. Drawings get the symbol and the "
                   "weld table; the cut list gets bead length and mass.")
    PARAMS = [
        Param("edges", "edges", "", "Edges to weld (pick in the 3D view)"),
        Param("type", "choice", "fillet", "Weld type", list(_WT)),
        Param("side", "choice", "arrow", "arrow | other | both | none", ["arrow", "other", "both", "none"]),
        Param("size", "float", 5.0, "Size: fillet leg / depth of bevel / plug Ø (mm)", minimum=0.0),
        Param("leg2", "float", 0.0, "Fillet second leg (0 = equal) (mm)", minimum=0.0),
        Param("size2", "float", 0.0, "Other-side size (0 = same) (mm)", minimum=0.0),
        Param("throat", "float", 0.0, "Groove weld size E (0 = CJP) (mm)", minimum=0.0),
        Param("length", "float", 0.0, "Segment length (0 = full edge) (mm)", minimum=0.0),
        Param("pitch", "float", 0.0, "Pitch of intermittent segments (0 = continuous) (mm)", minimum=0.0),
        Param("stagger", "bool", False, "Stagger both-sides intermittent welds"),
        Param("angle", "float", 0.0, "Groove angle (°)", minimum=0.0),
        Param("root", "float", 0.0, "Root opening (mm)", minimum=0.0),
        Param("count", "int", 0, "Number of spot / plug / stud welds", minimum=0),
        Param("contour", "choice", "none", "Contour", ["none", "flush", "convex", "concave"]),
        Param("finish", "choice", "", "Finish: C G H M R U", ["", "C", "G", "H", "M", "R", "U"]),
        Param("all_around", "bool", False, "Weld all around"),
        Param("field", "bool", False, "Field weld"),
        Param("melt_thru", "bool", False, "Melt-thru"),
        Param("backing", "choice", "none", "Backing", ["none", "backing", "spacer", "insert"]),
        Param("process", "text", "", "Process (tail): GMAW, SMAW, GTAW…"),
        Param("spec", "text", "", "Specification / WPS (tail)"),
        Param("solid", "bool", True, "Model the weld: fillet beads, groove preps and groove beads"),
        Param("show", "choice", "welded", "welded = bead with contour and crown | prep = joint prep only "
                                          "(material removed, before welding)", ["welded", "prep"]),
        Param("flip", "bool", False, "Outside edge: swap climb and seat faces"),
    ]

    def spec(self) -> dict:
        from .weldsym import default_spec
        return {k: self.params.get(k, v) for k, v in default_spec().items()}

    def summary(self):
        from .weldsym import call_out
        return call_out(self.spec())

    def build(self, ctx):
        from .selectors import select_edges, SelectorError
        from .weldsym import WELD_TYPES, allowed
        p = self.params
        body = ctx.require_body()
        if not (p.get("edges") or "").strip():
            raise FeatureError("Pick the edges to weld")
        try:
            edges = select_edges(body, p["edges"])
        except SelectorError as e:
            raise FeatureError(str(e)) from e
        k = p["type"] if p["type"] in WELD_TYPES else "fillet"
        if not allowed(k, p["side"]):
            raise FeatureError(f"{WELD_TYPES[k][0]}: '{p['side']}' side isn't used (AWS A2.4)")
        s1 = float(p["size"] or 0)
        s2 = float(p.get("leg2") or 0) or s1
        so = float(p.get("size2") or 0) or s1
        model = bool(p.get("solid", True)) and s1 > 0 and (k == "fillet" or k in GROOVE_SOLID)
        show = p.get("show") or "welded"
        beads, cuts, rows, welded = [], [], [], 0.0
        Lg, Pt = float(p["length"] or 0), float(p["pitch"] or 0)
        for i, e in enumerate(edges):
            fs = _faces_of_edge(body, e)
            L = e.length
            segs = _segments(L, Lg, Pt)
            wl = sum(b - a for a, b in segs)
            sides = 2 if p["side"] == "both" else 1
            welded += wl * sides
            if model and len(fs) >= 2:
                _P, _t, _legs, conc, climb, seat = _edge_frame(body, e, fs, 0.5, p.get("flip"))
                if k != "fillet" and conc:
                    raise FeatureError(f"Edge {i + 1}: groove welds go on an outside edge (the plate end at the "
                                       "joint), not an inside corner")
                jobs = []
                if p["side"] != "other" or conc:
                    jobs.append((e, fs, s1, s2, segs))
                if p["side"] in ("both", "other") and not conc:
                    # fillet: far side of the standing plate; groove: the opposite face of the plate (double groove)
                    o = _opposite_edge(body, e, seat if k == "fillet" else
                                       (climb if climb.area < seat.area else seat))
                    if o is not None:
                        ref = seat if k == "fillet" else (climb if climb.area < seat.area else seat)
                        ofs = [ref] + [f for f in _faces_of_edge(body, o) if not f.is_same(ref)][:1]
                        osg = _segments(o.length, Lg, Pt)
                        if p.get("stagger") and Pt:
                            osg = _segments(o.length, Lg, Pt, Pt / 2, ends=False)
                        jobs.append((o, ofs[::-1] if len(ofs) == 2 else ofs, so, so, osg))
                for edge, ff, a1, a2, sg in jobs:
                    if len(ff) < 2:
                        continue
                    for a, b in sg:
                        try:
                            if k == "fillet":
                                if show == "welded":
                                    beads.append(_bead(body, edge, ff, a1, a2, a, b, p.get("flip"), p.get("contour")))
                            else:
                                if (a, b) == sg[0]:               # the prep runs the whole edge
                                    prep, _bd = _groove(body, edge, ff, p, 0.0, edge.length, a1, p.get("flip"))
                                    if prep is not None:
                                        cuts.append(prep)
                                if show == "welded":
                                    beads.append(_groove(body, edge, ff, p, a, b, a1, p.get("flip"))[1])
                        except FeatureError:
                            raise
                        except Exception as ex:  # noqa: BLE001
                            raise FeatureError(f"Weld on edge {i + 1} failed ({ex})") from ex
            m = e.position_at(0.5)
            rows.append({"joint": i, "kind": "edge", "type": k, "size": s1, "length": round(weld_estimate(p, [L])["welded"], 1),
                         "at": [m.X, m.Y, m.Z], "all_around": bool(p["all_around"]), "process": p["process"],
                         "symbol": self.spec()})
        for group, op in ((cuts, "cut"), (beads, "join")):
            if group:
                tool = group[0]
                for b in group[1:]:
                    tool = tool + b
                ctx.apply(tool if isinstance(tool, Part) else Part(tool.wrapped), op, self.name)
        welds = getattr(ctx, "welds", None)
        if welds is not None:
            welds[self.name] = rows
        area = weld_area(p)
        welded = weld_estimate(p, [e.length for e in edges])["welded"]
        from .weldsym import size_text
        ctx.cutlists[self.name] = [{"section": f"Weld {WELD_TYPES[k][0].lower()} {size_text(self.spec())}",
                                    "item": "weld bead",
                                    "length": round(welded, 1), "long_point": round(welded, 1), "straight": False,
                                    "kg": round(area * welded * STEEL, 3), "joints": len(rows)}]
NEW_TYPES = NEW_TYPES + (EdgeWeld,)

STEEL = 7.85e-6          # kg/mm³


def weld_area(p: dict) -> float:
    """Weld-metal cross-section (mm²) of one side of a weld spec."""
    k = p.get("type", "fillet")
    s1 = float(p.get("size") or 0)
    s2 = float(p.get("leg2") or 0) or s1
    fam = _WT.get(k, ("", "fillet"))[1]
    if fam == "fillet":
        return s1 * s2 / 2
    if fam == "groove":
        ang = math.radians(float(p.get("angle") or 0))
        return s1 * (float(p.get("root") or 0) + s1 * math.tan(ang / (2 if k in ("v", "u") else 1))) + s1 * 1.5
    return s1 * s1 * 0.6


def weld_estimate(p: dict, edge_lengths) -> dict:
    """Segments, welded length (mm) and weld-metal mass (kg) for a spec on edges of the given lengths."""
    Lg, Pt = float(p.get("length") or 0), float(p.get("pitch") or 0)
    n, welded = 0, 0.0
    for L in edge_lengths:
        sg = _segments(L, Lg, Pt)
        sides = [sg]
        if p.get("side") == "both":
            sides.append(_segments(L, Lg, Pt, Pt / 2, ends=False) if p.get("stagger") and Pt else sg)
        for g in sides:
            n += len(g)
            welded += sum(b - a for a, b in g)
    return {"segments": n, "welded": welded, "kg": weld_area(p) * welded * STEEL}
