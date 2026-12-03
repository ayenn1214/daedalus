"""Drawing annotations and tables (3.1). Qt-free; each explodes to lines / polys / circles / text in sheet mm.

  {"t": "cloud", "shape": "rect|ellipse|poly|free", "pts": [[x, y], ...], "r": arc radius, "note": ""}
  {"t": "centermark", "c": [x, y], "r": r, "ext": true}                      circle / arc centre mark
  {"t": "centerline", "a": [x, y], "b": [x, y]}
  {"t": "datum_target", "p": target, "at": symbol centre, "label": "A1", "size": "Ø6", "kind": "point|line|area",
   "w": area w, "h": area h}
  {"t": "dowel", "c": [x, y], "r": r}
  {"t": "weld", "p": joint, "at": knee, "type": "fillet|groove|plug|spot|seam|bevel|square", "size": "6",
   "length": "", "pitch": "", "all_around": bool, "field": bool, "other_side": bool, "both_sides": bool,
   "contour": "flat|convex|concave|", "process": ""}
  {"t": "table", "p": top-left, "cells": [[...], ...], "widths": [mm, ...], "rh": row height, "h": text height,
   "header": true, "title": ""}
  {"t": "note", "p": [x, y], "text": "…", "h": 3.5, "border": "none|box|circle|triangle|hexagon|flag|diamond",
   "leader": [[x, y], …] (multi-jog: first point is the arrow tip), "upper": bool, "align": "left|center"}
  balloons (t "balloon") also take shape, qty ("2X"), stack [texts] + stack_dir right|up|left|down, lower (split
  circle), leader [[x, y], …].
  dims: kind "chamfer" (p1, p2 along the chamfer, at, angle_ref) · "arc" (c, r, a0, a1 deg, at) — arc length ·
  inspect {"label": "1", "rate": "100%"} adds the inspection frame.
"""
from __future__ import annotations

import math

L_ = "DIM"


def _l(a, b, style="dim", layer=L_):
    return {"t": "line", "a": [float(a[0]), float(a[1])], "b": [float(b[0]), float(b[1])], "style": style, "layer": layer}


def _t(p, s, h=3.0, align="center", valign="middle", layer=L_, angle=0.0):
    return {"t": "text", "p": [float(p[0]), float(p[1])], "text": str(s), "h": h, "align": align, "valign": valign,
            "angle": angle, "style": "text", "layer": layer}


def _poly(pts, closed=True, style="dim", layer=L_, fill=False):
    q = {"t": "poly", "pts": [[float(x), float(y)] for x, y in pts], "closed": closed, "style": style, "layer": layer}
    if fill:
        q["fill"] = True
    return q


def _arrow(tip, d, size=2.5, layer=L_):
    L = math.hypot(*d) or 1.0
    ux, uy = d[0] / L, d[1] / L
    bx, by = tip[0] - ux * size, tip[1] - uy * size
    w = size * 0.33
    return _poly([tip, (bx - uy * w, by + ux * w), (bx + uy * w, by - ux * w)], fill=True, layer=layer)


def text_w(s, h):
    return len(str(s)) * h * 0.62


# ---------------------------------------------------------------- shapes
def shape_outline(shape, c, r):
    """Closed outline of a balloon / note border shape around centre c, size r."""
    x, y = c
    if shape == "box":
        return [(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)]
    if shape == "diamond":
        return [(x, y - r * 1.25), (x + r * 1.25, y), (x, y + r * 1.25), (x - r * 1.25, y)]
    if shape == "triangle":
        return [(x - r * 1.3, y - r * 0.75), (x + r * 1.3, y - r * 0.75), (x, y + r * 1.5)]
    if shape == "hexagon":
        return [(x + r * 1.15 * math.cos(math.radians(a)), y + r * 1.15 * math.sin(math.radians(a)))
                for a in range(0, 360, 60)]
    if shape == "flag":
        return [(x - r, y - r), (x + r * 0.6, y - r), (x + r * 1.3, y), (x + r * 0.6, y + r), (x - r, y + r)]
    return [(x + r * math.cos(a * math.pi / 24), y + r * math.sin(a * math.pi / 24)) for a in range(48)]


