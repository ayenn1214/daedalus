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
        "to_3d (what both|board|components → the board as a solid in its own object 'PCB <circuit>'). "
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
                                              "clear_routing", "drc", "gerbers", "export_schematic", "to_3d"]},
        "circuit": S, "search": S, "kind": S, "x": N, "y": N, "rot": N, "mirror": {"type": "boolean"}, "value": S,
        "ref": S, "new_ref": S, "params": {"type": "object"}, "pairs": {"type": "array", "items": {"type": "array"}},
        "points": {"type": "array", "items": {"type": "array"}}, "name": S, "analysis": S, "tstop": N, "steps": N,
        "fstart": N, "fstop": N, "points_ac": N, "source": S, "w": N, "h": N, "track": N, "clearance": N,
        "thickness": N, "side": S, "path": S, "what": S, "margin": N, "gap": N, "max_aspect": N, "effort": N, "code": S, "pwm": S},
        "required": ["action"]},
}


def run(doc, args: dict) -> str:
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
    else:
        return J({"ok": False, "error": f"unknown action {a}"})
    put_circuit(doc, c)
    if a in ("add_part", "set_part", "remove_part", "connect", "wire", "label"):
        out["erc"] = [e["message"] for e in c.erc()][:12]
    return J(out)
