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
                     "sketch's closed profile — or outer [[x,y]…] + holes, kg_per_m) | export_csv (path) | "
                     "edge_info (edges selector e.g. at(x,y,z)|at(…), object: length, inside/outside corner, plate "
                     "thickness, AWS D1.1 min fillet) | weld_edges (edges, object, props {type fillet|square|v|bevel|"
                     "u|j|flare_v|flare_bevel|scarf|plug|spot|stud|seam|back|surfacing|edge, side arrow|other|both|"
                     "none, size, leg2, size2, throat, length, pitch, stagger, angle, root, count, contour none|flush|"
                     "convex|concave, finish C|G|H|M|R|U, all_around, field, melt_thru, backing none|backing|spacer|"
                     "insert, process, spec, solid, flip, show welded|prep}; feature = edit an existing weld)."),
     "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["cut_list", "set_item", "propagate", "welds", "configurations",
                                               "profiles", "save_profile", "export_csv", "edge_info", "weld_edges"]},
         "edges": S, "object": S, "feature": S, "sort": S, "collect": B, "include_excluded": B, "key": S, "props": O, "prop": S, "value": {},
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
    {"name": "configuration_tools",
     "description": ("More configuration work. action derive (parent, name) | tree | options (name, part_number, "
                     "pn_source document|configuration|custom, bom_children show|hide|promote, display_state, colors "
                     "{obj: '#rrggbb'}, mass_override {mass_kg, center_of_mass}) | part_number (name) | bom (type parts|"
                     "top|indented) | subassembly_bom (name, children, part_number) | publisher_set (fields [{label, "
                     "target, kind number|list|checkbox, min, max, choices}]) | publisher_configure (values) | order "
                     "(order: [names] | alpha | numeric | history) | rebuild_all (previews folder) | purge | "
                     "save_copy (path, configurations) | defeature (name, remove [fillet, chamfer, thread, draft, hole], "
                     "hole_below) | speedpak (name, keep_above_mm)."),
     "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["derive", "tree", "options", "part_number", "bom", "subassembly_bom",
                                               "publisher_set", "publisher_configure", "order", "rebuild_all",
                                               "purge", "save_copy", "defeature", "speedpak"]},
         "parent": S, "name": S, "part_number": S, "pn_source": S, "bom_children": S, "display_state": S,
         "colors": O, "mass_override": O, "type": S, "children": S, "fields": A, "values": O, "order": {},
         "previews": S, "path": S, "configurations": A, "remove": A, "hole_below": N, "keep_above_mm": N},
         "required": ["action"]}},
    {"name": "tree_tools",
     "description": ("Design tree and presentation. action folder (name, features) | dissolve_folder (name) | favorite "
                     "(feature, on) | tags (feature, tags []) | tagged (tag) | comment (target, text) | comments | "
                     "description (feature, text) | dependencies (feature) | freeze (feature, or none to thaw) | "
                     "journal (text — omit to read) | attach (path, embed) | markups | appearance (object, preset, "
                     "color, metallic, roughness, opacity, texture, decal {image, face_near, size}) | appearances_list "
                     "| scene (name)."),
     "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["folder", "dissolve_folder", "favorite", "tags", "tagged", "comment",
                                               "comments", "description", "dependencies", "freeze", "journal",
                                               "attach", "markups", "appearance", "appearances_list", "scene"]},
         "name": S, "features": A, "feature": S, "on": B, "tags": A, "tag": S, "target": S, "text": S, "path": S,
         "embed": B, "object": S, "preset": S, "color": S, "metallic": N, "roughness": N, "opacity": N,
         "texture": S, "decal": O}, "required": ["action"]}},
    {"name": "drawing_tools",
     "description": ("More drawing work (sheet mm unless noted). action hole_table (view, origin lower_left|… or "
                     "[x,y] view mm, decimals) | center_marks (view) | centerlines (view) | dowels (view, diameter) | "
                     "bend_table | design_table | table (cells [[…]], title, at) | table_excel (index, path) | symbol "
                     "(symbol weld|datum_target|cloud|note|centermark|centerline|dowel + its props: weld p, at, type "
                     "fillet|groove|square|bevel|plug|spot|seam, size, length, pitch, all_around, field, other_side, "
                     "both_sides, contour, process · datum_target p, at, label, size, kind point|line|area · cloud "
                     "shape rect|ellipse|poly|free, pts, note · note p, text, border, leader [[x,y]…], upper) | "
                     "stack_balloons (indexes, direction) | magnetic_line (a, b, indexes) | balloon_layout (view, "
                     "layout square|circle|top|bottom|left|right) | crop (view, region [[x,y]…] view mm or null) | "
                     "rotate (view, angle) | relative_view (front [x,y,z], top) | alternate (view, poses {obj: pose} or "
                     "a Mate Controller position name) | shaded (direction, size, at) | format_painter (source, "
                     "targets) | spell_check | print (path, scale 1 = 1:1 or 'fit', paper, landscape)."),
     "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["hole_table", "center_marks", "centerlines", "dowels", "bend_table",
                                               "design_table", "table", "table_excel", "symbol", "stack_balloons",
                                               "magnetic_line", "balloon_layout", "crop", "rotate", "relative_view",
                                               "alternate", "shaded", "format_painter", "spell_check", "print"]},
         "drawing": S, "sheet": S, "view": S, "origin": {}, "decimals": {"type": "integer"}, "diameter": N,
         "cells": A, "title": S, "at": A, "index": {"type": "integer"}, "path": S, "symbol": S, "props": O,
         "indexes": A, "direction": {}, "a": A, "b": A, "layout": S, "region": {}, "angle": N, "front": A, "top": A,
         "poses": {}, "size": N, "source": {"type": "integer"}, "targets": A, "scale": {}, "paper": S,
         "landscape": B}, "required": ["action"]}},
    {"name": "document_tools",
     "description": ("Document-level tools. action mass (coordinate {origin, x, y}, override) — inertia tensor, "
                     "principal axes | properties | set_properties (props, configuration) | property_form (fields "
                     "to set, omit to read) | add_sensor (name, kind mass|volume|area|bbox|dimension|interference|"
                     "clearance, op, limit, target, b) | sensors (check all) | save_template (name) | templates | "
                     "naming (pattern '{prefix}-{n:04d}', prefix, start, folder) | next_name | subtype | "
                     "search_files (folder, query, props) | where_used (folder, file) | pack_and_go (dest, prefix, "
                     "suffix, zip_name, include_drawings_pdf)."),
     "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["mass", "properties", "set_properties", "property_form", "add_sensor",
                                               "sensors", "save_template", "templates", "naming", "next_name",
                                               "subtype", "search_files", "where_used", "pack_and_go"]},
         "coordinate": O, "override": O, "props": O, "configuration": S, "fields": A, "name": S, "kind": S,
         "op": S, "limit": N, "target": S, "b": S, "pattern": S, "prefix": S, "start": {"type": "integer"},
         "folder": S, "query": S, "file": S, "dest": S, "suffix": S, "zip_name": S,
         "include_drawings_pdf": B}, "required": ["action"]}},
]


