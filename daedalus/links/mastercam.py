"""Mastercam hand-off: give Mastercam the part, stock, work offset, tools and operations from Daedalus's CAM setup;
bring Mastercam's posted programs back to see the toolpaths on the model.

Export (a folder per part, Documents/Daedalus/Mastercam/<part>/):
  <part>.step        the part as machined (the CAM orientation applied), mm — File ▸ Open in Mastercam
  <part>-stock.step  the stock block (Stock Setup ▸ From file / solid)
  tools.csv          T#, type, diameter, flutes, length, speed, feed — the list to pick from the Tool Manager
  setup.json         everything (stock, work offset, tools, operations with their parameters)
  setup-sheet.html   the same for people (print it for the machinist)
Import: posted NC from Mastercam (Fanuc / Haas / … G-code) shows in the toolpath viewer at the CAM work offset.

Mastercam's own tool libraries (.tooldb) and its NCI files are proprietary formats — the hand-off uses STEP and
plain files any Mastercam version reads.
"""
from __future__ import annotations

import csv
import html
import json
import re
from pathlib import Path

from . import LinkError, data_dir

TOOL_TYPES = {"flat": "Flat end mill", "ball": "Ball end mill", "face": "Face mill", "drill": "Drill",
              "tap": "Tap RH", "spot": "Spot drill"}


def _safe(n):
    return re.sub(r'[<>:"/\\|?*]+', "-", str(n)).strip() or "part"


def handoff(doc, out_dir: str | Path | None = None) -> dict:
    from ..manufacturing import cam
    setup = {**cam.default_setup(), **(doc.cam or {})}
    if not doc.result.bodies:
        raise LinkError("Nothing modelled to hand off")
    name = setup.get("object") or doc.objects[0].name
    placed = doc.placed_bodies()
    if name not in placed:
        raise LinkError(f"'{name}' has no body")
    stem = _safe(Path(doc.path).stem if doc.path else name)
    out = Path(out_dir) if out_dir else data_dir("Mastercam") / stem
    out.mkdir(parents=True, exist_ok=True)
    body = cam.orient_body(placed[name], setup.get("orient", "+Z"))
    stock = cam.stock_box(body, setup)
    ox = stock["x0"] if setup["origin"] == "corner" else (stock["x0"] + stock["x1"]) / 2
    oy = stock["y0"] if setup["origin"] == "corner" else (stock["y0"] + stock["y1"]) / 2
    origin = (ox, oy, stock["z1"])
    from build123d import Box, Pos, export_step
    part_step = out / f"{stem}.step"
    export_step(body, str(part_step))
    sx, sy, sz = stock["x1"] - stock["x0"], stock["y1"] - stock["y0"], stock["z1"] - stock["z0"]
    blk = Pos((stock["x0"] + stock["x1"]) / 2, (stock["y0"] + stock["y1"]) / 2, (stock["z0"] + stock["z1"]) / 2) * \
        Box(sx, sy, sz)
    stock_step = out / f"{stem}-stock.step"
    export_step(blk, str(stock_step))
    material = doc.material_of(name)
    tools = []
    for t in setup["tools"]:
        tool = cam.Tool(**t)
        rpm, feed, plunge = cam.speeds(tool, material, setup["max_rpm"])
        tools.append({"number": tool.number, "type": TOOL_TYPES.get(tool.kind, tool.kind), "kind": tool.kind,
                      "diameter_mm": tool.diameter, "flutes": tool.flutes, "length_mm": tool.length,
                      "name": tool.label(), "rpm": round(tool.rpm or rpm), "feed_mm_min": round(tool.feed or feed),
                      "plunge_mm_min": round(plunge), "pitch_mm": tool.pitch or None})
    with (out / "tools.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["T", "Type", "Diameter (mm)", "Flutes", "Length (mm)", "Name", "RPM", "Feed (mm/min)",
                    "Plunge (mm/min)", "Pitch (mm)"])
        for t in tools:
            w.writerow([t["number"], t["type"], t["diameter_mm"], t["flutes"], t["length_mm"], t["name"], t["rpm"],
                        t["feed_mm_min"], t["plunge_mm_min"], t["pitch_mm"] or ""])
    ops = [{k: v for k, v in op.items()} for op in setup.get("ops", []) if not op.get("suppressed")]
    info = {"part": stem, "object": name, "material": material.name, "units": "mm",
            "orientation": setup.get("orient", "+Z"),
            "stock": {"size_mm": [round(sx, 3), round(sy, 3), round(sz, 3)],
                      "min_mm": [round(stock["x0"], 3), round(stock["y0"], 3), round(stock["z0"], 3)],
                      "margin_mm": setup.get("margin")},
            "work_offset": {"name": "G54", "origin": setup["origin"], "at_mm": [round(v, 3) for v in origin],
                            "note": "stock top, " + ("front-left corner" if setup["origin"] == "corner" else "centre")},
            "machine": {"max_rpm": setup["max_rpm"], "post": setup.get("post"), "program": setup.get("program"),
                        "safe_z": setup.get("safe_z"), "clearance_z": setup.get("clearance_z"),
                        "coolant": setup.get("coolant")},
            "tools": tools, "operations": ops,
            "files": {"part": part_step.name, "stock": stock_step.name, "tools": "tools.csv"}}
    (out / "setup.json").write_text(json.dumps(info, indent=2, default=str), encoding="utf-8")
    (out / "setup-sheet.html").write_text(setup_sheet(info), encoding="utf-8")
    return {"folder": str(out), **info["files"], "setup": str(out / "setup.json"),
            "sheet": str(out / "setup-sheet.html")}


