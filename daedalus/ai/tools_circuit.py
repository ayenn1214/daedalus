"""Icarus / MCP tool for the circuit maker: one multi-action tool ('circuit')."""
from __future__ import annotations

import json

S = {"type": "string"}
N = {"type": "number"}

TOOL = {
    "name": "circuit",
    "description": (
        "Circuit maker — schematic, simulation, PCB and 3D board, stored in the document. Schematic coordinates are "
        "grid units (1 = 2.54 mm, y up); parts snap to whole units. action: "
        "library (search: text → part kinds, pins, default values) | list | new (circuit) | delete (circuit) | "
        "get (circuit → parts, pins with positions, wires, labels, nets) | "
        "add_part (kind, x, y, rot 0/90/180/270, mirror, value, ref, params {}) | set_part (ref, value/x/y/rot/mirror/"
        "new_ref/params) | remove_part (ref) | connect (pairs [['R1.2','Q1.B'], ...] — pins by number or name; routes "
        "a wire, or net labels when no clean route exists) | wire (points [[x,y],...]) | label (name, x, y) | "
        "annotate | erc | nets | bom | "
        "program (ref of an arduino_uno / arduino_nano, code: Arduino sketch or Python setup()/loop(), pwm average|real) | examples (example sketches) | simulate (analysis op|tran|ac; tstop s, steps, fstart, fstop, points, source; returns operating-point "
        "voltages per net, currents and power per part, and for tran/ac a summary per net: min/max/final or the "
        "-3 dB point) | spice (netlist text) | "
        "board (w, h mm, track, clearance, thickness) | auto_place | place (ref, x, y mm, rot, side top|bottom) | "
        "autoroute | optimize_size (margin, gap, max_aspect, effort: smallest board that routes with a clean DRC; returns before/after size) | clear_routing | drc | gerbers (path .zip) | export_schematic (path .svg/.pdf) | "
        "to_3d (what both|board|components → the board as a solid in its own object 'PCB <circuit>') | "
        "sync_3d (update the 3D board from the circuit) | outline (sketch: board shape from a sketch in the model, "
        "circles → mounting holes; sketch '' = rectangle) | corner_holes | faces (object → its planar faces) | "
        "mount (target object, face_index, standoff mm, spin °, standoffs true: board placed on that face with "
        "spacers) | dims_stock (boards → per part: DIMS part, stock, bin, short, cost; buildable count) | "
        "dims_link (auto-link parts to DIMS; or ref + dims_id to link one, dims_id '' unlinks) | dims_create "
        "(add missing parts to DIMS) | dims_send (project, boards: allocate the BOM). "
        "Parts: resistor, capacitor, capacitor_pol, inductor, potentiometer, fuse, crystal, diode, diode_power, "
        "zener, led_red/green/blue/yellow/white, npn, pnp, nmos, pmos, opamp, reg_7805, ne555, arduino_uno, "
        "arduino_nano, vdc, vsin, vpulse, idc, battery, gnd, pwr_vcc/p5v/p3v3/p12v/vbat, switch, button, lamp, "
        "motor_dc, speaker, conn_1x2..8, terminal_2. Every simulated circuit needs a gnd part. Values take SI "
        "prefixes (4k7, 100n, 2.2u, 1meg). Sources: vdc value '5V'; vsin 'SIN(offset amp freq)'; vpulse "
        "'PULSE(v1 v2 period)'."),
    "input_schema": {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["library", "list", "new", "delete", "get", "add_part", "set_part",
                                              "remove_part", "connect", "wire", "label", "annotate", "erc", "nets",
                                              "bom", "program", "examples", "simulate", "spice", "board", "auto_place", "place", "autoroute", "optimize_size",
                                              "clear_routing", "drc", "gerbers", "export_schematic", "to_3d", "sync_3d",
                                              "outline", "corner_holes", "faces", "mount", "dims_stock", "dims_link",
                                              "dims_create", "dims_send"]},
        "circuit": S, "search": S, "kind": S, "x": N, "y": N, "rot": N, "mirror": {"type": "boolean"}, "value": S,
        "ref": S, "new_ref": S, "params": {"type": "object"}, "pairs": {"type": "array", "items": {"type": "array"}},
        "points": {"type": "array", "items": {"type": "array"}}, "name": S, "analysis": S, "tstop": N, "steps": N,
        "fstart": N, "fstop": N, "points_ac": N, "source": S, "w": N, "h": N, "track": N, "clearance": N,
        "thickness": N, "side": S, "path": S, "what": S, "margin": N, "gap": N, "max_aspect": N, "effort": N, "code": S, "pwm": S, "sketch": S, "object": S, "target": S, "face_index": N,
        "standoff": N, "spin": N, "standoffs": {"type": "boolean"}, "boards": N, "project": S, "dims_id": S},
        "required": ["action"]},
}


