"""AWS A2.4 weld symbols: the weld types, which sides each may go on, the symbol geometry (reference line, arrow,
weld glyph, sizes, length-pitch, contour, finish, supplementary symbols, tail) as plain primitives, and the guide
text the weld dialog shows. One source for drawings and the dialog preview.

Primitives use sheet millimetres with y up: {"t": "line", "a", "b"}, {"t": "poly", "pts", "closed", "fill"},
{"t": "circle", "c", "r", "fill"}, {"t": "arc", "c", "r", "a0", "a1"} (degrees, counter-clockwise),
{"t": "text", "p", "s", "h", "align"}.
"""
from __future__ import annotations

import math

# key: (label, family, sides allowed: arrow / other / both / none) — from the AWS A2.4 chart ("Not used" cells left out)
WELD_TYPES: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "fillet": ("Fillet", "fillet", ("arrow", "other", "both")),
    "square": ("Square groove", "groove", ("arrow", "other", "both", "none")),
    "v": ("V groove", "groove", ("arrow", "other", "both")),
    "bevel": ("Bevel groove", "groove", ("arrow", "other", "both")),
    "u": ("U groove", "groove", ("arrow", "other", "both")),
    "j": ("J groove", "groove", ("arrow", "other", "both")),
    "flare_v": ("Flare-V groove", "groove", ("arrow", "other", "both")),
    "flare_bevel": ("Flare-bevel groove", "groove", ("arrow", "other", "both")),
    "scarf": ("Scarf (brazed joint)", "groove", ("arrow", "other", "both")),
    "plug": ("Plug or slot", "plug", ("arrow", "other")),
    "spot": ("Spot or projection", "spot", ("arrow", "other", "none")),
    "stud": ("Stud", "stud", ("arrow",)),
    "seam": ("Seam", "seam", ("arrow", "other", "none")),
    "back": ("Back or backing", "back", ("arrow", "other")),
    "surfacing": ("Surfacing", "surfacing", ("arrow",)),
    "edge": ("Edge", "edge", ("arrow", "other", "both")),
}
SIDES = {"arrow": "Arrow side", "other": "Other side", "both": "Both sides", "none": "No side significance"}
CONTOURS = ("none", "flush", "convex", "concave")
FINISHES = {"": "none", "C": "Chipping", "G": "Grinding", "H": "Hammering", "M": "Machining", "R": "Rolling",
            "U": "Unspecified"}
BACKINGS = ("none", "backing", "spacer", "insert")
PROCESSES = ("", "SMAW", "GMAW", "FCAW", "GTAW", "SAW", "RSW", "RSEW", "OFW", "B")

