"""PCB layout: footprints on a board, ratsnest, a two-layer grid autorouter, design rule check, and Gerber RS-274X /
Excellon drill output.

Board coordinates are millimetres with the origin at the board's lower-left corner, viewed from the top. A part's
placement is part.pcb = {x, y, rot, side}. Traces: {"net", "layer": "top"|"bottom", "width", "pts": [[x, y], ...]};
vias: {"net", "x", "y", "drill", "dia"}.
"""
from __future__ import annotations

import heapq
import io
import math
import zipfile
from dataclasses import dataclass

from . import parts as P
from .model import Circuit


@dataclass
class Pad:
    ref: str
    num: str
    net: str
    x: float
    y: float
    shape: str
    w: float
    h: float
    drill: float
    rot: int

    def poly(self):
        from shapely.geometry import Point, box
        from shapely import affinity
        if self.shape == "round":
            return Point(self.x, self.y).buffer(self.w / 2, 16)
        g = box(self.x - self.w / 2, self.y - self.h / 2, self.x + self.w / 2, self.y + self.h / 2)
        if self.shape == "oval":
            r = min(self.w, self.h) / 2
            g = g.buffer(-r + 1e-6).buffer(r, 16) if r > 1e-6 else g
        return affinity.rotate(g, self.rot, origin=(self.x, self.y)) if self.rot % 180 else g


def placed(c: Circuit):
    """Parts that have a footprint (power ports and ground have none)."""
    return [p for p in c.parts if P.footprint(p.defn.footprint)]


def _xf(pl, x, y):
    if pl.get("side") == "bottom":
        x = -x
    r = math.radians(pl.get("rot", 0))
    cs, sn = math.cos(r), math.sin(r)
    return (pl["x"] + x * cs - y * sn, pl["y"] + x * sn + y * cs)


def pads(c: Circuit) -> list[Pad]:
    pin_net = c.pin_net()
    out = []
    for p in placed(c):
        if not p.pcb:
            continue
        fp = P.footprint(p.defn.footprint)
        for num, x, y, shape, w, h, drill in fp.pads:
            X, Y = _xf(p.pcb, x, y)
            out.append(Pad(p.ref, num, pin_net.get((p.ref, num), ""), X, Y, shape, w, h, drill, int(p.pcb.get("rot", 0))))
    return out


def courtyard(p):
    from shapely.geometry import box
    from shapely import affinity
    fp = P.footprint(p.defn.footprint)
    w, h = fp.outline
    g = box(p.pcb["x"] - w / 2, p.pcb["y"] - h / 2, p.pcb["x"] + w / 2, p.pcb["y"] + h / 2)
    return affinity.rotate(g, p.pcb.get("rot", 0), origin=(p.pcb["x"], p.pcb["y"]))


# ------------------------------------------------------------ placement
def auto_place(c: Circuit, margin: float = 3.0, gap: float = 2.5, keep_placed: bool = False,
               fit_board: bool = True):
    """Place footprints in rows, connected parts next to each other. fit_board sizes the board to the
    placement (plus margin and routing room); otherwise the board keeps its width and grows taller if needed."""
    ps = placed(c)
    if not ps:
        return
    nets = c.nets()
    adj = {p.ref: set() for p in ps}
    for members in nets.values():
        refs = {r for r, _ in members if r in adj}
        if len(refs) > 12:                                 # power nets say little about locality
            continue
        for a in refs:
            adj[a] |= refs - {a}
    size = {p.ref: P.footprint(p.defn.footprint).outline for p in ps}
    order, seen = [], set()
    for start in sorted(ps, key=lambda p: -size[p.ref][0] * size[p.ref][1]):
        if start.ref in seen:
            continue
        queue = [start.ref]
        while queue:
            r = queue.pop(0)
            if r in seen:
                continue
            seen.add(r)
            order.append(r)
            queue += sorted(adj[r] - seen)
    b = c.board
    area = sum((w + gap) * (h + gap) for w, h in size.values())
    width = max(max(s[0] for s in size.values()), math.sqrt(area) * 1.35)     # roughly square
    if not fit_board:
        width = max(b.w - 2 * margin, max(s[0] for s in size.values()))
    x = y = 0.0
    row_h = 0.0
    pos = {}
    used_w = 0.0
    for r in order:
        w, h = size[r]
        if x > 0 and x + w > width:
            x, y = 0.0, y + row_h + gap
            row_h = 0.0
        pos[r] = (margin + x + w / 2, margin + y + h / 2)
        x += w + gap
        used_w = max(used_w, x - gap)
        row_h = max(row_h, h)
    used_h = y + row_h + 2 * margin
    if fit_board:                                           # board = the placement plus the margin, routing room
        b.w = float(math.ceil(used_w + 2 * margin + 4))
        b.h = float(math.ceil(used_h + 4))
    elif used_h > b.h:
        b.h = math.ceil(used_h)
    top = b.h - 2                                           # rows from the top edge down
    for p in ps:
        if keep_placed and p.pcb:
            continue
        px, py = pos[p.ref]
        p.pcb = {"x": round(px + 2, 3), "y": round(top - py, 3), "rot": 0, "side": "top"}