def _leader(pts, layer=L_):
    out = []
    for a, b in zip(pts, pts[1:]):
        out.append(_l(a, b, layer=layer))
    if len(pts) >= 2:
        out.append(_arrow(pts[0], (pts[0][0] - pts[1][0], pts[0][1] - pts[1][1]), layer=layer))
    return out


# ---------------------------------------------------------------- explode
def explode_balloon(p, opts=None):
    """Balloon: shape, split (upper / lower text), quantity, stacked items, multi-jog leader."""
    lay = p.get("layer", L_)
    at = p.get("at") or p["p"]
    r = float(p.get("r", 4.0))
    shape = p.get("shape", "circle")
    out = []
    if p.get("leader"):
        pts = [list(q) for q in p["leader"]] + [at]
        out += _leader(pts, lay)
    else:
        dx, dy = p["p"][0] - at[0], p["p"][1] - at[1]
        L = math.hypot(dx, dy) or 1.0
        out.append(_l((at[0] + dx / L * r, at[1] + dy / L * r), p["p"], layer=lay))
        out.append({"t": "circle", "c": list(p["p"]), "r": 0.6, "style": "dim", "fill": True, "layer": lay})
    items = [p.get("text", "")] + list(p.get("stack") or [])
    step = {"right": (2 * r, 0), "left": (-2 * r, 0), "up": (0, 2 * r), "down": (0, -2 * r)}[p.get("stack_dir", "right")]
    for i, txt in enumerate(items):
        c = (at[0] + step[0] * i, at[1] + step[1] * i)
        out.append(_poly(shape_outline(shape, c, r), layer=lay))
        if p.get("lower") is not None and i == 0:
            out.append(_l((c[0] - r, c[1]), (c[0] + r, c[1]), layer=lay))
            out.append(_t((c[0], c[1] + r * 0.45), txt, 3.0, layer=lay))
            out.append(_t((c[0], c[1] - r * 0.5), p["lower"], 2.5, layer=lay))
        else:
            out.append(_t(c, txt, 3.5 if len(str(txt)) < 3 else 2.8, layer=lay))
    if p.get("qty"):
        last = (at[0] + step[0] * (len(items) - 1), at[1] + step[1] * (len(items) - 1))
        out.append(_t((last[0] + r + 1.2, last[1]), p["qty"], 2.8, "left", layer=lay))
    return out


def explode_note(p, opts=None):
    lay = p.get("layer", "TEXT")
    h = float(p.get("h", 3.5))
    txt = str(p.get("text", ""))
    if p.get("upper"):
        txt = txt.upper()
    lines = txt.split("\n")
    w = max(text_w(s, h) for s in lines) if lines else 0
    H = len(lines) * h * 1.5
    x, y = p["p"]
    align = p.get("align", "left")
    out = []
    for i, s in enumerate(lines):
        out.append(_t((x if align == "left" else x + w / 2, y - i * h * 1.5), s, h, align, "top", lay))
    b = p.get("border", "none")
    cx, cy = (x + w / 2, y - H / 2 + h * 0.25)
    if b and b != "none":
        r = max(w, H) / 2 + 1.5
        if b == "box":
            out.append(_poly([(x - 1.5, y + 1.5), (x + w + 1.5, y + 1.5), (x + w + 1.5, y - H - 0.5),
                              (x - 1.5, y - H - 0.5)], layer=lay))
        else:
            out.append(_poly(shape_outline(b, (cx, cy), r), layer=lay))
    if p.get("leader"):
        pts = [list(q) for q in p["leader"]] + [[x - 1.5, y - h * 0.75]]
        out += _leader(pts, lay)
    return out


