"""A circuit's BOM into DIMS: purchased electronic parts allocated to a project."""
from __future__ import annotations

from .model import Circuit


def templates(c: Circuit) -> list[tuple[dict, int, dict]]:
    out = []
    for row in c.bom():
        name = f"{row['part']} {row['value']}".strip()
        t = {"type": "purchased", "name": name, "partNumber": row["value"] if row["part"].endswith(("transistor", "MOSFET",
                                                                                                    "Op-amp", "diode"))
             else "", "category": "Electronics", "unit": "ea",
             "notes": f"{row['footprint']} · {row['refs']} (Daedalus circuit {c.name})"}
        out.append((t, row["qty"], row))
    return out


def send_bom(inv, c: Circuit, project: str, units: float | None = None) -> dict:
    from ..inventory.cad import match_part
    from ..inventory.model import new_part, now_ms
    if not project.strip():
        raise ValueError("Give the project a name")
    pid = inv.find_or_create_project(project, **({"totalQtyNeeded": units} if units is not None else {}))
    added, linked, rows = [], [], []
    for t, qty, row in templates(c):
        p = match_part(inv, t)
        if p is None:
            p = new_part(**t)
            inv.parts.append(p)
            added.append(p["name"])
        else:
            linked.append(p["name"])
        inv.set_allocation(p, pid, qty)
        p["updatedAt"] = now_ms()
        rows.append({"part": p["name"], "id": p["id"], "qty_per_unit": qty, "refs": row["refs"]})
    return {"project": project, "projectId": pid, "added": added, "linked": linked, "rows": rows}
