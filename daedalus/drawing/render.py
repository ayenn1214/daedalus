"""Turn a drawing sheet into flat sheet-space primitives, and paint/export them with Qt (PDF, SVG, PNG).

flatten() is Qt-free: views are transformed to sheet mm, automatic annotations added, the title block,
border, BOM table and balloons generated. explode_dim() turns a dimension into lines, arrow heads and
text. paint() draws the result with a QPainter.
"""
from __future__ import annotations

import datetime as _dt
import math
from pathlib import Path

from .model import STYLES, Drawing, Sheet, scale_factor, scale_text
from .views import fmt, prim_bbox

LAYER_OF = {"visible": "VISIBLE", "hidden": "HIDDEN", "center": "CENTER", "dim": "DIM", "thin": "THIN",
            "hatch": "HATCH", "text": "TEXT", "border": "BORDER", "section": "SECTION",
            "construction": "CONSTRUCTION", "phantom": "PHANTOM", "cutting": "SECTION", "break": "THIN"}

from .practice import EDITABLE as TITLE_FIELDS  # noqa: E402  title block fields the user fills in


# ------------------------------------------------------------ geometry -----

def _xf(p, view):
    s = view["scale"]
    rot = view.get("rotate")
    if rot:
        c, sn = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        p = (p[0] * c - p[1] * sn, p[0] * sn + p[1] * c)
    return [view["x"] + p[0] * s, view["y"] + p[1] * s]


def transform(prim, view):
    """A view-local primitive in sheet mm."""
    s = view["scale"]
    q = dict(prim)
    t = prim["t"]
    if t == "line":
        q["a"], q["b"] = _xf(prim["a"], view), _xf(prim["b"], view)
    elif t == "poly":
        q["pts"] = [_xf(p, view) for p in prim["pts"]]
    elif t in ("circle", "arc"):
        q["c"], q["r"] = _xf(prim["c"], view), prim["r"] * s
        if t == "arc" and view.get("rotate"):
            q["a0"], q["a1"] = prim["a0"] + view["rotate"], prim["a1"] + view["rotate"]
    elif t == "text":
        q["p"] = _xf(prim["p"], view)
    elif t == "hatch":
        q["loops"] = [[_xf(p, view) for p in lp] for lp in prim["loops"]]
    elif t == "dim":
        for k in ("p1", "p2", "at", "c"):
            if k in prim:
                q[k] = _xf(prim[k], view)
        if "r" in prim:
            q["r"] = prim["r"] * s
        q["_unit"] = 1.0 / s                      # sheet mm → model mm
    elif t == "balloon":
        q["p"], q["at"] = _xf(prim["p"], view), _xf(prim["at"], view) if "at" in prim else None
    elif t == "image":
        q["p"], q["w"], q["h"] = _xf(prim["p"], view), prim["w"] * s, prim["h"] * s
    return q


def dim_value(d, opts):
    """Displayed text of a dimension: value per the dimensioning standard, tolerance, [dual units],
    (reference) — not-to-scale dimensions are underlined when drawn (see explode_dim)."""
    from .practice import format_angle
    if d.get("kind") == "ordinate":
        from .annot import ordinate_value
        return ordinate_value(d, opts)
    if d.get("text") and "<>" not in d["text"]:
        s = d["text"]
        return f"({s})" if d.get("ref") and not s.startswith("(") else s
    k = d.get("_unit", 1.0)
    kind = d.get("kind", "aligned")
    p1, p2 = d.get("p1", [0, 0]), d.get("p2", [0, 0])
    v = None
    pre = ""
    if kind == "h":
        v = abs(p2[0] - p1[0]) * k
    elif kind == "v":
        v = abs(p2[1] - p1[1]) * k
    elif kind == "dia":
        v, pre = 2 * d.get("r", 0) * k, "Ø"
    elif kind == "rad":
        v, pre = d.get("r", 0) * k, "R"
    elif kind == "angle":
        c = d.get("c", p1)
        a1 = math.atan2(p1[1] - c[1], p1[0] - c[0])
        a2 = math.atan2(p2[1] - c[1], p2[0] - c[0])
        s = format_angle(math.degrees((a2 - a1 + math.pi) % (2 * math.pi) - math.pi), opts)
    else:
        v = math.hypot(p2[0] - p1[0], p2[1] - p1[1]) * k
    if v is not None:
        s = pre + fmt(v, opts)
    if d.get("tol"):
        s += f" {d['tol']}"
    if v is not None and (d.get("dual", opts.dual_units)):
        s += f" [{pre}{fmt(v, opts, secondary=True)}]"
    if d.get("text"):
        s = d["text"].replace("<>", s)
    if d.get("ref"):
        s = f"({s})"
    return s


def _arrow(tip, direction, size):
    """A filled arrow head (as a closed poly) pointing along direction at tip."""
    dx, dy = direction
    L = math.hypot(dx, dy) or 1.0
    dx, dy = dx / L, dy / L
    w = size / 3.0
    bx, by = tip[0] - dx * size, tip[1] - dy * size
    return {"t": "poly", "pts": [list(tip), [bx - dy * w, by + dx * w], [bx + dy * w, by - dx * w]], "closed": True,
            "fill": True, "style": "dim"}


