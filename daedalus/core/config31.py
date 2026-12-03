"""Configurations and fundamentals (3.1): derived configurations, BOM options per configuration, part numbers,
colour / display state per configuration, Configuration Publisher, sort order, rebuild-all and purge, save as copy
with some configurations, Defeature and SpeedPak configurations, richer design tables; mass-property overrides
and inertia about any coordinate system, custom properties and the property form, sensors, document templates,
auto-naming and sub-types, file search / where-used and Pack and Go. Mixed into Document; data lives in
doc.ext (and in each configuration dict)."""
from __future__ import annotations

import copy
import json
import math
import os
import re
import shutil
from pathlib import Path

import numpy as np

from .features import FeatureError

DEFAULT = "Default"
BOM_PN = ("document", "configuration", "custom")
BOM_CHILDREN = ("show", "hide", "promote")
SENSOR_KINDS = ("mass", "volume", "area", "dimension", "interference", "clearance", "bbox")
DEFEATURE_TYPES = ("fillet", "chamfer", "hole", "thread", "draft", "text")


def _docs_dir() -> Path:
    return Path(os.path.expanduser("~")) / "Documents" / "Daedalus"


class Config31Mixin:
    # ================================================================ derived configurations
    def resolved_config(self, name: str | None = None) -> dict:
        """A configuration with its parents' overrides merged in (derived configurations)."""
        name = name or self.active_config
        c = self.config(name)
        chain, seen = [c], {name}
        while chain[-1].get("parent") and chain[-1]["parent"] not in seen:
            seen.add(chain[-1]["parent"])
            chain.append(self.config(chain[-1]["parent"]))
        if len(chain) == 1:
            return c
        out = {"name": c["name"], "description": c.get("description", "")}
        for key in ("params", "suppress", "variables", "objects", "props", "mates"):
            merged = {}
            for cc in reversed(chain):
                for k, v in (cc.get(key) or {}).items():
                    if key == "objects" and isinstance(v, dict):
                        merged[k] = {**merged.get(k, {}), **v}
                    else:
                        merged[k] = v
            out[key] = merged
        for key in ("material", "bom", "display_state", "mass_override"):
            out[key] = next((cc.get(key) for cc in chain if cc.get(key) is not None), None)
        return out

    def add_derived_configuration(self, parent: str, name: str, description: str = "", activate=True,
                                  checkpoint=True) -> dict:
        """A child configuration: inherits everything from parent; only its own overrides are stored."""
        self.config(parent)
        c = self.add_configuration(name, description, activate=False, checkpoint=checkpoint)
        c["parent"] = parent
        if activate:
            self.activate_configuration(name)
        return c

    def derived_tree(self) -> dict:
        kids: dict = {}
        for c in self.configurations:
            kids.setdefault(c.get("parent") or DEFAULT, []).append(c["name"])
        return kids

    # ================================================================ per-configuration display, BOM, numbers
    def set_config_options(self, name: str, part_number: str | None = None, pn_source: str | None = None,
                           bom_children: str | None = None, display_state: str | None = None,
                           colors: dict | None = None, mass_override: dict | None = None, checkpoint=True):
        """BOM part number (pn_source document | configuration | custom + part_number), how this configuration
        lists as a subassembly (bom_children show | hide | promote), a display state to switch to, component
        colours {obj: '#rrggbb'}, and a mass override {mass_kg, center_of_mass}."""
        if name == DEFAULT:
            c = self.ext.setdefault("default_config_options", {"name": DEFAULT})
        else:
            c = self.config(name)
        if checkpoint:
            self.checkpoint()
        bom = c.setdefault("bom", {})
        if pn_source is not None:
            if pn_source not in BOM_PN:
                raise FeatureError(f"pn_source: {' | '.join(BOM_PN)}")
            bom["pn_source"] = pn_source
        if part_number is not None:
            bom["part_number"] = part_number
            bom.setdefault("pn_source", "custom")
        if bom_children is not None:
            if bom_children not in BOM_CHILDREN:
                raise FeatureError(f"bom_children: {' | '.join(BOM_CHILDREN)}")
            bom["children"] = bom_children
        if display_state is not None:
            if display_state and display_state not in self.display_states():
                raise FeatureError(f"No display state '{display_state}'")
            c["display_state"] = display_state or None
        if colors:
            for obj, col in colors.items():
                self.obj(obj)
                c.setdefault("objects", {}).setdefault(obj, {})["color"] = col
        if mass_override is not None:
            c["mass_override"] = mass_override or None
        if name == self.active_config:
            self._apply_config_display(name)
        self.dirty = True
        return c

    def config_part_number(self, name: str | None = None) -> str:
        name = name or self.active_config
        c = self.ext.get("default_config_options", {}) if name == DEFAULT else self.resolved_config(name)
        bom = c.get("bom") or {}
        src = bom.get("pn_source", "document")
        if src == "custom" and bom.get("part_number"):
            return bom["part_number"]
        if src == "configuration":
            return name
        base = self.ext.get("props", {}).get("PartNumber") or (Path(self.path).stem if getattr(self, "path", None)
                                                                else "")
        return base or name

    def _apply_config_display(self, name: str):
        c = self.resolved_config(name) if name != DEFAULT else self.ext.get("default_config_options", {})
        if c.get("display_state") and c["display_state"] in self.display_states():
            self.activate_display_state(c["display_state"])
        base = self.ext.setdefault("_base_colors", {o.name: o.color for o in self.objects})
        for o in self.objects:
            col = (c.get("objects") or {}).get(o.name, {}).get("color")
            if col:
                base.setdefault(o.name, o.color)
                o.color = col
            elif o.name in base and name == DEFAULT:
                o.color = base[o.name]

    def activate_configuration(self, name: str, checkpoint=False):
        super().activate_configuration(name, checkpoint=checkpoint)
        self._apply_config_display(name)

    # ================================================================ BOM types
    def bom_structured(self, bom_type: str = "parts") -> list[dict]:
        """BOM as parts only (flat), top level (each subassembly one row) or indented (subassembly rows and their
        parts under them, level 1, 2 …). A subassembly's bom_children hide | promote changes how it lists."""
        rows = self.bom()
        if bom_type == "parts" or not getattr(self, "subassemblies", None):
            return [dict(r, level=1) for r in rows]
        by_obj = {}
        for r in rows:
            for o in r.get("objects", []):
                by_obj[o] = r
        subs = {s["name"]: s for s in self.subassemblies}

        def top_sub(obj):
            g = self.obj(obj).group
            last = None
            while g:
                last = g
                g = subs.get(g, {}).get("parent")
            return last

        out, done = [], set()
        item = 0
        for r in rows:
            o = r["objects"][0]
            sub = top_sub(o)
            if sub is None:
                item += 1
                out.append(dict(r, item=item, level=1))
                continue
            if sub in done:
                continue
            done.add(sub)
            mode = subs[sub].get("bom_children", "show")
            members = self.subassembly_members(sub)
            mrows = []
            seen = set()
            for m in members:
                rr = by_obj.get(m)
                if rr is not None and id(rr) not in seen:
                    seen.add(id(rr))
                    mrows.append(rr)
            if mode == "promote":
                for rr in mrows:
                    item += 1
                    out.append(dict(rr, item=item, level=1))
                continue
            item += 1
            out.append({"item": item, "part": subs[sub].get("part_number") or sub, "description": "Subassembly",
                        "qty": 1, "objects": members, "level": 1, "subassembly": True,
                        "mass_kg": round(sum(rr.get("mass_kg", 0) or 0 for rr in mrows), 4)})
            if bom_type == "indented" and mode == "show":
                for k, rr in enumerate(mrows, 1):
                    out.append(dict(rr, item=f"{item}.{k}", level=2))
        return out

    def set_subassembly_bom(self, name: str, children: str = "show", part_number: str | None = None):
        if children not in BOM_CHILDREN:
            raise FeatureError(f"children: {' | '.join(BOM_CHILDREN)}")
        s = self.subassembly(name)
        s["bom_children"] = children
        if part_number is not None:
            s["part_number"] = part_number

    # ================================================================ design table extras
    def config_table(self):
        """Adds $PARENT, $PARTNUMBER, $DISPLAYSTATE, $COLOR@<component>, $STATE@<component> (component
        suppression) and $PRP@<property> columns to the design table."""
        cols, rows = super().config_table()
        extra = []
        for c in self.configurations:
            if c.get("parent"):
                extra.append("$PARENT")
            if (c.get("bom") or {}).get("part_number"):
                extra.append("$PARTNUMBER")
            if c.get("display_state"):
                extra.append("$DISPLAYSTATE")
            for o, st in (c.get("objects") or {}).items():
                if "color" in st:
                    extra.append(f"$COLOR@{o}")
                if "suppressed" in st:
                    extra.append(f"$STATE@{o}")
            for k in (c.get("props") or {}):
                extra.append(f"$PRP@{k}")
        for k in extra:
            if k not in cols:
                cols.append(k)
        for r in rows:
            n = r["Configuration"]
            c = self.config(n) if n != DEFAULT else {}
            for k in cols:
                if k == "$PARENT":
                    r[k] = c.get("parent", "")
                elif k == "$PARTNUMBER":
                    r[k] = (c.get("bom") or {}).get("part_number", "")
                elif k == "$DISPLAYSTATE":
                    r[k] = c.get("display_state") or ""
                elif k.startswith("$COLOR@"):
                    o = k[7:]
                    r[k] = (c.get("objects") or {}).get(o, {}).get("color") or (self.obj(o).color if self.has_obj(o)
                                                                                else "")
                elif k.startswith("$STATE@") and self.has_obj(k[7:]) and k[7:] not in self._fnames():
                    r[k] = "S" if (c.get("objects") or {}).get(k[7:], {}).get("suppressed") else "U"
                elif k.startswith("$PRP@"):
                    r[k] = (c.get("props") or {}).get(k[5:], self.ext.get("props", {}).get(k[5:], ""))
        return cols, rows

    def import_config_table(self, rows, checkpoint=True):
        """Also takes 'Family' for the configuration column, $DESCRIPTION, $PARENT, $PARTNUMBER, $DISPLAYSTATE,
        $COLOR@<component> (#rrggbb or an RGB integer), $STATE@<component>, $PRP@<property>; $COMMENT and
        $USER_NOTES columns are ignored; blank rows / columns are skipped. Bad cells are reported, not fatal."""
        base_rows, extra, problems = [], [], []
        for row in rows:
            row = {str(k).strip(): v for k, v in row.items() if k not in (None, "") and str(k).strip()}
            if "Family" in row and "Configuration" not in row:
                row["Configuration"] = row.pop("Family")
            if "$DESCRIPTION" in row:
                row["Description"] = row.pop("$DESCRIPTION")
            name = str(row.get("Configuration") or "").strip()
            if not name:
                continue
            b, x = {}, {}
            for k, v in row.items():
                if k.upper() in ("$COMMENT", "$USER_NOTES") or k.startswith("$COMMENT"):
                    continue
                if k in ("$PARENT", "$PARTNUMBER", "$DISPLAYSTATE") or k.startswith(("$COLOR@", "$PRP@")) or (
                        k.startswith("$STATE@") and self.has_obj(k[7:]) and k[7:] not in self._fnames()):
                    x[k] = v
                elif k in ("Configuration", "Description") or k.startswith(("$VAR:", "$STATE@", "$MATERIAL")) or \
                        "." in k:
                    b[k] = v
                else:
                    problems.append(f"{name}: unknown column '{k}'")
            base_rows.append(b)
            extra.append((name, x))
        touched = super().import_config_table(base_rows, checkpoint=checkpoint)
        for name, x in extra:
            if name == DEFAULT or name not in self.config_names():
                continue
            c = self.config(name)
            for k, v in x.items():
                if v in (None, ""):
                    continue
                try:
                    if k == "$PARENT":
                        self.config(str(v))
                        c["parent"] = str(v)
                    elif k == "$PARTNUMBER":
                        c.setdefault("bom", {}).update(part_number=str(v), pn_source="custom")
                    elif k == "$DISPLAYSTATE":
                        c["display_state"] = str(v)
                    elif k.startswith("$COLOR@"):
                        col = str(v)
                        if col.isdigit():                       # SolidWorks RGB integer: R + G·256 + B·65536
                            n = int(col)
                            col = "#%02x%02x%02x" % (n & 255, (n >> 8) & 255, (n >> 16) & 255)
                        c.setdefault("objects", {}).setdefault(k[7:], {})["color"] = col
                    elif k.startswith("$STATE@"):
                        c.setdefault("objects", {}).setdefault(k[7:], {})["suppressed"] = \
                            str(v).strip().upper().startswith("S")
                    elif k.startswith("$PRP@"):
                        c.setdefault("props", {})[k[5:]] = str(v)
                except FeatureError as e:
                    problems.append(f"{name}: {k}: {e}")
        self.ext["design_table_problems"] = problems
        if extra:
            self.rebuild()
        return touched

    # ================================================================ Configuration Publisher
    def publisher(self) -> list[dict]:
        return self.ext.setdefault("publisher", [])

    def set_publisher(self, fields: list[dict], checkpoint=True):
        """Fields [{label, target ('Feature.param', '$VAR:name', '$STATE@Feature', '$MATERIAL'), kind number |
        list | checkbox, min, max, step, choices [..]}] — the form shown when someone configures this part."""
        for f in fields:
            if not f.get("target") or f.get("kind", "number") not in ("number", "list", "checkbox"):
                raise FeatureError("Each field needs a target and kind number | list | checkbox")
            if f.get("kind") == "list" and not f.get("choices"):
                raise FeatureError(f"{f.get('label') or f['target']}: a list needs choices")
        if checkpoint:
            self.checkpoint()
        self.ext["publisher"] = [dict(f) for f in fields]

    def publish_configure(self, values: dict, name: str | None = None, activate=True) -> str:
        """Pick the configuration matching the form values (by label or target), or make one."""
        fields = self.publisher()
        if not fields:
            raise FeatureError("This part has no Configuration Publisher form")
        row = {}
        for f in fields:
            key = f.get("label") or f["target"]
            if key not in values and f["target"] not in values:
                continue
            v = values.get(key, values.get(f["target"]))
            if f.get("kind", "number") == "number":
                v = float(v)
                if f.get("min") is not None and v < float(f["min"]) or f.get("max") is not None and v > float(f["max"]):
                    raise FeatureError(f"{key} must be between {f.get('min')} and {f.get('max')}")
            elif f.get("kind") == "list" and str(v) not in [str(c) for c in f["choices"]]:
                raise FeatureError(f"{key}: one of {f['choices']}")
            elif f.get("kind") == "checkbox":
                v = "U" if v in (True, "true", "1", 1, "U") else "S"
            row[f["target"]] = v
        cols, rows = self.config_table()
        for r in rows:
            if all(str(r.get(k)) == str(v) or _num_eq(r.get(k), v) for k, v in row.items()):
                if activate:
                    self.activate_configuration(r["Configuration"])
                return r["Configuration"]
        name = name or "-".join(_short(v) for v in row.values())[:40] or "Published"
        name = re.sub(r"[^\w\- ]", "_", name)
        while name in self.config_names():
            name += "_"
        self.import_config_table([{"Configuration": name, "Description": "Configuration Publisher", **row}],
                                 checkpoint=False)
        if activate:
            self.activate_configuration(name)
        return name

    # ================================================================ order, previews, rebuild, purge
    def config_order(self) -> list[str]:
        order = self.ext.get("config_order")
        names = self.config_names()
        if not order:
            return names
        return [n for n in order if n in names] + [n for n in names if n not in order]

    def set_config_order(self, order: list[str] | str):
        """A list of names, or 'alpha' / 'numeric' / 'history'."""
        names = self.config_names()
        if order == "alpha":
            order = sorted(names, key=str.lower)
        elif order == "numeric":
            order = sorted(names, key=lambda n: [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", n)])
        elif order == "history":
            order = names
        self.ext["config_order"] = list(order)

    def rebuild_all_configurations(self, previews: str | None = None, size: int = 256) -> list[dict]:
        """Rebuild every configuration (errors, mass, volume) — and with previews a folder, save a PNG of each."""
        cur = self.active_config
        out = []
        try:
            for n in self.config_order():
                self.activate_configuration(n)
                mp = self.mass_properties() if self.result.body is not None else {}
                row = {"configuration": n, "errors": {k: v for k, v in self.result.errors.items() if v},
                       "mass_kg": mp.get("mass_kg"), "volume_mm3": mp.get("volume_mm3")}
                if previews:
                    try:
                        Path(previews).mkdir(parents=True, exist_ok=True)
                        safe = re.sub(r"[^\w\-]", "_", n)
                        p = Path(previews) / f"{safe}.png"
                        self.export_preview(p, size)
                        row["preview"] = str(p)
                    except Exception as e:  # noqa: BLE001
                        row["preview_error"] = str(e)
                out.append(row)
        finally:
            self.activate_configuration(cur)
        self.ext["config_cache"] = {r["configuration"]: {k: v for k, v in r.items() if k != "configuration"}
                                    for r in out}
        return out

    def export_preview(self, path, size: int = 256):
        """A small shaded picture of the model (isometric, off-screen)."""
        from ..io.formats import shape_to_text  # noqa: F401  (ensures OCP is loaded)
        b = self.result.body
        if b is None:
            raise FeatureError("Nothing to preview")
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection
        verts, tris = b.tessellate(max(b.bounding_box().diagonal / 200, 0.05))
        V = np.array([[v.X, v.Y, v.Z] for v in verts])
        T = np.array(tris)
        fig = plt.figure(figsize=(size / 100, size / 100), dpi=100)
        ax = fig.add_subplot(111, projection="3d")
        polys = V[T]
        n = np.cross(polys[:, 1] - polys[:, 0], polys[:, 2] - polys[:, 0])
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        shade = 0.35 + 0.65 * np.clip(n @ np.array([0.4, -0.5, 0.75]), 0, 1)
        pc = Poly3DCollection(polys, facecolors=np.c_[shade * 0.55, shade * 0.62, shade * 0.72], linewidths=0)
        ax.add_collection3d(pc)
        lo, hi = V.min(0), V.max(0)
        c, r = (lo + hi) / 2, (hi - lo).max() / 2
        ax.set_xlim(c[0] - r, c[0] + r)
        ax.set_ylim(c[1] - r, c[1] + r)
        ax.set_zlim(c[2] - r, c[2] + r)
        ax.view_init(25, -55)
        ax.set_axis_off()
        fig.savefig(path, transparent=True)
        plt.close(fig)
        return str(path)

    def purge_configuration_data(self) -> dict:
        """Drop cached configuration data (previews, rebuild results, mesh caches) — smaller files."""
        n = len(self.ext.pop("config_cache", {}) or {})
        self.__dict__.pop("_mirror_cache", None)
        try:
            from ..ui import tessellate as T  # noqa: F401
            if hasattr(T, "clear_cache"):
                T.clear_cache()
        except Exception:  # noqa: BLE001
            pass
        return {"purged_configurations": n}

    def save_copy(self, path, configurations: list[str] | None = None) -> str:
        """Save a copy with only some configurations (the active one must be among them, or Default)."""
        d = self.to_dict()
        if configurations is not None:
            keep = set(configurations)
            d["configurations"] = [c for c in d.get("configurations", []) if c["name"] in keep]
            if d.get("active_config") not in keep:
                d["active_config"] = DEFAULT
            for c in d["configurations"]:
                if c.get("parent") and c["parent"] not in keep:
                    merged = self.resolved_config(c["name"])
                    c.update({k: copy.deepcopy(merged.get(k)) for k in ("params", "suppress", "variables",
                                                                       "objects", "props")})
                    c.pop("parent")
        Path(path).write_text(json.dumps(d), encoding="utf-8")
        return str(path)

    # ================================================================ simplified configurations
    def defeature(self, name: str = "Defeatured", remove=("fillet", "chamfer", "thread"), hole_below: float = 0.0,
                  checkpoint=True) -> list[str]:
        """A configuration with detail suppressed: fillets, chamfers, cosmetic threads, drafts, holes smaller
        than hole_below mm."""
        bad = [r for r in remove if r not in DEFEATURE_TYPES]
        if bad:
            raise FeatureError(f"remove: any of {', '.join(DEFEATURE_TYPES)}")
        off = []
        for f in self.features:
            t = f.TYPE
            if t in remove or (t == "hole" and ("hole" in remove or hole_below and
                                                float(f.params.get("diameter") or 0) < hole_below)):
                off.append(f.name)
        if name not in self.config_names():
            self.add_configuration(name, "Defeatured (simplified)", activate=False, checkpoint=checkpoint)
        self.set_configuration(name, suppress={n: True for n in off}, checkpoint=False)
        return off

    def speedpak(self, name: str = "SpeedPak", keep_above_mm: float = 0.0, checkpoint=True) -> list[str]:
        """A configuration of a big assembly showing only its outside: components that reach the assembly's
        bounding box (or are larger than keep_above_mm) stay, the inside ones are suppressed."""
        pb = self.placed_bodies()
        if len(pb) < 2:
            raise FeatureError("SpeedPak is for assemblies")
        boxes = {n: b.bounding_box() for n, b in pb.items()}
        lo = np.min([[bb.min.X, bb.min.Y, bb.min.Z] for bb in boxes.values()], axis=0)
        hi = np.max([[bb.max.X, bb.max.Y, bb.max.Z] for bb in boxes.values()], axis=0)
        tol = float(np.linalg.norm(hi - lo)) * 0.02
        inside = []
        for n, bb in boxes.items():
            a = np.array([bb.min.X, bb.min.Y, bb.min.Z])
            b = np.array([bb.max.X, bb.max.Y, bb.max.Z])
            touches = bool(np.any(a - lo < tol) or np.any(hi - b < tol))
            big = keep_above_mm and float(np.max(b - a)) > keep_above_mm
            if not touches and not big:
                inside.append(n)
        if name not in self.config_names():
            self.add_configuration(name, "SpeedPak (outside only)", activate=False, checkpoint=checkpoint)
        self.set_configuration(name, objects={n: {"suppressed": True} for n in inside}, checkpoint=False)
        return inside

    # ================================================================ mass properties
    def mass_properties_ex(self, coordinate: dict | None = None, override: dict | None = None) -> dict:
        """Mass properties with the inertia tensor (kg·mm²) at the centre of mass and about a coordinate
        system {origin [x,y,z], x [..], y [..]} (default the model origin), principal moments and axes, and
        the configuration's (or the given) mass override {mass_kg, center_of_mass}."""
        mp = self.mass_properties()
        if not mp:
            return {}
        pb = self.placed_bodies() or {"_": self.result.body}
        I_o = np.zeros((3, 3))
        m_tot, mc = 0.0, np.zeros(3)
        from OCP.BRepGProp import BRepGProp
        from OCP.GProp import GProp_GProps
        for n, b in pb.items():
            rho = self.material_of(n if n != "_" else None).density / 1e6      # kg / mm³ (density g/cm³)
            g = GProp_GProps()
            BRepGProp.VolumeProperties_s(b.wrapped, g)
            m = g.Mass() * rho
            c = g.CentreOfMass()
            Mi = g.MatrixOfInertia()                                         # about the CoM, unit density
            Ic = np.array([[Mi.Value(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)]) * rho
            cc = np.array([c.X(), c.Y(), c.Z()])
            I_o += Ic + m * (np.dot(cc, cc) * np.eye(3) - np.outer(cc, cc))   # parallel axis to the origin
            m_tot += m
            mc += m * cc
        com = mc / m_tot if m_tot else np.zeros(3)
        Icom = I_o - m_tot * (np.dot(com, com) * np.eye(3) - np.outer(com, com))
        ov = override if override is not None else (self.resolved_config().get("mass_override")
                                                    if self.active_config != DEFAULT else
                                                    self.ext.get("default_config_options", {}).get("mass_override"))
        if ov:
            if ov.get("mass_kg"):
                k = float(ov["mass_kg"]) / m_tot if m_tot else 1.0
                Icom, m_tot = Icom * k, float(ov["mass_kg"])
            if ov.get("center_of_mass"):
                com = np.asarray(ov["center_of_mass"], float)
        org = np.asarray((coordinate or {}).get("origin", [0, 0, 0]), float)
        ex = np.asarray((coordinate or {}).get("x", [1, 0, 0]), float)
        ey = np.asarray((coordinate or {}).get("y", [0, 1, 0]), float)
        ex /= np.linalg.norm(ex)
        ey = ey - ex * float(ey @ ex)
        ey /= np.linalg.norm(ey)
        R = np.array([ex, ey, np.cross(ex, ey)])
        d = com - org
        I_cs = R @ (Icom + m_tot * (np.dot(d, d) * np.eye(3) - np.outer(d, d))) @ R.T
        w, v = np.linalg.eigh(Icom)
        r = lambda M: [[round(float(x), 4) for x in row] for row in M]  # noqa: E731
        mp.update({"mass_kg": round(m_tot, 5), "center_of_mass": [round(float(x), 4) for x in com],
                   "inertia_at_com_kg_mm2": r(Icom), "inertia_at_cs_kg_mm2": r(I_cs),
                   "principal_moments_kg_mm2": [round(float(x), 4) for x in w],
                   "principal_axes": r(v.T), "overridden": bool(ov),
                   "radius_of_gyration_mm": [round(math.sqrt(max(float(x), 0) / m_tot), 4) if m_tot else 0 for x in w]})
        return mp

    # ================================================================ custom properties
    def properties(self) -> dict:
        """Document custom properties, then the active configuration's own (config-specific win)."""
        out = dict(self.ext.get("props", {}))
        if self.active_config != DEFAULT:
            out.update(self.resolved_config().get("props") or {})
        out.setdefault("PartNumber", self.config_part_number())
        return out

    def set_properties(self, props: dict, configuration: str | None = None, checkpoint=True):
        """Custom properties (value None removes); configuration: store them on that configuration only."""
        if checkpoint:
            self.checkpoint()
        if configuration and configuration != DEFAULT:
            self.set_configuration(configuration, props=props, checkpoint=False)
            return self.config(configuration).get("props")
        d = self.ext.setdefault("props", {})
        for k, v in props.items():
            if v is None:
                d.pop(k, None)
            else:
                d[k] = v
        self.dirty = True
        self._emit()
        return d

    def property_form(self) -> list[dict]:
        return self.ext.get("property_form") or [
            {"name": "Description", "kind": "text"}, {"name": "PartNumber", "kind": "text"},
            {"name": "Revision", "kind": "list", "choices": list("ABCDEFGH")},
            {"name": "DrawnBy", "kind": "text"}, {"name": "Finish", "kind": "list",
                                                  "choices": ["As machined", "Powder coat", "Anodize", "Zinc", "Paint"]},
            {"name": "Purchased", "kind": "checkbox"}]

    def set_property_form(self, fields: list[dict]):
        """The custom-property tab: [{name, kind text | number | list | checkbox | date, choices, default}]."""
        for f in fields:
            if not f.get("name") or f.get("kind", "text") not in ("text", "number", "list", "checkbox", "date"):
                raise FeatureError("Fields need a name and kind text | number | list | checkbox | date")
        self.ext["property_form"] = [dict(f) for f in fields]

    # ================================================================ sensors
    def sensors(self) -> list[dict]:
        return self.ext.setdefault("sensors", [])

    def add_sensor(self, name: str, kind: str, op: str = ">", limit: float = 0.0, target: str | None = None,
                   b: str | None = None, checkpoint=True) -> dict:
        """Alert when a value crosses a limit. kind mass (kg) | volume (mm³) | area | bbox (largest side, mm) |
        dimension (target 'Feature.param') | interference (any, or target vs b) | clearance (target vs b, mm)."""
        if kind not in SENSOR_KINDS:
            raise FeatureError(f"kind: {' | '.join(SENSOR_KINDS)}")
        if op not in ("<", ">", "<=", ">=", "=", "!="):
            raise FeatureError("op: < > <= >= = !=")
        if kind == "dimension" and not target:
            raise FeatureError("A dimension sensor needs target 'Feature.param'")
        if kind == "clearance" and not (target and b):
            raise FeatureError("A clearance sensor needs target and b (two components)")
        if checkpoint:
            self.checkpoint()
        s = {"name": name, "kind": kind, "op": op, "limit": float(limit), "target": target, "b": b}
        lst = self.sensors()
        lst[:] = [x for x in lst if x["name"] != name] + [s]
        return s

    def check_sensors(self) -> list[dict]:
        out = []
        for s in self.sensors():
            try:
                v = self._sensor_value(s)
                alert = _cmp(v, s["op"], s["limit"])
                out.append({**s, "value": v, "alert": alert})
            except Exception as e:  # noqa: BLE001
                out.append({**s, "value": None, "alert": True, "error": str(e)})
        self.ext["sensor_alerts"] = [r["name"] for r in out if r["alert"]]
        return out

    def _sensor_value(self, s):
        k = s["kind"]
        if k in ("mass", "volume", "area", "bbox"):
            mp = self.mass_properties()
            return {"mass": mp.get("mass_kg"), "volume": mp.get("volume_mm3"), "area": mp.get("area_mm2"),
                    "bbox": max(mp.get("bbox_mm") or [0])}[k]
        if k == "dimension":
            from .doc_v28 import _get_value, _split_target
            fn, pk = _split_target(s["target"])
            return float(_get_value(self.get(fn), pk))
        if k == "interference":
            hits = self.interference()
            if s.get("target"):
                hits = [h for h in hits if {h[0], h[1]} == {s["target"], s.get("b")} or
                        (not s.get("b") and s["target"] in h[:2])]
            return round(sum(h[2] for h in hits), 4)
        if k == "clearance":
            return self.clearance(s["target"], s["b"])
        raise FeatureError(k)

    # ================================================================ templates, naming, sub-types
    @staticmethod
    def template_dir() -> Path:
        return Path(os.environ.get("DAEDALUS_TEMPLATES") or _docs_dir() / "templates")

    def save_template(self, name: str) -> str:
        """Save this document's settings (units, material, layers, properties, property form, drawing
        options, sheet formats, export options, sensors) as a template — not its geometry."""
        d = self.to_dict()
        keep = {k: d[k] for k in ("material", "custom_materials", "layers", "export_options") if k in d}
        keep["ext"] = {k: v for k, v in (d.get("ext") or {}).items()
                       if k in ("props", "property_form", "sensors", "naming", "publisher")}
        for k in ("units", "unit_system", "decimals"):
            if k in d:
                keep[k] = d[k]
        keep["drawings"] = [{**dr, "sheets": [{**sh, "views": [], "items": []} for sh in dr.get("sheets", [])]}
                            for dr in d.get("drawings", [])][:1]
        p = self.template_dir() / f"{name}.daedalus-template"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"format": "daedalus-template", "version": 1, "doc": keep}), encoding="utf-8")
        return str(p)

    @classmethod
    def list_templates(cls) -> list[str]:
        d = cls.template_dir()
        return sorted(p.stem for p in d.glob("*.daedalus-template")) if d.exists() else []

    @classmethod
    def from_template(cls, name: str):
        p = cls.template_dir() / f"{name}.daedalus-template"
        if not p.exists():
            raise FeatureError(f"No template '{name}'")
        data = json.loads(p.read_text(encoding="utf-8"))["doc"]
        doc = cls()
        base = doc.to_dict()
        base.update({k: v for k, v in data.items() if k != "drawings"})
        base["features"] = []
        doc._load_dict(base)
        if data.get("drawings"):
            try:
                from ..drawing.model import Drawing
                doc.drawings = [Drawing.from_dict(data["drawings"][0])]
            except Exception:  # noqa: BLE001
                pass
        doc.rebuild()
        doc.dirty = False
        return doc

    def set_naming(self, pattern: str = "{prefix}-{n:04d}", prefix: str = "P", start: int = 1, folder: str = ""):
        """Auto-naming for new files: pattern with {prefix}, {n}, {date}, {config}, {subtype}."""
        self.ext["naming"] = {"pattern": pattern, "prefix": prefix, "next": int(start), "folder": folder}

    def next_file_name(self, consume=True) -> str:
        import datetime as _dt
        nm = self.ext.get("naming") or {"pattern": "{prefix}-{n:04d}", "prefix": "P", "next": 1}
        n = int(nm.get("next", 1))
        folder = nm.get("folder") or ""
        while True:
            name = nm["pattern"].format(prefix=nm.get("prefix", "P"), n=n, date=_dt.date.today().strftime("%Y%m%d"),
                                        config=self.active_config, subtype=self.subtype())
            if not folder or not (Path(folder) / f"{name}.daedalus").exists():
                break
            n += 1
        if consume:
            nm["next"] = n + 1
            self.ext["naming"] = nm
        return name

    def subtype(self) -> str:
        """Part / Assembly / Weldment / Sheet metal / Surface / Imported — or a rule match (subtype_rules)."""
        types = {f.TYPE for f in self.features if not f.suppressed}
        for rule in self.ext.get("subtype_rules", []):
            need = set(rule.get("features") or [])
            if need and need <= types:
                return rule["name"]
            if rule.get("objects_min") and len(self.objects) >= int(rule["objects_min"]):
                return rule["name"]
        if len([o for o in self.objects if self.result.bodies.get(o.name) is not None]) > 1:
            return "Assembly"
        if types & {"frame", "weld_bead", "gusset", "hss"}:
            return "Weldment"
        if any(t.startswith("sheet") or t in ("flange", "sketched_bend", "form_tool") for t in types):
            return "Sheet metal"
        if types and types <= {"import"}:
            return "Imported"
        if any(t.startswith("surface") for t in types) and self.result.body is None:
            return "Surface"
        return "Part"

    def set_subtype_rules(self, rules: list[dict]):
        """[{name, features [types] | objects_min}] checked in order before the built-in sub-types."""
        self.ext["subtype_rules"] = [dict(r) for r in rules]

    # ================================================================ files: search, where used, pack and go
    @staticmethod
    def search_files(folder, query: str = "", **props) -> list[dict]:
        """Find .daedalus files under folder whose name, material, properties, configurations, objects or
        features contain query; props narrows by property (e.g. Material='6061', Author='AN')."""
        out = []
        q = (query or "").lower()
        for p in sorted(Path(folder).rglob("*.daedalus")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            info = _file_info(p, d)
            hay = json.dumps(info).lower()
            if q and q not in hay:
                continue
            if any(str(v).lower() not in str(info.get("props", {}).get(k, info.get(k.lower(), ""))).lower()
                   for k, v in props.items()):
                continue
            out.append(info)
        return out

    @staticmethod
    def where_used(folder, file) -> list[dict]:
        """Documents under folder that link file (inserted parts, replaced components)."""
        target = Path(file).resolve()
        out = []
        for p in sorted(Path(folder).rglob("*.daedalus")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            for f in d.get("features", []):
                link = (f.get("params") or {}).get("link")
                if link and Path(link).resolve() == target:
                    out.append({"file": str(p), "feature": f["name"], "object": f.get("obj")})
        return out

    def references(self) -> list[str]:
        return sorted({f.params["link"] for f in self.features if f.TYPE == "import" and f.params.get("link")})

    def pack_and_go(self, dest, prefix: str = "", suffix: str = "", zip_name: str | None = None,
                    include_drawings_pdf=False, flatten=True) -> dict:
        """Copy this document and every linked part (recursively) to dest, renamed with prefix / suffix, links
        rewritten to the copies; optionally drawings as PDF and everything zipped."""
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        if not getattr(self, "path", None):
            raise FeatureError("Save the document first")
        mapping: dict = {}

        def new_name(p: Path):
            return dest / f"{prefix}{p.stem}{suffix}{p.suffix}"

        def visit(p: Path):
            p = p.resolve()
            if p in mapping:
                return
            mapping[p] = new_name(p)
            if p.suffix == ".daedalus" and p.exists():
                try:
                    d = json.loads(p.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001
                    return
                for f in d.get("features", []):
                    link = (f.get("params") or {}).get("link")
                    if link and Path(link).exists():
                        visit(Path(link))
        visit(Path(self.path))
        copied = []
        for src, dst in mapping.items():
            if src.suffix == ".daedalus":
                d = json.loads(src.read_text(encoding="utf-8"))
                for f in d.get("features", []):
                    link = (f.get("params") or {}).get("link")
                    if link and Path(link).resolve() in mapping:
                        f["params"]["link"] = str(mapping[Path(link).resolve()])
                dst.write_text(json.dumps(d), encoding="utf-8")
            else:
                shutil.copy2(src, dst)
            copied.append(str(dst))
        if include_drawings_pdf and getattr(self, "drawings", None):
            from ..drawing.render import export_pdf
            for dr in self.drawings:
                p = dest / f"{prefix}{dr.name}{suffix}.pdf"
                export_pdf(self, dr, p)
                copied.append(str(p))
        out = {"files": copied}
        if zip_name:
            import zipfile
            zp = dest.parent / (zip_name if zip_name.endswith(".zip") else zip_name + ".zip")
            with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
                for c in copied:
                    z.write(c, Path(c).name)
            out["zip"] = str(zp)
        return out


def _file_info(p, d):
    ext = d.get("ext") or {}
    return {"file": str(p), "name": p.stem, "material": d.get("material"),
            "props": ext.get("props", {}), "configurations": [c["name"] for c in d.get("configurations", [])],
            "objects": [o["name"] for o in d.get("objects", [])],
            "features": len(d.get("features", [])),
            "description": ext.get("props", {}).get("Description", "")}


def _short(v):
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def _num_eq(a, b):
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return False


def _cmp(v, op, limit):
    if v is None:
        return True
    return {"<": v < limit, ">": v > limit, "<=": v <= limit, ">=": v >= limit, "=": abs(v - limit) < 1e-9,
            "!=": abs(v - limit) >= 1e-9}[op]
