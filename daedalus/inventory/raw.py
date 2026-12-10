"""Raw material in DIMS: plate, sheet, bar and tube stock tracked like any part (type "material"), and how much of
it a shop quote needs.

Turned on in DIMS ▸ Settings ("Track raw material in inventory"); the switch lives in the shared settings, so
the whole team sees the same thing. A raw-material part carries part["raw"]:
    form      plate | sheet | block | flat bar | square bar | round bar | rect tube | round tube
    material  a Daedalus material name (Aluminum 6061-T6, Steel ASTM A36 …) — what quotes match on
    grade     free text (6061-T6, A36, 304 2B …), also matched
    thickness, width, length, diameter, wall   in mm (blank = not fixed, e.g. plate bought by the pound)
and its stock in part["unit"]: lb | kg | ft | in | m | mm | sheet | pc  (sheet / pc = whole pieces of the size
above). Unit cost is per that unit.

needs(inv, quote) lists the raw stock that matches the quote's material and fits the part, with what the job
needs in each item's unit, what's on hand, what's left after and what's short; use() records the usage.
"""
from __future__ import annotations

import math

from .model import Inventory, num

FORMS = ["plate", "sheet", "block", "flat bar", "square bar", "round bar", "rect tube", "round tube"]
UNITS = ["lb", "kg", "ft", "in", "m", "mm", "sheet", "pc"]
LENGTH_MM = {"mm": 1.0, "in": 25.4, "ft": 304.8, "m": 1000.0}
MASS_KG = {"kg": 1.0, "lb": 0.45359237}
SAW_KERF = 3.0          # mm per cut on bar stock
PLATE_KERF = 3.0        # mm around a piece cut from plate
TOL = 0.05              # sheet thickness tolerance (fraction) — 3 mm part on 3.175 stock still matches


def enabled(inv: Inventory) -> bool:
    return bool(((inv.syncMeta or {}).get("options") or {}).get("rawMaterials"))


def set_enabled(inv: Inventory, on: bool):
    meta = dict(inv.syncMeta or {})
    opts = dict(meta.get("options") or {})
    opts["rawMaterials"] = bool(on)
    meta["options"] = opts
    inv.syncMeta = meta


def items(inv: Inventory) -> list[dict]:
    return [p for p in inv.parts if p.get("type") == "material" and not p.get("discontinued")]


def spec(p) -> dict:
    r = dict(p.get("raw") or {})
    for k in ("thickness", "width", "length", "diameter", "wall"):
        r[k] = num(r.get(k)) or 0.0
    r["form"] = r.get("form") or "plate"
    return r


def describe(p) -> str:
    """'6061-T6 plate 1/2 × 48 × 96' — mm shown as entered."""
    r = spec(p)
    dims = [r[k] for k in ("diameter", "thickness", "width", "length") if r[k]]
    size = " × ".join(f"{d:g}" for d in dims)
    return " ".join(x for x in (r.get("grade") or r.get("material") or "", r["form"], f"{size} mm" if size else "")
                    if x).strip()


def _norm(s) -> str:
    return "".join(ch for ch in str(s or "").lower() if ch.isalnum())


def matches(p, material_name: str) -> bool:
    """The raw item is this quote's material: same Daedalus material, or its grade appears in the material's name."""
    r = spec(p)
    m = _norm(material_name)
    if not m:
        return False
    if r.get("material") and _norm(r["material"]) == m:
        return True
    g = _norm(r.get("grade"))
    return bool(g) and (g in m or m in g)


def _density(p, material) -> float:
    """g/cm³ — the raw item's material, else the quote's."""
    from ..core import materials as MAT
    r = spec(p)
    if r.get("material"):
        try:
            return float(MAT.get(r["material"]).density)
        except Exception:  # noqa: BLE001
            pass
    return float(getattr(material, "density", 7.85) or 7.85)