def setup_sheet(info: dict) -> str:
    e = html.escape
    rows = "".join(f"<tr><td>T{t['number']}</td><td>{e(t['type'])}</td><td>{t['diameter_mm']:g}</td>"
                   f"<td>{t['flutes']}</td><td>{t['length_mm']:g}</td><td>{t['rpm']}</td><td>{t['feed_mm_min']}</td>"
                   f"<td>{e(t['name'])}</td></tr>" for t in info["tools"])
    ops = "".join(f"<tr><td>{i + 1}</td><td>{e(str(o.get('name') or o.get('type', '')).title())}</td>"
                  f"<td>T{e(str(o.get('tool', '')))}</td><td>{e(', '.join(f'{k}={v}' for k, v in o.items() if k not in ('name', 'type', 'tool')))}</td></tr>"
                  for i, o in enumerate(info["operations"]))
    s, w = info["stock"], info["work_offset"]
    return f"""<!doctype html><meta charset="utf-8"><title>{e(info['part'])} — setup sheet</title>
<style>body{{font-family:Arial,sans-serif;margin:24px}}table{{border-collapse:collapse;margin:8px 0 18px}}
td,th{{border:1px solid #999;padding:4px 8px;text-align:left}}th{{background:#eee}}</style>
<h1>{e(info['part'])} — setup sheet</h1>
<p><b>Material</b> {e(info['material'])} · <b>Units</b> mm · <b>Orientation</b> model {e(info['orientation'])} up</p>
<p><b>Stock</b> {s['size_mm'][0]:g} × {s['size_mm'][1]:g} × {s['size_mm'][2]:g} mm ·
<b>Work offset</b> {e(w['name'])} at {e(w['note'])} (model {w['at_mm']})</p>
<h2>Tools</h2><table><tr><th>T</th><th>Type</th><th>Ø mm</th><th>Flutes</th><th>Length</th><th>RPM</th>
<th>Feed mm/min</th><th>Name</th></tr>{rows}</table>
<h2>Operations</h2><table><tr><th>#</th><th>Operation</th><th>Tool</th><th>Parameters</th></tr>{ops}</table>
<p>Files: {e(info['files']['part'])}, {e(info['files']['stock'])}, tools.csv, setup.json — from Daedalus.</p>"""


def is_program(path) -> bool:
    return Path(path).suffix.lower() in (".nc", ".tap", ".ngc", ".cnc", ".txt", ".mpf", ".eia", ".gcode", ".h", "")
