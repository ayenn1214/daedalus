"""Drawing commands (3.1): hole, bend, general and design tables; centre marks, centrelines, dowel pins,
datum targets, weld symbols, revision clouds, notes with borders and multi-jog leaders, balloon stacks and
magnetic lines, crop / rotated / relative / alternate-position / shaded views, format painter, tables to Excel,
spell check, print to scale."""
from __future__ import annotations

import math
import os
import re
from pathlib import Path

import numpy as np

from ..core.features import FeatureError


def _xf(p, v):
    from .render import _xf as X
    return X(p, v)


class Drawing31Mixin:
    # ---------------------------------------------------------------- helpers
    def _view(self, view, drawing=None, sheet=None):
        dr = self.drawing(drawing)
        sh = dr.sheet(sheet)
        v = next((q for q in sh.views if q["id"] == view or (q.get("label") or "") == view or q.get("dir") == view),
                 None)
        if v is None:
            raise FeatureError(f"No view '{view}' on {sh.name}")
        return dr, sh, v

    def _regen(self, dr):
        from . import views as dv
        if dr.linked:
            dv.regenerate(self, dr)
        self.dirty = True
        self._emit()

    def _add_items(self, sh, items):
        self.checkpoint()
        sh.items.extend(items)
        self.dirty = True
        self._emit()
        return items

    def _corner(self, sh, w, h, where="top_right", dr=None):
        W, H = sh.dims()
        m = 12
        if where == "top_left":
            return [m, H - m]
        if where == "bottom_left":
            return [m, m + h]
        return [W - m - w, H - m]

    # ---------------------------------------------------------------- tables
    def add_hole_table(self, view, origin="lower_left", at=None, drawing=None, sheet=None, decimals=2) -> dict:
        """Hole table for a view: each hole tagged (A1, A2 … by size, B1 …) with X / Y from the origin (a view
        corner name or [x, y] view-local mm) and the size."""
        from .annot31 import hole_table, table_size
        dr, sh, v = self._view(view, drawing, sheet)
        circles = v.get("_circles") or []
        if not circles:
            raise FeatureError("That view shows no holes")
        x0, y0, x1, y1 = v.get("_bbox", (0, 0, 0, 0))
        if isinstance(origin, str):
            origin = {"lower_left": [x0, y0], "upper_left": [x0, y1], "lower_right": [x1, y0],
                      "upper_right": [x1, y1], "center": [(x0 + x1) / 2, (y0 + y1) / 2]}.get(origin)
            if origin is None:
                raise FeatureError("origin: lower_left | upper_left | lower_right | upper_right | center | [x, y]")
        unit = 1.0
        if dr.options.units == "in":
            unit = 1 / 25.4
        tags, rows = hole_table(circles, origin, v, unit=unit, decimals=decimals)
        items = []
        for t in tags:
            c = _xf(t["c"], v)
            r = t["r"] * v["scale"]
            items.append({"t": "text", "p": [c[0] + r * 0.8 + 0.8, c[1] + r * 0.8 + 0.8], "text": t["tag"], "h": 2.5,
                          "align": "left", "style": "text", "layer": "TABLE", "_hole_tag": True})
        o = _xf(origin, v)
        items += [{"t": "line", "a": [o[0] - 4, o[1]], "b": [o[0] + 8, o[1]], "style": "thin", "layer": "TABLE"},
                  {"t": "line", "a": [o[0], o[1] - 4], "b": [o[0], o[1] + 8], "style": "thin", "layer": "TABLE"},
                  {"t": "text", "p": [o[0] - 1, o[1] - 1.5], "text": "X0 Y0", "h": 2.2, "align": "right",
                   "style": "text", "layer": "TABLE"}]
        tab = {"t": "table", "cells": rows, "title": "HOLE TABLE", "h": 2.6, "widths": [14, 22, 22, 22],
               "layer": "TABLE"}
        w, h = table_size(tab)
        tab["p"] = at or self._corner(sh, w, h, "top_left")
        items.append(tab)
        self._add_items(sh, items)
        return {"holes": len(tags), "rows": rows}

    def add_table(self, cells, at=None, title="", widths=None, drawing=None, sheet=None) -> dict:
        """A general table (cells: rows of text; the first row is the header)."""
        from .annot31 import table_size
        dr = self.drawing(drawing)
        sh = dr.sheet(sheet)
        if not cells or not isinstance(cells, list):
            raise FeatureError("cells: [[…], …]")
        tab = {"t": "table", "cells": [[("" if c is None else str(c)) for c in r] for r in cells], "title": title,
               "layer": "TABLE"}
        if widths:
            tab["widths"] = [float(x) for x in widths]
        w, h = table_size(tab)
        tab["p"] = at or self._corner(sh, w, h, "top_left")
        self._add_items(sh, [tab])
        return tab

    def add_bend_table(self, feature=None, at=None, drawing=None, sheet=None) -> dict:
        flats = self.result.flats or {}
        if not flats:
            raise FeatureError("No sheet-metal flat pattern in this model")
        feature = feature or next(iter(flats))
        fl = flats.get(feature)
        if fl is None:
            raise FeatureError(f"'{feature}' has no flat pattern")
        rows = [["TAG", "DIRECTION", "ANGLE", "RADIUS", "ALLOWANCE"]]
        for i, b in enumerate(fl.get("bends", []), 1):
            rows.append([f"B{i}", str(b.get("direction", "")).upper(), f"{b.get('angle', 0):.1f}°",
                         f"{b.get('radius', 0):.2f}", f"{b.get('allowance', 0):.3f}"])
        if len(rows) == 1:
            raise FeatureError("The flat pattern has no bends")
        return self.add_table(rows, at, "BEND TABLE", drawing=drawing, sheet=sheet)

    def add_design_table(self, at=None, drawing=None, sheet=None) -> dict:
        cols, rows = self.config_table()
        cells = [cols] + [[str(r.get(c, "")) for c in cols] for r in rows]
        return self.add_table(cells, at, "DESIGN TABLE", drawing=drawing, sheet=sheet)

    def table_to_excel(self, index: int, path, drawing=None, sheet=None) -> str:
        sh = self.drawing(drawing).sheet(sheet)
        tabs = [it for it in sh.items if it.get("t") == "table"]
        if not 0 <= index < len(tabs):
            raise FeatureError(f"Sheet has {len(tabs)} table(s)")
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = (tabs[index].get("title") or "Table")[:31]
        for r in tabs[index]["cells"]:
            ws.append(list(r))
        wb.save(path)
        return str(path)

    # ---------------------------------------------------------------- symbols
    def add_center_marks(self, view, drawing=None, sheet=None, ext=True) -> int:
        dr, sh, v = self._view(view, drawing, sheet)
        items = [{"t": "centermark", "c": _xf(c["c"], v), "r": c["r"] * v["scale"], "ext": ext, "layer": "CENTER"}
                 for c in v.get("_circles") or []]
        if not items:
            raise FeatureError("That view shows no circles")
        self._add_items(sh, items)
        return len(items)

    def add_centerlines(self, view, drawing=None, sheet=None) -> int:
        """Centrelines through rows of equal holes (bolt rows lined up horizontally or vertically)."""
        dr, sh, v = self._view(view, drawing, sheet)
        cs = v.get("_circles") or []
        items, done = [], set()
        for i, a in enumerate(cs):
            for j, b in enumerate(cs):
                if j <= i or abs(a["r"] - b["r"]) > 1e-6:
                    continue
                for ax in (0, 1):
                    if abs(a["c"][1 - ax] - b["c"][1 - ax]) < 1e-6:
                        key = (ax, round(a["c"][1 - ax], 4))
                        group = [c for c in cs if abs(c["c"][1 - ax] - a["c"][1 - ax]) < 1e-6 and abs(c["r"] - a["r"]) < 1e-6]
                        if key in done:
                            continue
                        done.add(key)
                        lo = min(group, key=lambda c: c["c"][ax])
                        hi = max(group, key=lambda c: c["c"][ax])
                        items.append({"t": "centerline", "a": _xf(lo["c"], v), "b": _xf(hi["c"], v),
                                      "ext": a["r"] * v["scale"] + 2.5, "layer": "CENTER"})
        if not items:
            raise FeatureError("No rows of equal holes in that view")
        self._add_items(sh, items)
        return len(items)

    def add_dowel_symbols(self, view, diameter: float, tol: float = 0.05, drawing=None, sheet=None) -> int:
        dr, sh, v = self._view(view, drawing, sheet)
        items = [{"t": "dowel", "c": _xf(c["c"], v), "r": c["r"] * v["scale"]}
                 for c in v.get("_circles") or [] if abs(2 * c["r"] - diameter) <= tol]
        if not items:
            raise FeatureError(f"No Ø{diameter:g} holes in that view")
        self._add_items(sh, items)
        return len(items)

    def add_symbol(self, symbol: str, drawing=None, sheet=None, **props) -> dict:
        """weld (p, at, type, size, length, pitch, all_around, field, other_side, both_sides, contour, process) |
        datum_target (p, at, label, size, kind point|line|area) | cloud (shape rect|ellipse|poly|free, pts, r, note)
        | note (p, text, border, leader, upper) | centermark (c, r) | centerline (a, b) | dowel (c, r)."""
        from .annot31 import NEW_TYPES
        kind = symbol
        if kind not in NEW_TYPES or kind == "table":
            raise FeatureError(f"kind: {' | '.join(k for k in NEW_TYPES if k != 'table')}")
        need = {"weld": ("p",), "datum_target": ("p",), "cloud": ("pts",), "note": ("p", "text"), "centermark": ("c",),
                "centerline": ("a", "b"), "dowel": ("c",)}[kind]
        miss = [k for k in need if k not in props]
        if miss:
            raise FeatureError(f"{kind} needs {', '.join(miss)}")
        if kind == "weld":
            from .annot31 import WELD_GLYPHS
            if props.get("type", "fillet") not in WELD_GLYPHS:
                raise FeatureError(f"weld type: {' | '.join(WELD_GLYPHS)}")
        item = {"t": kind, **props}
        item.setdefault("layer", {"cloud": "REV", "weld": "WELD", "note": "TEXT", "centermark": "CENTER",
                                  "centerline": "CENTER"}.get(kind, "DIM"))
        self._add_items(self.drawing(drawing).sheet(sheet), [item])
        return item

    def add_revision_cloud(self, pts, shape="rect", note="", r=3.0, drawing=None, sheet=None) -> dict:
        return self.add_symbol("cloud", drawing, sheet, pts=pts, shape=shape, note=note, r=r)

    # ---------------------------------------------------------------- balloons
    def _balloons(self, sh, indexes=None):
        idx = [i for i, it in enumerate(sh.items) if it.get("t") == "balloon"]
        return [i for i in idx if indexes is None or i in indexes]

    def stack_balloons(self, indexes, direction="right", drawing=None, sheet=None) -> dict:
        """Merge balloons into one stack on the first one's leader."""
        sh = self.drawing(drawing).sheet(sheet)
        idx = self._balloons(sh, indexes)
        if len(idx) < 2:
            raise FeatureError("Pick at least two balloons")
        self.checkpoint()
        first = sh.items[idx[0]]
        first["stack"] = list(first.get("stack") or []) + [sh.items[i]["text"] for i in idx[1:]]
        first["stack_dir"] = direction
        for i in sorted(idx[1:], reverse=True):
            sh.items.pop(i)
        self._emit()
        return first

    def align_balloons(self, a, b, indexes=None, drawing=None, sheet=None) -> int:
        """Magnetic line: spread balloons evenly along the line a → b (leaders follow)."""
        sh = self.drawing(drawing).sheet(sheet)
        idx = self._balloons(sh, indexes)
        if not idx:
            raise FeatureError("No balloons")
        self.checkpoint()
        a, b = np.asarray(a, float), np.asarray(b, float)
        d = b - a
        idx.sort(key=lambda i: float(np.dot(np.asarray(sh.items[i]["p"], float) - a, d)))
        n = len(idx)
        for k, i in enumerate(idx):
            t = 0.5 if n == 1 else k / (n - 1)
            sh.items[i]["at"] = [float(x) for x in a + d * t]
            sh.items[i]["magnetic"] = [list(map(float, a)), list(map(float, b))]
        self._emit()
        return n

    def balloon_layout(self, view, layout="square", drawing=None, sheet=None):
        """Auto-balloon layout for a view: square | circle | top | bottom | left | right."""
        if layout not in ("square", "circle", "top", "bottom", "left", "right", "auto"):
            raise FeatureError("layout: square | circle | top | bottom | left | right | auto")
        dr, sh, v = self._view(view, drawing, sheet)
        self.checkpoint()
        v["balloon_layout"] = layout
        v["balloons"] = True
        self._regen(dr)

    # ---------------------------------------------------------------- views
    def crop_view(self, view, region=None, drawing=None, sheet=None):
        """Crop a view to a closed outline (view-local mm, ≥3 points); None removes the crop."""
        dr, sh, v = self._view(view, drawing, sheet)
        if region is not None and len(region) < 3:
            raise FeatureError("region: at least 3 points [[x, y], …] in view mm")
        self.checkpoint()
        v["crop"] = [list(map(float, q)) for q in region] if region else None
        self._regen(dr)
        return v

    def rotate_view(self, view, angle: float, drawing=None, sheet=None):
        dr, sh, v = self._view(view, drawing, sheet)
        self.checkpoint()
        v["rotate"] = float(angle) % 360 or None
        self._regen(dr)
        return v

    def add_relative_view(self, front, top=None, x=None, y=None, scale=None, label="", drawing=None, sheet=None):
        """A view looking along a direction you choose: front = the direction from the part towards you
        ([x, y, z], e.g. a face normal), top = which way is up in the view."""
        f = np.asarray(front, float)
        if np.linalg.norm(f) < 1e-9:
            raise FeatureError("front direction has zero length")
        up = np.asarray(top if top is not None else ([0, 0, 1] if abs(f[2]) < 0.9 * np.linalg.norm(f) else [0, 1, 0]),
                        float)
        dr = self.drawing(drawing)
        v = self.add_drawing_view(dr.name, kind="projected", dir="front", x=x, y=y, scale=scale,
                                  label=label or "RELATIVE VIEW", sheet=sheet)
        v["dir"], v["vector"], v["up"] = "custom", [float(q) for q in f], [float(q) for q in up]
        v.pop("parent", None)
        self._regen(dr)
        return v

    def add_alternate_position(self, view, poses: dict, drawing=None, sheet=None):
        """Show components in another position as phantom lines on a view: poses {obj: [tx,ty,tz,rx,ry,rz]}
        (or a Mate Controller position name)."""
        dr, sh, v = self._view(view, drawing, sheet)
        if isinstance(poses, str):
            if poses not in self.mate_positions():
                raise FeatureError(f"No mate position '{poses}'")
            saved = {o.name: list(o.pose) for o in self.objects}
            vals = {m.name: (m.value, m.value2) for m in self.mates}
            try:
                self.apply_mate_position(poses, checkpoint=False)
                poses = {o.name: list(o.pose) for o in self.objects if o.pose != saved[o.name]}
            finally:
                for m in self.mates:
                    m.value, m.value2 = vals[m.name]
                for o in self.objects:
                    o.pose = saved[o.name]
        for n in poses:
            self.obj(n)
        self.checkpoint()
        v["alternate"] = {k: [float(x) for x in p] for k, p in poses.items()}
        self._regen(dr)
        return v

    def add_shaded_view(self, direction="iso", at=None, size=80.0, drawing=None, sheet=None) -> dict:
        """A shaded picture of the model placed on the sheet (an image, not a projection)."""
        from .model import VIEW_DIRS
        d = np.asarray(VIEW_DIRS[direction][0] if isinstance(direction, str) else direction, float)
        el = math.degrees(math.asin(d[2] / np.linalg.norm(d)))
        az = math.degrees(math.atan2(d[1], d[0]))
        folder = Path(os.path.expanduser("~")) / ".daedalus" / "drawing-images"
        folder.mkdir(parents=True, exist_ok=True)
        from .model import new_id
        p = folder / f"shaded-{new_id()}.png"
        _shaded_png(self, p, el, az, int(size / 25.4 * 150))
        sh = self.drawing(drawing).sheet(sheet)
        W, H = sh.dims()
        item = {"t": "image", "p": at or [W - 20 - size, 60], "w": float(size), "h": float(size), "path": str(p),
                "layer": "SHADED"}
        self._add_items(sh, [item])
        return item

    # ---------------------------------------------------------------- tools
    def format_painter(self, source: int, targets: list[int], drawing=None, sheet=None) -> int:
        """Copy the look (text height, style, layer, colour, border, shape, font) of one sheet item to others."""
        sh = self.drawing(drawing).sheet(sheet)
        if not 0 <= source < len(sh.items):
            raise FeatureError("No such source item")
        src = sh.items[source]
        keys = ("h", "style", "layer", "color", "border", "shape", "font", "upper", "align")
        self.checkpoint()
        n = 0
        for i in targets:
            if 0 <= i < len(sh.items) and i != source:
                for k in keys:
                    if k in src:
                        sh.items[i][k] = src[k]
                n += 1
        self._emit()
        return n

    def spell_check(self, drawing=None, extra_words=()) -> list[dict]:
        """Words in notes, text and tables that aren't in the dictionary (plus your extra words and common
        drawing abbreviations)."""
        words = _dictionary() | {w.lower() for w in extra_words}
        out = []
        dr = self.drawing(drawing)
        for sh in dr.sheets:
            texts = []
            for i, it in enumerate(sh.items):
                if it.get("t") in ("text", "note"):
                    texts.append((i, it.get("text", "")))
                elif it.get("t") == "table":
                    texts += [(i, str(c)) for r in it.get("cells", []) for c in r]
            texts += [(f"note{k}", str(n)) for k, n in enumerate(getattr(sh, "notes", []) or [])]
            for i, t in texts:
                for w in re.findall(r"[A-Za-z][A-Za-z']{2,}", t):
                    lw = w.lower().strip("'")
                    if lw not in words and not (w.isupper() and len(w) <= 5):
                        out.append({"sheet": sh.name, "item": i, "word": w})
        return out