def _names():
    return {t["name"] for t in TOOLS31}


def J(o):
    return json.dumps(o, default=lambda x: float(x) if hasattr(x, "__float__") else str(x))


def run31(doc, name, args):
    d = doc
    if name == "circuit":
        from .tools_circuit import run as _run_circuit
        return _run_circuit(doc, args)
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
        if a in ("edge_info", "weld_edges"):
            from ..core.features import FeatureError
            obj = args.get("object") or d.active_object
            if a == "edge_info":
                body = d.result.bodies.get(obj)
                if body is None:
                    raise FeatureError(f"'{obj}' has no solid")
                return J(W.weld_edge_info(body, args["edges"], bool((args.get("props") or {}).get("flip"))))
            params = dict(args.get("props") or {})
            if args.get("edges"):
                params["edges"] = args["edges"]
            if args.get("feature"):
                d.edit(args["feature"], params)
                f = d.get(args["feature"])
            else:
                if obj != d.active_object and d.has_obj(obj):
                    d.active_object = obj
                f = d.add("edge_weld", params)
            return J({"ok": f.name not in d.result.errors, "feature": f.name, "summary": f.summary(),
                      "error": d.result.errors.get(f.name), "welds": d.result.welds.get(f.name, [])})
    if name == "assembly_tools":
        return _asm(d, args)
    if name == "configuration_tools":
        return _cfg(d, args)
    if name == "document_tools":
        return _doc(d, args)
    if name == "tree_tools":
        return _tree(d, args)
    if name == "drawing_tools":
        return _drw(d, args)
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