def explode_dim(d, opts):
    """Lines, arrow heads and text for a dimension (sheet mm)."""
    if d.get("kind") == "ordinate":
        from .annot import explode_ordinate
        return explode_ordinate(d, opts)
    A, th = opts.arrow, opts.dim_text_height
    txt = dim_value(d, opts)
    out = []
    kind = d.get("kind", "aligned")
    p1, p2, at = d.get("p1", [0, 0]), d.get("p2", [0, 0]), d.get("at", [0, 0])
    lay = d.get("layer", "DIM")

    def L(a, b):
        out.append({"t": "line", "a": list(a), "b": list(b), "style": "dim", "layer": lay})

    ul = bool(d.get("nts"))                         # not to scale: underlined

    def T(p, ang=0.0, align="center"):
        out.append({"t": "text", "p": list(p), "text": txt, "h": th, "angle": ang, "align": align, "style": "text",
                    "layer": lay, **({"underline": True} if ul else {})})

    if kind in ("h", "v", "aligned"):
        if kind == "h":
            u = (1.0, 0.0)
        elif kind == "v":
            u = (0.0, 1.0)
        else:
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            Ln = math.hypot(dx, dy) or 1.0
            u = (dx / Ln, dy / Ln)
        n = (-u[1], u[0])
        off = (at[0] - p1[0]) * n[0] + (at[1] - p1[1]) * n[1]
        q1 = [p1[0] + n[0] * off, p1[1] + n[1] * off]
        t2 = (p2[0] - p1[0]) * u[0] + (p2[1] - p1[1]) * u[1]
        q2 = [q1[0] + u[0] * t2, q1[1] + u[1] * t2]
        sg = 1 if off >= 0 else -1
        gap, ext = 1.0, 2.0
        for p, q in (((p2, q2),) if d.get("half") else ((p1, q1), (p2, q2))):
            L([p[0] + n[0] * gap * sg, p[1] + n[1] * gap * sg], [q[0] + n[0] * ext * sg, q[1] + n[1] * ext * sg])
        dirn = (q2[0] - q1[0], q2[1] - q1[1])
        if d.get("half"):                           # dimension not complete: free end gets a double arrowhead
            f0 = [q1[0] + dirn[0] * 0.35, q1[1] + dirn[1] * 0.35]
            L(f0, q2)
            out.append(_arrow(q2, dirn, A))
            out.append(_arrow(f0, (-dirn[0], -dirn[1]), A * 0.8))
            Ln_ = math.hypot(*dirn) or 1
            out.append(_arrow([f0[0] + dirn[0] / Ln_ * A * 0.8, f0[1] + dirn[1] / Ln_ * A * 0.8],
                              (-dirn[0], -dirn[1]), A * 0.8))
        else:
            L(q1, q2)
            if math.hypot(*dirn) > 2.5 * A:
                out.append(_arrow(q1, (-dirn[0], -dirn[1]), A))
                out.append(_arrow(q2, dirn, A))
            else:                                       # arrows outside on short dims
                out.append(_arrow(q1, dirn, A))
                out.append(_arrow(q2, (-dirn[0], -dirn[1]), A))
        ang = math.degrees(math.atan2(u[1], u[0]))
        if ang > 90.0001 or ang < -89.9999:
            ang -= 180 if ang > 0 else -180
        tpos = (at[0] - p1[0]) * u[0] + (at[1] - p1[1]) * u[1]
        tpos = min(max(tpos, min(0, t2)), max(0, t2)) if abs(t2) > 3 * th else t2 / 2
        ar = math.radians(ang)
        up = (-math.sin(ar), math.cos(ar))
        if getattr(opts, "dim_text", "aligned") == "unidirectional" and abs(ang) > 0.5:
            # horizontal text, beside the dimension line, away from the part
            tw = len(txt) * th * 0.62
            side = sg if abs(n[0]) > 1e-6 else 1
            base = [q1[0] + u[0] * tpos, q1[1] + u[1] * tpos]
            mid = [base[0] + n[0] * side * (tw / 2 + 1.2), base[1] + n[1] * side * (tw / 2 + 1.2)]
            out.append({"t": "text", "p": mid, "text": txt, "h": th, "angle": 0.0, "align": "center",
                        "valign": "middle", "style": "text", "layer": lay, **({"underline": True} if ul else {})})
        else:
            mid = [q1[0] + u[0] * tpos + up[0] * 0.8, q1[1] + u[1] * tpos + up[1] * 0.8]
            out.append({"t": "text", "p": mid, "text": txt, "h": th, "angle": ang, "align": "center",
                        "valign": "bottom", "style": "text", "layer": lay, **({"underline": True} if ul else {})})
    elif kind in ("dia", "rad"):
        c, r = d.get("c", p1), d.get("r", 0)
        dx, dy = at[0] - c[0], at[1] - c[1]
        Ln = math.hypot(dx, dy) or 1.0
        u = (dx / Ln, dy / Ln)
        edge = [c[0] + u[0] * r, c[1] + u[1] * r]
        if kind == "dia" and d.get("through", False):
            far = [c[0] - u[0] * r, c[1] - u[1] * r]
            L(far, at)
            out.append(_arrow(far, (-u[0], -u[1]), A))
        elif kind == "rad":
            L(c, at)
        else:
            L(edge, at)
        out.append(_arrow(edge, u if Ln < r else (-u[0], -u[1]), A))
        right = at[0] >= c[0]
        tw = len(txt) * th * 0.62
        shelf = [at[0] + (tw + 1 if right else -tw - 1), at[1]]
        L(at, shelf)
        T([at[0] + (0.5 if right else -0.5), at[1] + 0.8], 0, "left" if right else "right")
        out[-1]["valign"] = "bottom"
    elif kind == "angle":
        c = d.get("c", p1)
        r = math.hypot(at[0] - c[0], at[1] - c[1])
        a1 = math.degrees(math.atan2(p1[1] - c[1], p1[0] - c[0]))
        a2 = math.degrees(math.atan2(p2[1] - c[1], p2[0] - c[0]))
        if (a2 - a1) % 360 > 180:
            a1, a2 = a2, a1
        out.append({"t": "arc", "c": list(c), "r": r, "a0": a1, "a1": a2, "style": "dim", "layer": lay})
        for a, sgn in ((a1, 1), (a2, -1)):
            ra = math.radians(a)
            tip = [c[0] + r * math.cos(ra), c[1] + r * math.sin(ra)]
            out.append(_arrow(tip, (math.sin(ra) * sgn, -math.cos(ra) * sgn), A))
        am = math.radians(a1 + ((a2 - a1) % 360) / 2)
        T([c[0] + (r + 1 + th / 2) * math.cos(am), c[1] + (r + 1 + th / 2) * math.sin(am)])
    elif kind == "leader":
        L(p1, at)
        out.append(_arrow(p1, (p1[0] - at[0], p1[1] - at[1]), A))
        T([at[0] + 0.8, at[1]], 0, "left")
    return out


# -------------------------------------------------------- sheet extras -----

def _rect(x0, y0, x1, y1, style="border", layer="BORDER"):
    return {"t": "poly", "pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "closed": True, "style": style,
            "layer": layer}


def _text(p, s, h=3.5, align="left", layer="TEXT", valign="bottom", angle=0):
    return {"t": "text", "p": list(p), "text": str(s), "h": h, "align": align, "valign": valign, "angle": angle,
            "style": "text", "layer": layer}


