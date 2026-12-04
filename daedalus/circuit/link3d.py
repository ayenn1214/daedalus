"""The circuit's links to the 3D model: a board outline from a sketch, keeping the 3D board up to date, mounting the
board on a face of another part (with standoffs), and corner mounting holes."""
from __future__ import annotations

import json
import math

import numpy as np

from .model import Circuit


# ------------------------------------------------------------ outline from a sketch
def sketches(doc) -> list[str]:
    return [f.name for f in doc.features if f.TYPE == "sketch" and not f.suppressed]


def outline_from_sketch(doc, sketch: str, hole_max: float = 8.0) -> dict:
    """Board shape from a sketch: its largest closed loop is the outline; closed loops inside it become mounting holes
    (circles Ø ≤ hole_max) or cut-outs (anything else). In the sketch plane, moved so the outline's lower-left corner
    is the board origin."""
    from build123d import Wire
    from shapely.geometry import Polygon
    disp = doc.result.sketches.get(sketch)
    if disp is None:
        raise ValueError(f"No sketch '{sketch}' (or it failed to build)")
    shape, plane = disp
    edges = [e for e in shape.edges()]
    if not edges:
        raise ValueError(f"{sketch} is empty")
    wires = Wire.combine(edges)
    loops = []
    for w in wires:
        if not w.is_closed:
            continue
        pts = []
        for e in w.edges():
            n = 2 if e.geom_type.name == "LINE" else max(16, int(e.length / 0.8))
            for i in range(n):
                v = plane.to_local_coords(e.position_at(i / n))
                q = (round(v.X, 4), round(v.Y, 4))
                if not pts or q != pts[-1]:
                    pts.append(q)
        if len(pts) < 3:
            continue
        poly = Polygon(pts)
        if not poly.is_valid:
            poly = poly.buffer(0)
        es = w.edges()
        circle = None
        if len(es) <= 2 and all(e.geom_type.name == "CIRCLE" for e in es):
            cpt = plane.to_local_coords(es[0].arc_center)
            circle = (cpt.X, cpt.Y, 2 * es[0].radius)
        loops.append((poly, circle))
    if not loops:
        raise ValueError(f"{sketch} has no closed loop to use as a board outline")
    loops.sort(key=lambda t: -t[0].area)
    outer = loops[0][0]
    minx, miny, maxx, maxy = outer.bounds
    holes, cutouts = [], []
    for poly, circle in loops[1:]:
        if not outer.contains(poly.representative_point()):
            continue
        if circle and circle[2] <= hole_max:
            holes.append([round(circle[0] - minx, 3), round(circle[1] - miny, 3), round(circle[2], 3)])
        else:
            cutouts.append([[round(x - minx, 3), round(y - miny, 3)] for x, y in list(poly.exterior.coords)[:-1]])
    outline = [[round(x - minx, 3), round(y - miny, 3)] for x, y in list(outer.exterior.coords)[:-1]]
    return {"outline": outline, "cutouts": cutouts, "holes": holes, "w": round(maxx - minx, 3),
            "h": round(maxy - miny, 3), "origin": [minx, miny]}


def apply_outline(c: Circuit, o: dict, sketch: str):
    b = c.board
    b.outline, b.cutouts, b.holes, b.w, b.h, b.source = o["outline"], o["cutouts"], o["holes"], o["w"], o["h"], sketch


def clear_outline(c: Circuit):
    b = c.board
    b.outline, b.cutouts, b.source = [], [], ""


def corner_holes(c: Circuit, d: float = 3.2, inset: float = 3.5):
    """M3 mounting holes at the four corners (rectangular boards) — replaces existing holes."""
    b = c.board
    if b.outline:
        from shapely.geometry import Point
        shp = b.shape().buffer(-inset)
        minx, miny, maxx, maxy = shp.bounds
        cand = [(minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy)]
        pts = []
        for x, y in cand:
            q = shp.exterior.interpolate(shp.exterior.project(Point(x, y)))
            pts.append((q.x, q.y))
    else:
        pts = [(inset, inset), (b.w - inset, inset), (b.w - inset, b.h - inset), (inset, b.h - inset)]
    b.holes = [[round(x, 3), round(y, 3), d] for x, y in pts]


# ------------------------------------------------------------ keeping the 3D board current
def board_features(doc, name: str | None = None):
    return [f for f in doc.features if f.TYPE == "pcb_board" and (name is None or f.params.get("circuit") == name)]


def sync_boards(doc, c: Circuit) -> list[str]:
    """Push the circuit into every 3D board made from it whose snapshot is out of date. Returns updated features."""
    data = json.dumps(c.to_dict())
    out = []
    for f in board_features(doc, c.name):
        if f.params.get("data") != data:
            doc.edit(f.name, {"data": data})
            out.append(f.name)
    return out