GUIDE = {
    "type": "<b>Weld type</b> — the weld glyph on the reference line. Fillet: two surfaces at an angle (T, lap, "
            "corner joints). Grooves: the joint is prepared (square, V, bevel, U, J, flare) and filled. Plug/slot, "
            "spot, seam, stud, back, surfacing and edge welds as in AWS A2.4. Sides the chart marks “Not used” "
            "are greyed out.",
    "side": "<b>Location</b> — <i>Arrow side</i>: the weld is on the side of the joint the arrow touches; the glyph "
            "hangs <i>below</i> the reference line. <i>Other side</i>: the opposite side; glyph <i>above</i>. "
            "<i>Both sides</i>: glyph on both. <i>No side</i>: centred on the line (spot, seam, square/flash).",
    "size": "<b>Size</b> — left of the glyph. Fillet: leg length. Groove: depth of bevel (S), with the weld size "
            "(effective throat E) in brackets: <tt>S(E)</tt>. Plug: diameter. Spot: diameter or strength. "
            "AWS D1.1 minimum fillet: plate ≤ 1/4 in (6 mm) → 1/8 in (3 mm); ≤ 1/2 in (12) → 3/16 (5); "
            "≤ 3/4 in (20) → 1/4 (6); thicker → 5/16 (8). Fields take any unit: 1/4\", 6 mm, 0.25 in.",
    "leg2": "<b>Unequal leg</b> — second leg of a fillet (written 6×10). 0 = equal legs.",
    "size2": "<b>Other-side size</b> — for <i>both sides</i>, the size on the other side if it differs. 0 = same.",
    "throat": "<b>Weld size (E)</b> — effective throat of a groove weld, shown in brackets after the depth. "
              "0 = complete joint penetration (no bracket).",
    "length": "<b>Length</b> — right of the glyph. Blank (0) means the weld runs the full length of the edge. "
              "With a pitch, it is the length of each segment of an intermittent weld. Per AWS A2.4 an intermittent "
              "weld has a segment at each end of the edge: 12 ft with 1-20 gives welds at 0, 20 … 140 in and one "
              "at the far end, 143–144 in (9 welds).",
    "pitch": "<b>Pitch</b> — centre-to-centre spacing of intermittent segments, written <tt>L-P</tt> "
             "(e.g. 50-150). 0 = continuous.",
    "stagger": "<b>Staggered</b> — both-sides intermittent welds offset by half a pitch; the other-side glyph is "
               "drawn shifted along the reference line.",
    "angle": "<b>Groove angle</b> — included angle of the groove (or countersink of a plug weld), written "
             "outside the glyph. Typical: V 60°, bevel 45°, U/J 20°.",
    "root": "<b>Root opening</b> — gap at the root of the joint (or filling depth of a plug weld), written "
            "inside the glyph.",
    "count": "<b>Number of welds</b> — spot, seam, stud, plug, slot and projection welds: written in brackets "
             "on the side away from the glyph, e.g. (6).",
    "contour": "<b>Contour</b> — finished weld face: flush (flat), convex or concave; drawn above the glyph and "
               "applied to the modelled bead (none = as-welded crown).",
    "finish": "<b>Finishing method</b> — letter above the contour: C chipping, G grinding, H hammering, "
              "M machining, R rolling, U unspecified.",
    "all_around": "<b>Weld all around</b> — circle at the arrow/reference junction: the weld continues all the "
                  "way round the joint (e.g. a tube to a plate).",
    "field": "<b>Field weld</b> — flag at the junction: made on site, not in the shop.",
    "melt_thru": "<b>Melt-thru</b> — complete penetration visible on the far side; filled half-round on the "
                 "side opposite the weld.",
    "backing": "<b>Backing / spacer / consumable insert</b> — backing strip (rectangle opposite the groove), "
               "spacer (rectangle on the line) or consumable insert (square opposite).",
    "process": "<b>Process</b> — in the tail: SMAW (stick), GMAW (MIG), FCAW (flux core), GTAW (TIG), SAW, "
               "RSW (resistance spot), RSEW (seam). Leave blank for no tail.",
    "spec": "<b>Specification / reference</b> — WPS number, specification or note, also in the tail.",
    "solid": "<b>Model the weld</b> — fillets become solid beads in the corner (inside edges) or standing on the "
             "mating face (outside edges). V, bevel, U, J and square grooves cut the joint prep into the plate and "
             "fill it with a bead plus crown; melt-thru adds root reinforcement on the far face. Flare, plug, spot, "
             "seam, stud, back, surfacing and edge welds are symbol, length and mass only.",
    "show": "<b>Show</b> — <i>Welded</i>: the finished weld; the contour sets the bead face (convex crown, flush = "
            "ground flat with the plate, concave = dished). <i>Joint prep</i>: the plate as machined before welding "
            "— the bevel, V, U or J cut — with no bead.",
    "flip": "<b>Flip</b> — on an outside edge, swap which face the bead climbs and which face it sits on (fillet), "
            "or which face is the weld face (groove).",
    "edges": "<b>Edges</b> — pick edges in the 3D view (Edge select mode), then open this dialog; or type an "
             "edge selector (vertical, top, at(x,y,z)…).",
}

ELEMENTS = ("Elements of a weld symbol (AWS A2.4): the <b>arrow</b> points at the joint; the <b>reference "
            "line</b> carries the weld glyph — below it for the arrow side, above for the other side. "
            "<b>Size</b> left of the glyph, <b>length-pitch</b> right of it, <b>groove angle</b> and "
            "<b>contour</b>/<b>finish</b> outside it, <b>root opening</b> inside it, <b>number of welds</b> in "
            "brackets opposite. The <b>circle</b> (all around) and <b>flag</b> (field weld) sit at the junction; "
            "the <b>tail</b> carries the process or specification and is left off when there is none. Elements "
            "keep their places when the tail and arrow are reversed.")