def title_values(doc, drawing: Drawing, sheet: Sheet) -> dict:
    """What the title block shows: your fields, plus the ones Daedalus fills in (scale, size, sheet n of N,
    units, CAD version, file names, material, mass, drawing number)."""
    from .. import __version__
    from . import practice as P
    t = dict(sheet.title)
    if "author" in t and not t.get("drawn"):
        t["drawn"] = t["author"]
    if "date" in t and not t.get("drawn_date"):
        t["drawn_date"] = t["date"]
    t.setdefault("drawn_date", _dt.date.today().isoformat())
    t.setdefault("title", getattr(doc, "name", "") or "Part")
    t["revision"] = t.get("revision") or (getattr(sheet, "revisions", None) or [{}])[-1].get("rev", "A") or "A"
    t["scale"] = scale_text(sheet.scale)
    t["size"] = sheet.size if sheet.size != "Custom" else f"{sheet.dims()[0]:g}×{sheet.dims()[1]:g}"
    t["sheet"] = f"{drawing.sheets.index(sheet) + 1} OF {len(drawing.sheets)}" if sheet in drawing.sheets else "1 OF 1"
    t["units"] = t.get("units") or ("MM" if drawing.options.units == "mm" else "INCH")
    if drawing.options.dual_units:
        t["units"] += " [IN]" if drawing.options.units == "mm" else " [MM]"
    fn = Path(getattr(doc, "path", "") or "").name if doc is not None else ""
    t["file"] = t.get("file") or (f"{drawing.name} · {fn}" if fn else drawing.name)
    objs = sorted({o for v in sheet.views for o in (v.get("objects") or [])})
    if not objs and sheet.views and getattr(doc, "objects", None):
        objs = [o.name for o in doc.objects if o.visible and doc.result.bodies.get(o.name) is not None]
    t["source"] = t.get("source") or (", ".join(objs)[:60] if objs else fn or "")
    t["cad"] = t.get("cad") or (f"Daedalus {__version__} · {drawing.name}" + (f" · {fn}" if fn else "") +
                                (f" · SOURCE: {t['source']}" if t["source"] and t["source"] != fn else ""))
    if not t.get("material") and getattr(doc, "objects", None):
        try:
            names = objs or [o.name for o in doc.objects if o.visible]
            mats = {doc.material_of(n).name for n in names}
            t["material"] = ", ".join(sorted(mats))[:60]
        except Exception:  # noqa: BLE001
            pass
    if not t.get("mass") and doc is not None and objs:
        try:
            m = sum(doc.result.bodies[n].volume * doc.material_of(n).density / 1e6 for n in objs
                    if doc.result.bodies.get(n) is not None)
            t["mass"] = f"{m:.3g} kg"
        except Exception:  # noqa: BLE001
            pass
    if not t.get("number") and doc is not None and hasattr(doc, "objects"):
        try:
            t["number"] = P.number_for(doc, objs, getattr(doc, "numbering", None))
        except Exception:  # noqa: BLE001
            pass
    if not t.get("tolerance"):
        t["tolerance"] = "LINEAR ±0.1 · ANGULAR ±0.5°" if drawing.options.units == "mm" else \
            ".XX ±.01 · .XXX ±.005 · ANGULAR ±0.5°"
    if drawing.options.dim_standard:
        t["tolerance"] += f" · {drawing.options.dim_standard.split(' (')[0]}"
    return t


def border_and_title(doc, drawing: Drawing, sheet: Sheet):
    """Frame, zones and title block per the sheet's format (practice.py)."""
    from . import practice as P
    W, H = sheet.dims()
    if not W or not sheet.border:
        return []
    f = P.sheet_format(drawing, sheet)
    L, B, R, T = P.frame_rect(drawing, sheet)
    out = [_rect(0, 0, W, H, "thin", "BORDER"), _rect(L, B, R, T)]
    out += P.zones(drawing, sheet)
    if f.get("title_block", {}).get("rows"):
        out += P.title_block(doc, drawing, sheet, title_values(doc, drawing, sheet))
    out += P.notes_block(drawing, sheet, drawing.options.text_height * 0.8)
    return out


def bom_table(doc, sheet: Sheet, at=None, drawing=None):
    """Parts list, bottom right just above the title block: item, part no., description, material, qty and the
    drawing number of each part (when the model is numbered)."""
    try:
        rows = doc.bom()
    except Exception:  # noqa: BLE001
        return []
    shown = {o for v in sheet.views for o in (v.get("objects") or [])}
    if shown and rows:                     # a subassembly drawing lists only its own parts, with its quantities
        sub = []
        for r in rows:
            mine = [o for o in r.get("objects", []) if o in shown]
            if mine:
                sub.append(dict(r, qty=len(mine)))
        rows = sub
    if not rows:
        return []
    from . import practice as P
    W, H = sheet.dims()
    nums = {}
    try:
        nums = P.object_numbers(doc, getattr(doc, "numbering", None)) if getattr(doc, "numbering", None) else {}
    except Exception:  # noqa: BLE001
        nums = {}
    cols = [("ITEM", 12), ("PART NO.", 38), ("DESCRIPTION", 70), ("MATERIAL", 40), ("QTY", 12)]
    if nums:
        cols = [("ITEM", 12), ("PART NO.", 34), ("DESCRIPTION", 58), ("MATERIAL", 34), ("DWG NO.", 30), ("QTY", 12)]
    tw = sum(w for _, w in cols)
    rh = 6.0
    if at is None and drawing is not None:
        x0_, y0_, x1_, y1_ = P.title_block_rect(drawing, sheet)
        at = [x1_ - tw, y1_ + rh * (len(rows) + 1)]
    x0 = (at or [W - 10 - tw, 0])[0]
    ytop = (at or [0, 10 + 40 + rh * (len(rows) + 1)])[1]
    out = []
    y = ytop
    for i, row in enumerate([None, *rows]):
        out.append(_rect(x0, y - rh, x0 + tw, y, "thin", "BOM"))
        x = x0
        if row is None:
            vals = [c for c, _ in cols]
        else:
            vals = [row["item"], row.get("part", ""), row.get("description", ""), row.get("material", "")]
            if nums:
                vals.append(next((nums[n] for n in row.get("objects", []) if n in nums), ""))
            vals.append(row.get("qty", 1))
        for (lab, w), v in zip(cols, vals):
            out.append({"t": "line", "a": [x, y - rh], "b": [x, y], "style": "thin", "layer": "BOM"})
            out.append(_text([x + 1.2, y - rh + 1.6], str(v)[: int(w / 1.9)], 2.5 if row is None else 2.8, layer="BOM"))
            x += w
        y -= rh
    return out