def _cfg(d, g):
    a = g["action"]
    if a == "derive":
        return J({"ok": True, "configuration": d.add_derived_configuration(g["parent"], g["name"], checkpoint=False)})
    if a == "tree":
        return J({"tree": d.derived_tree(), "order": d.config_order(), "active": d.active_config})
    if a == "options":
        c = d.set_config_options(g.get("name") or d.active_config, g.get("part_number"), g.get("pn_source"),
                                 g.get("bom_children"), g.get("display_state"), g.get("colors"),
                                 g.get("mass_override"), checkpoint=False)
        return J({"ok": True, "options": {k: c.get(k) for k in ("bom", "display_state", "mass_override")}})
    if a == "part_number":
        return J({"part_number": d.config_part_number(g.get("name"))})
    if a == "bom":
        return J({"rows": d.bom_structured(g.get("type", "parts"))})
    if a == "subassembly_bom":
        d.set_subassembly_bom(g["name"], g.get("children", "show"), g.get("part_number"))
        return J({"ok": True})
    if a == "publisher_set":
        d.set_publisher(g.get("fields") or [], checkpoint=False)
        return J({"ok": True})
    if a == "publisher_configure":
        return J({"ok": True, "configuration": d.publish_configure(g.get("values") or {}, g.get("name"))})
    if a == "order":
        d.set_config_order(g.get("order") or "history")
        return J({"order": d.config_order()})
    if a == "rebuild_all":
        return J({"configurations": d.rebuild_all_configurations(g.get("previews"))})
    if a == "purge":
        return J(d.purge_configuration_data())
    if a == "save_copy":
        return J({"ok": True, "path": d.save_copy(g["path"], g.get("configurations"))})
    if a == "defeature":
        return J({"ok": True, "suppressed": d.defeature(g.get("name", "Defeatured"),
                                                        tuple(g.get("remove") or ("fillet", "chamfer", "thread")),
                                                        float(g.get("hole_below", 0.0)), checkpoint=False)})
    if a == "speedpak":
        return J({"ok": True, "suppressed": d.speedpak(g.get("name", "SpeedPak"), float(g.get("keep_above_mm", 0.0)),
                                                       checkpoint=False)})
    return None


def _doc(d, g):
    a = g["action"]
    if a == "mass":
        return J(d.mass_properties_ex(g.get("coordinate"), g.get("override")))
    if a == "properties":
        return J({"properties": d.properties()})
    if a == "set_properties":
        return J({"ok": True, "properties": d.set_properties(g.get("props") or {}, g.get("configuration"),
                                                             checkpoint=False)})
    if a == "property_form":
        if g.get("fields"):
            d.set_property_form(g["fields"])
        return J({"fields": d.property_form()})
    if a == "add_sensor":
        return J({"ok": True, "sensor": d.add_sensor(g["name"], g["kind"], g.get("op", ">"), float(g.get("limit", 0)),
                                                     g.get("target"), g.get("b"), checkpoint=False)})
    if a == "sensors":
        return J({"sensors": d.check_sensors()})
    if a == "save_template":
        return J({"ok": True, "path": d.save_template(g["name"])})
    if a == "templates":
        return J({"templates": d.list_templates()})
    if a == "naming":
        d.set_naming(g.get("pattern", "{prefix}-{n:04d}"), g.get("prefix", "P"), int(g.get("start", 1)),
                     g.get("folder", ""))
        return J({"ok": True, "next": d.next_file_name(consume=False)})
    if a == "next_name":
        return J({"name": d.next_file_name()})
    if a == "subtype":
        return J({"subtype": d.subtype()})
    if a == "search_files":
        return J({"files": d.search_files(g["folder"], g.get("query", ""), **(g.get("props") or {}))})
    if a == "where_used":
        return J({"used_in": d.where_used(g["folder"], g["file"])})
    if a == "pack_and_go":
        return J(d.pack_and_go(g["dest"], g.get("prefix", ""), g.get("suffix", ""), g.get("zip_name"),
                               g.get("include_drawings_pdf", False)))
    return None