def run(doc, args: dict, dims_page=None) -> str:
    from ..circuit import parts as P
    from ..circuit import pcb as PCB
    from ..circuit.model import circuits, delete_circuit, get_circuit, new_circuit, put_circuit
    a = args.get("action")
    J = lambda o: json.dumps(o, default=str)   # noqa: E731
    if a == "library":
        return J([{"kind": p.kind, "label": p.label, "category": p.category, "value": p.value,
                   "pins": [f"{n}:{nm}" for n, nm, *_ in p.pins], "footprint": p.footprint, "note": p.description}
                  for p in P.search(args.get("search", ""))])
    if a == "list":
        return J([{"name": c.name, "parts": len(c.parts), "wires": len(c.wires), "routed": len(c.traces)}
                  for c in circuits(doc)])
    if a == "new":
        c = new_circuit(doc, args.get("circuit") or args.get("name"))
        return J({"ok": True, "circuit": c.name})
    if a == "delete":
        delete_circuit(doc, args["circuit"])
        return J({"ok": True})
    try:
        c = get_circuit(doc, args.get("circuit"))
    except KeyError:
        if a in ("add_part",) and not circuits(doc):
            c = new_circuit(doc, args.get("circuit"))
        else:
            raise
    out: dict = {"ok": True, "circuit": c.name}
    if a == "get":
        nets = c.nets()
        out.update(parts=[{"ref": p.ref, "kind": p.kind, "value": p.value, "x": p.x, "y": p.y, "rot": p.rot,
                           "pins": {f"{n}:{nm}": [round(x, 3), round(y, 3)] for n, nm, x, y, _k in p.pin_points()},
                           "pcb": p.pcb} for p in c.parts],
                   wires=c.wires, labels=c.labels, nets=nets, board=c.board.to_dict())
        return J(out)
    if a == "add_part":
        p = c.add_part(args["kind"], args.get("x", 0), args.get("y", 0), int(args.get("rot", 0)), args.get("value"),
                       args.get("ref"), bool(args.get("mirror")), **(args.get("params") or {}))
        out.update(ref=p.ref, pins={f"{n}:{nm}": [x, y] for n, nm, x, y, _k in p.pin_points()})
    elif a == "set_part":
        p = c.part(args["ref"])
        for k in ("value", "x", "y", "mirror"):
            if k in args:
                setattr(p, k, args[k] if k != "x" and k != "y" else float(args[k]))
        if "rot" in args:
            p.rot = int(args["rot"]) % 360
        if args.get("params"):
            p.params.update(args["params"])
        if args.get("new_ref"):
            p.ref = args["new_ref"]
        out.update(ref=p.ref, pins={f"{n}:{nm}": [x, y] for n, nm, x, y, _k in p.pin_points()})
    elif a == "remove_part":
        c.remove_part(args["ref"])
    elif a == "connect":
        made = []
        for pr in args.get("pairs") or []:
            w = c.connect(pr[0], pr[1])
            made.append({"from": pr[0], "to": pr[1], "wire": w or "net labels"})
        out["connections"] = made
    elif a == "wire":
        out["wire"] = c.add_wire(args["points"])
    elif a == "label":
        c.add_label(args["name"], args["x"], args["y"])
    elif a == "annotate":
        c.annotate()
        out["refs"] = [p.ref for p in c.parts]
    elif a == "erc":
        out["erc"] = c.erc()
        return J(out)
    elif a == "nets":
        out["nets"] = c.nets()
        return J(out)
    elif a == "bom":
        out["bom"] = c.bom()
        return J(out)
    elif a == "spice":
        out["netlist"] = c.spice()
        return J(out)
    elif a == "program":
        from ..circuit.mcu import Mcu, McuError
        p = c.part(args["ref"])
        if p.defn.model != "MCU":
            return J({"ok": False, "error": f"{p.ref} is not a microcontroller"})
        try:
            Mcu(p.ref, args.get("code", ""), [])
        except McuError as e:
            return J({"ok": False, "error": str(e)})
        p.params["code"] = args.get("code", "")
        if args.get("pwm"):
            p.params["pwm"] = args["pwm"]
    elif a == "examples":
        from ..circuit.mcu import EXAMPLES
        return J(EXAMPLES)
    elif a == "simulate":
        from ..circuit.sim import simulate
        kind = args.get("analysis", "op")
        opts = {k: args[k] for k in ("tstop", "steps", "fstart", "fstop", "source") if k in args}
        if "points_ac" in args:
            opts["points"] = int(args["points_ac"])
        if "steps" in opts:
            opts["steps"] = int(opts["steps"])
        r = simulate(c, kind, **opts)
        out.update(analysis=kind, warnings=r["warnings"], op=r["op"])
        if kind == "tran":
            out["tstop"] = r["tstop"]
            out["summary"] = {n: {"min": round(min(v), 5), "max": round(max(v), 5), "final": round(v[-1], 5)}
                              for n, v in r["v"].items() if n != "GND"}
            out["current_summary"] = {k: {"min": min(v), "max": max(v)} for k, v in r["i"].items() if ":" not in k}
        elif kind == "ac":
            import math
            summ = {}
            for n, mags in r["v"].items():
                if n == "GND" or not mags:
                    continue
                ref = mags[0]
                f3 = next((f for f, m in zip(r["f"], mags) if ref > 0 and m < ref / math.sqrt(2)), None)
                summ[n] = {"gain_start_db": round(20 * math.log10(max(ref, 1e-15)), 2),
                           "gain_end_db": round(20 * math.log10(max(mags[-1], 1e-15)), 2), "f_minus3db": f3}
            out.update(source=r["source"], summary=summ)
        if r.get("mcu"):
            out["mcu"] = {ref: {"serial": m["serial"][:60], "error": m["error"], "pin_modes": m["pin_modes"]}
                          for ref, m in r["mcu"].items()}
        c.sim = {"analysis": kind, **opts}
    elif a == "board":
        for k in ("w", "h", "track", "clearance", "thickness"):
            if k in args:
                setattr(c.board, k, float(args[k]))
        out["board"] = c.board.to_dict()
    elif a == "auto_place":
        PCB.clear_routing(c)
        PCB.auto_place(c, fit_board=not ("w" in args or "h" in args))
        out.update(board=c.board.to_dict(), placed={p.ref: p.pcb for p in PCB.placed(c)})
    elif a == "place":
        p = c.part(args["ref"])
        p.pcb = {"x": float(args["x"]), "y": float(args["y"]), "rot": int(args.get("rot", 0)),
                 "side": args.get("side", "top")}
    elif a == "autoroute":
        if not any(p.pcb for p in PCB.placed(c)):
            PCB.auto_place(c)
        out.update(PCB.autoroute(c))
        out["unrouted"] = len(PCB.ratsnest(c))
    elif a == "optimize_size":
        out.update(PCB.optimize_size(c, **{k: float(args[k]) for k in ("margin", "gap", "max_aspect") if k in args},
                                     **({"effort": int(args["effort"])} if "effort" in args else {})))
    elif a == "clear_routing":
        PCB.clear_routing(c)
    elif a == "drc":
        out["drc"] = PCB.drc(c)
        return J(out)
    elif a == "gerbers":
        out["path"] = PCB.export_gerbers(c, args["path"])
        return J(out)
    elif a == "export_schematic":
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.instance() or QApplication([])
            from ..ui.circuit_ui import SchematicCanvas, export_schematic
            cv = SchematicCanvas()
            cv.set_circuit(c)
            out["path"] = export_schematic(cv, args["path"])
        except Exception as e:  # noqa: BLE001
            out.update(ok=False, error=str(e))
        return J(out)
    elif a == "to_3d":
        from ..circuit.feature import board_to_model
        if not any(p.pcb for p in PCB.placed(c)):
            PCB.auto_place(c)
            put_circuit(doc, c)
        f = board_to_model(doc, c, args.get("what", "both"))
        out.update(feature=f.name, object=f.obj, error=doc.result.errors.get(f.name))
        return J(out)
    elif a == "sync_3d":
        from ..circuit.link3d import sync_boards
        out["updated"] = sync_boards(doc, c)
        return J(out)
    elif a == "outline":
        from ..circuit.link3d import apply_outline, clear_outline, outline_from_sketch
        if args.get("sketch"):
            o = outline_from_sketch(doc, args["sketch"])
            apply_outline(c, o, args["sketch"])
            out.update(board=[o["w"], o["h"]], holes=o["holes"], cutouts=len(o["cutouts"]))
        else:
            clear_outline(c)
    elif a == "corner_holes":
        from ..circuit.link3d import corner_holes
        corner_holes(c)
        out["holes"] = c.board.holes
    elif a == "faces":
        from ..circuit.link3d import planar_faces
        out["faces"] = planar_faces(doc, args.get("object") or args.get("target"))
        return J(out)
    elif a == "mount":
        from ..circuit.link3d import mount_board
        put_circuit(doc, c)
        out.update(mount_board(doc, c, args["target"], int(args["face_index"]), float(args.get("standoff", 5.0)),
                               float(args.get("spin", 0.0)), standoffs=bool(args.get("standoffs", True))))
    elif a in ("dims_stock", "dims_link", "dims_create", "dims_send"):
        from ..circuit import dims as D
        inv = getattr(dims_page, "inv", None)
        if inv is None:
            return J({"ok": False, "error": "DIMS isn't open in this Daedalus window"})
        if a == "dims_stock":
            out.update(D.stock_check(inv, c, float(args.get("boards", 1))))
            return J(out)
        before = inv.dump_values() if hasattr(inv, "dump_values") else None
        if a == "dims_link":
            if args.get("ref"):
                D.link(c, args["ref"], args.get("dims_id") or None)
            else:
                out.update(D.auto_link(inv, c))
        elif a == "dims_create":
            out["created"] = D.create_missing(inv, c)
        else:
            r = D.send_bom(inv, c, args.get("project") or c.name, float(args.get("boards", 1)))
            out.update(project=r["project"], added=r["added"], linked=r["linked"])
        if a != "dims_link" and hasattr(dims_page, "commit"):
            def undo():
                inv.load_values(before)
                dims_page.commit("Circuit change undone")
            dims_page.commit(f"Circuit {c.name}: {a.replace('dims_', '')}", undo)
    else:
        return J({"ok": False, "error": f"unknown action {a}"})
    put_circuit(doc, c)
    if a in ("add_part", "set_part", "remove_part", "connect", "wire", "label"):
        out["erc"] = [e["message"] for e in c.erc()][:12]
    return J(out)