def _table(cols, rows, x0, ytop, layer, rh=6.0):
    tw = sum(w for _, w in cols)
    out, y = [], ytop
    for row in [None, *rows]:
        out.append(_rect(x0, y - rh, x0 + tw, y, "thin", layer))
        x = x0
        vals = [c for c, _ in cols] if row is None else row
        for (lab, w), v in zip(cols, vals):
            out.append({"t": "line", "a": [x, y - rh], "b": [x, y], "style": "thin", "layer": layer})
            out.append(_text([x + 1.2, y - rh + 1.6], str(v)[: int(w / 1.9)], 2.5 if row is None else 2.8,
                             layer=layer))
            x += w
        y -= rh
    return out


def cutlist_table(doc, sheet: Sheet, at=None, drawing=None):
    """Weldment cut list: item, qty, description, length, angles, mass — top right of the sheet."""
    from ..core.weldments import cut_list_items
    try:
        items = cut_list_items(doc)
    except Exception:  # noqa: BLE001
        return []
    if not items:
        return []
    from ..core import units as U
    cols = [("ITEM", 11), ("QTY", 10), ("DESCRIPTION", 58), (f"LENGTH ({U.label('length')})", 22), ("ANGLE 1", 16),
            ("ANGLE 2", 16), (f"MASS ({U.label('mass')})", 18)]
    W, H = sheet.dims()
    tw = sum(w for _, w in cols)
    if at is None:
        at = [W - 10 - tw, H - 10]
        if drawing is not None:
            from . import practice as P
            try:
                fx0, fy0, fx1, fy1 = P.frame_rect(drawing, sheet)
                at = [max(fx0, fx1) - tw, max(fy0, fy1)]
            except Exception:  # noqa: BLE001
                pass
    rows = []
    for r in items:
        desc = r.get("description") or r["section"]
        rows.append([r["item"], r["qty"], desc,
                     U.fmt(r["long_point"], "length", show_unit=False) if r.get("long_point") is not None else "",
                     f"{r['angle1']:g}°" if r.get("angle1") else "", f"{r['angle2']:g}°" if r.get("angle2") else "",
                     U.fmt(r["total_kg"], "mass", show_unit=False) if r.get("total_kg") else ""])
    return _table(cols, rows, at[0], at[1], "CUTLIST")


def weld_table_prims(doc, sheet: Sheet, at=None, drawing=None):
    from ..core.weldments import weld_table
    rows = weld_table(doc)
    if not rows:
        return []
    from ..core import units as U
    from ..core.weldsym import WELD_TYPES, num
    cols = [("WELD", 12), ("TYPE", 26), (f"SIZE ({U.label('length')})", 18), (f"LENGTH ({U.label('length')})", 22),
            ("L-P", 18), ("PROCESS", 22)]
    tw = sum(w for _, w in cols)
    W, H = sheet.dims()
    at = at or [10 + 2, 10 + 6.0 * (len(rows) + 1) + 2]
    data = []
    for i, r in enumerate(rows):
        sym = r.get("symbol") or {}
        lp = ""
        if sym.get("length") and sym.get("pitch"):
            lp = f"{num(sym['length'])}-{num(sym['pitch'])}"
        data.append([i + 1, WELD_TYPES.get(r["type"], (r["type"],))[0] if sym else r["type"],
                     num(r["size"]) if r.get("size") else "", U.fmt(r["length"], "length", show_unit=False), lp,
                     r.get("process", "")])
    return _table(cols, data, at[0], at[1], "WELDS")


def weld_symbol(p, w, i=0):
    """AWS / ISO 2553 style weld symbol: arrow to the joint, reference line, fillet triangle (or groove V) with
    the size, all-around circle, process in the tail."""
    ang = math.radians(35 + 50 * (i % 4))
    k = [p[0] + 14 * math.cos(ang), p[1] + 14 * math.sin(ang)]
    if w.get("symbol"):
        from ..core.weldsym import symbol, to_drawing
        return to_drawing(symbol(w["symbol"], p, k, ref_len=24.0))
    sgn = 1 if math.cos(ang) >= 0 else -1
    e = [k[0] + 22 * sgn, k[1]]
    L = "WELD"
    out = [{"t": "line", "a": k, "b": p, "style": "dim", "layer": L},
           _arrow(p, ((p[0] - k[0]) / 14, (p[1] - k[1]) / 14), 2.5),
           {"t": "line", "a": k, "b": e, "style": "dim", "layer": L}]
    out[1]["layer"] = L
    mx = (k[0] + e[0]) / 2
    if w.get("type") == "groove":
        out += [{"t": "line", "a": [mx - 2.5, k[1] - 4], "b": [mx, k[1]], "style": "dim", "layer": L},
                {"t": "line", "a": [mx + 2.5, k[1] - 4], "b": [mx, k[1]], "style": "dim", "layer": L}]
    else:
        out.append({"t": "poly", "pts": [[mx - 2, k[1]], [mx - 2, k[1] - 4], [mx + 2, k[1]]], "closed": True,
                    "style": "dim", "layer": L})
    out.append(_text([mx - 3.5, k[1] - 3.8], f"{w.get('size', 0):g}", 2.5, "right", L))
    if w.get("all_around"):
        out.append({"t": "circle", "c": k, "r": 1.6, "style": "dim", "layer": L})
    if w.get("process"):
        out += [{"t": "line", "a": e, "b": [e[0] + 3 * sgn, e[1] + 3], "style": "dim", "layer": L},
                {"t": "line", "a": e, "b": [e[0] + 3 * sgn, e[1] - 3], "style": "dim", "layer": L},
                _text([e[0] + 4 * sgn, e[1] - 1], w["process"], 2.5, "left" if sgn > 0 else "right", L)]
    return out


