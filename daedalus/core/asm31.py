"""Assemblies (3.1): display states, sketch / curve / chain / hole-driven component patterns, opposite-hand
mirrors, collision-aware moves, clearance and hole-alignment checks, mate diagnostics, copy with mates,
replace components, external references (save to file, lock, break), Mate Controller positions, mate
references and auto-mating, advanced component selection, large-assembly simplification, envelopes,
smart fasteners, assembly features (cuts and holes through several parts), visualization by property and
reordering. Mixed into Document; persistent data lives in doc.ext."""
from __future__ import annotations

import copy
import math
from pathlib import Path

import numpy as np

from . import assembly as asm
from .features import FeatureError

PATTERN_KINDS31 = ("sketch", "curve", "chain", "holes")
VIS_PROPS = ("mass", "volume", "cost", "material", "quantity", "density", "surface_area")
SELECT_PROPS = ("name", "material", "part_no", "description", "mass", "volume", "visible", "suppressed",
                "group", "envelope", "fixed", "color", "size", "standard")


def _unit(v):
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    if n < 1e-12:
        raise FeatureError("Direction has zero length")
    return v / n


def _rot_between(a, b):
    """Rotation matrix turning unit a onto unit b."""
    a, b = _unit(a), _unit(b)
    v = np.cross(a, b)
    c = float(a @ b)
    if np.linalg.norm(v) < 1e-12:
        if c > 0:
            return np.eye(3)
        p = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
        k = _unit(np.cross(a, p))
        return asm.rotmat(k * math.pi)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K * (1 / (1 + c))


def _M(R=None, t=None):
    M = np.eye(4)
    if R is not None:
        M[:3, :3] = R
    if t is not None:
        M[:3, 3] = t
    return M


