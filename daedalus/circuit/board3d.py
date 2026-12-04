"""The board as a solid for the 3D model: FR-4 blank with rounded corners and drilled pads / vias / mounting holes,
optional raised copper, and simple component bodies from each footprint's 3D description."""
from __future__ import annotations



from . import parts as P
from . import pcb as PCB
from .model import Circuit


def _placed(shape, p, thick):
    from build123d import Location
    pl = p.pcb
    rot = pl.get("rot", 0)
    if pl.get("side") == "bottom":
        from build123d import Axis
        shape = shape.rotate(Axis.X, 180).translate((0, 0, -thick))
        return shape.rotate(Axis.Z, -rot).moved(Location((pl["x"], pl["y"], 0)))
    from build123d import Axis
    return shape.rotate(Axis.Z, rot).moved(Location((pl["x"], pl["y"], 0)))


def component_body(p, thick: float):
    """A simple body for one placed part, in board coordinates (board top at z = thick)."""
    from build123d import Axis, Box, Cylinder, Pos, Sphere, Align
    fp = P.footprint(p.defn.footprint)
    if not fp or not fp.body:
        return None
    b = fp.body
    s = b.get("shape", "box")
    z0 = thick
    up = (Align.CENTER, Align.CENTER, Align.MIN)
    if s == "box":
        shp = Pos(0, 0, z0) * Box(b["w"], b["d"], b["h"], align=up)
    elif s == "cyl":
        shp = Pos(0, 0, z0) * Cylinder(b["r"], b["h"], align=up)
    elif s == "cyl_h":
        body = Cylinder(b["r"], b["w"]).rotate(Axis.Y, 90)
        pads = [pd for pd in fp.pads]
        span = abs(pads[-1][1] - pads[0][1])
        lead = Cylinder(0.3, span).rotate(Axis.Y, 90)
        shp = Pos(0, 0, z0 + b["r"] + 0.3) * body + Pos(0, 0, z0 + b["r"] + 0.3) * lead
        for _n, x, y, *_r in pads:
            shp = shp + Pos(x, y, z0) * Cylinder(0.3, b["r"] + 0.3, align=up)
    elif s == "led":
        r, h = b["r"], b["h"]
        shp = Pos(0, 0, z0 + 1.0) * Cylinder(r, h - r - 1.0, align=up) + Pos(0, 0, z0 + h - r) * Sphere(r) + \
            Pos(0, 0, z0 + 1.0) * Cylinder(r + 0.4, 1.0, align=up)
    elif s == "to220":
        shp = Pos(0, 0, z0 + 3.0) * Box(b["w"], b["d"], 9.0, align=up) + \
            Pos(0, b["d"] / 2 - 0.65, z0 + 12.0) * Box(b["w"], 1.3, 6.5, align=up) - \
            Pos(0, b["d"] / 2 - 0.65, z0 + 15.5) * Cylinder(1.8, 3, rotation=(90, 0, 0))
        for _n, x, y, *_r in fp.pads:
            shp = shp + Pos(x, y, z0) * Box(0.8, 0.5, 3.0, align=up)
    elif s == "button":
        shp = Pos(0, 0, z0) * Box(b["w"], b["d"], 3.5, align=up) + Pos(0, 0, z0 + 3.5) * Cylinder(1.75, b["h"] - 3.5, align=up)
    elif s == "header":
        shp = Pos(0, 0, z0) * Box(b["w"], b["d"], 2.5, align=up)
        for _n, x, y, *_r in fp.pads:
            shp = shp + Pos(x, y, z0 - 3.0) * Box(0.64, 0.64, b["h"] + 3.0, align=up)
    elif s == "module":
        shp = Pos(0, 0, z0 + b["h"] - 1.6) * Box(b["w"], b["d"], 1.6, align=up)
        for _n, x, y, *_r in fp.pads:
            shp = shp + Pos(x, y, z0) * Box(2.54, 2.54, b["h"] - 1.6, align=up)
    else:
        return None
    return _placed(shp, p, thick)


def board_solid(c: Circuit, what: str = "both", copper: bool = True):
    """what: board | components | both. Board top face at z = thickness, bottom at z = 0, lower-left corner at 0,0."""
    from build123d import Box, Cylinder, Pos, Align, Axis, Compound
    b = c.board
    t = b.thickness
    shapes = []
    if what in ("board", "both"):
        if b.outline:
            blank = _extrude_poly(b.shape(), 0.0, t)
            if blank is None:
                raise ValueError("The board outline isn't a clean closed shape")
        else:
            blank = Box(b.w, b.h, t, align=(Align.MIN, Align.MIN, Align.MIN))
            if b.corner_r > 0:
                try:
                    blank = blank.fillet(min(b.corner_r, b.w / 2 - 0.1, b.h / 2 - 0.1), blank.edges().filter_by(Axis.Z))
                except Exception:  # noqa: BLE001
                    pass
        holes = [(p.x, p.y, p.drill) for p in PCB.pads(c) if p.drill > 0] + \
                [(v["x"], v["y"], v.get("drill", b.via_drill)) for v in c.vias] + [(x, y, d) for x, y, d in b.holes]
        if holes:
            cyls = [Pos(x, y, -1) * Cylinder(d / 2, t + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
                    for x, y, d in holes]
            blank = blank.cut(*cyls)                          # one boolean with every hole
        shapes.append(blank)
        if copper:
            from shapely.geometry import LineString
            from shapely.ops import unary_union
            cu = 0.05
            for layer, z in (("top", t), ("bottom", -cu)):
                geoms = [LineString(tr["pts"]).buffer(tr.get("width", b.track) / 2, 8)
                         for tr in c.traces if tr["layer"] == layer and len(tr["pts"]) > 1]
                geoms += [p.poly().difference(_hole(p)) for p in PCB.pads(c) if p.drill > 0 or layer == "top"]
                if not geoms:
                    continue
                u = unary_union(geoms).simplify(0.02).buffer(0)
                for poly in getattr(u, "geoms", [u]):
                    s = _extrude_poly(poly, z, cu)
                    if s is None or not s.is_valid:
                        s = _extrude_poly(poly.buffer(0.01, 4).buffer(-0.01, 4).simplify(0.05), z, cu)
                    if s is not None and s.is_valid:
                        shapes.append(s)
    if what in ("components", "both"):
        for p in PCB.placed(c):
            if not p.pcb:
                continue
            s = component_body(p, t)
            if s is not None:
                shapes.append(s)
    if not shapes:
        raise ValueError("Nothing to build: place the parts on the board first")
    if len(shapes) == 1:
        return shapes[0]
    return Compound(shapes)            # copper and parts only sit on the board: no boolean needed (much faster)


def _hole(p):
    from shapely.geometry import Point
    return Point(p.x, p.y).buffer(p.drill / 2, 16)


def _extrude_poly(poly, z, h):
    from build123d import Face, Wire, Vector, extrude
    try:
        outer = Wire.make_polygon([Vector(x, y, z) for x, y in list(poly.exterior.coords)[:-1]], close=True)
        inners = [Wire.make_polygon([Vector(x, y, z) for x, y in list(r.coords)[:-1]], close=True) for r in poly.interiors]
        f = Face(outer, inners)
        return extrude(f, amount=h)
    except Exception:  # noqa: BLE001
        return None