def flatten(doc, drawing: Drawing, sheet: Sheet, include_views=True):
    """Every primitive of the sheet in sheet mm, dimensions kept as 'dim' prims."""
    opts = drawing.options
    out = list(border_and_title(doc, drawing, sheet)) if doc is not None else []
    for v in sheet.views if include_views else []:
        if "_prims" not in v or "scale" not in v:
            continue
        vp = []
        for p in v.get("_prims", []):
            q = transform(p, v)
            q.setdefault("layer", LAYER_OF.get(q.get("style", "visible"), "0"))
            q["view"] = v["id"]
            vp.append(q)
        for p in v.get("_alt", []):                      # alternate position: phantom lines
            q = transform(p, v)
            q.update(style="phantom", layer="PHANTOM", view=v["id"])
            vp.append(q)
        if v.get("crop") and len(v["crop"]) >= 3:
            vp = crop_prims(vp, [_xf(c, v) for c in v["crop"]])
        out += vp
        for p in v.get("_auto", []):
            q = transform(p, v)
            q.setdefault("layer", "DIM" if q["t"] == "dim" else LAYER_OF.get(q.get("style", "thin"), "0"))
            q["view"] = v["id"]
            out.append(q)
        x0, y0, x1, y1 = v.get("_bbox", (0, 0, 0, 0))
        label = v.get("label") or ""
        if v.get("kind") == "section":
            from .practice import section_label
            label = label or section_label(v)
        if v.get("kind") == "detail":
            label = label or f"DETAIL {v.get('detail', {}).get('name', 'B')}"
        if label:
            if v["scale"] != scale_factor(sheet.scale):
                label += f" ({_scale_str(v['scale'])})"
            out.append(_text([v["x"], v["y"] + y0 * v["scale"] - 8], label, 3.5, "center", "TEXT", "top"))
        if v.get("exploded") and opts.explode_lines and v.get("_explode_lines"):
            for a, b in v["_explode_lines"]:
                out.append({**transform({"t": "line", "a": a, "b": b}, v), "style": "phantom", "layer": "PHANTOM"})
        for sv in sheet.views:                       # cutting-plane lines / detail circles on the parent
            sec = sv.get("section") or {}
            if sv.get("parent") == v["id"] and sv.get("kind") == "section" and (sec.get("path") or sec.get("line")):
                out += cutting_plane(sv, v)

            if sv.get("parent") == v["id"] and sv.get("kind") == "detail":
                dt = sv["detail"]
                out.append({**transform({"t": "circle", "c": dt["c"], "r": dt["r"]}, v), "style": "thin",
                            "layer": "THIN"})
                c = _xf(dt["c"], v)
                out.append(_text([c[0] + dt["r"] * v["scale"] + 2, c[1] + dt["r"] * v["scale"]],
                                 dt.get("name", "B"), 5, "left", "TEXT"))
        if drawing.options.balloons and v.get("balloons"):
            from .views import balloons
            bl = balloons(doc, sheet, v)
            lay = v.get("balloon_layout")
            spots = balloon_spots(v, [_xf(b["p"], v) for b in bl], lay) if lay and lay != "auto" else None
            for i, b in enumerate(bl):
                p = _xf(b["p"], v)
                if spots:
                    at = spots[i]
                else:
                    ang = math.radians(30 + 37 * i)
                    at = [p[0] + 18 * math.cos(ang), p[1] + 18 * math.sin(ang)]
                out.append({"t": "balloon", "p": p, "at": at, "text": str(b["item"]), "style": "dim", "layer": "DIM"})
        if v.get("weld_symbols"):
            from .views import weld_marks
            for i, w in enumerate(weld_marks(doc, v)):
                out += weld_symbol(_xf(w["p"], v), w, i)
        if v.get("cutlist_balloons"):
            from .views import cutlist_balloons
            for i, b in enumerate(cutlist_balloons(doc, v)):
                p = _xf(b["p"], v)
                ang = math.radians(60 + 41 * i)
                at = [p[0] + 16 * math.cos(ang), p[1] + 16 * math.sin(ang)]
                out.append({"t": "balloon", "p": p, "at": at, "text": str(b["item"]), "style": "dim", "layer": "DIM"})
    if drawing.options.bom and any(v.get("bom") for v in sheet.views):
        out += bom_table(doc, sheet, drawing=drawing)
    if any(v.get("cutlist") for v in sheet.views):
        out += cutlist_table(doc, sheet, drawing=drawing)
    if any(v.get("weld_table") for v in sheet.views):
        out += weld_table_prims(doc, sheet, drawing=drawing)
    from .annot import revision_table
    from .practice import frame_rect
    out += revision_table(sheet, frame_rect(drawing, sheet) if sheet.dims()[0] else None)
    for it in sheet.items:
        if not sheet.layers.get(it.get("layer", "0"), {}).get("visible", True):
            continue
        q = dict(it)
        q.setdefault("layer", "0")
        if q["t"] == "dim" and "_unit" not in q:
            q["_unit"] = q.get("unit") or (1.0 / scale_factor(sheet.scale) if sheet.dims()[0] else 1.0)
        out.append(q)
    return out


def balloon_spots(v, pts, layout):
    """Balloon positions around a view: square (on a box around it), circle, or a row top / bottom / left / right,
    each balloon matched to the nearest free spot so leaders don't cross much."""
    if not pts:
        return []
    x0, y0, x1, y1 = v.get("_bbox", (0, 0, 0, 0))
    a, b = _xf((x0, y0), v), _xf((x1, y1), v)
    lo_x, hi_x, lo_y, hi_y = min(a[0], b[0]) - 14, max(a[0], b[0]) + 14, min(a[1], b[1]) - 14, max(a[1], b[1]) + 14
    cx, cy = (lo_x + hi_x) / 2, (lo_y + hi_y) / 2
    n = len(pts)
    if layout == "circle":
        R = max(hi_x - lo_x, hi_y - lo_y) / 2
        order = sorted(range(n), key=lambda i: math.atan2(pts[i][1] - cy, pts[i][0] - cx))
        out = [None] * n
        for k, i in enumerate(order):
            ang = math.atan2(pts[i][1] - cy, pts[i][0] - cx)
            out[i] = [cx + R * math.cos(ang), cy + R * math.sin(ang)]
        return out
    if layout in ("top", "bottom", "left", "right"):
        horiz = layout in ("top", "bottom")
        key = (lambda i: pts[i][0]) if horiz else (lambda i: pts[i][1])
        order = sorted(range(n), key=key)
        out = [None] * n
        for k, i in enumerate(order):
            t = (k + 0.5) / n
            if horiz:
                out[i] = [lo_x + (hi_x - lo_x) * t, hi_y if layout == "top" else lo_y]
            else:
                out[i] = [lo_x if layout == "left" else hi_x, lo_y + (hi_y - lo_y) * t]
        return out
    # square: project each onto the nearest side of the box, then spread along it
    out = []
    for p in pts:
        d = {"l": p[0] - lo_x, "r": hi_x - p[0], "b": p[1] - lo_y, "t": hi_y - p[1]}
        side = min(d, key=d.get)
        out.append([lo_x if side == "l" else hi_x if side == "r" else p[0],
                    lo_y if side == "b" else hi_y if side == "t" else p[1]])
    for i in range(n):                                  # nudge apart balloons that land on top of each other
        for j in range(i):
            if math.hypot(out[i][0] - out[j][0], out[i][1] - out[j][1]) < 9:
                if out[i][1] in (lo_y, hi_y):
                    out[i][0] += 9
                else:
                    out[i][1] += 9
    return out