def _shaded_png(doc, path, elev, azim, px):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    bodies = list(doc.placed_bodies().values()) or ([doc.result.body] if doc.result.body is not None else [])
    if not bodies:
        raise FeatureError("Nothing to show")
    fig = plt.figure(figsize=(px / 100, px / 100), dpi=100)
    ax = fig.add_subplot(111, projection="3d")
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for b in bodies:
        verts, tris = b.tessellate(max(b.bounding_box().diagonal / 250, 0.05))
        V = np.array([[v.X, v.Y, v.Z] for v in verts])
        T = np.array(tris)
        if not len(T):
            continue
        polys = V[T]
        n = np.cross(polys[:, 1] - polys[:, 0], polys[:, 2] - polys[:, 0])
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        shade = 0.35 + 0.65 * np.clip(n @ np.array([0.4, -0.5, 0.75]), 0, 1)
        ax.add_collection3d(Poly3DCollection(polys, facecolors=np.c_[shade * 0.6, shade * 0.64, shade * 0.7],
                                             linewidths=0))
        lo, hi = np.minimum(lo, V.min(0)), np.maximum(hi, V.max(0))
    c, r = (lo + hi) / 2, (hi - lo).max() / 2
    ax.set_xlim(c[0] - r, c[0] + r)
    ax.set_ylim(c[1] - r, c[1] + r)
    ax.set_zlim(c[2] - r, c[2] + r)
    ax.view_init(elev, azim)
    ax.set_axis_off()
    fig.savefig(path, transparent=True)
    plt.close(fig)


