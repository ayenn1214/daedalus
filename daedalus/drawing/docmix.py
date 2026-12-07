"""Drawing operations shared by the full Document and the light 2D document (drawings module on its own).
Needs from the host: drawings, dirty, checkpoint(), _emit(); model views also use objects, obj(), result."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from ..errors import FeatureError


class DrawingDocMixin:
    def drawing(self, name: str | None = None):
        if not self.drawings:
            raise FeatureError("No drawings yet — create one with new_drawing")
        if name is None:
            return self.drawings[0]
        for d in self.drawings:
            if d.name == name:
                return d
        raise FeatureError(f"No drawing named '{name}'. Drawings: {[d.name for d in self.drawings]}")

    def new_drawing(self, name: str | None = None, size: str = "A3", views=("front", "top", "right", "iso"),
                    objects=None, standard: str | None = None, units: str | None = None, landscape: bool = True,
                    title: dict | None = None, bom: bool | None = None, flat: str | None = None, local: bool = False,
                    _undo: bool = True):
        """A drawing sheet with a standard view set laid out at an automatic scale."""
        from ..drawing import views as dv
        from ..drawing.model import SHEETS, Drawing, Sheet
        if size not in SHEETS:
            raise FeatureError(f"Sheet size must be one of {list(SHEETS)}")
        bad = [v for v in views if v not in ("front", "back", "top", "bottom", "right", "left", "iso", "dimetric",
                                              "trimetric")]
        if bad:
            raise FeatureError(f"Unknown view(s) {bad}")
        for o in objects or []:
            self.obj(o)
        name = name or f"Drawing{len(self.drawings) + 1}"
        if any(d.name == name for d in self.drawings):
            raise FeatureError(f"A drawing named '{name}' exists")
        if _undo:
            self.checkpoint()
        dr = Drawing(name=name)
        if standard:
            dr.options.standard = standard
        if units:
            dr.options.units = units
        sh = Sheet(size=size, landscape=landscape, title=dict(title or {}))
        dr.sheets.append(sh)
        if flat:
            if flat not in self.result.flats:
                raise FeatureError(f"'{flat}' isn't a built sheet-metal feature")
            v = {"id": dv.new_id(), "kind": "flat", "feature": flat, "label": "FLAT PATTERN"}
            dv.compute(self, v, dr.options)
            x0, y0, x1, y1 = v["_bbox"]
            W, H = sh.dims()
            sh.scale = dv.nice_scale(x1 - x0, y1 - y0, W - 60, H - 90)
            from ..drawing.model import scale_factor
            v.update(x=W * 0.42 - (x0 + x1) / 2 * scale_factor(sh.scale), y=H * 0.58 - (y0 + y1) / 2 *
                     scale_factor(sh.scale), scale=scale_factor(sh.scale))
            sh.views.append(v)
        elif views:
            placed = dv.standard_views(self, dr, sh, tuple(views), objects=list(objects or []), local=local)
            multi = len([o for o in self.objects if self.result.bodies.get(o.name) is not None]) > 1
            if placed and (bom if bom is not None else multi):
                iso = next((v for v in placed if v["dir"] in ("iso", "dimetric", "trimetric", "oblique")), placed[0])
                iso["balloons"] = True
                iso["bom"] = True
            if placed and (self.result.cutlists or getattr(self.result, "welds", None)):
                iso = next((v for v in placed if v["dir"] in ("iso", "dimetric", "trimetric", "oblique")), placed[0])
                if self.result.cutlists:
                    iso["cutlist"] = iso["cutlist_balloons"] = True
                if getattr(self.result, "welds", None):
                    iso["weld_symbols"] = iso["weld_table"] = True
        self.drawings.append(dr)
        dv.regenerate(self, dr)
        self.dirty = True
        if _undo:
            self._emit()
        return dr

    def component_drawings(self, standard_parts: bool = False) -> list[dict]:
        """What 'Drawings for all components' would make: one row per subassembly and per distinct part (instances
        and copies of one part share a drawing). Rows: level, kind, name, number, objects, qty, exists."""
        from ..drawing.practice import drawing_numbers
        rows = drawing_numbers(self, dict(getattr(self, "numbering", None) or {}))[1:]
        have = {d.name for d in self.drawings}
        out = []
        for r in rows:
            if r["kind"] == "standard" and not standard_parts:
                continue
            r = dict(r)
            r["qty"] = len(r["objects"])
            r["drawing"] = self._component_drawing_name(r)
            r["exists"] = r["drawing"] in have
            out.append(r)
        return out

    def _views_fit(self, dr, pad: float = 14.0) -> bool:
        """Every view (with room for its dimensions) inside the frame and clear of the title block and parts list."""
        from ..drawing import practice as P
        sh = dr.sheets[0]
        fx0, fy0, fx1, fy1 = P.frame_rect(dr, sh)
        tx0, ty0, tx1, ty1 = P.title_block_rect(dr, sh)
        for v in sh.views:
            if "_bbox" not in v or v.get("x") is None:
                continue
            k = float(v.get("scale", 1.0))
            c = v.get("center") or [0, 0, 0]
            b = v["_bbox"]
            x0, y0 = v["x"] + b[0] * k - pad, v["y"] + b[1] * k - pad
            x1, y1 = v["x"] + b[2] * k + pad, v["y"] + b[3] * k + pad
            del c
            if x0 < fx0 or y0 < fy0 or x1 > fx1 or y1 > fy1:
                return False
            top = ty1
            if v.get("bom"):
                try:
                    top += 6.0 * (len(self.bom()) + 1)
                except Exception:  # noqa: BLE001
                    pass
            if x1 > tx0 and y0 < top:
                return False
        return True

    @staticmethod
    def _component_drawing_name(r) -> str:
        return f"{r['number']} {r['name']}".strip() if r.get("number") else str(r["name"])

    def generate_drawings(self, kinds=("part", "subassembly"), standard_parts: bool = False, size: str = "auto",
                          views=("front", "top", "right", "iso"), standard: str | None = None,
                          units: str | None = None, one_drawing: bool = False, flat_patterns: bool = True,
                          replace: bool = False, only=None, pdf_dir: str | Path | None = None,
                          name: str = "Component drawings") -> dict:
        """A detail drawing for every subassembly and every distinct part of the assembly (one undo step).
        Parts are drawn in their own frame; subassemblies as placed, with balloons and their own parts list.
        size auto picks the smallest sheet that fits at 1:2 or larger (A4–A1, or Letter–ANSI D with ANSI);
        one_drawing puts every component on its own sheet of one drawing; flat_patterns adds a flat-pattern sheet
        to sheet-metal parts; existing component drawings are kept unless replace; only = names to make;
        pdf_dir exports each drawing as a PDF. Returns {made, skipped, pdfs}."""
        from ..drawing import views as dv
        from ..drawing.model import SHEETS, Sheet, scale_factor
        alias = {"parts": "part", "subassemblies": "subassembly", "standard_parts": "standard",
                 "standards": "standard"}
        want = {alias.get(k, k) for k in (kinds or ())}
        if standard_parts:
            want.add("standard")
        bad = want - {"part", "subassembly", "standard"}
        if bad:
            raise FeatureError(f"kinds: part | subassembly | standard (not {sorted(bad)})")
        if not want:
            raise FeatureError("Nothing to draw — pick parts and/or subassemblies")
        rows = [r for r in self.component_drawings(standard_parts="standard" in want) if r["kind"] in want]
        if only:
            keep = {str(x) for x in only}
            rows = [r for r in rows if r["name"] in keep or r["drawing"] in keep or r["number"] in keep]
        if not rows:
            raise FeatureError("The model has no components to draw" + (" with those names" if only else ""))
        ansi = (standard or "").upper() == "ANSI" or (units == "in" and not standard)
        ladder = ["Letter (A)", "Tabloid (B)", "ANSI C", "ANSI D"] if ansi else ["A4", "A3", "A2", "A1"]
        if size != "auto" and (size not in SHEETS or size in ("Model space", "Custom")):
            raise FeatureError(f"size: auto or one of {[k for k in SHEETS if k not in ('Model space', 'Custom')]}")

        def pick_size(objs, local):
            if size != "auto":
                return size
            from ..core.assembly import location_of
            boxes = []
            for n in objs:
                b = self.result.bodies.get(n)
                if b is None:
                    continue
                o = self.obj(n)
                if not local and any(o.pose):
                    b = b.moved(location_of(o.pose))
                boxes.append(b.bounding_box())
            if not boxes:
                return ladder[1]
            ext = [max(bb.max.X for bb in boxes) - min(bb.min.X for bb in boxes),
                   max(bb.max.Y for bb in boxes) - min(bb.min.Y for bb in boxes),
                   max(bb.max.Z for bb in boxes) - min(bb.min.Z for bb in boxes)]
            e = sorted(ext, reverse=True)
            need_w, need_h = e[0] + e[1], e[1] + e[2]          # base + side view across, base + top view up
            for nm in ladder:
                W, H = Sheet(size=nm).dims()
                if need_w * 0.5 <= (W - 40) * 0.75 + 1e-6 and need_h * 0.5 <= (H - 70) * 0.8 + 1e-6:
                    return nm                                   # fits at 1:2 or better
            return ladder[-1]

        self.checkpoint()
        made, skipped, pdfs = [], [], []
        book = None
        if one_drawing:
            book = next((d for d in self.drawings if d.name == name), None)
            if book is not None and replace:
                self.drawings.remove(book)
                book = None
            if book is not None:
                skipped.append({"name": name, "why": "exists (replace to remake)"})
                rows = []
        tmp = 0
        for r in rows:
            local = r["kind"] != "subassembly"
            objs = r["objects"][:1] if local else list(r["objects"])
            dname = r["drawing"]
            if not one_drawing:
                old = next((d for d in self.drawings if d.name == dname), None)
                if old is not None and not replace:
                    skipped.append({"name": dname, "why": "exists"})
                    continue
                if old is not None:
                    self.drawings.remove(old)
            title = {"title": str(r["name"])[:60]}
            if r.get("number"):
                title["number"] = r["number"]
            o0 = self.obj(r["objects"][0])
            if r["kind"] != "subassembly" and o0.description:
                title["title"] = f"{r['name']} — {o0.description}"[:60]
            if r["qty"] > 1 and r["kind"] != "subassembly":
                title["project"] = f"QTY {r['qty']} PER ASSY"
            tmp += 1
            nm = dname if not one_drawing else f"__component_tmp_{tmp}"
            sz = pick_size(objs, local)
            try:
                while True:
                    dr = self.new_drawing(name=nm, size=sz, views=tuple(views), objects=objs, standard=standard,
                                          units=units, title=title, bom=r["kind"] == "subassembly", local=local,
                                          _undo=False)
                    nxt = ladder.index(sz) + 1 if size == "auto" and sz in ladder else len(ladder)
                    if (scale_factor(dr.sheets[0].scale) >= 0.5 - 1e-9 and self._views_fit(dr)) \
                            or nxt >= len(ladder):
                        break               # 1:2 or larger and clear of the frame and title block, or biggest sheet
                    self.drawings.remove(dr)
                    sz = ladder[nxt]
            except FeatureError as e:
                skipped.append({"name": dname, "why": str(e)})
                continue
            sh = dr.sheets[0]
            sh.name = (r.get("number") or str(r["name"]))[:31] if one_drawing else "Sheet1"
            if r["kind"] != "subassembly":
                frames = any(f.obj == o0.name and f.TYPE in ("frame", "edge_weld", "weld_bead") and not f.suppressed
                             for f in self.features)
                for v in sh.views:
                    if not frames:
                        for k in ("cutlist", "cutlist_balloons", "weld_symbols", "weld_table"):
                            v.pop(k, None)
                    v.pop("balloons", None)
                    v.pop("bom", None)
            if flat_patterns and r["kind"] != "subassembly":
                fls = [k for k, v in self.result.flats.items() if v.get("object") == o0.name]
                if fls:
                    fs = Sheet(size=sh.size, landscape=True, title=dict(title), name=(sh.name + " FLAT")[:31]
                               if one_drawing else "Flat pattern")
                    v = {"id": dv.new_id(), "kind": "flat", "feature": fls[0], "label": "FLAT PATTERN"}
                    dv.compute(self, v, dr.options)
                    x0, y0, x1, y1 = v["_bbox"]
                    W, H = fs.dims()
                    fs.scale = dv.nice_scale(x1 - x0, y1 - y0, W - 60, H - 90)
                    k = scale_factor(fs.scale)
                    v.update(x=W * 0.42 - (x0 + x1) / 2 * k, y=H * 0.58 - (y0 + y1) / 2 * k, scale=k)
                    fs.views.append(v)
                    dr.sheets.append(fs)
            if one_drawing:
                self.drawings.remove(dr)
                if book is None:
                    dr.name = name
                    book = dr
                    self.drawings.append(book)
                else:
                    book.sheets.extend(dr.sheets)
            made.append({"drawing": name if one_drawing else dr.name, "kind": r["kind"], "name": r["name"],
                         "number": r.get("number", ""), "sheets": len(dr.sheets), "size": sh.size})
        for d in ([book] if one_drawing and book is not None and made else
                  [d for d in self.drawings if d.name in {m["drawing"] for m in made}]):
            dv.regenerate(self, d)
        if pdf_dir and made:
            out = Path(pdf_dir)
            out.mkdir(parents=True, exist_ok=True)
            names = [name] if one_drawing else [m["drawing"] for m in made]
            for n in names:
                safe = "".join(ch if ch.isalnum() or ch in " ._-()" else "_" for ch in n).strip() or "drawing"
                pdfs.append(self.export_drawing(out / f"{safe}.pdf", n))
        self.dirty = True
        self._emit()
        return {"made": made, "skipped": skipped, "pdfs": pdfs}

    def add_drawing_view(self, drawing: str | None = None, kind: str = "projected", dir: str = "front",
                         x: float | None = None, y: float | None = None, scale: float | None = None,
                         parent: str | None = None, line=None, flip: bool = False, center=None, radius=None,
                         label: str = "", objects=None, sheet: str | None = None, exploded=False, hidden=None,
                         feature: str | None = None, breaks=None, section_type: str | None = None, path=None):
        """Add a view: projected/iso/oblique (dir), section (line [[x,y],[x,y]] in the parent view, or path for an
        offset / aligned section; section_type full | half | offset | aligned | removed | revolved), detail
        (center [x,y] + radius in the parent view) or flat (sheet-metal feature)."""
        from ..drawing import views as dv
        from ..drawing.model import VIEW_DIRS, scale_factor
        dr = self.drawing(drawing)
        sh = dr.sheet(sheet)
        if kind not in ("projected", "base", "iso", "section", "detail", "flat", "auxiliary"):
            raise FeatureError("kind: projected | base | iso | section | detail | flat | auxiliary")
        byid = {v["id"]: v for v in sh.views}
        bylabel = {v.get("label") or v["id"]: v for v in sh.views}
        par = None
        if parent:
            par = byid.get(parent) or bylabel.get(parent) or next((v for v in sh.views if v.get("dir") == parent),
                                                                 None)
            if par is None:
                raise FeatureError(f"No view '{parent}' on {sh.name}")
        elif kind in ("section", "detail", "auxiliary"):
            par = next((v for v in sh.views if v.get("kind") in ("base", "projected")), None)
            if par is None:
                raise FeatureError("Section/detail/auxiliary views need a parent view")
        if par is not None and "_prims" not in par:
            dv.regenerate(self, dr)
        W, H = sh.dims()
        s_sheet = scale_factor(sh.scale)
        v = {"id": dv.new_id(), "kind": kind, "objects": list(objects or (par or {}).get("objects", [])),
             "label": label, "exploded": exploded}
        if par is not None and par.get("local") and not objects:
            v["local"] = True                          # a view of a detail drawing stays in the part's frame
        if hidden is not None:
            v["hidden"] = hidden
        letters = [vv.get("section", {}).get("name") for vv in sh.views] + \
                  [vv.get("detail", {}).get("name") for vv in sh.views]
        nxt = next(ch for ch in "ABCDEFGHJKLMNPRSTUVWXYZ" if ch not in letters)
        if kind in ("projected", "base", "iso"):
            if dir not in VIEW_DIRS:
                raise FeatureError(f"dir must be one of {list(VIEW_DIRS)}")
            v["dir"] = dir
            if kind == "iso" or dir in ("iso", "dimetric", "trimetric", "oblique"):
                v["kind"], v["hidden"] = "iso", v.get("hidden", False)
            if par is not None:
                v["parent"], v["center"] = par["id"], par.get("center")
        elif kind == "section":
            pts = [list(map(float, q)) for q in (path or line or [])]
            styp = section_type or ("offset" if len(pts) > 2 else "full")
            if styp not in ("full", "half", "offset", "aligned", "removed", "revolved"):
                raise FeatureError("section_type: full | half | offset | aligned | removed | revolved")
            if len(pts) < 2:
                raise FeatureError("A section needs line=[[x1,y1],[x2,y2]] (or path=[…] for offset / aligned) in the "
                                   "parent view's mm")
            if styp == "aligned" and len(pts) != 3:
                raise FeatureError("An aligned section needs path=[end A, vertex, end B] (two arms meeting at the "
                                   "centre)")
            if styp == "offset" and len(pts) < 3:
                raise FeatureError("An offset section needs path=[p1, p2, p3, …] (the cutting line, bent at 90°)")
            d, u, r = (np.asarray(q, float) for q in par["_basis"])
            c = np.asarray(par["center"], float)
            P3 = [c + r * q[0] + u * q[1] for q in pts]
            sec = {"name": nxt, "type": styp, "line": [pts[0], pts[-1]] if styp != "offset" else [pts[0], pts[1]]}
            if styp == "aligned":
                A, V, B = P3
                a_ = (A - V) / np.linalg.norm(A - V)
                b_ = (B - V) / np.linalg.norm(B - V)
                ang = math.degrees(math.atan2(np.dot(np.cross(b_, -a_), d), np.dot(b_, -a_)))
                w = a_ + b_
                w = w / np.linalg.norm(w) if np.linalg.norm(w) > 1e-9 else np.cross(d, a_)
                m = np.cross(d, w)
                m = m if np.dot(m, b_) > 0 else -m
                end = V - a_ * np.linalg.norm(B - V)
                L3 = end - A
                n = np.cross(L3, d)
                n = n / np.linalg.norm(n) * (-1 if flip else 1)
                sec.update(point=list(A), normal=list(n), path=pts, vertex=list(V), axis=list(d), rotate=float(ang),
                           bisector_normal=list(m))
            elif styp == "offset":
                L0 = P3[1] - P3[0]
                n = np.cross(L0, d)
                n = n / np.linalg.norm(n) * (-1 if flip else 1)
                planes = []
                for p_, q_ in zip(P3, P3[1:]):
                    nn = np.cross(q_ - p_, d)
                    if np.linalg.norm(nn) > 1e-9:
                        planes.append([list(p_), list(nn / np.linalg.norm(nn))])
                BIG = 1e4
                e0 = np.asarray(pts[0]) - (np.asarray(pts[1]) - pts[0]) / np.linalg.norm(np.subtract(pts[1], pts[0])) * BIG
                ek = np.asarray(pts[-1]) + (np.asarray(pts[-1]) - pts[-2]) / np.linalg.norm(np.subtract(pts[-1], pts[-2])) * BIG
                n2 = np.array([n @ r, n @ u])
                n2 = n2 / (np.linalg.norm(n2) or 1)
                poly2 = [e0, *[np.asarray(q) for q in pts], ek, ek - n2 * BIG, e0 - n2 * BIG]
                sec.update(point=list(P3[0]), normal=list(n), path=pts, planes=planes,
                           polygon3d=[list(c + r * q[0] + u * q[1]) for q in poly2], depth_dir=list(d))
                L3 = L0
            else:
                L3 = P3[1] - P3[0]
                if np.linalg.norm(L3) < 1e-9:
                    raise FeatureError("Section line has zero length")
                n = np.cross(L3, d)
                n = n / np.linalg.norm(n) * (-1 if flip else 1)
                sec.update(point=list(P3[0]), normal=list(n))
                if styp == "half":
                    sec.update(along=list(L3 / np.linalg.norm(L3)), split=list(c))
            look = -n
            lk = np.array([look @ r, look @ u])
            sec["look2d"] = list(lk / (np.linalg.norm(lk) or 1))
            v.update(parent=par["id"], dir="custom", vector=list(n), up=list(d if abs(n @ d) < 0.99 else u),
                     section=sec, center=par.get("center"))
            v["up"] = list(np.cross(n, L3 / np.linalg.norm(L3)))
            if styp == "revolved":
                v["up"] = list(L3 / np.linalg.norm(L3))
                v["annotate"] = False
        elif kind == "auxiliary":
            if not line or len(line) != 2:
                raise FeatureError("An auxiliary view needs line=[[x1,y1],[x2,y2]] along an edge in the parent view")
            d, u, r = (np.asarray(q, float) for q in par["_basis"])
            e2 = np.asarray(line[1], float) - np.asarray(line[0], float)
            if np.linalg.norm(e2) < 1e-9:
                raise FeatureError("Auxiliary edge has zero length")
            e2 = e2 / np.linalg.norm(e2)
            n2 = np.array([-e2[1], e2[0]]) * (-1 if flip else 1)
            vec = r * n2[0] + u * n2[1]
            v.update(parent=par["id"], dir="custom", vector=list(vec), up=list(d), center=par.get("center"),
                     aux={"line": [list(line[0]), list(line[1])], "name": nxt})
            v["label"] = label or f"VIEW {nxt}"
        elif kind == "detail":
            if center is None or radius is None:
                raise FeatureError("A detail needs center=[x,y] and radius in the parent view's mm")
            v.update(parent=par["id"], detail={"c": list(center), "r": float(radius), "name": nxt})
            scale = scale or par.get("scale", s_sheet) * 2
        elif kind == "flat":
            if feature not in self.result.flats:
                raise FeatureError(f"'{feature}' isn't a built sheet-metal feature")
            v.update(feature=feature, label=label or "FLAT PATTERN")
        v["scale"] = float(scale or (par or {}).get("scale", s_sheet))
        v["_scale"] = v["scale"]
        if breaks:
            v["breaks"] = [dict(b) for b in breaks]
        self.checkpoint()
        sh.views.append(v)
        dv.regenerate(self, dr)
        if kind == "section" and v["section"]["type"] == "revolved" and (x is None or y is None):
            a_, b_ = v["section"]["line"]
            mx, my = (a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2
            x0, y0, x1, y1 = v.get("_bbox", (0, 0, 0, 0))
            x = par["x"] + mx * par["scale"] - (x0 + x1) / 2 * v["scale"]
            y = par["y"] + my * par["scale"] - (y0 + y1) / 2 * v["scale"]
        if x is None or y is None:                  # first free spot on a coarse grid, right of / below the parent
            x0, y0, x1, y1 = v.get("_bbox", (0, 0, 0, 0))
            vw, vh = (x1 - x0) * v["scale"], (y1 - y0) * v["scale"]
            taken = []
            for o in sh.views:
                if o is v or "x" not in o:
                    continue
                a, b, c_, d_ = o.get("_bbox", (0, 0, 0, 0))
                taken.append((o["x"] + a * o["scale"] - 8, o["y"] + b * o["scale"] - 14, o["x"] + c_ * o["scale"] + 8,
                              o["y"] + d_ * o["scale"] + 8))
            from ..drawing.practice import title_block_rect
            tb = title_block_rect(dr, sh)
            taken.append((tb[0] - 5, 0, W, tb[3] + 5))     # title block
            best = None
            for gy in np.arange(H - 25 - vh / 2, 25 + vh / 2, -5.0):
                for gx in np.arange(25 + vw / 2, W - 25 - vw / 2, 5.0):
                    box = (gx - vw / 2, gy - vh / 2, gx + vw / 2, gy + vh / 2)
                    if all(box[2] < t[0] or box[0] > t[2] or box[3] < t[1] or box[1] > t[3] for t in taken):
                        best = (gx, gy)
                        break
                if best:
                    break
            best = best or (W * 0.7, H * 0.5)
            x = best[0] - (x0 + x1) / 2 * v["scale"]
            y = best[1] - (y0 + y1) / 2 * v["scale"]
        v["x"], v["y"] = float(x), float(y)
        dv.regenerate(self, dr)
        self.dirty = True
        self._emit()
        return v

    def set_drawing(self, drawing: str | None = None, sheet: str | None = None, options: dict | None = None,
                    title: dict | None = None, size: str | None = None, landscape: bool | None = None,
                    scale=None, rename: str | None = None):
        from ..drawing import views as dv
        from ..drawing.model import SHEETS, Options
        dr = self.drawing(drawing)
        sh = dr.sheet(sheet)
        if options:
            bad = [k for k in options if k not in Options.__dataclass_fields__]
            if bad:
                raise FeatureError(f"Unknown drawing option(s) {bad}. Options: {list(Options.__dataclass_fields__)}")
        if size and size not in SHEETS:
            raise FeatureError(f"Sheet size must be one of {list(SHEETS)}")
        self.checkpoint()
        if options:
            for k, val in options.items():
                setattr(dr.options, k, type(getattr(dr.options, k))(val))
        if title:
            sh.title.update({k: str(v) for k, v in title.items()})
        if size:
            sh.size = size
        if landscape is not None:
            sh.landscape = bool(landscape)
        if scale:
            a, b = (scale if isinstance(scale, (list, tuple)) else [float(q) for q in str(scale).split(":")])
            old = sh.scale[0] / sh.scale[1]
            sh.scale = [a, b]
            for v in sh.views:
                if abs(v.get("scale", old) - old) < 1e-9 or v.get("kind") != "detail":
                    v["scale"] = a / b if v.get("kind") != "detail" else v["scale"] * (a / b) / old
        if rename:
            dr.name = rename
        dv.regenerate(self, dr)
        self.dirty = True
        self._emit()
        return dr

    def align_drawing_view(self, view: str, to: str = "", direction: str = "horizontal", by: str = "origin",
                           drawing: str | None = None, sheet: str | None = None) -> dict:
        """Line a view up with another: direction horizontal (same height) | vertical (same x); by origin (the model
        origin of both) | center (the middle of the part). to: the other view, or "sheet" (the sheet's centre)."""
        from ..drawing import views as dv
        dr = self.drawing(drawing)
        sh = dr.sheet(sheet)

        def find(ref):
            return next((q for q in sh.views if q["id"] == ref or (q.get("label") or "") == ref or q.get("dir") == ref),
                        None)
        v = find(view)
        if v is None:
            raise FeatureError(f"No view '{view}' on {sh.name}")
        if direction not in ("horizontal", "vertical"):
            raise FeatureError("direction: horizontal | vertical")
        if by not in ("origin", "center"):
            raise FeatureError("by: origin | center")
        if to in ("sheet", "", None):
            W, H = sh.dims()
            ref = [W / 2, H / 2]
        else:
            ref = find(to)
            if ref is None or ref is v:
                raise FeatureError(f"No other view '{to}' on {sh.name}")
        dv.regenerate(self, dr)
        self.checkpoint()
        try:
            dv.align(v, ref, direction, by)
        except ValueError as e:
            raise FeatureError(str(e)) from e
        dv.regenerate(self, dr)
        self.dirty = True
        self._emit()
        return v

    def set_drawing_view(self, view: str, drawing: str | None = None, sheet: str | None = None, breaks=None,
                         label: str | None = None, scale: float | None = None, x: float | None = None,
                         y: float | None = None, hidden: bool | None = None, broken_out=None,
                         flags: dict | None = None):
        """Change a view: breaks [{"axis": "x"|"y", "a": lo, "b": hi}] in view mm (broken view; [] = none),
        label, scale, position, hidden lines; flags {balloons, bom, cutlist, cutlist_balloons, weld_symbols,
        weld_table: bool} turn on the tables and symbols that hang off a view."""
        from ..drawing import views as dv
        dr = self.drawing(drawing)
        sh = dr.sheet(sheet)
        v = next((q for q in sh.views if q["id"] == view or (q.get("label") or "") == view or q.get("dir") == view),
                 None)
        if v is None:
            raise FeatureError(f"No view '{view}' on {sh.name}")
        self.checkpoint()
        if breaks is not None:
            for b in breaks:
                if b.get("axis", "x") not in ("x", "y") or "a" not in b or "b" not in b:
                    raise FeatureError("breaks: [{axis: x|y, a, b}]")
            v["breaks"] = [dict(b) for b in breaks]
        if label is not None:
            v["label"] = label
        if scale:
            v["scale"] = float(scale)
        if x is not None:
            v["x"] = float(x)
        if y is not None:
            v["y"] = float(y)
        if hidden is not None:
            v["hidden"] = bool(hidden)
        for k, val in (flags or {}).items():
            if k not in ("balloons", "bom", "cutlist", "cutlist_balloons", "weld_symbols", "weld_table"):
                raise FeatureError(f"Unknown view flag '{k}'")
            v[k] = bool(val)
        if broken_out is not None:
            if broken_out and len(broken_out.get("region") or []) < 3:
                raise FeatureError("broken_out: {region: [[x,y], …] (≥3 points, view mm), depth: mm from the view "
                                   "centre towards you (0 = through the middle)}")
            if broken_out:
                v["broken_out"] = {"region": [list(map(float, q)) for q in broken_out["region"]],
                                   "depth": float(broken_out.get("depth", 0.0))}
            else:
                v.pop("broken_out", None)
        dv.regenerate(self, dr)
        self.dirty = True
        self._emit()
        return v

    # ------------------------------------------------------------ working-drawing practice
    def add_drawing_note(self, text: str | None = None, drawing: str | None = None, sheet: str | None = None,
                         template: str | None = None, index: int | None = None) -> list:
        """A numbered note (lower left of the sheet): your text or a standard template (practice.NOTE_TEMPLATES)."""
        from ..drawing.practice import NOTE_TEMPLATES
        dr = self.drawing(drawing)
        sh = dr.sheet(sheet)
        if template:
            if template not in NOTE_TEMPLATES:
                raise FeatureError(f"template: one of {list(NOTE_TEMPLATES)}")
            text = text or NOTE_TEMPLATES[template]
        if not (text or "").strip():
            raise FeatureError("Give the note's text (or a template)")
        self.checkpoint()
        if index is None:
            sh.notes.append(text.strip())
        else:
            sh.notes.insert(int(index), text.strip())
        self.dirty = True
        self._emit()
        return sh.notes

    def set_drawing_notes(self, notes: list, drawing: str | None = None, sheet: str | None = None) -> list:
        dr = self.drawing(drawing)
        sh = dr.sheet(sheet)
        self.checkpoint()
        sh.notes = [str(n).strip() for n in notes if str(n).strip()]
        self.dirty = True
        self._emit()
        return sh.notes

    def set_numbering(self, **opts) -> dict:
        """Drawing-number format for the model (XXXXX.AA.BB…): base, separator, digits, start, step, fill,
        subassemblies_first, standard_parts, prefix, suffix, order, levels."""
        from ..drawing.practice import NUMBERING
        bad = [k for k in opts if k not in NUMBERING]
        if bad:
            raise FeatureError(f"Unknown numbering option(s) {bad}. Options: {list(NUMBERING)}")
        self.checkpoint()
        cur = dict(getattr(self, "numbering", None) or {})
        cur.update(opts)
        self.numbering = cur
        self.dirty = True
        self._emit()
        return cur

    def drawing_numbers(self, **opts) -> list:
        from ..drawing.practice import drawing_numbers
        o = dict(getattr(self, "numbering", None) or {})
        o.update(opts)
        return drawing_numbers(self, o)

    def apply_drawing_numbers(self) -> dict:
        """Write each drawing's number into its title block (from the model's numbering)."""
        from ..drawing.practice import number_for
        self.checkpoint()
        out = {}
        for dr in self.drawings:
            for sh in dr.sheets:
                objs = sorted({o for v in sh.views for o in (v.get("objects") or [])})
                num = number_for(self, objs, getattr(self, "numbering", None))
                if num:
                    sh.title["number"] = num
                    out[f"{dr.name}/{sh.name}"] = num
        self.dirty = True
        self._emit()
        return out

    def set_sheet_format(self, drawing: str | None = None, sheet: str | None = None, name: str | None = None,
                         custom: dict | None = None, save_as: str | None = None, size: str | None = None,
                         custom_size=None, all_sheets: bool = False) -> dict:
        """The sheet's frame, margins, zones and title block layout: a named format (built-in or saved), or a
        custom one ({margins [l,b,r,t], zones, zone_size, frame_weight, projection_symbol, labels,
        title_block {width, rows [{h, cells [[field, width], …]}]}}); save_as keeps it as a template."""
        from ..drawing import practice as P
        from ..drawing import views as dv
        dr = self.drawing(drawing)
        sheets = dr.sheets if all_sheets else [dr.sheet(sheet)]
        if name and name not in P.list_formats():
            raise FeatureError(f"No sheet format '{name}'. Formats: {list(P.list_formats())}")
        if custom:
            try:
                P.check_format({**P.FORMATS["ISO 5457 (filing margin)"], **custom})
            except ValueError as e:
                raise FeatureError(str(e)) from None
        if custom_size is not None:
            w, h = (float(q) for q in custom_size)
            if w < 50 or h < 50:
                raise FeatureError("custom_size: [width, height] mm, at least 50 × 50")
        self.checkpoint()
        for sh in sheets:
            if name:
                sh.format = {"name": name}
            if custom:
                sh.format = {"custom": dict(custom)}
            if custom_size is not None:
                sh.custom_size = [w, h]
                sh.size = "Custom"
            elif size:
                sh.size = size
        if save_as:
            fm = P.sheet_format(dr, sheets[0])
            P.save_format(save_as, fm)
        dv.regenerate(self, dr)
        self.dirty = True
        self._emit()
        return P.sheet_format(dr, sheets[0])

    def set_dimension_standard(self, standard: str, drawing: str | None = None) -> dict:
        """Dimension the drawing to a standard: ISO 129-1, ASME Y14.5 (inch / metric / dual), DIN 406, JIS,
        BS 8888 — text orientation, decimal sign, leading / trailing zeros, units, projection angle, sizes."""
        from ..drawing.practice import DIM_STANDARDS
        if standard not in DIM_STANDARDS:
            raise FeatureError(f"standard: one of {list(DIM_STANDARDS)}")
        return self.set_drawing(drawing, options={**DIM_STANDARDS[standard], "dim_standard": standard}).options.to_dict()

    def add_dimension_set(self, kind: str, points, axis: str = "x", at=None, step: float = 8.0,
                          drawing: str | None = None, sheet: str | None = None) -> list:
        """Chain (feature to feature) or baseline (all from one datum) dimensions through points, sheet mm."""
        from ..drawing.practice import dimension_set
        dr = self.drawing(drawing)
        sh = dr.sheet(sheet)
        try:
            dims = dimension_set(kind, points, axis, at, step)
        except ValueError as e:
            raise FeatureError(str(e)) from None
        self.checkpoint()
        for dm in dims:
            dm.setdefault("layer", "DIM")
            sh.items.append(dm)
        self.dirty = True
        self._emit()
        return dims

    def add_revision(self, description: str, drawing: str | None = None, sheet: str | None = None,
                     rev: str | None = None, date: str | None = None, approved: str = "", zone: str = "") -> dict:
        """Add a row to the sheet's revision table (rev letter auto-increments); the title block REV follows."""
        import datetime as _dt

        from ..drawing.annot import next_revision
        dr = self.drawing(drawing)
        sh = dr.sheet(sheet)
        self.checkpoint()
        row = {"rev": rev or next_revision(sh.revisions), "description": str(description),
               "date": date or _dt.date.today().isoformat(), "approved": approved, "zone": zone}
        sh.revisions.append(row)
        self.dirty = True
        self._emit()
        return row

    def add_ordinate_dims(self, origin, points, axis: str = "x", drawing: str | None = None,
                          sheet: str | None = None, offset: float = 10.0) -> list[dict]:
        """Ordinate dimensions (sheet mm) from an origin point to each point, aligned on one line."""
        from ..drawing.annot import ordinate_set
        from ..drawing.model import scale_factor
        if axis not in ("x", "y"):
            raise FeatureError("axis: x | y")
        dr = self.drawing(drawing)
        sh = dr.sheet(sheet)
        items = ordinate_set(origin, points, axis, offset, unit=1.0 / scale_factor(sh.scale) if sh.dims()[0] else None)
        self.checkpoint()
        sh.items.extend(items)
        self.dirty = True
        self._emit()
        return items

    def add_drawing_item(self, item: dict, drawing: str | None = None, sheet: str | None = None):
        """A 2D entity in sheet mm (see daedalus.drawing.model for the primitive schema)."""
        from .annot31 import NEW_TYPES as _N31
        if item.get("t") not in ("line", "poly", "circle", "arc", "text", "hatch", "dim", "balloon", "gdt", "datum",
                                 "finish") + _N31:
            raise FeatureError("item t: line | poly | circle | arc | text | hatch | dim | balloon | gdt | datum | "
                               "finish | " + " | ".join(_N31))
        if item.get("t") == "gdt":
            from ..drawing.annot import GDT
            if item.get("symbol", "position") not in GDT:
                raise FeatureError(f"GD&T symbol must be one of {list(GDT)}")
        dr = self.drawing(drawing)
        self.checkpoint()
        dr.sheet(sheet).items.append(dict(item))
        self.dirty = True
        self._emit()
        return item

    def delete_drawing(self, name: str):
        dr = self.drawing(name)
        self.checkpoint()
        self.drawings.remove(dr)
        self._emit()

    def regenerate_drawings(self):
        from ..drawing import views as dv
        for dr in self.drawings:
            if dr.linked:
                dv.regenerate(self, dr)

    def export_drawing(self, path: str | Path, drawing: str | None = None, sheet: str | None = None, **kw) -> str:
        """PDF (all sheets), SVG, PNG, DXF or DWG (DWG needs the ODA File Converter)."""
        from ..drawing import dxfio
        from ..drawing import views as dv
        dr = self.drawing(drawing)
        if dr.linked:
            dv.regenerate(self, dr)
        try:
            return dxfio.save_2d(self, dr, path, dr.sheet(sheet) if sheet else None, **kw)
        except dxfio.DwgUnavailable as e:
            raise FeatureError(str(e)) from e
        except ValueError as e:
            raise FeatureError(str(e)) from e

    def open_2d(self, path: str | Path):
        """Open a DXF/DWG/SVG/HPGL file as an editable 2D drawing."""
        from ..drawing import dxfio
        try:
            dr = dxfio.read_2d(path)
        except dxfio.DwgUnavailable as e:
            raise FeatureError(str(e)) from e
        except ValueError as e:
            raise FeatureError(str(e)) from e
        base, i = dr.name, 2
        while any(d.name == dr.name for d in self.drawings):
            dr.name = f"{base} ({i})"
            i += 1
        self.checkpoint()
        self.drawings.append(dr)
        self.dirty = True
        self._emit()
        return dr