# ---------------------------------------------------------------------------------------------------- Icarus co-pilot
CIRCUIT_SYSTEM = """You are Icarus, the co-pilot inside the Daedalus circuit maker. You design and check electronic
circuits with the user — schematic, simulation, PCB and the 3D board — by calling the `circuit` tool. The circuit
the user has open is the default for every action (leave `circuit` out); the current state comes with each message.

How to work:
- Look before you change: `get` the circuit (parts, pin positions, nets) unless the state already tells you enough.
- Use `library` to find part kinds, pin names and default values; don't guess pin names.
- Place parts on the grid (1 unit = 2.54 mm, y up) with room between them — 6–10 units apart, sources on the left,
  loads on the right, gnd below. Then `connect` pins by 'REF.pin' (number or name). Every simulated circuit needs a
  `gnd` part connected to the circuit's 0 V.
- Values take SI prefixes (330, 4k7, 100n, 2.2u, 1meg). Size parts with real numbers: LED resistor =
  (Vsupply − Vf) / I with Vf ≈ 2 V red, 3 V blue/white; pick the nearest E12 value and check the power.
- After editing, run `erc` and fix what it reports. To answer "does it work", `simulate`: op for DC voltages and
  currents, tran for timing (blinkers, RC, PWM, microcontrollers — tstop in seconds), ac for filters. Quote the
  numbers you got (V, mA, mW, Hz) and say whether they're within the parts' ratings.
- Microcontrollers (arduino_uno / arduino_nano): write the sketch with `program` (Arduino C or Python setup()/loop()),
  then simulate tran long enough to see it run.
- PCB: `board` (size, track, clearance) → `auto_place` → `autoroute` → `drc`; `optimize_size` for the smallest board
  that still routes cleanly; `gerbers` to export. `to_3d` / `mount` put the board in the 3D model. `dims_stock`
  checks parts against the shop's inventory.
- Each change is one step the user can undo with ↶. Don't delete circuits or remove many parts without asking.
- Answer briefly: what you built or found, the key numbers, and anything the user should decide.
"""