# ------------------------------------------------------------ mounting on a part
def planar_faces(doc, obj: str, limit: int = 40) -> list[dict]:
    """Planar faces of an object, largest first: index (into body.faces()), area, centre and outward normal (world)."""
    from ..core import assembly as A
    body = doc.result.bodies.get(obj)
    if body is None:
        return []
    M = A.pose_matrix(doc.obj(obj).pose)
    out = []
    for i, f in enumerate(body.faces()):
        if f.geom_type.name != "PLANE":
            continue
        c = f.center()
        n = f.normal_at(c)
        cw = M @ np.array([c.X, c.Y, c.Z, 1.0])
        nw = M[:3, :3] @ np.array([n.X, n.Y, n.Z])
        out.append({"index": i, "area": round(f.area, 1), "center": [round(v, 3) for v in cw[:3]],
                    "normal": [round(v, 4) for v in nw], "label": _face_label(nw, f.area)})
    out.sort(key=lambda r: -r["area"])
    return out[:limit]


def _face_label(n, area):
    names = {(0, 0, 1): "top", (0, 0, -1): "bottom", (1, 0, 0): "right", (-1, 0, 0): "left", (0, 1, 0): "back",
             (0, -1, 0): "front"}
    k = tuple(int(round(v)) if abs(abs(v) - 1) < 1e-3 else 9 for v in n)
    return f"{names.get(k, 'angled')} face, {area:.0f} mm²"


def _frame_from_normal(n, spin_deg):
    n = np.asarray(n, float)
    n /= np.linalg.norm(n)
    up = np.array([0.0, 0.0, 1.0])
    ref = np.array([1.0, 0.0, 0.0]) if abs(n @ up) > 0.9 else up
    x = np.cross(ref, n) if abs(n @ up) <= 0.9 else np.array([1.0, 0.0, 0.0]) - n * n[0]
    if abs(n @ up) <= 0.9:
        x = np.cross(up, n)                              # board x runs horizontally on a wall
    x /= np.linalg.norm(x)
    y = np.cross(n, x)
    a = math.radians(spin_deg)
    x, y = x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)
    return np.column_stack([x, y, n])


def mount_board(doc, circuit: Circuit, target: str, face_index: int, standoff: float = 5.0, spin: float = 0.0,
                offset=(0.0, 0.0), standoffs: bool = True, standoff_d: float = 5.5) -> dict:
    """Place the circuit's 3D board on a planar face of another object: board bottom `standoff` mm off the face,
    centred on it (plus `offset` along the board's x / y), turned by `spin`°. With standoffs, round spacers are made
    between the face and each mounting hole, as their own object."""
    from ..core import assembly as A
    from .feature import board_to_model
    feats = board_features(doc, circuit.name)
    f = feats[0] if feats else board_to_model(doc, circuit)
    obj = f.obj
    faces = {r["index"]: r for r in planar_faces(doc, target, limit=10000)}
    if face_index not in faces:
        raise ValueError(f"Face {face_index} of {target} isn't a planar face")
    fc = faces[face_index]
    R = _frame_from_normal(fc["normal"], spin)
    b = circuit.board
    centre_local = np.array([b.w / 2 + offset[0], b.h / 2 + offset[1], 0.0])
    goal = np.array(fc["center"]) + np.array(fc["normal"]) * standoff
    t = goal - R @ centre_local
    pose = list(t) + list(A.rotvec(R))
    doc.set_object(obj, pose=pose)
    made = None
    if standoffs and standoff > 0 and b.holes:
        made = _standoffs(doc, circuit, R, t, standoff, standoff_d)
    return {"object": obj, "pose": [round(v, 4) for v in pose], "face": fc["label"], "standoffs": made}


def _standoffs(doc, circuit, R, t, h, d):
    from build123d import Align, Cylinder, Pos
    from ..core import assembly as A
    name = f"Standoffs {circuit.name}"
    pts = [(x, y, hd) for x, y, hd in circuit.board.holes]
    if not pts:
        return None
    shapes = None
    for x, y, hd in pts:
        cyl = Pos(x, y, -h) * Cylinder(d / 2, h, align=(Align.CENTER, Align.CENTER, Align.MIN)) - \
            Pos(x, y, -h - 1) * Cylinder(max(hd / 2 - 0.35, 0.8), h + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
        shapes = cyl if shapes is None else shapes + cyl
    from ..io.formats import shape_to_text
    data = shape_to_text(shapes)
    prev = doc.active_object
    if not doc.has_obj(name):
        doc.add_object(name, color="#c8c8c8")
    else:
        for f in [f for f in doc.features if f.obj == name]:
            doc.delete(f.name)
    doc.active_object = name
    try:
        doc.add("import", {"data": data, "op": "join"})
    finally:
        doc.active_object = prev if doc.has_obj(prev) else name
    doc.set_object(name, pose=list(t) + list(A.rotvec(R)))
    return name