def _tree(d, g):
    a = g["action"]
    if a == "folder":
        d.add_to_folder(g["name"], g.get("features") or [], checkpoint=False)
        return J({"ok": True, "folders": d.tree_folders()})
    if a == "dissolve_folder":
        d.dissolve_folder(g["name"])
        return J({"ok": True})
    if a == "favorite":
        d.set_favorite(g["feature"], g.get("on", True))
        return J({"favorites": d.favorites()})
    if a == "tags":
        d.set_tags(g["feature"], g.get("tags") or [])
        return J({"tags": d.tags()})
    if a == "tagged":
        return J({"features": d.features_tagged(g["tag"])})
    if a == "comment":
        return J({"ok": True, "comment": d.add_comment(g.get("target") or "__doc__", g["text"])})
    if a == "comments":
        return J({"comments": d.all_comments()})
    if a == "description":
        d.set_description(g["feature"], g.get("text", ""))
        return J({"ok": True})
    if a == "dependencies":
        return J(d.dependency_tree(g["feature"]))
    if a == "freeze":
        d.set_freeze(g.get("feature") or None)
        return J({"ok": True, "frozen_through": g.get("feature")})
    if a == "journal":
        if g.get("text") is not None:
            d.set_journal(g["text"])
        j = d.journal()
        return J({"text": j.get("text", ""), "attachments": [x["name"] for x in j["attachments"]]})
    if a == "attach":
        return J({"ok": True, "attachment": d.attach(g["path"], g.get("embed", False))})
    if a == "markups":
        return J({"markups": [{k: v for k, v in m.items() if k != "image"} for m in d.markups()]})
    if a == "appearance":
        return J({"ok": True, "appearance": d.set_appearance(g["object"], g.get("preset"), g.get("color"),
                                                             g.get("metallic"), g.get("roughness"), g.get("opacity"),
                                                             g.get("texture"), g.get("decal"), checkpoint=False)})
    if a == "appearances_list":
        from ..core.tree31 import APPEARANCES, SCENES
        return J({"appearances": list(APPEARANCES), "scenes": list(SCENES), "set": d.appearances()})
    if a == "scene":
        d.set_scene(g["name"])
        return J({"ok": True})
    return None


def _drw(d, g):
    a = g["action"]
    dr, sh = g.get("drawing"), g.get("sheet")
    if a == "hole_table":
        return J(d.add_hole_table(g["view"], g.get("origin", "lower_left"), g.get("at"), dr, sh, g.get("decimals", 2)))
    if a == "center_marks":
        return J({"marks": d.add_center_marks(g["view"], dr, sh)})
    if a == "centerlines":
        return J({"centerlines": d.add_centerlines(g["view"], dr, sh)})
    if a == "dowels":
        return J({"dowels": d.add_dowel_symbols(g["view"], float(g["diameter"]), 0.05, dr, sh)})
    if a == "bend_table":
        return J({"ok": True, "rows": d.add_bend_table(None, g.get("at"), dr, sh)["cells"]})
    if a == "design_table":
        return J({"ok": True, "rows": d.add_design_table(g.get("at"), dr, sh)["cells"]})
    if a == "table":
        d.add_table(g["cells"], g.get("at"), g.get("title", ""), None, dr, sh)
        return J({"ok": True})
    if a == "table_excel":
        return J({"ok": True, "path": d.table_to_excel(int(g.get("index", 0)), g["path"], dr, sh)})
    if a == "symbol":
        return J({"ok": True, "item": d.add_symbol(g["symbol"], dr, sh, **(g.get("props") or {}))})
    if a == "stack_balloons":
        return J({"ok": True, "balloon": d.stack_balloons(g.get("indexes"), g.get("direction", "right"), dr, sh)})
    if a == "magnetic_line":
        return J({"ok": True, "balloons": d.align_balloons(g["a"], g["b"], g.get("indexes"), dr, sh)})
    if a == "balloon_layout":
        d.balloon_layout(g["view"], g.get("layout", "square"), dr, sh)
        return J({"ok": True})
    if a == "crop":
        d.crop_view(g["view"], g.get("region"), dr, sh)
        return J({"ok": True})
    if a == "rotate":
        d.rotate_view(g["view"], float(g.get("angle", 90)), dr, sh)
        return J({"ok": True})
    if a == "relative_view":
        v = d.add_relative_view(g["front"], g.get("top"), drawing=dr, sheet=sh)
        return J({"ok": True, "id": v["id"]})
    if a == "alternate":
        d.add_alternate_position(g["view"], g["poses"], dr, sh)
        return J({"ok": True})
    if a == "shaded":
        return J({"ok": True, "image": d.add_shaded_view(g.get("direction", "iso"), g.get("at"),
                                                         float(g.get("size", 80)), dr, sh)})
    if a == "format_painter":
        return J({"ok": True, "items": d.format_painter(int(g["source"]), g.get("targets") or [], dr, sh)})
    if a == "spell_check":
        return J({"words": d.spell_check(dr)})
    if a == "print":
        return J({"ok": True, "path": d.export_drawing(g["path"], dr, None, print_scale=g.get("scale", 1.0),
                                                       paper=g.get("paper"), landscape=g.get("landscape", True))})
    return None


from .tools_circuit import TOOL as _CIRCUIT_TOOL  # noqa: E402

TOOLS31.append(_CIRCUIT_TOOL)
NAMES = _names()
