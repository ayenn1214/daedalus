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
    {"name": "assembly_tools",
     "description": ("Assembly work. action move (object, delta [x,y,z], axis + angle°, pivot, collision stop|ignore, "
                     "others) | clearance (a, b) | clearance_check (objects, minimum mm) | hole_alignment (tolerance) "
                     "| diagnose_mates (MateXpert) | copy (objects, offset, with_mates) | replace (object, path) | "
                     "references (external) | lock_reference (feature, locked) | break_reference (feature) | "
                     "save_external (object, path) | reorder (objects, index) | envelope (object, on) | "
                     "envelope_select (object, mode inside|outside|crossing) | select (criteria [{prop, op, value}], "
                     "match all|any, save_as) | run_search (name) | simplify (on, below_mm, hide_hardware) | "
                     "smart_fasteners (objects, kind, nut, washer) | cut (shape hole|box, point, direction, diameter, "
                     "depth 0 = through, size [w,h], objects) | visualize (prop mass|volume|cost|material|quantity|"
                     "density|surface_area) | holes (object)."),
     "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["move", "clearance", "clearance_check", "hole_alignment",
                                               "diagnose_mates", "copy", "replace", "references", "lock_reference",
                                               "break_reference", "save_external", "reorder", "envelope",
                                               "envelope_select", "select", "run_search", "simplify",
                                               "smart_fasteners", "cut", "visualize", "holes"]},
         "object": S, "objects": A, "a": S, "b": S, "delta": A, "axis": A, "angle": N, "pivot": A,
         "collision": S, "others": A, "minimum": N, "tolerance": N, "offset": A, "with_mates": B, "path": S,
         "feature": S, "locked": B, "index": {"type": "integer"}, "on": B, "mode": S, "criteria": A, "match": S,
         "save_as": S, "name": S, "below_mm": N, "hide_hardware": B, "kind": S, "nut": B, "washer": B, "shape": S,
         "point": A, "direction": A, "diameter": N, "depth": N, "size": A, "prop": S}, "required": ["action"]}},
    {"name": "display_state",
     "description": ("Display states (hide / show, colour and transparency per component, separate from "
                     "configurations). action list | add (name) | set (name, objects {obj: {visible, color, "
                     "transparency 0-1}}) | activate (name) | delete (name) | table."),
     "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["list", "add", "set", "activate", "delete", "table"]}, "name": S,
         "objects": O}, "required": ["action"]}},
    {"name": "mate_controller",
     "description": ("Mate Controller and mate references. action positions | add_position (name, values {mate: "
                     "value} — default: distance / angle mates as they are now) | apply (name) | animate (names, "
                     "steps) | to_configurations | add_reference (object, name, ref — a face / axis spec, "
                     "mate_type auto|coincident|concentric|…) | auto_mate (object)."),
     "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["positions", "add_position", "apply", "animate", "to_configurations",
                                               "add_reference", "auto_mate"]},
         "name": S, "values": O, "names": A, "steps": {"type": "integer"}, "object": S, "ref": {},
         "mate_type": S}, "required": ["action"]}},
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
    if name == "assembly_tools":
        return _asm(d, args)
    if name == "display_state":
        a = args["action"]
        if a == "list":
            return J({"states": list(d.display_states()), "active": d.ext.get("active_display_state")})
        if a == "add":
            d.add_display_state(args["name"], checkpoint=False)
        elif a == "set":
            d.set_display_state(args["name"], args.get("objects") or {}, checkpoint=False)
        elif a == "activate":
            d.activate_display_state(args["name"])
        elif a == "delete":
            d.delete_display_state(args["name"], checkpoint=False)
        elif a == "table":
            return J({"rows": d.display_state_table()})
        return J({"ok": True, "active": d.ext.get("active_display_state")})
    if name == "mate_controller":
        a = args["action"]
        if a == "positions":
            return J({"positions": d.mate_positions()})
        if a == "add_position":
            return J({"ok": True, "position": d.add_mate_position(args["name"], args.get("values"), checkpoint=False)})
        if a == "apply":
            d.apply_mate_position(args["name"], checkpoint=False)
            return J({"ok": True, "poses": {o.name: o.pose for o in d.objects}})
        if a == "animate":
            fr = d.animate_positions(args["names"], int(args.get("steps", 20)))
            return J({"frames": len(fr), "last": fr[-1] if fr else {}})
        if a == "to_configurations":
            return J({"ok": True, "configurations": d.positions_to_configurations()})
        if a == "add_reference":
            return J({"ok": True, "reference": d.add_mate_reference(args["object"], args["name"], args["ref"],
                                                                      args.get("mate_type", "auto"), checkpoint=False)})
        if a == "auto_mate":
            return J({"ok": True, "mates": d.auto_mate(args["object"], checkpoint=False)})
    return None