def imperial() -> bool:
    """True when the document shows lengths in inches / feet."""
    from . import units as U
    s = U.active()
    return s.unit("length") in ("in", "ft", "yd", "mi", "mil") or s.length_format in ("fractional", "ft-in")


def min_fillet(t: float, inch: bool | None = None) -> float:
    """AWS D1.1 minimum fillet weld size (mm) for base metal thickness t (mm): 1/8, 3/16, 1/4, 5/16 in, or the
    metric 3, 5, 6, 8 mm when the document is metric."""
    inch = imperial() if inch is None else inch
    i = 0 if t <= 6.4 else 1 if t <= 12.7 else 2 if t <= 19.0 else 3
    return (3.175, 4.7625, 6.35, 7.9375)[i] if inch else (3.0, 5.0, 6.0, 8.0)[i]


def nice(mm: float, inch: bool | None = None) -> float:
    """A round size in the document's units (mm): metric to 0.5 mm; inches to 1/16 below 1 in, 1/4 in up to 4 in,
    whole inches beyond."""
    inch = imperial() if inch is None else inch
    if not inch:
        return round(mm * 2) / 2
    v = mm / 25.4
    step = 1 / 16 if v < 1 else (0.25 if v < 4 else 1.0)
    return round(round(v / step) * step, 6) * 25.4


def num(mm: float) -> str:
    """A length (stored mm) as weld-symbol text in the document's units, no unit mark: 6, 1/4, 1-1/2, 0.25."""
    from . import units as U
    s = U.active()
    u = s.unit("length")
    if u in ("ft", "yd", "mi") or s.length_format == "ft-in":
        u = "in"
    elif u in ("m", "km", "cm", "µm"):
        u = "mm"
    if u == "in" and s.length_format in ("fractional", "ft-in"):
        t = U.fmt_fraction_in(mm / 25.4, s.denominator, "")
        return t.replace(" ", "-")                    # 1 1/2 → 1-1/2 (AWS)
    v = U.from_base(mm, u, "length")
    return f"{round(v, 4 if u == 'in' else 2):g}"


def allowed(kind: str, side: str) -> bool:
    return side in WELD_TYPES.get(kind, WELD_TYPES["fillet"])[2]


def default_spec() -> dict:
    return {"type": "fillet", "side": "arrow", "size": 5.0, "size2": 0.0, "leg2": 0.0, "throat": 0.0,
            "length": 0.0, "pitch": 0.0, "stagger": False, "angle": 0.0, "root": 0.0, "count": 0,
            "contour": "none", "finish": "", "all_around": False, "field": False, "melt_thru": False,
            "backing": "none", "process": "", "spec": ""}


def _g(v):
    return f"{float(v):g}"


def size_text(s: dict, other=False) -> str:
    k = s.get("type", "fillet")
    sz = float((s.get("size2") or 0) if other and s.get("size2") else s.get("size") or 0)
    if not sz:
        return ""
    t = num(sz)
    if k == "fillet" and float(s.get("leg2") or 0):
        t += f"×{num(s['leg2'])}"
    if WELD_TYPES.get(k, ("", "fillet"))[1] == "groove" and float(s.get("throat") or 0):
        t += f"({num(s['throat'])})"
    if k == "plug":
        t = "Ø" + t
    return t


def lp_text(s: dict) -> str:
    L, P = float(s.get("length") or 0), float(s.get("pitch") or 0)
    if L and P:
        return f"{num(L)}-{num(P)}"
    if P and WELD_TYPES.get(s.get("type"), ("", ""))[1] in ("spot", "seam", "stud", "plug"):
        return num(P)
    return num(L) if L else ""