def explode_cloud(p, opts=None):
    """Revision cloud: scallops along the outline."""
    lay = p.get("layer", "REV")
    pts = [tuple(q) for q in p["pts"]]
    shape = p.get("shape", "poly")
    if shape == "rect" and len(pts) >= 2:
        (x0, y0), (x1, y1) = pts[0], pts[1]
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    elif shape == "ellipse" and len(pts) >= 2:
        (cx, cy), (rx, ry) = pts[0], pts[1]
        pts = [(cx + rx * math.cos(a * math.pi / 36), cy + ry * math.sin(a * math.pi / 36)) for a in range(72)]
    r = float(p.get("r", 3.0))
    loop = pts + [pts[0]]
    path = []
    for a, b in zip(loop, loop[1:]):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(L / (2 * r)))
        for k in range(n):
            path.append((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n))
    path.append(path[0])
    # orientation: scallops bulge outwards
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(path, path[1:]))
    out = []
    for a, b in zip(path, path[1:]):
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1e-9
        rr = L / 2
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        a0, a1 = (ang - 180, ang) if area > 0 else (ang, ang + 180)
        out.append({"t": "arc", "c": [mx, my], "r": rr, "a0": a0, "a1": a1, "style": "thin", "layer": lay})
    if p.get("note"):
        xs = [q[0] for q in pts]
        ys = [q[1] for q in pts]
        out.append(_t((max(xs) + 2, max(ys)), p["note"], 3.0, "left", layer=lay))
    return out


def explode_centermark(p, opts=None):
    c, r = p["c"], float(p.get("r", 3))
    g = min(1.5, r * 0.3)
    e = r + 2.5 if p.get("ext", True) else r * 0.45
    out = [_l((c[0] - g, c[1]), (c[0] + g, c[1]), "center", "CENTER"),
           _l((c[0], c[1] - g), (c[0], c[1] + g), "center", "CENTER")]
    if p.get("ext", True):
        for sx, sy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            out.append(_l((c[0] + sx * (g + 1), c[1] + sy * (g + 1)), (c[0] + sx * e, c[1] + sy * e), "center",
                          "CENTER"))
    return out


def explode_centerline(p, opts=None):
    a, b = p["a"], p["b"]
    L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    e = float(p.get("ext", 2.5))
    return [_l((a[0] - ux * e, a[1] - uy * e), (b[0] + ux * e, b[1] + uy * e), "center", "CENTER")]


def explode_datum_target(p, opts=None):
    lay = p.get("layer", L_)
    tgt, at = p["p"], p.get("at") or [p["p"][0] + 12, p["p"][1] + 12]
    r = 5.0
    out = [{"t": "circle", "c": list(at), "r": r, "style": "dim", "layer": lay},
           _l((at[0] - r, at[1]), (at[0] + r, at[1]), layer=lay),
           _t((at[0], at[1] + r * 0.45), p.get("size", ""), 2.4, layer=lay),
           _t((at[0], at[1] - r * 0.5), p.get("label", "A1"), 2.8, layer=lay)]
    dx, dy = tgt[0] - at[0], tgt[1] - at[1]
    L = math.hypot(dx, dy) or 1.0
    out.append(_l((at[0] + dx / L * r, at[1] + dy / L * r), tgt, layer=lay))
    kind = p.get("kind", "point")
    if kind == "point":
        s = 1.6
        out += [_l((tgt[0] - s, tgt[1] - s), (tgt[0] + s, tgt[1] + s), layer=lay),
                _l((tgt[0] - s, tgt[1] + s), (tgt[0] + s, tgt[1] - s), layer=lay)]
    elif kind == "line":
        w = float(p.get("w", 10))
        out.append(_l((tgt[0] - w / 2, tgt[1]), (tgt[0] + w / 2, tgt[1]), "phantom", lay))
    else:
        w, h = float(p.get("w", 8)), float(p.get("h", 8))
        out.append({"t": "hatch", "loops": [[[tgt[0] - w / 2, tgt[1] - h / 2], [tgt[0] + w / 2, tgt[1] - h / 2],
                                             [tgt[0] + w / 2, tgt[1] + h / 2], [tgt[0] - w / 2, tgt[1] + h / 2]]],
                    "pattern": "ANSI31", "spacing": 1.2, "layer": lay})
        out.append(_poly([(tgt[0] - w / 2, tgt[1] - h / 2), (tgt[0] + w / 2, tgt[1] - h / 2),
                          (tgt[0] + w / 2, tgt[1] + h / 2), (tgt[0] - w / 2, tgt[1] + h / 2)], style="phantom",
                         layer=lay))
    return out