def crop_prims(prims, poly):
    """Keep only what lies inside a closed polygon (crop view): lines / polys / arcs / circles are cut at it."""
    from shapely.geometry import LineString, Point, Polygon
    P = Polygon(poly)
    out = []

    def keep_lines(coords, src):
        g = LineString(coords).intersection(P)
        parts = getattr(g, "geoms", [g])
        for part in parts:
            if part.is_empty or part.geom_type != "LineString":
                continue
            c = [list(xy) for xy in part.coords]
            if len(c) == 2:
                out.append({**{k: v for k, v in src.items() if k not in ("a", "b", "pts", "c", "r", "a0", "a1")},
                            "t": "line", "a": c[0], "b": c[1]})
            else:
                out.append({**{k: v for k, v in src.items() if k not in ("a", "b", "pts", "c", "r", "a0", "a1")},
                            "t": "poly", "pts": c, "closed": False})
    for p in prims:
        t = p["t"]
        if t == "line":
            keep_lines([p["a"], p["b"]], p)
        elif t == "poly":
            pts = p["pts"] + ([p["pts"][0]] if p.get("closed") else [])
            keep_lines(pts, p)
        elif t in ("circle", "arc"):
            a0, a1 = (0.0, 360.0) if t == "circle" else (p["a0"], p["a1"] if p["a1"] > p["a0"] else p["a1"] + 360)
            n = max(12, int((a1 - a0) / 5))
            pts = [[p["c"][0] + p["r"] * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                    p["c"][1] + p["r"] * math.sin(math.radians(a0 + (a1 - a0) * i / n))] for i in range(n + 1)]
            if P.contains(LineString(pts)):
                out.append(p)
            else:
                keep_lines(pts, p)
        elif t in ("text", "balloon", "dim"):
            q = p.get("p") or p.get("at") or p.get("p1")
            if q is None or P.contains(Point(q)):
                out.append(p)
        else:
            out.append(p)
    return out


def cutting_plane(sv, parent):
    """Cutting-plane line on the parent view: thin chain, thick ends, arrows towards the viewing direction
    (looking at the part that's kept), letters at the arrows. Revolved sections draw none."""
    sec = sv["section"]
    if sec.get("type") == "revolved":
        return []
    pts = [list(map(float, q)) for q in (sec.get("path") or sec["line"])]
    S = [_xf(q, parent) for q in pts]
    out = [{"t": "poly", "pts": S, "closed": False, "style": "phantom", "layer": "SECTION"}]
    nm = sec.get("name", "A")
    look = sec.get("look2d")                        # viewing direction in the parent view (unit 2D)
    for i, (end, nxt) in enumerate(((S[0], S[1]), (S[-1], S[-2]))):
        dx, dy = nxt[0] - end[0], nxt[1] - end[1]
        Ln = math.hypot(dx, dy) or 1.0
        ux, uy = dx / Ln, dy / Ln
        out.append({"t": "line", "a": end, "b": [end[0] + ux * 7, end[1] + uy * 7], "style": "cutting",
                    "layer": "SECTION"})
        if look:
            lx, ly = look
        else:
            lx, ly = -uy, ux
        tip = [end[0] + lx * 9, end[1] + ly * 9]       # arrow from the line, pointing the way you look
        out.append({"t": "line", "a": end, "b": tip, "style": "thin", "layer": "SECTION"})
        out.append(_arrow(tip, (lx, ly), 3.0))
        out[-1]["layer"] = "SECTION"
        out.append(_text([tip[0] + lx * 3.5 - ux * 3.5, tip[1] + ly * 3.5 - uy * 3.5], nm, 5, "center", "TEXT",
                         "middle"))
    for a, b in zip(S[1:-1], S[2:-1]) if sec.get("path") and len(S) > 2 else []:
        out.append({"t": "line", "a": a, "b": b, "style": "cutting", "layer": "SECTION"})
    return out


def _scale_str(s):
    return f"{s:g}:1" if s >= 1 else f"1:{1 / s:g}"


def explode(prims, opts):
    """Replace dims and balloons with plain geometry."""
    out = []
    from .annot import explode_v28
    from . import annot31 as A31
    for p in prims:
        v28 = explode_v28(p, opts) if p["t"] in ("gdt", "datum", "finish") else None
        if v28 is None and p["t"] in A31.NEW_TYPES:
            v28 = A31.explode31(p, opts)
        if v28 is not None:
            out += v28
        elif p["t"] == "dim":
            d31 = A31.explode_dim31(p, opts) if p.get("kind") in ("chamfer", "arc") else None
            got = d31 if d31 is not None else explode_dim(p, opts)
            if p.get("inspect"):
                tx = next((g for g in got if g["t"] == "text"), None)
                if tx is not None:
                    got = got + A31.inspection_frame(tx, p["inspect"])
            out += got
        elif p["t"] == "balloon" and (p.get("shape") or p.get("stack") or p.get("qty") or p.get("leader")
                                      or p.get("lower") is not None):
            out += A31.explode_balloon(p, opts)
        elif p["t"] == "balloon":
            p0, at = p["p"], p["at"]
            r = 4.0
            dx, dy = p0[0] - at[0], p0[1] - at[1]
            L = math.hypot(dx, dy) or 1
            out.append({"t": "line", "a": [at[0] + dx / L * r, at[1] + dy / L * r], "b": p0, "style": "dim",
                        "layer": p.get("layer", "DIM")})
            out.append({"t": "circle", "c": p0, "r": 0.6, "style": "dim", "fill": True, "layer": p.get("layer", "DIM")})
            out.append({"t": "circle", "c": at, "r": r, "style": "dim", "layer": p.get("layer", "DIM")})
            out.append(_text(at, p["text"], 3.5, "center", p.get("layer", "DIM"), "middle"))
        else:
            out.append(p)
    return out


def extents(prims):
    bb = prim_bbox([p for p in prims if p["t"] != "text"])
    xs, ys = [bb[0], bb[2]], [bb[1], bb[3]]
    for p in prims:
        if p["t"] == "text":
            xs.append(p["p"][0])
            ys.append(p["p"][1])
        if p["t"] in ("dim", "balloon") and p.get("at"):
            xs.append(p["at"][0])
            ys.append(p["at"][1])
    return (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)


# ------------------------------------------------------------------ Qt ------

def hatch_segments(p, opts):
    """[(a, b, dashed)] for a hatch prim: its pattern's line families (ANSI31…38) at its angle and spacing."""
    from .practice import hatch_families
    sp = p.get("spacing", opts.hatch_spacing)
    ang = p.get("angle", 45.0)
    out = []
    for da, mult, phase, dashed in hatch_families(p.get("pattern", "ANSI31")):
        for a, b in _hatch_lines(p["loops"], sp * mult, ang + da, phase):
            out.append((a, b, dashed))
    return out