def call_out(s: dict) -> str:
    """One-line text form, e.g. 'Fillet 6 both sides, 50-150 staggered, all around, GMAW'."""
    k = s.get("type", "fillet")
    bits = [f"{WELD_TYPES.get(k, ('Weld',))[0]} {size_text(s)}".strip(), SIDES.get(s.get("side", "arrow"), "").lower()]
    if lp_text(s):
        bits.append(lp_text(s) + (" staggered" if s.get("stagger") and s.get("pitch") else ""))
    if float(s.get("angle") or 0):
        bits.append(f"{_g(s['angle'])}°")
    if float(s.get("root") or 0):
        bits.append(f"root {num(s['root'])}")
    for key, word in (("all_around", "all around"), ("field", "field weld"), ("melt_thru", "melt-thru")):
        if s.get(key):
            bits.append(word)
    if s.get("contour", "none") != "none":
        bits.append(s["contour"] + (f" ({FINISHES.get(s.get('finish'), '')})" if s.get("finish") else ""))
    if s.get("backing", "none") != "none":
        bits.append(s["backing"])
    if s.get("process"):
        bits.append(s["process"])
    return ", ".join(b for b in bits if b)


# ------------------------------------------------------------ geometry
def _L(a, b):
    return {"t": "line", "a": [a[0], a[1]], "b": [b[0], b[1]]}


def _arc(c, r, a0, a1):
    return {"t": "arc", "c": [c[0], c[1]], "r": r, "a0": a0, "a1": a1}


def _txt(p, s, h=2.5, align="center"):
    return {"t": "text", "p": [p[0], p[1]], "s": str(s), "h": h, "align": align}


def _half_disc(c, r, up: bool, n=10):
    pts = [[c[0] + r * math.cos(math.pi * i / n), c[1] + (1 if up else -1) * r * math.sin(math.pi * i / n)]
           for i in range(n + 1)]
    return {"t": "poly", "pts": pts, "closed": True, "fill": True}


def glyph(kind: str, mx: float, y: float, sd: int, h: float = 4.0) -> list[dict]:
    """The weld glyph at mx on the reference line y; sd −1 below (arrow side), +1 above (other side), 0 centred."""
    q = h / 4.0
    s = sd or -1
    if kind == "fillet":
        return [{"t": "poly", "pts": [[mx - 2 * q, y], [mx - 2 * q, y + s * h], [mx + 2 * q, y]], "closed": True}]
    if kind == "square":
        if sd == 0:
            return [_L((mx - q, y - h / 2), (mx - q, y + h / 2)), _L((mx + q, y - h / 2), (mx + q, y + h / 2))]
        return [_L((mx - q, y), (mx - q, y + s * h)), _L((mx + q, y), (mx + q, y + s * h))]
    if kind == "v":
        return [_L((mx - 2.5 * q, y + s * h), (mx, y)), _L((mx + 2.5 * q, y + s * h), (mx, y))]
    if kind == "bevel":
        return [_L((mx - 1.5 * q, y), (mx - 1.5 * q, y + s * h)), _L((mx - 1.5 * q, y), (mx + 1.5 * q, y + s * h))]
    if kind == "u":
        r = 2 * q
        return [_L((mx, y), (mx, y + s * q)), _arc((mx, y + s * 3 * q), r, *((180, 360) if s > 0 else (0, 180)))]
    if kind == "j":
        x0, r = mx - 1.5 * q, 2.5 * q
        return [_L((x0, y), (x0, y + s * h)),
                _arc((x0 + r, y + s * q), r, *((90, 180) if s > 0 else (180, 270)))]
    if kind == "flare_v":
        c = y + s * h / 2
        return [_arc((mx - 3 * q, c), 2 * q, -60, 60), _arc((mx + 3 * q, c), 2 * q, 120, 240)]
    if kind == "flare_bevel":
        c = y + s * h / 2
        return [_L((mx - q, y), (mx - q, y + s * h)), _arc((mx + 2.5 * q, c), 2 * q, 120, 240)]
    if kind == "scarf":
        return [_L((mx - 2 * q, y + s * 0.5 * q), (mx, y + s * h)), _L((mx - q, y + s * 0.5 * q), (mx + q, y + s * h))]
    if kind == "plug":
        return [{"t": "poly", "pts": [[mx - 2.5 * q, y], [mx + 2.5 * q, y], [mx + 2.5 * q, y + s * 3 * q],
                                      [mx - 2.5 * q, y + s * 3 * q]], "closed": True}]
    if kind == "spot":
        return [{"t": "circle", "c": [mx, y if sd == 0 else y + s * 2 * q], "r": 2 * q}]
    if kind == "stud":
        c = (mx, y - 2.2 * q)
        d = 2 * q * 0.7071
        return [{"t": "circle", "c": list(c), "r": 2 * q}, _L((c[0] - d, c[1] - d), (c[0] + d, c[1] + d)),
                _L((c[0] - d, c[1] + d), (c[0] + d, c[1] - d))]
    if kind == "seam":
        cy = y if sd == 0 else y + s * 2 * q
        return [{"t": "circle", "c": [mx, cy], "r": 2 * q}, _L((mx - 3 * q, cy - 0.8 * q), (mx + 3 * q, cy - 0.8 * q)),
                _L((mx - 3 * q, cy + 0.8 * q), (mx + 3 * q, cy + 0.8 * q))]
    if kind == "back":
        return [_arc((mx, y), 2 * q, *((0, 180) if s > 0 else (180, 360)))]
    if kind == "surfacing":
        r = 1.5 * q
        return [_arc((mx - r, y), r, 180, 360), _arc((mx + r, y), r, 180, 360)]
    if kind == "edge":
        return [{"t": "poly", "pts": [[mx - 2 * q, y], [mx + 2 * q, y], [mx + 2 * q, y + s * h],
                                      [mx - 2 * q, y + s * h]], "closed": True},
                _L((mx, y), (mx, y + s * h))]
    return glyph("fillet", mx, y, sd, h)