def explode_dowel(p, opts=None):
    c, r = p["c"], float(p.get("r", 3)) + 1.0
    lay = p.get("layer", L_)
    out = [{"t": "circle", "c": list(c), "r": r, "style": "dim", "layer": lay},
           _l((c[0] - r, c[1]), (c[0] + r, c[1]), layer=lay), _l((c[0], c[1] - r), (c[0], c[1] + r), layer=lay)]
    for q0 in (0, 180):                                  # two opposite quadrants filled
        pts = [tuple(c)] + [(c[0] + r * math.cos(math.radians(q0 + a)), c[1] + r * math.sin(math.radians(q0 + a)))
                            for a in range(0, 91, 10)]
        out.append(_poly(pts, fill=True, layer=lay))
    return out


WELD_GLYPHS = ("fillet", "groove", "square", "bevel", "plug", "spot", "seam")


def explode_weld(p, opts=None):
    lay = p.get("layer", "WELD")
    tip = p["p"]
    knee = p.get("at") or [tip[0] + 12, tip[1] + 10]
    sgn = 1 if knee[0] >= tip[0] else -1
    end = [knee[0] + 24 * sgn, knee[1]]
    out = [_l(tip, knee, layer=lay), _arrow(tip, (tip[0] - knee[0], tip[1] - knee[1]), layer=lay),
           _l(knee, end, layer=lay)]
    mx = knee[0] + 9 * sgn
    sides = [-1] if not p.get("other_side") else [1]
    if p.get("both_sides"):
        sides = [-1, 1]
    for sd in sides:                                     # −1: arrow side (below the line), +1: other side
        y = knee[1]
        typ = p.get("type", "fillet")
        if typ == "fillet":
            out.append(_poly([(mx - 2, y), (mx - 2, y + sd * 4), (mx + 2, y)], layer=lay))
        elif typ in ("groove", "bevel"):
            out.append(_l((mx - 2.5, y + sd * 4), (mx, y), layer=lay))
            if typ == "groove":
                out.append(_l((mx + 2.5, y + sd * 4), (mx, y), layer=lay))
            else:
                out.append(_l((mx - 2.5, y), (mx - 2.5, y + sd * 4), layer=lay))
        elif typ == "square":
            out += [_l((mx - 1.2, y), (mx - 1.2, y + sd * 4), layer=lay), _l((mx + 1.2, y), (mx + 1.2, y + sd * 4),
                                                                              layer=lay)]
        elif typ == "plug":
            out.append(_poly([(mx - 2.5, y), (mx + 2.5, y), (mx + 2.5, y + sd * 3), (mx - 2.5, y + sd * 3)], layer=lay))
        elif typ == "spot":
            out.append({"t": "circle", "c": [mx, y + sd * 2], "r": 2.0, "style": "dim", "layer": lay})
        elif typ == "seam":
            out.append({"t": "circle", "c": [mx, y], "r": 2.0, "style": "dim", "layer": lay})
            out += [_l((mx - 3, y - 0.8), (mx + 3, y - 0.8), layer=lay), _l((mx - 3, y + 0.8), (mx + 3, y + 0.8),
                                                                            layer=lay)]
        cont = p.get("contour")
        if cont == "flat":
            out.append(_l((mx - 2.5, y + sd * 5), (mx + 2.5, y + sd * 5), layer=lay))
        elif cont in ("convex", "concave"):
            out.append({"t": "arc", "c": [mx, y + sd * (5 if cont == "convex" else 7)], "r": 2.5,
                        "a0": 20 if (sd > 0) == (cont == "convex") else 200,
                        "a1": 160 if (sd > 0) == (cont == "convex") else 340, "style": "dim", "layer": lay})
        ty = y + sd * 2.2
        if p.get("size"):
            out.append(_t((mx - 3.2 * sgn, ty), p["size"], 2.5, "right" if sgn > 0 else "left", layer=lay))
        lp = "-".join(x for x in (str(p.get("length") or ""), str(p.get("pitch") or "")) if x)
        if lp:
            out.append(_t((mx + 3.2 * sgn, ty), lp, 2.5, "left" if sgn > 0 else "right", layer=lay))
    if p.get("all_around"):
        out.append({"t": "circle", "c": list(knee), "r": 1.6, "style": "dim", "layer": lay})
    if p.get("field"):
        out += [_l(knee, (knee[0], knee[1] + 6), layer=lay),
                _poly([(knee[0], knee[1] + 6), (knee[0] + 3 * sgn, knee[1] + 5), (knee[0], knee[1] + 4)], fill=True,
                      layer=lay)]
    if p.get("process"):
        out += [_l(end, (end[0] + 3 * sgn, end[1] + 3), layer=lay), _l(end, (end[0] + 3 * sgn, end[1] - 3), layer=lay),
                _t((end[0] + 4 * sgn, end[1]), p["process"], 2.5, "left" if sgn > 0 else "right", layer=lay)]
    return out