def _fit2(a, b, W, L):
    """How many a×b rectangles fit on W×L (grid, either way round)."""
    if W <= 0 or L <= 0:
        return 0
    return max(int(W // a) * int(L // b), int(W // b) * int(L // a))


def need(p, q: dict, material=None, params: dict | None = None) -> dict:
    """What quote q needs of raw item p, in p's unit. Keys: fits, why, qty (needed), per (pieces per stock
    piece), each (mm³ of stock per part)."""
    r, unit = spec(p), (p.get("unit") or "pc").strip().lower()
    n = int(q.get("qty") or 1)
    rho = _density(p, material)
    out = {"fits": False, "why": "", "qty": 0.0, "per": None, "unit": unit}
    if q["process"] == "sheet":
        t = float(q.get("thickness") or 0)
        T = r["thickness"]
        if r["form"] not in ("sheet", "plate"):
            out["why"] = f"{r['form']} — a sheet / laser job needs sheet or plate"
            return out
        if T and abs(T - t) > max(0.1, TOL * t):
            out["why"] = f"{T:g} mm thick — the part is {t:.2f} mm"
            return out
        kerf = float((params or {}).get("kerf", 0.2))
        bw, bh = q.get("blank") or (0, 0)
        a, b = bw + 2 * kerf, bh + 2 * kerf
        each_mm3 = q["sheet_kg"] * 1e6 / rho if rho else 0      # nested blank, as the quote prices it
    else:
        dims = sorted((float(x) for x in q["stock_mm"]), reverse=True)     # stock block: long, mid, short
        L0, B0, C0 = dims
        f = r["form"]
        if f in ("plate", "sheet", "block"):
            T = r["thickness"]
            if T and T + 1e-6 < C0:
                out["why"] = f"{T:g} mm thick — the stock block needs {C0:.1f} mm"
                return out
            t_use = T or C0
            a, b = L0 + PLATE_KERF, B0 + PLATE_KERF
            each_mm3 = a * b * t_use
        elif f in ("round bar", "round tube"):
            D = r["diameter"]
            if D and D + 1e-6 < max(B0, C0):
                out["why"] = f"Ø{D:g} mm — the part needs Ø{max(B0, C0):.1f} mm"
                return out
            if f == "round tube":
                out["why"] = "tube — quote the part from bar or plate"
                return out
            Dd = D or max(B0, C0)
            cut = L0 + SAW_KERF
            each_mm3 = math.pi / 4 * Dd * Dd * cut
            a, b = cut, None
        else:                                              # flat / square bar, rect tube
            W, T = r["width"], r["thickness"]
            sec = sorted((W, T), reverse=True)
            if (sec[0] and sec[0] + 1e-6 < B0) or (sec[1] and sec[1] + 1e-6 < C0):
                out["why"] = f"{sec[0]:g} × {sec[1]:g} mm bar — the part needs {B0:.1f} × {C0:.1f} mm"
                return out
            if f == "rect tube":
                out["why"] = "tube — quote the part from bar or plate"
                return out
            cut = L0 + SAW_KERF
            each_mm3 = (W or B0) * (T or C0) * cut
            a, b = cut, None
    out["fits"] = True
    out["each_mm3"] = each_mm3
    if unit in MASS_KG:                                    # by weight
        out["qty"] = each_mm3 * n / 1000 * rho / 1000 / MASS_KG[unit]
    elif unit in LENGTH_MM:                                # by length: bars, or strips of plate / sheet
        if b is None:
            out["qty"] = a * n / LENGTH_MM[unit]
        else:
            W = r["width"]
            rows = max(1, int(W // b)) if W else 1
            out["qty"] = math.ceil(n / rows) * a / LENGTH_MM[unit]
    elif unit in ("sheet", "pc"):                          # whole pieces of the stock size
        if b is None:
            Lst = r["length"]
            if not Lst:
                out.update(fits=False, why="no stock length set — needed to count bars")
                return out
            per = int(Lst // a)
        else:
            per = _fit2(a, b, r["width"], r["length"])
        if per < 1:
            out.update(fits=False, why="the piece is bigger than one stock " + ("sheet" if unit == "sheet" else
                                                                                  "piece"))
            return out
        out["per"] = per
        out["qty"] = float(math.ceil(n / per))
    else:
        out.update(fits=False, why=f"unit '{unit}' — use lb, kg, ft, in, m, mm, sheet or pc")
        return out
    out["qty"] = round(out["qty"], 3)
    return out


def needs(inv: Inventory, q: dict, material=None, params: dict | None = None) -> list[dict]:
    """Every raw item of the quote's material: fits, need, on hand, left after, short, cost (CAD)."""
    rows = []
    for p in items(inv):
        if not matches(p, q.get("material", "")):
            continue
        nd = need(p, q, material, params)
        have = num(p.get("currentStock"))
        cost_each = inv.to_cad(num(p.get("unitCost")), p.get("unitCostCurrency")) if hasattr(inv, "to_cad") \
            else num(p.get("unitCost"))
        rows.append({"part": p, "id": p["id"], "name": p["name"], "desc": describe(p), "unit": nd["unit"],
                     "fits": nd["fits"], "why": nd["why"], "need": nd["qty"], "per": nd["per"], "on_hand": have,
                     "left": round(have - nd["qty"], 3), "short": round(max(nd["qty"] - have, 0), 3),
                     "cost_each": cost_each, "cost": round(nd["qty"] * cost_each, 2) if cost_each else None,
                     "below_reorder": nd["fits"] and num(p.get("reorderPoint")) > 0 and
                     have - nd["qty"] <= num(p.get("reorderPoint"))})
    # fits first, then enough on hand, then cheapest for this job (units differ, so cost is the common measure)
    rows.sort(key=lambda r: (not r["fits"], r["short"] > 0, r["cost"] is None, r["cost"] or 0))
    return rows


def with_stock_cost(q: dict, cost: float, margin_pct: float) -> dict:
    """The quote re-priced with material at the DIMS stock cost."""
    q = dict(q)
    q["material_cost"] = float(cost)
    q["subtotal"] = q["machine_cost"] + q["material_cost"]
    q["margin"] = q["subtotal"] * margin_pct / 100
    q["total"] = q["subtotal"] + q["margin"]
    q["unit"] = q["total"] / max(1, int(q["qty"]))
    q["material_source"] = "DIMS stock"
    return q


def use(inv: Inventory, part_id: str, qty: float, note: str) -> str:
    """Take the raw material out of stock (usage, logged). Returns the transaction id."""
    if qty <= 0:
        raise ValueError("Nothing to use")
    return inv.record(part_id, "usage", round(float(qty), 3), note)