def symbol(spec: dict, tip, knee=None, ref_len: float = 30.0, h: float = 2.5) -> list[dict]:
    """Primitives of a complete AWS weld symbol: arrow from `knee` to `tip`, reference line from the knee, the
    glyph(s) with every element in its AWS place, supplementary symbols and the tail."""
    s = {**default_spec(), **(spec or {})}
    k = s["type"] if s["type"] in WELD_TYPES else "fillet"
    tip = [float(tip[0]), float(tip[1])]
    knee = [float(v) for v in (knee or (tip[0] + 12, tip[1] + 10))]
    sg = 1 if knee[0] >= tip[0] else -1
    end = [knee[0] + ref_len * sg, knee[1]]
    y = knee[1]
    dx, dy = tip[0] - knee[0], tip[1] - knee[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    a = 2.5
    out = [_L(knee, end), _L(knee, tip),
           {"t": "poly", "pts": [tip, [tip[0] - ux * a - uy * a * 0.35, tip[1] - uy * a + ux * a * 0.35],
                                 [tip[0] - ux * a + uy * a * 0.35, tip[1] - uy * a - ux * a * 0.35]],
            "closed": True, "fill": True}]
    mx = knee[0] + sg * ref_len * 0.42
    side = s["side"] if allowed(k, s["side"]) else WELD_TYPES[k][2][0]
    sds = {"arrow": [-1], "other": [1], "both": [-1, 1], "none": [0]}[side]
    fam = WELD_TYPES[k][1]
    hh = 4.0
    for sd in sds:
        gx = mx + (2.0 * sg if (sd > 0 and s.get("stagger") and float(s.get("pitch") or 0) and side == "both")
                   else 0.0)
        out += glyph(k, gx, y, sd, hh)
        sv = sd or -1
        ty = y + sv * hh * 0.55 if sd else y - hh * 0.9
        st = size_text(s, other=sd > 0)
        if st:
            out.append(_txt((gx - (3.4 if fam != "groove" else 3.8) * sg, ty), st, h, "right" if sg > 0 else "left"))
        lp = lp_text(s)
        if lp:
            out.append(_txt((gx + 3.4 * sg, ty), lp, h, "left" if sg > 0 else "right"))
        if float(s.get("root") or 0):
            rx = gx - (0.4 if k in ("bevel", "j", "flare_bevel") else 0.0)
            out.append(_txt((rx, y + sv * (hh - 0.9)), num(s["root"]), h * 0.7))
        lvl = hh + 2.0
        if float(s.get("angle") or 0):
            out.append(_txt((gx, y + sv * lvl), f"{_g(s['angle'])}°", h * 0.9))
            lvl += h + 0.6
        c = s.get("contour", "none")
        if c == "flush":
            out.append(_L((gx - 2.5, y + sv * lvl), (gx + 2.5, y + sv * lvl)))
        elif c == "convex":
            out.append(_arc((gx, y + sv * (lvl - 1.6)), 3.0, *((30, 150) if sv > 0 else (210, 330))))
        elif c == "concave":
            out.append(_arc((gx, y + sv * (lvl + 2.2)), 3.0, *((210, 330) if sv > 0 else (30, 150))))
        if c != "none":
            lvl += 1.6
        if s.get("finish"):
            out.append(_txt((gx, y + sv * (lvl + h * 0.6)), s["finish"], h))
    opp = 1 if sds[0] < 0 else -1                       # the side away from the glyph (single-sided symbols)
    if int(s.get("count") or 0) and fam in ("spot", "seam", "stud", "plug"):
        out.append(_txt((mx, y + opp * 3.2), f"({int(s['count'])})", h))
    if s.get("melt_thru") and side != "both":
        out.append(_half_disc((mx, y), 2.0, up=opp > 0))
    b = s.get("backing", "none")
    if b == "backing" and side != "both":
        out.append({"t": "poly", "pts": [[mx - 3, y], [mx + 3, y], [mx + 3, y + opp * 2.2], [mx - 3, y + opp * 2.2]],
                    "closed": True})
    elif b == "spacer":
        out.append({"t": "poly", "pts": [[mx - 3, y - 1.2], [mx + 3, y - 1.2], [mx + 3, y + 1.2], [mx - 3, y + 1.2]],
                    "closed": True})
    elif b == "insert" and side != "both":
        out.append({"t": "poly", "pts": [[mx - 1.5, y], [mx + 1.5, y], [mx + 1.5, y + opp * 3], [mx - 1.5, y + opp * 3]],
                    "closed": True})
    if s.get("all_around"):
        out.append({"t": "circle", "c": list(knee), "r": 1.6})
    if s.get("field"):
        out += [_L(knee, (knee[0], knee[1] + 6)),
                {"t": "poly", "pts": [[knee[0], knee[1] + 6], [knee[0] + 3.5 * sg, knee[1] + 5],
                                      [knee[0], knee[1] + 4]], "closed": True, "fill": True}]
    tail = " ".join(x for x in (s.get("process") or "", s.get("spec") or "") if x)
    if tail:
        out += [_L(end, (end[0] + 3 * sg, end[1] + 3)), _L(end, (end[0] + 3 * sg, end[1] - 3)),
                _txt((end[0] + 4 * sg, end[1]), tail, h, "left" if sg > 0 else "right")]
    return out


def to_drawing(prims: list[dict], layer: str = "WELD") -> list[dict]:
    """Symbol primitives → drawing primitives (styles, layer, text keys)."""
    out = []
    for q in prims:
        if q["t"] == "text":
            out.append({"t": "text", "p": q["p"], "text": q["s"], "h": q["h"], "align": q.get("align", "center"),
                        "valign": "middle", "angle": 0, "style": "text", "layer": layer})
        else:
            out.append({**q, "style": "dim", "layer": layer})
    return out


def from_annotation(p: dict) -> dict:
    """A drawing weld annotation's fields (other_side / both_sides / contour 'flat'…) as a symbol spec."""
    t = p.get("type", "fillet")
    t = {"groove": "v"}.get(t, t)
    side = "both" if p.get("both_sides") else ("other" if p.get("other_side") else p.get("side", "arrow"))
    cont = {"flat": "flush"}.get(p.get("contour") or "none", p.get("contour") or "none")
    spec = {k: p[k] for k in default_spec() if k in p}

    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0
    spec.update(type=t if t in WELD_TYPES else "fillet", side=side, contour=cont)
    for k in ("size", "length", "pitch", "angle", "root"):
        if k in p and not isinstance(p[k], (int, float)):
            spec[k] = num(p[k])
    return spec
