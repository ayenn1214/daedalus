"""Daedalus 3.1 tools: weldments, assemblies, configurations, display, UI-side model data."""
from __future__ import annotations

import json

S = {"type": "string"}
N = {"type": "number"}
B = {"type": "boolean"}
A = {"type": "array"}
O = {"type": "object"}

TOOLS31 = [
    {"name": "weldment",
     "description": ("Weldment cut list and setup. action cut_list (sort section|length|qty|sub_weldment|none, "
                     "collect true = identical bodies counted together, include_excluded) | set_item (key from "
                     "cut_list, props {description, part_number, material, exclude, bom_qty, …}) | propagate "
                     "(prop, value, keys [] = all) | welds (weld beads) | configurations (adds 'As Welded' and "
                     "'As Machined') | profiles (custom profile library) | save_profile (name, sketch — a 2D "
                     "sketch's closed profile — or outer [[x,y]…] + holes, kg_per_m) | export_csv (path)."),
     "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["cut_list", "set_item", "propagate", "welds", "configurations",
                                               "profiles", "save_profile", "export_csv"]},
         "sort": S, "collect": B, "include_excluded": B, "key": S, "props": O, "prop": S, "value": {},
         "keys": A, "name": S, "sketch": S, "outer": A, "holes": A, "kg_per_m": N, "path": S},
         "required": ["action"]}},
]


def _names():
    return {t["name"] for t in TOOLS31}


def J(o):
    return json.dumps(o, default=lambda x: float(x) if hasattr(x, "__float__") else str(x))


def run31(doc, name, args):
    d = doc
    if name == "weldment":
        from ..core import weldments as W
        a = args["action"]
        if a == "cut_list":
            rows = W.cut_list_items(d, collect_identical=args.get("collect", True), sort=args.get("sort", "section"),
                                    include_excluded=args.get("include_excluded", False))
            return J({"items": [{k: v for k, v in r.items() if k != "mids"} for r in rows]})
        if a == "set_item":
            return J({"ok": True, "props": W.set_item_props(d, args["key"], **(args.get("props") or {}))})
        if a == "propagate":
            n = W.propagate_prop(d, args["prop"], args.get("value"), args.get("keys") or None)
            return J({"ok": True, "items": n})
        if a == "welds":
            return J({"welds": W.weld_table(d)})
        if a == "configurations":
            return J({"ok": True, "configurations": W.weldment_configurations(d)})
        if a == "profiles":
            return J({"folder": str(W.profile_dir()), "profiles": W.list_profiles()})
        if a == "save_profile":
            if args.get("sketch"):
                outer, holes = W.profile_from_sketch(d, args["sketch"])
            else:
                outer, holes = args["outer"], args.get("holes") or []
            p = W.save_profile(args["name"], outer, holes, args.get("kg_per_m"))
            return J({"ok": True, "path": str(p)})
        if a == "export_csv":
            return J({"ok": True, "path": W.cut_list_csv(d, args["path"])})
    return None


NAMES = _names()