def _asm(d, g):
    a = g["action"]
    if a == "move":
        return J(d.move_component(g["object"], g.get("delta") or (0, 0, 0), g.get("axis"), g.get("angle", 0.0),
                                  g.get("pivot"), g.get("collision", "stop"), others=g.get("others"),
                                  checkpoint=False))
    if a == "clearance":
        return J({"clearance": d.clearance(g["a"], g["b"])})
    if a == "clearance_check":
        return J({"pairs": d.clearance_check(g.get("objects"), float(g.get("minimum", 1.0)))})
    if a == "hole_alignment":
        return J({"issues": d.hole_alignment(float(g.get("tolerance", 0.5)))})
    if a == "diagnose_mates":
        return J(d.diagnose_mates())
    if a == "copy":
        return J({"ok": True, "objects": d.copy_components(g["objects"], g.get("offset") or (0, 0, 0),
                                                           g.get("with_mates", True), checkpoint=False)})
    if a == "replace":
        return J(d.replace_component(g["object"], g["path"], checkpoint=False))
    if a == "references":
        return J({"references": d.external_references()})
    if a == "lock_reference":
        d.lock_reference(g["feature"], g.get("locked", True))
        return J({"ok": True})
    if a == "break_reference":
        d.break_reference(g["feature"], checkpoint=False)
        return J({"ok": True})
    if a == "save_external":
        return J({"ok": True, "object": d.save_component_external(g["object"], g["path"], checkpoint=False)})
    if a == "reorder":
        d.reorder_objects(g["objects"], int(g.get("index", 0)), checkpoint=False)
        return J({"ok": True, "order": [o.name for o in d.objects]})
    if a == "envelope":
        d.set_envelope(g["object"], g.get("on", True), checkpoint=False)
        return J({"ok": True})
    if a == "envelope_select":
        return J({"objects": d.envelope_select(g["object"], g.get("mode", "inside"))})
    if a == "select":
        return J({"objects": d.select_components(g.get("criteria") or [], g.get("match", "all"), g.get("save_as"))})
    if a == "run_search":
        return J({"objects": d.run_search(g["name"])})
    if a == "simplify":
        return J({"hidden": d.simplify_large_assembly(g.get("on", True), float(g.get("below_mm", 25.0)),
                                                      g.get("hide_hardware", True))})
    if a == "smart_fasteners":
        return J({"fasteners": d.smart_fasteners(g.get("objects"), g.get("kind", "socket head cap screw"),
                                                 g.get("nut", True), g.get("washer", False), checkpoint=False)})
    if a == "cut":
        return J({"ok": True, "objects": d.assembly_cut(g.get("shape", "hole"), g.get("objects"),
                                                        g.get("point") or (0, 0, 0), g.get("direction") or (0, 0, -1),
                                                        float(g.get("diameter", 10.0)), float(g.get("depth", 0.0)),
                                                        g.get("size") or (10, 10), checkpoint=False)})
    if a == "visualize":
        return J({"rows": d.visualize(g.get("prop", "mass"))})
    if a == "holes":
        return J({"holes": [{k: (v.tolist() if hasattr(v, "tolist") else v) for k, v in h.items()}
                            for h in d.holes_on(g["object"])]})
    return None


NAMES = _names()