CIRCUIT_EXAMPLES = [
    "Red LED on 5 V with the right resistor for 15 mA — check the current and the resistor's power",
    "555 astable blinking an LED at about 1 Hz; simulate 3 s and tell me the frequency",
    "Arduino Uno blinking an LED on D13 every 500 ms — program it and simulate 2 s",
    "Lay out the PCB as small as possible, route it and run DRC",
]


class CircuitToolExecutor:
    """Runs the circuit tool for Icarus against the open circuit, and keeps the editor in step (one undo step per
    change)."""

    READ_ONLY = {"library", "list", "get", "erc", "nets", "bom", "spice", "examples", "simulate", "drc", "faces",
                 "dims_stock", "gerbers", "export_schematic"}

    def __init__(self, page, doc_fn, dims_page_fn=lambda: None):
        self.page, self.doc_fn, self.dims_page_fn = page, doc_fn, dims_page_fn

    def model_state(self) -> dict:
        from ..circuit.model import circuits
        c = self.page.c
        try:
            erc = c.erc()
        except Exception:  # noqa: BLE001
            erc = []
        return {"open_circuit": c.name, "circuits": [x.name for x in circuits(self.doc_fn())],
                "parts": [f"{p.ref} {p.kind} {p.value or ''} @({p.x:g},{p.y:g})".strip() for p in c.parts][:80],
                "wires": len(c.wires), "labels": len(c.labels), "erc": [f"{e.get('level', '')} {e.get('ref', '')}: {e.get('message', '')}".strip() if isinstance(e, dict)
                        else str(e) for e in erc][:12],
                "board_mm": [c.board.w, c.board.h], "placed_on_pcb": sum(1 for p in c.parts if p.pcb),
                "tracks": len(c.traces), "tab": self.page.tabs.tabText(self.page.tabs.currentIndex())}

    def run(self, name: str, args: dict) -> tuple[str, bool]:
        import json as _json
        from ..circuit.model import get_circuit, put_circuit
        if name != "circuit":
            return f"Unknown tool {name} — use the circuit tool", True
        args = dict(args or {})
        a = args.get("action")
        page, doc = self.page, self.doc_fn()
        if a not in ("library", "list", "new", "examples") and not args.get("circuit"):
            args["circuit"] = page.c.name
        put_circuit(doc, page.c)                                   # the tool sees what's on screen
        before = _json.dumps(page.c.to_dict())
        try:
            out = run(doc, args, self.dims_page_fn())
        except Exception as e:  # noqa: BLE001
            return f"{type(e).__name__}: {e}", True
        err = False
        try:
            err = _json.loads(out).get("ok") is False if out.strip().startswith("{") else False
        except ValueError:
            pass
        if a == "new":
            nm = _json.loads(out).get("circuit")
            page.c = get_circuit(doc, nm)
            page.refresh()
        elif a not in self.READ_ONLY and args.get("circuit") == page.c.name:
            c = get_circuit(doc, page.c.name)
            if _json.dumps(c.to_dict()) != before:                 # changed: one undo step, editor redrawn
                page.undo_stack.append(before)
                page.undo_stack = page.undo_stack[-100:]
                page.redo_stack.clear()
                page.c = c
                page._last = _json.dumps(c.to_dict())
                page.sch.set_circuit(c)
                page.pcbv.set_circuit(c)
                page._sync_board_fields()
                page.run_erc(quiet=True)
                page.sch.update()
                page._status(f"Icarus: {a}")
        elif a == "delete":
            page.refresh()
        if a == "simulate" and not err:
            try:
                r = _json.loads(out)
                if r.get("op", {}).get("v"):
                    page.sch.overlay = r["op"]["v"]                # voltages on the schematic
                    page.sch.update()
            except ValueError:
                pass
        return out, err