_WORDS = None
DRAWING_WORDS = """thru through typ typical places dia diameter radius reference ref max min unless otherwise specified
dimensions are in millimetres millimeters inches tolerances tolerance angular linear break all sharp edges corners
deburr remove burrs finish surface roughness paint powder coat anodize anodise clear black zinc plate plating heat
treat hardness rockwell weld welds welding per spec standard asme iso ansi din material steel aluminum aluminium
stainless brass copper plastic nylon delrin acetal hole holes tapped tap thread threads counterbore countersink
spotface depth deep equally spaced spaced bolt circle chamfer fillet fillets radii slot slots keyway bend bends up
down flat pattern sheet metal gauge thickness thick drawing scale sheet revision rev date drawn checked approved
title part number qty quantity item description notes note see detail section view views front top right left
iso isometric back bottom assembly assemble install installation torque loctite grease lubricate press fit slip
clearance interference fitting machined machine mill milled turned lathe drill drilled ream reamed bore bored
grind ground polish polished inspect inspection critical dimension datum position flatness parallel parallelism
perpendicular perpendicularity concentric concentricity runout profile true geometric basic dowel pin pins screw
screws bolt bolts nut nuts washer washers rivet rivets insert inserts helicoil clinch pem stud studs ship shipping
package packaging label labels mark marked marking engrave engraved laser cut cutting plasma waterjet saw length
width height outside inside both sides side face faces edge edges centre center centered centred typ places each
only otherwise free state approx approximately after before prior assembly between and the of to for with on in at
by from or not no be is are as all any shall must use used using this that these those per where which when then
min max nom nominal""".split()


def _dictionary():
    global _WORDS
    if _WORDS is None:
        w = set(DRAWING_WORDS)
        for p in ("/usr/share/dict/words", "/usr/share/dict/american-english", "/usr/share/dict/british-english"):
            if os.path.exists(p):
                with open(p, encoding="utf-8", errors="ignore") as fh:
                    w |= {x.strip().lower() for x in fh if x.strip()}
                break
        try:                                   # optional: pip install pyspellchecker (full English dictionary)
            from spellchecker import SpellChecker
            w |= set(SpellChecker().word_frequency.keys())
        except Exception:  # noqa: BLE001
            pass
        _WORDS = w
    return _WORDS