def explode_table(p, opts=None):
    lay = p.get("layer", "TABLE")
    cells = p.get("cells") or []
    if not cells:
        return []
    ncol = max(len(r) for r in cells)
    h = float(p.get("h", 2.8))
    widths = list(p.get("widths") or [])
    for c in range(len(widths), ncol):
        widths.append(max(text_w(r[c] if c < len(r) else "", h) + 3 for r in cells))
    rh = float(p.get("rh", h * 2.1))
    x0, y = p["p"]
    out = []
    if p.get("title"):
        tw = sum(widths)
        out.append(_poly([(x0, y), (x0 + tw, y), (x0 + tw, y + rh), (x0, y + rh)], style="thin", layer=lay))
        out.append(_t((x0 + tw / 2, y + rh / 2), p["title"], h, layer=lay))
    for i, row in enumerate(cells):
        x = x0
        for c in range(ncol):
            w = widths[c]
            out.append(_poly([(x, y), (x + w, y), (x + w, y - rh), (x, y - rh)], style="thin", layer=lay))
            v = row[c] if c < len(row) else ""
            if v not in (None, ""):
                out.append(_t((x + 1.2, y - rh / 2), v, h * (0.9 if i == 0 and p.get("header", True) else 1.0),
                              "left", layer=lay))
            x += w
        y -= rh
    return out


def table_size(p):
    cells = p.get("cells") or [[]]
    h = float(p.get("h", 2.8))
    ncol = max(len(r) for r in cells) if cells else 0
    widths = list(p.get("widths") or [])
    for c in range(len(widths), ncol):
        widths.append(max(text_w(r[c] if c < len(r) else "", h) + 3 for r in cells))
    return sum(widths), float(p.get("rh", h * 2.1)) * len(cells)


def explode_dim31(d, opts):
    """Chamfer and arc-length dimensions; returns None for other kinds."""
    lay = d.get("layer", L_)
    th = getattr(opts, "dim_text_height", 3.0)
    k = d.get("_unit", 1.0)
    dec = getattr(opts, "decimals", 1)
    if d.get("kind") == "chamfer":
        p1, p2, at = d["p1"], d["p2"], d["at"]
        L = math.hypot(p2[0] - p1[0], p2[1] - p1[1]) * k
        ang = math.degrees(math.atan2(abs(p2[1] - p1[1]), abs(p2[0] - p1[0])))
        leg = L * math.cos(math.radians(ang))
        txt = d.get("text") or f"{leg:.{dec}f} X {ang:.0f}°"
        mid = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
        return [_l(at, mid, layer=lay), _arrow(mid, (mid[0] - at[0], mid[1] - at[1]), layer=lay),
                _t((at[0] + 1, at[1] + 1.2), txt, th, "left", "bottom", lay)]
    if d.get("kind") == "arc":
        c, r = d["c"], d["r"]
        a0, a1 = math.radians(d.get("a0", 0)), math.radians(d.get("a1", 90))
        at = d.get("at") or [c[0], c[1] + r + 6]
        R = math.hypot(at[0] - c[0], at[1] - c[1])
        length = abs(a1 - a0) * r * k
        txt = d.get("text") or f"⌒{length:.{dec}f}"
        out = [{"t": "arc", "c": list(c), "r": R, "a0": math.degrees(a0), "a1": math.degrees(a1), "style": "dim",
                "layer": lay}]
        for a in (a0, a1):
            out.append(_l((c[0] + (r + 1) * math.cos(a), c[1] + (r + 1) * math.sin(a)),
                          (c[0] + (R + 2) * math.cos(a), c[1] + (R + 2) * math.sin(a)), layer=lay))
        am = (a0 + a1) / 2
        out.append(_t((c[0] + (R + 3) * math.cos(am), c[1] + (R + 3) * math.sin(am)), txt, th, layer=lay))
        return out
    return None