# ------------------------------------------------------------ connectivity on the board
def _copper_groups(c: Circuit):
    """Union pads, trace vertices and vias that touch on the board → set of connected pad keys per group."""
    pd = pads(c)
    parent = {}

    def f(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def u(a, b):
        parent[f(a)] = f(b)
    items = []                     # (key, geometry, layers)
    for p in pd:
        items.append((("pad", p.ref, p.num), p.poly(), {"top", "bottom"} if p.drill > 0 else {"top"}))
    from shapely.geometry import LineString, Point
    for i, t in enumerate(c.traces):
        g = LineString(t["pts"]).buffer(t.get("width", c.board.track) / 2) if len(t["pts"]) > 1 else Point(t["pts"][0]).buffer(0.1)
        items.append((("trace", i), g, {t["layer"]}))
    for i, v in enumerate(c.vias):
        items.append((("via", i), Point(v["x"], v["y"]).buffer(v.get("dia", c.board.via_dia) / 2), {"top", "bottom"}))
    for k, _g, _l in items:
        f(k)
    for i in range(len(items)):
        ki, gi, li = items[i]
        for j in range(i + 1, len(items)):
            kj, gj, lj = items[j]
            if li & lj and gi.intersects(gj):
                u(ki, kj)
    return pd, f


def ratsnest(c: Circuit) -> list[tuple]:
    """Unrouted connections [(net, (x1, y1), (x2, y2))]: per net, a minimum spanning tree between copper islands."""
    pd, f = _copper_groups(c)
    by_net = {}
    for p in pd:
        if p.net:
            by_net.setdefault(p.net, []).append(p)
    out = []
    for net, ps in by_net.items():
        islands = {}
        for p in ps:
            islands.setdefault(f(("pad", p.ref, p.num)), []).append(p)
        groups = list(islands.values())
        if len(groups) < 2:
            continue
        connected = [groups[0]]
        rest = groups[1:]
        while rest:
            best = None
            for gi, g in enumerate(rest):
                for a in (q for grp in connected for q in grp):
                    for b in g:
                        d = math.hypot(a.x - b.x, a.y - b.y)
                        if best is None or d < best[0]:
                            best = (d, gi, a, b)
            _d, gi, a, b = best
            out.append((net, (a.x, a.y), (b.x, b.y), (a.ref, a.num), (b.ref, b.num)))
            connected.append(rest.pop(gi))
    return out


# ------------------------------------------------------------ autorouter
def autoroute(c: Circuit, grid: float = 0.5, via_cost: float = 8.0, layers: tuple = ("top", "bottom"),
              max_cells: int = 400000) -> dict:
    """Route every ratsnest connection on a grid with A*: Manhattan moves on each layer and vias between them.
    Other nets' copper (pads, traces, vias) is blocked with the clearance. Short connections go first."""
    from shapely.geometry import LineString, Point
    b = c.board
    nx, ny = int(b.w / grid) + 1, int(b.h / grid) + 1
    if nx * ny * len(layers) > max_cells:
        grid = math.sqrt(b.w * b.h * len(layers) / max_cells) * 1.05
        nx, ny = int(b.w / grid) + 1, int(b.h / grid) + 1
    tw, cl = b.track, b.clearance
    routed, failed = 0, []
    todo = sorted(ratsnest(c), key=lambda r: math.dist(r[1], r[2]))
    L = len(layers)

    def cell(x, y):
        return (min(max(int(round(x / grid)), 0), nx - 1), min(max(int(round(y / grid)), 0), ny - 1))

    for net, a, bpt, _ra, _rb in todo:
        # obstacle map for this net
        block = [bytearray(nx * ny) for _ in range(L)]
        inflate = tw / 2 + cl

        def mark(geom, lyrs, own):
            if own:
                return
            minx, miny, maxx, maxy = geom.buffer(inflate).bounds
            g2 = geom.buffer(inflate)
            for ix in range(max(int(minx / grid), 0), min(int(maxx / grid) + 2, nx)):
                for iy in range(max(int(miny / grid), 0), min(int(maxy / grid) + 2, ny)):
                    if g2.contains(Point(ix * grid, iy * grid)):
                        for li, ln in enumerate(layers):
                            if ln in lyrs:
                                block[li][iy * nx + ix] = 1
        for p in pads(c):
            mark(p.poly(), {"top", "bottom"} if p.drill > 0 else {"top"}, p.net == net)
        for t in c.traces:
            if len(t["pts"]) > 1:
                mark(LineString(t["pts"]).buffer(t.get("width", tw) / 2), {t["layer"]}, t["net"] == net)
        for v in c.vias:
            mark(Point(v["x"], v["y"]).buffer(v.get("dia", b.via_dia) / 2), {"top", "bottom"}, v["net"] == net)
        edge = int(math.ceil((tw / 2 + 0.3) / grid))           # keep off the board edge
        for li in range(L):
            for ix in range(nx):
                for iy in list(range(edge)) + list(range(ny - edge, ny)):
                    block[li][iy * nx + ix] = 1
            for iy in range(ny):
                for ix in list(range(edge)) + list(range(nx - edge, nx)):
                    block[li][iy * nx + ix] = 1
        s, g = cell(*a), cell(*bpt)
        starts = [(s[0], s[1], li) for li in range(L)]
        goals = {(g[0], g[1], li) for li in range(L)}
        for sx, sy, sl in starts + list(goals):
            block[sl][sy * nx + sx] = 0
        path = _astar(starts, goals, block, nx, ny, L, via_cost)
        if not path:
            failed.append(f"{net}: {_ra[0]}.{_ra[1]} → {_rb[0]}.{_rb[1]}")
            continue
        routed += 1
        # path → traces per layer + vias
        seg = [path[0]]
        for prev, cur in zip(path, path[1:]):
            if cur[2] != prev[2]:
                _emit(c, net, seg, layers, grid, a, bpt)
                c.vias.append({"net": net, "x": round(cur[0] * grid, 3), "y": round(cur[1] * grid, 3),
                               "drill": b.via_drill, "dia": b.via_dia})
                seg = [cur]
            else:
                seg.append(cur)
        _emit(c, net, seg, layers, grid, a, bpt)
    return {"routed": routed, "failed": failed, "grid": grid}


def _emit(c, net, seg, layers, grid, a, b):
    if len(seg) < 2:
        return
    pts = [[x * grid, y * grid] for x, y, _l in seg]
    # snap the ends onto the pad centres
    for end, idx in ((a, 0), (b, -1)):
        if math.dist(pts[idx], end) < grid * 0.75:
            pts[idx] = [end[0], end[1]]
    simp = [pts[0]]
    for i in range(1, len(pts) - 1):
        x0, y0 = simp[-1]
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        if abs((x1 - x0) * (y2 - y1) - (y1 - y0) * (x2 - x1)) > 1e-9:
            simp.append(pts[i])
    simp.append(pts[-1])
    c.traces.append({"net": net, "layer": layers[seg[0][2]], "width": c.board.track,
                     "pts": [[round(x, 3), round(y, 3)] for x, y in simp]})


def _astar(starts, goals, block, nx, ny, L, via_cost):
    gx, gy = next(iter(goals))[:2]
    h = lambda x, y: abs(x - gx) + abs(y - gy)   # noqa: E731
    best = {}
    came = {}
    heap = []
    for s in starts:
        best[s] = 0.0
        heapq.heappush(heap, (h(s[0], s[1]), 0.0, s, None))
    while heap:
        f, gcost, cur, d = heapq.heappop(heap)
        if cur in goals:
            path = [cur]
            while path[-1] in came:
                path.append(came[path[-1]])
            return path[::-1]
        if gcost > best.get(cur, 1e18):
            continue
        x, y, l = cur
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            X, Y = x + dx, y + dy
            if 0 <= X < nx and 0 <= Y < ny and not block[l][Y * nx + X]:
                step = 1.0 + (0.4 if d is not None and d != (dx, dy) else 0.0)     # prefer straight runs
                if l == 1:
                    step += 0.1 * (dx != 0)                                         # bottom: prefer vertical
                elif dy != 0:
                    step += 0.1
                nxt = (X, Y, l)
                ng = gcost + step
                if ng < best.get(nxt, 1e18):
                    best[nxt] = ng
                    came[nxt] = cur
                    heapq.heappush(heap, (ng + h(X, Y), ng, nxt, (dx, dy)))
        for l2 in range(L):
            if l2 != l and not block[l2][y * nx + x]:
                nxt = (x, y, l2)
                ng = gcost + via_cost
                if ng < best.get(nxt, 1e18):
                    best[nxt] = ng
                    came[nxt] = cur
                    heapq.heappush(heap, (ng + h(x, y), ng, nxt, None))
    return None


def clear_routing(c: Circuit, net: str | None = None):
    c.traces = [t for t in c.traces if net and t["net"] != net]
    c.vias = [v for v in c.vias if net and v["net"] != net]


# ------------------------------------------------------------ DRC
def drc(c: Circuit) -> list[dict]:
    """Clearances between different nets, unrouted connections, parts off the board or overlapping."""
    from shapely.geometry import LineString, Point, box
    b = c.board
    out = []
    items = []
    for p in pads(c):
        items.append((p.net, p.poly(), {"top", "bottom"} if p.drill > 0 else {"top"}, f"{p.ref}.{p.num}"))
    for t in c.traces:
        if len(t["pts"]) > 1:
            items.append((t["net"], LineString(t["pts"]).buffer(t.get("width", b.track) / 2),
                          {t["layer"]}, f"track {t['net']}"))
    for v in c.vias:
        items.append((v["net"], Point(v["x"], v["y"]).buffer(v.get("dia", b.via_dia) / 2), {"top", "bottom"}, f"via {v['net']}"))
    for i in range(len(items)):
        ni, gi, li, di = items[i]
        for j in range(i + 1, len(items)):
            nj, gj, lj, dj = items[j]
            if ni and ni == nj or not (li & lj):
                continue
            d = gi.distance(gj)
            if d < b.clearance - 1e-6:
                x, y = gi.centroid.x, gi.centroid.y
                out.append({"level": "error", "message": f"Clearance {d:.2f} mm < {b.clearance} between {di} and {dj}",
                            "x": round(x, 2), "y": round(y, 2)})
    edge = box(0, 0, b.w, b.h)
    cy = {}
    for p in placed(c):
        if not p.pcb:
            out.append({"level": "error", "message": f"{p.ref} is not placed on the board"})
            continue
        g = courtyard(p)
        cy[p.ref] = g
        if not edge.contains(g):
            out.append({"level": "error", "message": f"{p.ref} is off the board edge", "x": p.pcb["x"], "y": p.pcb["y"]})
    refs = list(cy)
    for i in range(len(refs)):
        for j in range(i + 1, len(refs)):
            if cy[refs[i]].intersection(cy[refs[j]]).area > 0.5:
                out.append({"level": "warning", "message": f"{refs[i]} and {refs[j]} courtyards overlap"})
    for net, a, bpt, ra, rb in ratsnest(c):
        out.append({"level": "error", "message": f"Unrouted: {net} {ra[0]}.{ra[1]} → {rb[0]}.{rb[1]}",
                    "x": round(a[0], 2), "y": round(a[1], 2)})
    return out


# ------------------------------------------------------------ Gerber / Excellon
def _g(v):
    return f"{int(round(v * 1e6)):d}"                       # 4.6 format, mm


def _gerber(name, func, body: list[str], apertures: dict) -> str:
    out = ["G04 Daedalus circuit — %s*" % name, "%FSLAX46Y46*%", "%MOMM*%", f"%TF.FileFunction,{func}*%",
           "%LPD*%"]
    for code, spec in apertures.items():
        out.append(f"%ADD{code}{spec}*%")
    out += body + ["M02*"]
    return "\n".join(out) + "\n"


class _Ap:
    def __init__(self):
        self.ap = {}

    def get(self, spec):
        if spec not in self.ap:
            self.ap[spec] = 10 + len(self.ap)
        return self.ap[spec]

    def table(self):
        return {code: spec for spec, code in self.ap.items()}


def gerbers(c: Circuit) -> dict[str, str]:
    """{filename: content} for copper, mask, silkscreen, outline and drill."""
    b = c.board
    files = {}
    pd = pads(c)

    def pad_flash(ap, p, grow=0.0):
        w, h = p.w + grow, p.h + grow
        if p.rot % 180 == 90:
            w, h = h, w
        if p.shape == "round":
            code = ap.get(f"C,{w:.4f}")
        elif p.shape == "oval":
            code = ap.get(f"O,{w:.4f}X{h:.4f}")
        else:
            code = ap.get(f"R,{w:.4f}X{h:.4f}")
        return [f"D{code}*", f"X{_g(p.x)}Y{_g(p.y)}D03*"]

    for layer, tag, func in (("top", "F_Cu", "Copper,L1,Top"), ("bottom", "B_Cu", "Copper,L2,Bot")):
        ap, body = _Ap(), []
        for p in pd:
            if p.drill > 0 or layer == "top":
                body += pad_flash(ap, p)
        for v in c.vias:
            code = ap.get("C,%.4f" % v.get("dia", b.via_dia))
            body += [f"D{code}*", f"X{_g(v['x'])}Y{_g(v['y'])}D03*"]
        for t in c.traces:
            if t["layer"] != layer or len(t["pts"]) < 2:
                continue
            code = ap.get("C,%.4f" % t.get("width", b.track))
            body.append(f"D{code}*")
            x0, y0 = t["pts"][0]
            body.append(f"X{_g(x0)}Y{_g(y0)}D02*")
            for x, y in t["pts"][1:]:
                body.append(f"X{_g(x)}Y{_g(y)}D01*")
        files[f"{c.name}-{tag}.gbr"] = _gerber(c.name, func, body, ap.table())
    for side, tag, func in (("top", "F_Mask", "Soldermask,Top"), ("bottom", "B_Mask", "Soldermask,Bot")):
        ap, body = _Ap(), []
        for p in pd:
            if p.drill > 0 or side == "top":
                body += pad_flash(ap, p, 0.1)
        files[f"{c.name}-{tag}.gbr"] = _gerber(c.name, func, body, ap.table())
    ap, body = _Ap(), []                                    # silkscreen: footprint outlines and references
    code = ap.get("C,0.1500")
    body.append(f"D{code}*")
    for p in placed(c):
        if not p.pcb or p.pcb.get("side") == "bottom":
            continue
        g = courtyard(p)
        xs, ys = g.exterior.coords.xy
        body.append(f"X{_g(xs[0])}Y{_g(ys[0])}D02*")
        for x, y in zip(xs[1:], ys[1:]):
            body.append(f"X{_g(x)}Y{_g(y)}D01*")
        body += _text_strokes(p.ref, p.pcb["x"] - len(p.ref) * 0.6, g.bounds[3] + 0.4, 1.0)
    files[f"{c.name}-F_SilkS.gbr"] = _gerber(c.name, "Legend,Top", body, ap.table())
    ap, body = _Ap(), []
    body.append(f"D{ap.get('C,0.1000')}*")
    pts = [(0, 0), (b.w, 0), (b.w, b.h), (0, b.h), (0, 0)]
    body.append(f"X{_g(pts[0][0])}Y{_g(pts[0][1])}D02*")
    for x, y in pts[1:]:
        body.append(f"X{_g(x)}Y{_g(y)}D01*")
    files[f"{c.name}-Edge_Cuts.gbr"] = _gerber(c.name, "Profile,NP", body, ap.table())
    # Excellon drill (PTH)
    tools = {}
    holes = [(p.drill, p.x, p.y) for p in pd if p.drill > 0] + \
            [(v.get("drill", b.via_drill), v["x"], v["y"]) for v in c.vias] + [(d, x, y) for x, y, d in b.holes]
    for d, _x, _y in holes:
        tools.setdefault(round(d, 3), len(tools) + 1)
    lines = ["M48", "; Daedalus circuit drill file", "METRIC,TZ", "FMAT,2"]
    lines += [f"T{t}C{d:.3f}" for d, t in tools.items()] + ["%", "G90", "G05"]
    for d, t in tools.items():
        lines.append(f"T{t}")
        lines += [f"X{x:.3f}Y{y:.3f}" for dd, x, y in holes if round(dd, 3) == d]
    lines.append("M30")
    files[f"{c.name}.drl"] = "\n".join(lines) + "\n"
    return files


def export_gerbers(c: Circuit, path: str) -> str:
    """Write a zip of Gerbers + drill (ready to upload to a board house)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in gerbers(c).items():
            z.writestr(name, text)
    with open(path, "wb") as f:
        f.write(buf.getvalue())
    return path


# minimal stroke font for references (digits, capitals, a few symbols), unit height 1
_FONT = {
    "0": [[(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]], "1": [[(0.5, 0), (0.5, 1)]], "2": [[(0, 1), (1, 1), (1, 0.5), (0, 0.5), (0, 0), (1, 0)]],
    "3": [[(0, 1), (1, 1), (1, 0), (0, 0)], [(0, 0.5), (1, 0.5)]], "4": [[(0, 1), (0, 0.5), (1, 0.5)], [(1, 1), (1, 0)]],
    "5": [[(1, 1), (0, 1), (0, 0.5), (1, 0.5), (1, 0), (0, 0)]], "6": [[(1, 1), (0, 1), (0, 0), (1, 0), (1, 0.5), (0, 0.5)]],
    "7": [[(0, 1), (1, 1), (1, 0)]], "8": [[(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)], [(0, 0.5), (1, 0.5)]],
    "9": [[(1, 0.5), (0, 0.5), (0, 1), (1, 1), (1, 0)]], "R": [[(0, 0), (0, 1), (1, 1), (1, 0.5), (0, 0.5), (1, 0)]],
    "C": [[(1, 1), (0, 1), (0, 0), (1, 0)]], "D": [[(0, 0), (0, 1), (0.7, 1), (1, 0.7), (1, 0.3), (0.7, 0), (0, 0)]],
    "Q": [[(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)], [(0.6, 0.3), (1.1, -0.1)]], "U": [[(0, 1), (0, 0), (1, 0), (1, 1)]],
    "J": [[(1, 1), (1, 0), (0, 0), (0, 0.3)]], "L": [[(0, 1), (0, 0), (1, 0)]], "V": [[(0, 1), (0.5, 0), (1, 1)]],
    "S": [[(1, 1), (0, 1), (0, 0.5), (1, 0.5), (1, 0), (0, 0)]], "W": [[(0, 1), (0.25, 0), (0.5, 0.5), (0.75, 0), (1, 1)]],
    "B": [[(0, 0), (0, 1), (0.8, 1), (0.8, 0.5), (0, 0.5)], [(0.8, 0.5), (1, 0.5), (1, 0), (0, 0)]],
    "T": [[(0, 1), (1, 1)], [(0.5, 1), (0.5, 0)]], "M": [[(0, 0), (0, 1), (0.5, 0.5), (1, 1), (1, 0)]],
    "A": [[(0, 0), (0, 1), (1, 1), (1, 0)], [(0, 0.5), (1, 0.5)]], "F": [[(1, 1), (0, 1), (0, 0)], [(0, 0.5), (0.7, 0.5)]],
    "Y": [[(0, 1), (0.5, 0.5), (1, 1)], [(0.5, 0.5), (0.5, 0)]], "K": [[(0, 0), (0, 1)], [(1, 1), (0, 0.5), (1, 0)]],
    "P": [[(0, 0), (0, 1), (1, 1), (1, 0.5), (0, 0.5)]], "G": [[(1, 1), (0, 1), (0, 0), (1, 0), (1, 0.5), (0.5, 0.5)]],
    "N": [[(0, 0), (0, 1), (1, 0), (1, 1)]], "E": [[(1, 1), (0, 1), (0, 0), (1, 0)], [(0, 0.5), (0.7, 0.5)]],
    "H": [[(0, 0), (0, 1)], [(1, 0), (1, 1)], [(0, 0.5), (1, 0.5)]], "I": [[(0.5, 0), (0.5, 1)]],
    "X": [[(0, 0), (1, 1)], [(0, 1), (1, 0)]], "Z": [[(0, 1), (1, 1), (0, 0), (1, 0)]], "O": [[(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]],
    "+": [[(0, 0.5), (1, 0.5)], [(0.5, 0), (0.5, 1)]], "-": [[(0, 0.5), (1, 0.5)]],
}


def text_paths(text, x, y, h):
    out = []
    for i, ch in enumerate(str(text).upper()):
        for stroke in _FONT.get(ch, []):
            out.append([(x + (i * 1.25 + sx * 0.8) * h, y + sy * h) for sx, sy in stroke])
    return out


def _text_strokes(text, x, y, h):
    out = []
    for stroke in text_paths(text, x, y, h):
        out.append(f"X{_g(stroke[0][0])}Y{_g(stroke[0][1])}D02*")
        out += [f"X{_g(px)}Y{_g(py)}D01*" for px, py in stroke[1:]]
    return out
