"""A circuit's links to DIMS: each schematic part can point at an inventory part (part.params['dims_id']); stock check
for N boards (on hand, bin, short, cost); create missing parts; send / allocate the BOM to a project."""
from __future__ import annotations

from .model import Circuit


def templates(c: Circuit) -> list[tuple[dict, int, dict]]:
    """[(inventory template, qty per board, bom row)] — linked parts carry their inventory id."""
    out = []
    ids = {}
    for p in c.parts:
        if p.params.get("dims_id"):
            ids[(p.kind, p.value)] = p.params["dims_id"]
    for row in c.bom():
        k = next(((p.kind, p.value) for p in c.parts if p.ref == row["refs"].split(", ")[0]), None)
        name = f"{row['part']} {row['value']}".strip()
        t = {"type": "purchased", "name": name,
             "partNumber": row["value"] if row["part"].endswith(("transistor", "MOSFET", "Op-amp", "diode", "78xx",
                                                                 "timer", "Uno", "Nano")) else "",
             "category": "Electronics", "unit": "ea",
             "notes": f"{row['footprint']} · {row['refs']} (Daedalus circuit {c.name})"}
        if k in ids:
            t["inventoryId"] = ids[k]
        out.append((t, row["qty"], row))
    return out


def auto_link(inv, c: Circuit) -> dict:
    """Link every part that has a match in DIMS (by id, part number or name). Returns {linked, missing}."""
    from ..inventory.cad import match_part
    linked, missing = [], []
    for t, _q, row in templates(c):
        hit = match_part(inv, t)
        refs = row["refs"].split(", ")
        if hit:
            for p in c.parts:
                if p.ref in refs:
                    p.params["dims_id"] = hit["id"]
            linked.append({"refs": row["refs"], "part": hit.get("name")})
        else:
            missing.append({"refs": row["refs"], "part": t["name"]})
    return {"linked": linked, "missing": missing}


def link(c: Circuit, ref: str, inv_id: str | None):
    """Point one part (and every other part of the same kind and value) at an inventory part, or unlink."""
    p0 = c.part(ref)
    for p in c.parts:
        if p.kind == p0.kind and p.value == p0.value:
            if inv_id:
                p.params["dims_id"] = inv_id
            else:
                p.params.pop("dims_id", None)


def stock_check(inv, c: Circuit, boards: float = 1.0) -> dict:
    """Per BOM row: the DIMS part, stock, bin, needed for `boards`, short, open orders, unit and line cost."""
    from ..inventory.cad import match_part
    from ..inventory.model import num
    rows, total, short_lines = [], 0.0, 0
    open_orders = inv.open_part_orders() if hasattr(inv, "open_part_orders") else []
    for t, qty, row in templates(c):
        p = match_part(inv, t)
        need = qty * boards
        stock = num(p.get("currentStock")) if p else 0
        unit = num(p.get("unitCost")) if p else 0.0
        on_order = sum(num(o.get("qty")) for o in open_orders if p and o.get("partId") == p["id"])
        short = max(0.0, need - stock)
        status = "not in DIMS" if p is None else ("short" if short > 0 else "ok")
        short_lines += status != "ok"
        total += unit * need
        rows.append({"refs": row["refs"], "part": row["part"], "value": row["value"], "qty_per_board": qty,
                     "needed": need, "dims_part": p.get("name") if p else None, "dims_id": p.get("id") if p else None,
                     "in_stock": stock if p else None, "bin": inv.location_label_for(p.get("locationId")) if p else "",
                     "short": short, "on_order": on_order, "unit_cost": unit, "line_cost": round(unit * need, 2),
                     "status": status})
    return {"boards": boards, "rows": rows, "total_cost": round(total, 2),
            "cost_per_board": round(total / boards, 2) if boards else 0.0, "problems": short_lines,
            "buildable": _buildable(rows)}


def _buildable(rows):
    best = None
    for r in rows:
        if r["in_stock"] is None:
            return 0
        n = int(r["in_stock"] // r["qty_per_board"]) if r["qty_per_board"] else 10 ** 9
        best = n if best is None else min(best, n)
    return best or 0


def create_missing(inv, c: Circuit) -> list[str]:
    """Add every part DIMS doesn't have yet (0 stock) and link it."""
    from ..inventory.cad import match_part
    from ..inventory.model import new_part
    made = []
    for t, _q, row in templates(c):
        if match_part(inv, t) is None:
            p = new_part(**{k: v for k, v in t.items() if k != "inventoryId"})
            inv.parts.append(p)
            made.append(p["name"])
            link(c, row["refs"].split(", ")[0], p["id"])
    return made


def send_bom(inv, c: Circuit, project: str, units: float | None = None) -> dict:
    """Parts into DIMS (new ones created) allocated to a project, per board × units."""
    from ..inventory.cad import match_part
    from ..inventory.model import new_part, now_ms
    if not project.strip():
        raise ValueError("Give the project a name")
    pid = inv.find_or_create_project(project, **({"totalQtyNeeded": units} if units is not None else {}))
    added, linked, rows = [], [], []
    for t, qty, row in templates(c):
        p = match_part(inv, t)
        if p is None:
            p = new_part(**{k: v for k, v in t.items() if k != "inventoryId"})
            inv.parts.append(p)
            added.append(p["name"])
        else:
            linked.append(p["name"])
        link(c, row["refs"].split(", ")[0], p["id"])
        inv.set_allocation(p, pid, qty)
        p["updatedAt"] = now_ms()
        rows.append({"part": p["name"], "id": p["id"], "qty_per_unit": qty, "refs": row["refs"]})
    return {"project": project, "projectId": pid, "added": added, "linked": linked, "rows": rows}


def board_components(inv, c: Circuit) -> list[dict]:
    """[{partId, qty}] for a PCB assembly part in DIMS (components created when missing)."""
    from ..inventory.cad import match_part
    from ..inventory.model import new_part
    out = []
    for t, qty, row in templates(c):
        p = match_part(inv, t)
        if p is None:
            p = new_part(**{k: v for k, v in t.items() if k != "inventoryId"})
            inv.parts.append(p)
        link(c, row["refs"].split(", ")[0], p["id"])
        out.append({"partId": p["id"], "qty": qty})
    return out