def inspection_frame(text_prim, insp):
    """Oval inspection frame around a dimension's text, with label / rate cells."""
    p = text_prim["p"]
    h = text_prim.get("h", 3.0)
    w = text_w(text_prim["text"], h) + 4
    lab, rate = str(insp.get("label", "")), str(insp.get("rate", ""))
    x0 = p[0] - (w / 2 if text_prim.get("align", "center") == "center" else 1)
    y0, y1 = p[1] - h * 0.8, p[1] + h * 0.8
    out = []
    lw = text_w(lab, h) + 3 if lab else 0
    rw = text_w(rate, h) + 3 if rate else 0
    left, right = x0 - lw, x0 + w + rw
    rr = (y1 - y0) / 2
    out.append({"t": "arc", "c": [left, (y0 + y1) / 2], "r": rr, "a0": 90, "a1": 270, "style": "dim", "layer": L_})
    out.append({"t": "arc", "c": [right, (y0 + y1) / 2], "r": rr, "a0": -90, "a1": 90, "style": "dim", "layer": L_})
    out += [_l((left, y0 - 0), (right, y0)), _l((left, y1), (right, y1))]
    if lab:
        out += [_l((x0, y0), (x0, y1)), _t((left + lw / 2, p[1]), lab, h * 0.85)]
    if rate:
        out += [_l((x0 + w, y0), (x0 + w, y1)), _t((x0 + w + rw / 2, p[1]), rate, h * 0.85)]
    return out


NEW_TYPES = ("cloud", "centermark", "centerline", "datum_target", "dowel", "weld", "table", "note")


def explode31(p, opts):
    t = p["t"]
    fn = {"cloud": explode_cloud, "centermark": explode_centermark, "centerline": explode_centerline,
          "datum_target": explode_datum_target, "dowel": explode_dowel, "weld": explode_weld,
          "table": explode_table, "note": explode_note}.get(t)
    return fn(p, opts) if fn else None


# ---------------------------------------------------------------- hole tables
def hole_table(circles, origin, view, start_tag="A", tag_h=2.5, unit=1.0, decimals=2):
    """Tags (A1, A2 … per size) next to each hole and the table rows: TAG, X LOC, Y LOC, SIZE (model units from
    the origin). circles in view-local mm; origin in view-local mm."""
    by_size: dict = {}
    seen = []
    for c in circles:
        key = round(c["r"] * 2 * unit, 3)
        q = (round(c["c"][0], 3), round(c["c"][1], 3), key)
        if q in seen:
            continue
        seen.append(q)
        by_size.setdefault(key, []).append(c)
    tags, rows = [], [["TAG", "X LOC", "Y LOC", "SIZE"]]
    letter = ord(start_tag)
    for size in sorted(by_size, reverse=True):
        lst = sorted(by_size[size], key=lambda c: (round(c["c"][1], 3), round(c["c"][0], 3)))
        for i, c in enumerate(lst, 1):
            tag = f"{chr(letter)}{i}"
            x = (c["c"][0] - origin[0]) * unit
            y = (c["c"][1] - origin[1]) * unit
            rows.append([tag, f"{x:.{decimals}f}", f"{y:.{decimals}f}", f"Ø{size:.{decimals}f}"])
            tags.append({"tag": tag, "c": c["c"], "r": c["r"]})
        letter += 1
    return tags, rows