class Asm31Mixin:
    # ================================================================ display states
    def display_states(self) -> dict:
        return self.ext.setdefault("display_states", {})

    def _capture_display(self) -> dict:
        return {o.name: {"visible": o.visible, "color": o.color, "transparency": o.transparency}
                for o in self.objects}

    def add_display_state(self, name: str, activate=True, checkpoint=True) -> dict:
        if not name or name in self.display_states():
            raise FeatureError(f"Display state name '{name}' is empty or taken")
        if checkpoint:
            self.checkpoint()
        st = self.display_states()
        if not st:                                         # remember where we started
            st["Default"] = self._capture_display()
        st[name] = self._capture_display()
        if activate:
            self.ext["active_display_state"] = name
        self._emit()
        return st[name]

    def set_display_state(self, name: str, objects: dict, checkpoint=True):
        """objects {obj: {visible, color, transparency}} — also applied now when the state is active."""
        st = self.display_states()
        if name not in st:
            raise FeatureError(f"No display state '{name}'")
        if checkpoint:
            self.checkpoint()
        for obj, props in objects.items():
            self.obj(obj)
            cur = st[name].setdefault(obj, {})
            for k, v in props.items():
                if k not in ("visible", "color", "transparency"):
                    raise FeatureError(f"Display state property '{k}': visible | color | transparency")
                cur[k] = float(v) if k == "transparency" else v
        if self.ext.get("active_display_state") == name:
            self._apply_display(st[name])
        self._emit()

    def _apply_display(self, state: dict):
        for o in self.objects:
            d = state.get(o.name)
            if d is None:
                continue
            o.visible = bool(d.get("visible", o.visible))
            o.color = d.get("color", o.color)
            o.transparency = float(d.get("transparency", o.transparency) or 0.0)

    def activate_display_state(self, name: str, checkpoint=False):
        st = self.display_states()
        if name not in st:
            raise FeatureError(f"No display state '{name}'")
        if checkpoint:
            self.checkpoint()
        cur = self.ext.get("active_display_state")
        if cur in st:                                      # keep edits made while it was active
            st[cur] = self._capture_display()
        self._apply_display(st[name])
        self.ext["active_display_state"] = name
        self._emit()

    def delete_display_state(self, name: str, checkpoint=True):
        st = self.display_states()
        if name not in st:
            raise FeatureError(f"No display state '{name}'")
        if checkpoint:
            self.checkpoint()
        del st[name]
        if self.ext.get("active_display_state") == name:
            self.ext["active_display_state"] = next(iter(st), None)

    def display_state_table(self) -> list[dict]:
        rows = []
        for sname, objs in self.display_states().items():
            for o, d in objs.items():
                rows.append({"state": sname, "object": o, **d})
        return rows

    # ================================================================ patterns (extra kinds)
    def _pattern_transforms31(self, pat) -> list:
        kind = pat["kind"]
        src = pat.get("source")
        if src and not self.has_obj(src):
            raise FeatureError(f"Pattern source '{src}' doesn't exist")
        P = asm.pose_matrix(self.obj(src).pose) if src else np.eye(4)
        seed = self.obj(pat["seeds"][0]) if pat.get("seeds") and self.has_obj(pat["seeds"][0]) else None
        s0 = np.asarray(seed.pose[:3], float) if seed is not None else np.zeros(3)
        if kind == "sketch":
            pts = [(P @ np.append(q, 1.0))[:3] for q in self._sketch_points(src, pat["sketch"])]
            if len(pts) < 2:
                raise FeatureError("The sketch needs at least 2 points (point entities, circle centres)")
            ref = pat.get("ref")
            r = int(ref) if ref is not None else int(np.argmin([np.linalg.norm(q - s0) for q in pts]))
            return [_M(t=q - pts[r]) for k, q in enumerate(pts) if k != r]
        if kind in ("curve", "chain"):
            ctx = self._ctx_of(src)
            wires = ctx.paths.get(pat["path"])
            if not wires:
                raise FeatureError(f"'{pat['path']}' has no path curves in {src}")
            w = wires[0]
            L = w.length
            pos = lambda u: P @ np.append([w.position_at(u).X, w.position_at(u).Y, w.position_at(u).Z], 1.0)  # noqa
            tan = lambda u: _unit(P[:3, :3] @ np.array([w.tangent_at(u).X, w.tangent_at(u).Y, w.tangent_at(u).Z]))  # noqa
            # where the seed sits on the curve
            us = np.linspace(0, 1, 201)
            u0 = float(us[int(np.argmin([np.linalg.norm(pos(u)[:3] - s0) for u in us]))])
            closed = w.is_closed or kind == "chain"
            pitch = float(pat.get("spacing") or 0.0)
            n = int(pat.get("count") or 0)
            if kind == "chain" and pitch > 0 and not n:
                n = max(2, int(L // pitch))
            if n < 2:
                raise FeatureError("Curve / chain pattern needs count ≥ 2 (or a pitch on a chain)")
            if pitch <= 0:
                pitch = L / n if closed else L * (1 - u0) / max(n - 1, 1)
            out = []
            p0, t0 = pos(u0)[:3], tan(u0)
            align = pat.get("align", True) or kind == "chain"
            for i in range(1, n):
                u = u0 + pitch * i / L
                if u > 1 + 1e-9:
                    if not closed:
                        break
                    u -= math.floor(u)
                pi, ti = pos(u)[:3], tan(u)
                R = _rot_between(t0, ti) if align else np.eye(3)
                if kind == "chain" and pat.get("alternate") and i % 2:
                    R = asm.rotmat(ti * math.pi / 2) @ R
                out.append(_M(t=pi) @ _M(R=R) @ _M(t=-p0))
            return out
        if kind == "holes":
            holes = self.holes_on(src, pat.get("diameter") or None, float(pat.get("tol") or 0.2))
            if len(holes) < 2:
                raise FeatureError(f"{src} has fewer than 2 matching holes")
            r = int(np.argmin([np.linalg.norm(np.asarray(h["c"]) - s0) for h in holes]))
            c0, d0 = np.asarray(holes[r]["c"]), np.asarray(holes[r]["d"])
            out = []
            for k, h in enumerate(holes):
                if k == r:
                    continue
                R = _rot_between(d0, h["d"]) if abs(float(np.dot(d0, h["d"]))) < 0.9999 else np.eye(3)
                out.append(_M(t=np.asarray(h["c"])) @ _M(R=R) @ _M(t=-c0))
            return out
        raise FeatureError(f"Unknown pattern kind '{kind}'")

    def _sketch_points(self, obj, sketch):
        f = next((g for g in self.features if g.name == sketch and g.obj == obj), None)
        if f is None or f.TYPE != "sketch":
            raise FeatureError(f"'{sketch}' isn't a 2D sketch on {obj}")
        ctx = self._ctx_of(obj)
        plane = None
        for d in (ctx.sketches, ctx.sketch_display):
            if sketch in d:
                plane = d[sketch][1]
                break
        if plane is None:
            from .features import resolve_plane
            plane = resolve_plane(f.params["plane"], f.params["offset"], ctx)
        loc = []
        geom = f.params.get("geometry") or {}
        if geom.get("points"):
            from .sketch2d import solve as solve_sketch
            try:
                g = solve_sketch(geom).geometry if geom.get("curves") else geom
            except Exception:  # noqa: BLE001
                g = geom
            used = set()
            centres = []
            for c in g.get("curves", []):
                if c.get("type") == "circle":
                    centres.append(c.get("c") or c.get("center"))
                for k in ("a", "b", "m"):
                    if c.get(k):
                        used.add(c[k])
            for pid, q in g["points"].items():
                if pid in centres or (pid not in used and not str(pid).startswith("_")):
                    loc.append((float(q[0]), float(q[1])))
        for e in f.params.get("entities") or []:
            if e.get("type") in ("circle", "point"):
                loc.append((float(e.get("x", 0)), float(e.get("y", 0))))
        out = []
        for x, y in loc:
            v = plane.from_local_coords((x, y, 0))
            out.append(np.array([v.X, v.Y, v.Z]))
        return out

    def holes_on(self, obj, diameter=None, tol=0.2) -> list[dict]:
        """Holes on a placed object: [{c (world, middle of the bore), d (axis), dia, depth}] — coaxial
        faces (counterbores) merged into one hole."""
        b = self.placed_bodies().get(obj)
        if b is None:
            raise FeatureError(f"{obj} has no body")
        out = []
        for f in b.faces():
            if f.geom_type.name != "CYLINDER":
                continue
            try:
                r = f.radius
                ax = f.axis_of_rotation if hasattr(f, "axis_of_rotation") else None
            except Exception:  # noqa: BLE001
                continue
            if ax is None:
                continue
            c = f.center()
            n = f.normal_at(c)
            to_axis = np.array([ax.position.X - c.X, ax.position.Y - c.Y, ax.position.Z - c.Z])
            d = _unit([ax.direction.X, ax.direction.Y, ax.direction.Z])
            radial = to_axis - d * float(to_axis @ d)
            if float(np.dot([n.X, n.Y, n.Z], radial)) < 0:      # normal points away from the axis: a boss
                continue
            if diameter and abs(2 * r - float(diameter)) > tol:
                continue
            bb = f.bounding_box()
            cc = np.array([c.X, c.Y, c.Z]) + radial
            depth = float(max(bb.size.X, bb.size.Y, bb.size.Z))
            dup = next((h for h in out if abs(abs(float(np.dot(h["d"], d))) - 1) < 1e-6
                        and np.linalg.norm(np.cross(cc - h["c"], d)) < 1e-3), None)
            if dup is not None:
                if 2 * r < dup["dia"]:
                    dup["dia"] = round(2 * r, 4)
                continue
            out.append({"c": cc, "d": d, "dia": round(2 * r, 4), "depth": round(depth, 3)})
        return out

    # ================================================================ moving with collisions
    def move_component(self, name: str, delta=(0, 0, 0), axis=None, angle=0.0, pivot=None, collision="stop",
                       steps: int = 24, others=None, checkpoint=True) -> dict:
        """Move (delta mm) and / or rotate (axis, angle°, about pivot) a component; collision stop halts at
        the first contact with another component (or the listed ones). Returns the fraction moved, what it
        hit and the clearance left."""
        o = self.obj(name)
        if o.fixed:
            raise FeatureError(f"{name} is fixed")
        if checkpoint:
            self.checkpoint()
        start = list(o.pose)
        M0 = asm.pose_matrix(start)
        piv = np.asarray(pivot if pivot is not None else self.object_center(name), float)

        def pose_at(f):
            R = asm.rotmat(_unit(axis) * math.radians(angle * f)) if axis is not None and angle else np.eye(3)
            T = _M(t=np.asarray(delta, float) * f + piv) @ _M(R=R) @ _M(t=-piv)
            W = T @ M0
            return [float(v) for v in W[:3, 3]] + [float(v) for v in asm.rotvec(W[:3, :3])]

        placed = self.placed_bodies()
        body = self.result.bodies.get(name)
        if body is None:
            raise FeatureError(f"{name} has no body")
        targets = [(n, b) for n, b in placed.items() if n != name and (others is None or n in others)
                   and not self.obj(n).envelope and not self.obj(n).suppressed]
        hit, frac = None, 1.0
        if collision == "stop" and targets:
            prev = 0.0
            for k in range(1, steps + 1):
                f = k / steps
                moved = body.moved(asm.location_of(pose_at(f)))
                bb = moved.bounding_box()
                for n, b in targets:
                    ob = b.bounding_box()
                    if bb.max.X < ob.min.X or ob.max.X < bb.min.X or bb.max.Y < ob.min.Y or ob.max.Y < bb.min.Y \
                            or bb.max.Z < ob.min.Z or ob.max.Z < bb.min.Z:
                        continue
                    try:
                        if (moved & b).volume > 1e-3:
                            hit = n
                            break
                    except Exception:  # noqa: BLE001
                        continue
                if hit:
                    lo, hi = prev, f                      # refine the contact
                    for _ in range(8):
                        mid = (lo + hi) / 2
                        mv = body.moved(asm.location_of(pose_at(mid)))
                        if (mv & dict(targets)[hit]).volume > 1e-3:
                            hi = mid
                        else:
                            lo = mid
                    frac = lo
                    break
                prev = f
        o.pose = pose_at(frac)
        self.solve_assembly(keep=name)
        clear = self.clearance(name, hit) if hit else None
        self.dirty = True
        self._emit()
        return {"moved": round(frac, 4), "hit": hit, "clearance": clear, "pose": o.pose}

    def clearance(self, a: str, b: str) -> float:
        pb = self.placed_bodies()
        if a not in pb or b not in pb:
            raise FeatureError("Both components need bodies")
        return round(float(pb[a].distance_to(pb[b])), 4)

    def clearance_check(self, objects=None, minimum: float = 1.0) -> list[dict]:
        """Pairs closer than `minimum` mm (touching or interfering pairs are 0)."""
        pb = {n: b for n, b in self.placed_bodies().items() if (objects is None or n in objects)
              and not self.obj(n).envelope and not self.obj(n).suppressed}
        names = list(pb)
        out = []
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a, b = pb[names[i]], pb[names[j]]
                ba, bb = a.bounding_box(), b.bounding_box()
                gap = max(ba.min.X - bb.max.X, bb.min.X - ba.max.X, ba.min.Y - bb.max.Y, bb.min.Y - ba.max.Y,
                          ba.min.Z - bb.max.Z, bb.min.Z - ba.max.Z)
                if gap > minimum:
                    continue
                d = float(a.distance_to(b))
                if d < minimum:
                    out.append({"a": names[i], "b": names[j], "clearance": round(d, 4)})
        return sorted(out, key=lambda r: r["clearance"])

    def hole_alignment(self, tolerance: float = 0.5) -> list[dict]:
        """Holes in different components meant to line up (parallel, axes within `tolerance` mm) that don't
        (axes apart by more than 0.001 mm) or that differ in diameter."""
        holes = []
        for o in self.objects:
            if o.envelope or o.suppressed:
                continue
            try:
                holes += [dict(h, obj=o.name) for h in self.holes_on(o.name)]
            except FeatureError:
                continue
        out = []
        for i in range(len(holes)):
            for j in range(i + 1, len(holes)):
                h1, h2 = holes[i], holes[j]
                if h1["obj"] == h2["obj"] or abs(abs(float(np.dot(h1["d"], h2["d"]))) - 1) > 1e-4:
                    continue
                off = float(np.linalg.norm(np.cross(h2["c"] - h1["c"], h1["d"])))
                along = abs(float((h2["c"] - h1["c"]) @ h1["d"]))
                if off > tolerance or along > (h1["depth"] + h2["depth"]) / 2 + 1.0:
                    continue
                if off > 1e-3 or abs(h1["dia"] - h2["dia"]) > 1e-3:
                    out.append({"a": h1["obj"], "b": h2["obj"], "offset": round(off, 4), "dia_a": h1["dia"],
                                "dia_b": h2["dia"], "at": [round(float(v), 3) for v in h1["c"]],
                                "issue": "misaligned" if off > 1e-3 else "different diameter"})
        return out

    # ================================================================ mates
    def diagnose_mates(self) -> dict:
        """MateXpert: which mates conflict. Solves without each failing mate in turn and lists the
        smallest groups that make the assembly solve."""
        res = self.solve_assembly(apply=False)
        if res is None or res.ok:
            return {"ok": True, "failed": [], "culprits": [], "residuals": {}}
        failed = list(res.failed)
        culprits = []
        for m in self.mates:
            if m.suppressed:
                continue
            m.suppressed = True
            try:
                r = self.solve_assembly(apply=False)
            finally:
                m.suppressed = False
            if r is None or r.ok:
                culprits.append(m.name)
        worst = sorted(((k, v) for k, v in (res.residuals or {}).items() if v > 1e-6), key=lambda kv: -kv[1])
        return {"ok": False, "failed": failed, "culprits": culprits,
                "residuals": {k: round(float(v), 6) for k, v in worst},
                "advice": ("Suppress or edit one of: " + ", ".join(culprits)) if culprits else
                ("No single mate fixes it — check the failed mates' references (missing faces) and pairs "
                 "of them together")}

    def replace_mate_references(self, old_obj: str, new_obj: str, checkpoint=True) -> list[str]:
        """Point every mate on old_obj at new_obj, re-finding each face on the new body by position."""
        if checkpoint:
            self.checkpoint()
        done, failed = [], []
        for m in self.mates:
            for side in ("a", "b"):
                ref = getattr(m, side)
                if ref["obj"] != old_obj:
                    continue
                r = ref["ref"]
                spec = {"face_near": list(r.get("p", [0, 0, 0]))}
                if r.get("kind") == "plane":
                    spec["normal"] = list(r["n"])
                elif r.get("kind") == "axis":
                    spec = {"axis_near": list(r.get("p", [0, 0, 0]))}
                try:
                    new = self.ref_on(new_obj, spec)
                    setattr(m, side, {**ref, "obj": new_obj, "ref": new})
                    done.append(m.name)
                except FeatureError:
                    failed.append(m.name)
        for n in set(failed):
            self.mate(n).suppressed = True
        self.solve_assembly()
        self._emit()
        return sorted(set(done) - set(failed)) + [f"{n} (no matching face — suppressed)" for n in sorted(set(failed))]

    def copy_components(self, names, offset=(0, 0, 0), with_mates=True, checkpoint=True) -> list[str]:
        """Copies of components (instances sharing geometry) moved by offset; with_mates copies the mates
        between the copied set, and mates to components outside it stay attached to the same partner."""
        if checkpoint:
            self.checkpoint()
        made = {}
        for n in names:
            o = self.obj(n)
            base = o.instance_of or n
            nm = self._unique_obj_name(f"{n}-copy")
            c = asm.Obj(nm, o.color, o.visible, False, list(o.pose), o.material, o.part_no, o.unit_cost,
                        o.description, copy.deepcopy(o.std), None, o.group, instance_of=base,
                        mirrored=o.mirrored)
            c.pose = [c.pose[i] + float(offset[i]) for i in range(3)] + list(c.pose[3:])
            self.objects.append(c)
            self._noted_add("obj", c)
            made[n] = nm
        if with_mates:
            for m in list(self.mates):
                objs = set(m.objects())
                if not objs & set(made):
                    continue
                if m.type in ("lock", "gear", "rack", "screw", "linear_coupler"):
                    continue
                m2 = asm.Mate.from_dict(copy.deepcopy(m.to_dict()))
                m2.name = self._unique_mate_name(m.name)
                for side in ("a", "b"):
                    r = getattr(m2, side)
                    if r["obj"] in made:
                        r["obj"] = made[r["obj"]]
                for k in list(m2.extra):
                    if isinstance(m2.extra[k], dict) and m2.extra[k].get("obj") in made:
                        m2.extra[k]["obj"] = made[m2.extra[k]["obj"]]
                if all(x == y for x, y in zip(m2.objects(), m.objects())):
                    continue
                if any(o_ not in made.values() for o_ in m2.objects()) and offset and any(offset):
                    continue                    # a copy moved away can't keep a mate to the original's partner
                self.mates.append(m2)
        self.dirty = True
        self.rebuild()
        return list(made.values())

    def _unique_mate_name(self, base):
        n = 2
        name = f"{base}-{n}"
        while any(m.name == name for m in self.mates):
            n += 1
            name = f"{base}-{n}"
        return name

    def replace_component(self, name: str, path, checkpoint=True) -> dict:
        """Swap a component's geometry for another part file, keeping its name, pose and mates (each mate's
        face is re-found on the new part by position)."""
        if checkpoint:
            self.checkpoint()
        o = self.obj(name)
        tmp = self.insert_part_file(path, link=True, checkpoint=False, name=f"{name}__new")
        feats = [f for f in self.features if f.obj == tmp]
        self.features = [f for f in self.features if f.obj != name]
        for f in feats:
            f.obj = name
        self.objects = [x for x in self.objects if x.name != tmp]
        self._names_changed()
        o.instance_of = None
        o.source = {"system": "file", "path": str(path), "name": Path(path).name, "linked": True}
        self.rebuild()
        report = self.replace_mate_references(name, name, checkpoint=False)
        return {"object": name, "mates": report}

    # ================================================================ external references
    def external_references(self) -> list[dict]:
        import os
        locked = set(self.ext.get("locked_links", []))
        out = []
        for f in self.features:
            link = f.params.get("link") if f.TYPE == "import" else None
            if not link:
                continue
            exists = os.path.exists(link)
            out.append({"feature": f.name, "object": f.obj, "file": link, "exists": exists,
                        "locked": f.name in locked,
                        "out_of_date": exists and os.path.getmtime(link) > float(f.params.get("mtime") or 0) + 1e-6})
        return out

    def lock_reference(self, feature: str, locked=True):
        s = set(self.ext.get("locked_links", []))
        (s.add if locked else s.discard)(feature)
        self.ext["locked_links"] = sorted(s)

    def break_reference(self, feature: str, checkpoint=True):
        """Make a linked component virtual: keep its geometry, forget the file."""
        f = self.get(feature)
        if f.TYPE != "import" or not f.params.get("link"):
            raise FeatureError(f"{feature} isn't a linked component")
        if checkpoint:
            self.checkpoint()
        f.params["link"] = ""
        self.lock_reference(feature, False)
        self._emit()

    def save_component_external(self, name: str, path, link=True, checkpoint=True) -> str:
        """Save a virtual (in-document) component to its own part file; link: the component becomes that
        file (edits there flow back with update_links)."""
        from .document import Document
        src_feats = [f for f in self.features if f.obj == name]
        if not src_feats:
            raise FeatureError(f"{name} has no features of its own")
        d = Document()
        d.features = []
        d.objects[0].name = name
        d.objects[0].material = self.obj(name).material
        for f in src_feats:
            g = type(f)(f.name, copy.deepcopy(f.params), f.suppressed, layer="Default", obj=name)
            d.features.append(g)
        d._names_changed()
        d.rebuild()
        d.save(str(path)) if hasattr(d, "save") else Path(path).write_text(__import__("json").dumps(d.to_dict()))
        if link:
            if checkpoint:
                self.checkpoint()
            pose = list(self.obj(name).pose)
            res = self.replace_component(name, path, checkpoint=False)
            self.obj(name).pose = pose
            self.solve_assembly()
            return res["object"]
        return name

    # ================================================================ Mate Controller
    def mate_positions(self) -> dict:
        return self.ext.setdefault("mate_positions", {})

    def add_mate_position(self, name: str, values: dict | None = None, checkpoint=True) -> dict:
        """A named position: values {mate: value} for distance / angle mates (default: their values now)."""
        if checkpoint:
            self.checkpoint()
        keep = ("distance", "angle", "limit_distance", "limit_angle", "path", "slot")
        vals = {m.name: m.value for m in self.mates if m.type in keep} if values is None else dict(values)
        for k in vals:
            self.mate(k)
        self.mate_positions()[name] = {k: float(v) for k, v in vals.items()}
        return self.mate_positions()[name]

    def apply_mate_position(self, name: str, checkpoint=True):
        pos = self.mate_positions().get(name)
        if pos is None:
            raise FeatureError(f"No position '{name}'")
        if checkpoint:
            self.checkpoint()
        for k, v in pos.items():
            m = self.mate(k)
            if m.type in asm.RANGE_MATES:
                m.value = m.value2 = v
            else:
                m.value = v
        self.solve_assembly()
        self._emit()

    def animate_positions(self, names: list[str], steps: int = 20) -> list[dict]:
        """Poses of every component for an animation through the listed positions (restores the current
        mate values afterwards)."""
        saved = {m.name: (m.value, m.value2) for m in self.mates}
        poses0 = {o.name: list(o.pose) for o in self.objects}
        frames = []
        try:
            for a, b in zip(names, names[1:]):
                pa, pb = self.mate_positions()[a], self.mate_positions()[b]
                for k in range(steps + (1 if b == names[-1] else 0)):
                    f = k / steps
                    for m in self.mates:
                        if m.name in pa or m.name in pb:
                            v0 = pa.get(m.name, m.value)
                            v1 = pb.get(m.name, m.value)
                            m.value = v0 + (v1 - v0) * f
                            if m.type in asm.RANGE_MATES:
                                m.value2 = m.value
                    self.solve_assembly()
                    frames.append({o.name: list(o.pose) for o in self.objects})
        finally:
            for m in self.mates:
                m.value, m.value2 = saved[m.name]
            for o in self.objects:
                o.pose = poses0[o.name]
        return frames

    def positions_to_configurations(self) -> list[str]:
        made = []
        for name, vals in self.mate_positions().items():
            if name not in self.config_names():
                self.add_configuration(name, "Mate Controller position", activate=False, checkpoint=False)
            self.config(name)["mates"] = dict(vals)
            made.append(name)
        return made

    def activate_configuration(self, name: str, checkpoint=False):
        super().activate_configuration(name, checkpoint=checkpoint)
        vals = self.config(name).get("mates") if hasattr(self, "config") else None
        if vals:
            for k, v in vals.items():
                if any(m.name == k for m in self.mates):
                    m = self.mate(k)
                    m.value = v
                    if m.type in asm.RANGE_MATES:
                        m.value2 = v
            self.solve_assembly()

    # ================================================================ mate references
    def mate_references(self, obj: str | None = None):
        mr = self.ext.setdefault("mate_refs", {})
        return mr if obj is None else mr.get(obj, [])

    def add_mate_reference(self, obj: str, name: str, ref, mate_type: str = "auto", checkpoint=True) -> dict:
        """A named reference on a component (face / axis) that auto-mates to the same-named reference on
        another component when inserted or with auto_mate. mate_type auto: plane → coincident,
        axis → concentric."""
        r = self.ref_on(obj, ref)
        if mate_type == "auto":
            mate_type = "concentric" if r["kind"] == "axis" else "coincident"
        if checkpoint:
            self.checkpoint()
        lst = self.ext.setdefault("mate_refs", {}).setdefault(obj, [])
        lst[:] = [x for x in lst if not (x["name"] == name and x["ref"].get("kind") == r["kind"])]
        lst.append({"name": name, "type": mate_type, "ref": r})
        return lst[-1]

    def auto_mate(self, obj: str, checkpoint=True) -> list[str]:
        """Mate obj to other components through matching mate references."""
        mine = self.mate_references(obj)
        if not mine:
            raise FeatureError(f"{obj} has no mate references")
        if checkpoint:
            self.checkpoint()
        made = []
        for other, refs in self.mate_references().items():
            if other == obj or not self.has_obj(other):
                continue
            for r in mine:
                partner = next((x for x in refs if x["name"] == r["name"] and x["ref"]["kind"] == r["ref"]["kind"]),
                               None)
                if partner is None:
                    continue
                try:
                    m = self.add_mate(r["type"], {"obj": other, "ref": partner["ref"]}, {"obj": obj, "ref": r["ref"]},
                                      checkpoint=False)
                    made.append(m.name)
                except FeatureError:
                    continue
            if made:
                break
        return made

    # ================================================================ selection
    def _comp_value(self, o, prop):
        b = self.result.bodies.get(o.name)
        if prop == "name":
            return o.name
        if prop in ("mass", "volume", "size", "surface_area", "density", "cost"):
            if b is None:
                return None
            m = self.material_of(o.name)
            if prop == "volume":
                return b.volume
            if prop == "mass":
                return b.volume * m.density / 1e6
            if prop == "density":
                return m.density
            if prop == "surface_area":
                return b.area
            if prop == "cost":
                return float(o.unit_cost) if o.unit_cost is not None else b.volume * m.density / 1e6 * m.price()
            bb = b.bounding_box()
            return max(bb.size.X, bb.size.Y, bb.size.Z)
        if prop == "material":
            return self.material_of(o.name).name
        if prop == "standard":
            return bool(o.std or o.part_no)
        return getattr(o, prop, None)

    def select_components(self, criteria: list[dict], match: str = "all", save_as: str | None = None) -> list[str]:
        """criteria [{prop, op (= != < > <= >= contains startswith), value}] on name, material, part_no,
        description, mass (kg), volume (mm³), size (largest bbox side), visible, suppressed, group, envelope,
        fixed, color, standard. match all | any."""
        ops = {"=": lambda a, b: str(a).lower() == str(b).lower() if isinstance(b, str) else a == b,
               "!=": lambda a, b: not (str(a).lower() == str(b).lower() if isinstance(b, str) else a == b),
               "<": lambda a, b: a is not None and a < b, ">": lambda a, b: a is not None and a > b,
               "<=": lambda a, b: a is not None and a <= b, ">=": lambda a, b: a is not None and a >= b,
               "contains": lambda a, b: str(b).lower() in str(a or "").lower(),
               "startswith": lambda a, b: str(a or "").lower().startswith(str(b).lower())}
        for c in criteria:
            if c.get("prop") not in SELECT_PROPS:
                raise FeatureError(f"prop: one of {', '.join(SELECT_PROPS)}")
            if c.get("op", "=") not in ops:
                raise FeatureError(f"op: one of {', '.join(ops)}")
        out = []
        for o in self.objects:
            hits = [ops[c.get("op", "=")](self._comp_value(o, c["prop"]), c.get("value")) for c in criteria]
            if (all(hits) if match == "all" else any(hits)):
                out.append(o.name)
        if save_as:
            self.ext.setdefault("searches", {})[save_as] = {"criteria": criteria, "match": match}
        return out

    def run_search(self, name: str) -> list[str]:
        s = self.ext.get("searches", {}).get(name)
        if s is None:
            raise FeatureError(f"No saved search '{name}'")
        return self.select_components(s["criteria"], s.get("match", "all"))

    # ================================================================ large assemblies, envelopes
    def simplify_large_assembly(self, on=True, below_mm: float = 25.0, hide_hardware=True) -> list[str]:
        """Large-assembly mode: hide small parts and hardware (remembered, restored with on=False)."""
        if not on:
            hidden = self.ext.pop("simplified", [])
            for n in hidden:
                if self.has_obj(n):
                    self.obj(n).visible = True
            self._emit()
            return hidden
        crit = [{"prop": "size", "op": "<", "value": below_mm}]
        names = set(self.select_components(crit))
        if hide_hardware:
            names |= set(self.select_components([{"prop": "standard", "op": "=", "value": True}]))
        names = [n for n in names if self.obj(n).visible]
        for n in names:
            self.obj(n).visible = False
        self.ext["simplified"] = sorted(set(self.ext.get("simplified", [])) | set(names))
        self._emit()
        return sorted(names)

    def set_envelope(self, name: str, on=True, checkpoint=True):
        if checkpoint:
            self.checkpoint()
        self.obj(name).envelope = bool(on)
        self._emit()

    def envelope_select(self, envelope: str, mode: str = "inside") -> list[str]:
        """Components inside / outside / crossing an envelope component."""
        pb = self.placed_bodies()
        env = pb.get(envelope)
        if env is None:
            raise FeatureError(f"{envelope} has no body")
        out = []
        for n, b in pb.items():
            if n == envelope or self.obj(n).envelope:
                continue
            try:
                common = (b & env).volume
            except Exception:  # noqa: BLE001
                continue
            frac = common / (b.volume or 1.0)
            kind = "inside" if frac > 0.999 else ("outside" if frac < 1e-6 else "crossing")
            if kind == mode:
                out.append(n)
        return out

    # ================================================================ smart fasteners
    CLEARANCE_M = [(3.4, "M3"), (4.5, "M4"), (5.5, "M5"), (6.6, "M6"), (9.0, "M8"), (11.0, "M10"), (13.5, "M12"),
                   (17.5, "M16"), (22.0, "M20")]

    def smart_fasteners(self, objects=None, kind: str = "socket head cap screw", nut=True, washer=False,
                        checkpoint=True) -> list[dict]:
        """Bolt every through-hole stack: holes lined up through the listed components (all by default) get a
        screw sized from the hole (ISO clearance) and long enough for the stack (+ nut)."""
        from . import standards as S
        groups = []
        objs = [o.name for o in self.objects if (objects is None or o.name in objects) and not o.envelope
                and not o.std and not o.part_no]
        for n in objs:
            try:
                hs = self.holes_on(n)
            except FeatureError:
                continue
            for h in hs:
                g = next((g for g in groups if abs(abs(float(np.dot(g["d"], h["d"]))) - 1) < 1e-4 and
                          np.linalg.norm(np.cross(h["c"] - g["c"], g["d"])) < 0.05), None)
                if g is None:
                    groups.append({"c": h["c"], "d": h["d"], "dia": h["dia"], "objs": [n], "depth": h["depth"],
                                   "lo": float(h["c"] @ h["d"]) - h["depth"] / 2,
                                   "hi": float(h["c"] @ h["d"]) + h["depth"] / 2})
                else:
                    g["objs"].append(n)
                    g["dia"] = min(g["dia"], h["dia"])
                    g["lo"] = min(g["lo"], float(h["c"] @ h["d"]) - h["depth"] / 2)
                    g["hi"] = max(g["hi"], float(h["c"] @ h["d"]) + h["depth"] / 2)
        if checkpoint and groups:
            self.checkpoint()
        made = []
        for g in groups:
            size = next((s for c, s in self.CLEARANCE_M if g["dia"] <= c + 0.05 and g["dia"] >= c * 0.8), None)
            if size is None:
                continue
            stack = g["hi"] - g["lo"]
            dnom = float(size[1:])
            need = stack + (0.8 * dnom + 2.5 if nut else 0)
            lengths = [L for L in (6, 8, 10, 12, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 80, 90, 100, 110, 120,
                                   130, 140, 150, 160, 180, 200)]
            L = next((x for x in lengths if x >= need), lengths[-1])
            top = g["c"] + g["d"] * (g["hi"] - float(g["c"] @ g["d"]))
            try:
                r = self.insert_part(kind, size, L, target={"obj": g["objs"][0],
                                                            "face": {"axis_near": [float(v) for v in g["c"]]},
                                                            "near": [float(v) for v in top]},
                                     nut=nut, washer=washer, checkpoint=False)
            except (FeatureError, KeyError, ValueError) as e:
                made.append({"size": size, "length": L, "error": str(e), "at": [round(float(v), 3) for v in g["c"]]})
                continue
            made.append({"size": size, "length": L, "objects": r.get("objects", []), "through": g["objs"],
                         "at": [round(float(v), 3) for v in g["c"]]})
        if not groups:
            raise FeatureError("No holes found")
        return made

    # ================================================================ assembly features
    def assembly_cut(self, shape: str = "hole", objects=None, point=(0, 0, 0), direction=(0, 0, -1),
                     diameter: float = 10.0, depth: float = 0.0, size=(10, 10), checkpoint=True,
                     name: str | None = None) -> list[str]:
        """Assembly-level cut through several components at once (a hole drilled after assembly, a slot cut
        across a stack): hole (diameter, depth 0 = through all) | box (size [w, h], depth). The cut is added
        to each component it touches, in that part's own coordinates."""
        from build123d import Box, Cylinder, Plane
        from ..io.formats import shape_to_text, store_blob
        d = _unit(direction)
        p = np.asarray(point, float)
        pb = self.placed_bodies()
        if not pb:
            raise FeatureError("No components")
        span = depth or 2 * max(max(b.bounding_box().size.X, b.bounding_box().size.Y, b.bounding_box().size.Z)
                                for b in pb.values()) + 2 * float(np.linalg.norm(p))
        pl = Plane(origin=tuple(p), z_dir=tuple(d))
        if shape == "hole":
            tool = pl * Cylinder(diameter / 2, span, align=(_c(), _c(), _mx()))
        elif shape == "box":
            tool = pl * Box(float(size[0]), float(size[1]), span, align=(_c(), _c(), _mx()))
        else:
            raise FeatureError("shape: hole | box")
        if checkpoint:
            self.checkpoint()
        base = name or ("AsmHole" if shape == "hole" else "AsmCut")
        k = 1
        while any(f.name.startswith(f"{base}{k}") for f in self.features):
            k += 1
        done = []
        for n, b in pb.items():
            if objects is not None and n not in objects:
                continue
            o = self.obj(n)
            if o.envelope or o.instance_of:
                continue
            try:
                if (b & tool).volume < 1e-6:
                    continue
            except Exception:  # noqa: BLE001
                continue
            local = tool.moved(asm.location_of(o.pose).inverse()) if any(o.pose) else tool
            self.add("import", {"data": store_blob(shape_to_text(local)), "source": f"{base}{k}", "format": "asm",
                                "op": "cut"}, name=self._unique_feature_name(f"{base}{k}-{n}"), rebuild=False,
                     checkpoint=False, obj=n)
            done.append(n)
        if not done:
            raise FeatureError("The cut doesn't touch any component")
        self.rebuild()
        return done

    # ================================================================ visualization, order
    def visualize(self, prop: str = "mass", apply=True) -> list[dict]:
        """Colour components by a property (blue low → red high, or one colour per material). Saved as the
        'Visualization' display state; activate another state to go back."""
        if prop not in VIS_PROPS:
            raise FeatureError(f"prop: one of {', '.join(VIS_PROPS)}")
        rows = []
        for o in self.objects:
            if self.result.bodies.get(o.name) is None:
                continue
            if prop == "quantity":
                key = o.instance_of or o.part_no or o.name
                v = sum(1 for x in self.objects if (x.instance_of or x.part_no or x.name) == key)
            else:
                v = self._comp_value(o, prop)
            rows.append({"object": o.name, "value": v})
        if not rows:
            return []
        if prop == "material":
            mats = sorted({r["value"] for r in rows})
            pal = ["#4e79a7", "#f28e2b", "#e15759", "#76b7b2", "#59a14f", "#edc948", "#b07aa1", "#ff9da7",
                   "#9c755f", "#bab0ac"]
            for r in rows:
                r["color"] = pal[mats.index(r["value"]) % len(pal)]
        else:
            vals = [float(r["value"] or 0) for r in rows]
            lo, hi = min(vals), max(vals)
            for r, v in zip(rows, vals):
                t = 0.0 if hi - lo < 1e-12 else (v - lo) / (hi - lo)
                r["color"] = _ramp(t)
        if apply:
            st = self.display_states()
            if not st:
                st["Default"] = self._capture_display()
            cur = self.ext.get("active_display_state")
            if cur in st and cur != "Visualization":
                st[cur] = self._capture_display()
            st["Visualization"] = {r["object"]: {"visible": self.obj(r["object"]).visible, "color": r["color"],
                                                 "transparency": 0.0} for r in rows}
            self._apply_display(st["Visualization"])
            self.ext["active_display_state"] = "Visualization"
            self._emit()
        return sorted(rows, key=lambda r: (str(r["value"]) if prop == "material" else -(r["value"] or 0)))

    def reorder_objects(self, names: list[str], index: int, checkpoint=True):
        """Move components to a position in the tree (BOM item order follows)."""
        if checkpoint:
            self.checkpoint()
        moving = [self.obj(n) for n in names]
        rest = [o for o in self.objects if o.name not in names]
        index = max(0, min(int(index), len(rest)))
        self.objects = rest[:index] + moving + rest[index:]
        self._names_changed()
        self.dirty = True
        self._emit()


def _c():
    from build123d import Align
    return Align.CENTER


def _mx():
    from build123d import Align
    return Align.MIN


def _ramp(t: float) -> str:
    """Blue → cyan → green → yellow → red."""
    stops = [(0.0, (49, 99, 206)), (0.25, (54, 184, 214)), (0.5, (94, 194, 98)), (0.75, (240, 200, 60)),
             (1.0, (220, 60, 50))]
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            f = (t - t0) / (t1 - t0) if t1 > t0 else 0
            return "#%02x%02x%02x" % tuple(int(a + (b - a) * f) for a, b in zip(c0, c1))
    return "#dc3c32"