def _hatch_lines(loops, spacing, angle=45.0, phase=0.0):
    """Hatch segments clipped to the loops (even-odd), pure python."""
    a = math.radians(angle)
    u = (math.cos(a), math.sin(a))
    n = (-u[1], u[0])
    pts = [q for lp in loops for q in lp]
    if not pts:
        return []
    proj = [q[0] * n[0] + q[1] * n[1] for q in pts]
    lo, hi = min(proj), max(proj)
    segs = []
    edges = [(lp[i], lp[(i + 1) % len(lp)]) for lp in loops for i in range(len(lp))]
    k = math.floor(lo / spacing - phase) + 1
    while (k + phase) * spacing < hi:
        c = (k + phase) * spacing
        ts = []
        for p, q in edges:
            dp, dq = p[0] * n[0] + p[1] * n[1] - c, q[0] * n[0] + q[1] * n[1] - c
            if (dp > 0) != (dq > 0):
                f = dp / (dp - dq)
                x, y = p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f
                ts.append(x * u[0] + y * u[1])
        ts.sort()
        for i in range(0, len(ts) - 1, 2):
            a0, a1 = ts[i], ts[i + 1]
            segs.append(([n[0] * c + u[0] * a0, n[1] * c + u[1] * a0], [n[0] * c + u[0] * a1, n[1] * c + u[1] * a1]))
        k += 1
    return segs


def paint(painter, prims, opts, k=4.0, oy=0.0, ox=0.0, screen=True, selected=(), layers=None, hover=None):
    """Draw exploded sheet primitives. Device = (x*k + ox, oy - y*k)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QBrush, QColor, QFont, QPainterPath, QPen

    def P(q):
        return QPointF(q[0] * k + ox, oy - q[1] * k)

    pens = {}

    def pen_for(p, sel=False):
        style = p.get("style", "visible")
        lw, dash, col = STYLES.get(style, STYLES["visible"])
        if layers and p.get("layer") in layers and layers[p["layer"]].get("color") and not p.get("color"):
            c = layers[p["layer"]]["color"]
            col = c if c.lower() not in ("#000000", "#ffffff") else col
        col = p.get("color") or col
        if sel:
            col = "#1f7ae0"
        key = (style, col, sel)
        if key in pens:
            return pens[key]
        w = lw * k
        pen = QPen(QColor(col))
        pen.setWidthF(max(w, 1.0) if screen else w)
        pen.setCapStyle(Qt.RoundCap if not dash else Qt.FlatCap)
        if dash:
            ww = max(pen.widthF(), 1e-3)
            pen.setDashPattern([max(0.5, d * k / ww) for d in dash])
        pens[key] = pen
        return pen

    font_cache = {}
    for idx, p in enumerate(prims):
        t = p["t"]
        sel = id(p) in selected or p.get("_sel")
        painter.setPen(pen_for(p, sel))
        painter.setBrush(Qt.NoBrush)
        if t == "line":
            painter.drawLine(P(p["a"]), P(p["b"]))
        elif t == "poly":
            pts = [P(q) for q in p["pts"]]
            if len(pts) < 2:
                continue
            path = QPainterPath(pts[0])
            for q in pts[1:]:
                path.lineTo(q)
            if p.get("closed"):
                path.closeSubpath()
            if p.get("fill"):
                painter.setBrush(QBrush(painter.pen().color()))
            painter.drawPath(path)
        elif t == "circle":
            c, r = P(p["c"]), p["r"] * k
            if p.get("fill"):
                painter.setBrush(QBrush(painter.pen().color()))
            painter.drawEllipse(c, r, r)
        elif t == "arc":
            c, r = p["c"], p["r"]
            span = (p["a1"] - p["a0"]) % 360 or 360
            rect = QRectF(c[0] * k + ox - r * k, oy - c[1] * k - r * k, 2 * r * k, 2 * r * k)
            painter.drawArc(rect, int(round(p["a0"] * 16)), int(round(span * 16)))
        elif t == "hatch":
            path = QPainterPath()
            path.setFillRule(Qt.OddEvenFill)
            for lp in p["loops"]:
                if len(lp) > 2:
                    path.moveTo(P(lp[0]))
                    for q in lp[1:]:
                        path.lineTo(P(q))
                    path.closeSubpath()
            if p.get("solid"):
                painter.fillPath(path, QColor(p.get("color", "#000000")))
                continue
            dpen = None
            for a, b, dashed in hatch_segments(p, opts):
                if dashed:
                    if dpen is None:
                        dpen = QPen(painter.pen())
                        ww = max(dpen.widthF(), 1e-3)
                        dpen.setDashPattern([max(0.5, 1.5 * k / ww), max(0.5, 1.0 * k / ww)])
                    painter.save()
                    painter.setPen(dpen)
                    painter.drawLine(P(a), P(b))
                    painter.restore()
                else:
                    painter.drawLine(P(a), P(b))
        elif t == "image":
            from PySide6.QtGui import QImage
            img = QImage(str(p.get("path", "")))
            if not img.isNull():
                w, h = p["w"] * k, p["h"] * k
                sc = min(w / img.width(), h / img.height())
                rw, rh = img.width() * sc, img.height() * sc
                x0, y0 = p["p"][0] * k + ox, oy - p["p"][1] * k - h
                painter.drawImage(QRectF(x0 + (w - rw) / 2, y0 + (h - rh) / 2, rw, rh), img)
        elif t == "text":
            h = p.get("h", opts.text_height)
            px = max(h * k, 1.0)
            key = (p.get("font", opts.font), round(px * 4))
            f = font_cache.get(key)
            if f is None:
                f = QFont(key[0])
                f.setPixelSize(max(1, int(round(px * 1.0 / 0.72))))   # cap height ≈ 0.72 em
                font_cache[key] = f
            if p.get("underline"):                    # not-to-scale dimension
                f = QFont(f)
                f.setUnderline(True)
            painter.setFont(f)
            painter.save()
            painter.translate(P(p["p"]))
            if p.get("angle"):
                painter.rotate(-p["angle"])
            fm = painter.fontMetrics()
            lines = str(p.get("text", "")).split("\n")
            lh = fm.height()
            tw = max(fm.horizontalAdvance(s) for s in lines) if lines else 0
            al = p.get("align", "left")
            dx = -tw / 2 if al == "center" else (-tw if al == "right" else 0)
            va = p.get("valign", "bottom")
            total = lh * len(lines)
            top = {"bottom": -total + fm.descent(), "middle": -total / 2, "top": 0}.get(va, -total)
            for i, s in enumerate(lines):
                lw_ = fm.horizontalAdvance(s)
                ddx = (tw - lw_) / 2 if al == "center" else ((tw - lw_) if al == "right" else 0)
                painter.drawText(QPointF(dx + ddx, top + fm.ascent() + i * lh), s)
            painter.restore()
        if hover is not None and idx == hover:
            pass


_APP = None


def _ensure_app():
    """Fonts need a QGuiApplication; make an offscreen one for headless use (scripts, tests)."""
    global _APP
    from PySide6.QtCore import QCoreApplication
    if QCoreApplication.instance() is None:
        import os
        import sys
        if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication     # a full QApplication so widgets work later too
        _APP = QApplication([])
    return QCoreApplication.instance()


def sheet_prims(doc, drawing, sheet):
    return explode(flatten(doc, drawing, sheet), drawing.options)


def _page_extents(doc, drawing, sheet, prims):
    W, H = sheet.dims()
    if W:
        return 0.0, 0.0, W, H
    x0, y0, x1, y1 = extents(prims)
    pad = max(x1 - x0, y1 - y0) * 0.03 + 2
    return x0 - pad, y0 - pad, x1 + pad, y1 + pad


def export_pdf(doc, drawing: Drawing, path, sheets=None, print_scale=None, paper=None, landscape=True):
    """Vector PDF, one page per sheet, true scale. print_scale (1.0 = 1:1, 0.5 = half size, 'fit') prints onto
    paper (a sheet size name like 'A4' / 'Letter (A)'), tiled over several pages when it doesn't fit."""
    if print_scale is not None or paper:
        return export_pdf_scaled(doc, drawing, path, sheets, print_scale or 1.0, paper, landscape)
    _ensure_app()
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
    w = QPdfWriter(str(path))
    w.setResolution(1200)
    w.setTitle(drawing.name)
    w.setCreator("Daedalus")
    painter = None
    sheets = sheets or drawing.sheets
    for i, sh in enumerate(sheets):
        prims = sheet_prims(doc, drawing, sh)
        x0, y0, x1, y1 = _page_extents(doc, drawing, sh, prims)
        size = QPageSize(QSizeF(x1 - x0, y1 - y0), QPageSize.Millimeter, sh.name, QPageSize.ExactMatch)
        w.setPageLayout(QPageLayout(size, QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
        if i == 0:
            painter = QPainter(w)
        else:
            w.newPage()
        k = 1200 / 25.4
        paint(painter, prims, drawing.options, k=k, ox=-x0 * k, oy=y1 * k, screen=False, layers=sh.layers)
    if painter:
        painter.end()
    return str(path)


def export_pdf_scaled(doc, drawing, path, sheets=None, print_scale=1.0, paper=None, landscape=True):
    _ensure_app()
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
    from .model import SHEETS
    w = QPdfWriter(str(path))
    w.setResolution(1200)
    w.setTitle(drawing.name)
    w.setCreator("Daedalus")
    painter = None
    first = True
    k = 1200 / 25.4
    tiles = 0
    for sh in sheets or drawing.sheets:
        prims = sheet_prims(doc, drawing, sh)
        x0, y0, x1, y1 = _page_extents(doc, drawing, sh, prims)
        pw, ph = SHEETS.get(paper or sh.size, (x1 - x0, y1 - y0)) if paper or sh.size in SHEETS else (x1 - x0, y1 - y0)
        if not pw:
            pw, ph = x1 - x0, y1 - y0
        if not landscape:
            pw, ph = min(pw, ph), max(pw, ph)
        f = min(pw / (x1 - x0), ph / (y1 - y0)) if print_scale == "fit" else float(print_scale)
        W, H = (x1 - x0) * f, (y1 - y0) * f
        nx, ny = max(1, math.ceil(W / pw - 1e-6)), max(1, math.ceil(H / ph - 1e-6))
        for j in range(ny):
            for i in range(nx):
                size = QPageSize(QSizeF(pw, ph), QPageSize.Millimeter, f"{sh.name} {i + 1},{j + 1}", QPageSize.ExactMatch)
                w.setPageLayout(QPageLayout(size, QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
                if first:
                    painter = QPainter(w)
                    first = False
                else:
                    w.newPage()
                kk = k * f
                painter.save()
                paint(painter, prims, drawing.options, k=kk, ox=-x0 * kk - i * pw * k, oy=y1 * kk - j * ph * k,
                      screen=False, layers=sh.layers)
                painter.restore()
                tiles += 1
    if painter:
        painter.end()
    return str(path)


def export_svg(doc, drawing: Drawing, path, sheet=None):
    _ensure_app()
    from PySide6.QtCore import QRect, QSize
    from PySide6.QtGui import QPainter
    from PySide6.QtSvg import QSvgGenerator
    sh = sheet or drawing.sheet()
    prims = sheet_prims(doc, drawing, sh)
    x0, y0, x1, y1 = _page_extents(doc, drawing, sh, prims)
    k = 90 / 25.4 * 1.0
    gen = QSvgGenerator()
    gen.setFileName(str(path))
    gen.setTitle(drawing.name)
    gen.setDescription("Daedalus drawing")
    gen.setResolution(90)
    gen.setSize(QSize(int((x1 - x0) * k) + 1, int((y1 - y0) * k) + 1))
    gen.setViewBox(QRect(0, 0, int((x1 - x0) * k) + 1, int((y1 - y0) * k) + 1))
    painter = QPainter(gen)
    paint(painter, prims, drawing.options, k=k, ox=-x0 * k, oy=y1 * k, screen=False, layers=sh.layers)
    painter.end()
    return str(path)


def export_png(doc, drawing: Drawing, path, sheet=None, dpi=200):
    _ensure_app()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    sh = sheet or drawing.sheet()
    prims = sheet_prims(doc, drawing, sh)
    x0, y0, x1, y1 = _page_extents(doc, drawing, sh, prims)
    k = dpi / 25.4
    img = QImage(max(1, int((x1 - x0) * k)), max(1, int((y1 - y0) * k)), QImage.Format_RGB32)
    img.fill(Qt.white)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing)
    paint(painter, prims, drawing.options, k=k, ox=-x0 * k, oy=y1 * k, screen=False, layers=sh.layers)
    painter.end()
    img.save(str(path))
    return str(path)
