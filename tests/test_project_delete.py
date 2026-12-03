"""Delete a DIMS project, optionally with its parts and sub-components."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from daedalus.inventory.model import Inventory, new_part  # noqa: E402


def inv_with_projects():
    inv = Inventory()
    a, b = inv.find_or_create_project("Orpheus stand"), inv.find_or_create_project("Cart")
    weld = new_part(name="Frame", partNumber="M10-0001", type="manufactured")
    piece = new_part(name="Rail", partNumber="M10-0002", type="manufactured")
    sub = new_part(name="Tab", partNumber="M10-0003", type="manufactured")
    piece["components"] = [{"partId": sub["id"], "qty": 2}]
    weld["components"] = [{"partId": piece["id"], "qty": 4}]
    servo = new_part(name="Servo SG90", type="purchased")
    bolt = new_part(name="M5 bolt", type="fastener")
    shared_sub = new_part(name="Bracket", partNumber="M10-0009", type="manufactured")
    keeper = new_part(name="Handle", partNumber="M20-0001", type="manufactured",
                      components=[{"partId": shared_sub["id"], "qty": 1}])
    inv.parts = [weld, piece, sub, servo, bolt, shared_sub, keeper]
    inv.set_allocation(weld, a, 1)
    inv.set_allocation(servo, a, 2)
    inv.set_allocation(bolt, a, 4)
    inv.set_allocation(bolt, b, 8)                       # shared with another project
    inv.set_allocation(shared_sub, a, 1)                 # also inside a part that stays (unassigned Handle)
    return inv, a, b


def test_plan_keeps_shared_parts():
    inv, a, b = inv_with_projects()
    plan = inv.project_removal_plan(a)
    gone = {p["name"] for p in plan["delete"]}
    kept = {p["name"]: why for p, why in plan["keep"]}
    assert gone == {"Frame", "Rail", "Tab", "Servo SG90"}
    assert kept["M5 bolt"] == "also on Cart" and kept["Bracket"].startswith("used in M20-0001")


def test_delete_with_and_without_parts():
    inv, a, b = inv_with_projects()
    assert inv.delete_project(a) == [] and len(inv.parts) == 7
    assert all(not inv.allocation(p, a) for p in inv.parts) and inv.project(b)
    inv, a, b = inv_with_projects()
    gone = inv.delete_project(a, with_parts=True)
    assert {p["name"] for p in gone} == {"Frame", "Rail", "Tab", "Servo SG90"}
    assert {p["name"] for p in inv.parts} == {"M5 bolt", "Bracket", "Handle"}
    assert inv.allocation(next(p for p in inv.parts if p["name"] == "M5 bolt"), b)


def test_icarus_tool_preview_and_delete():
    from daedalus.ai.dims_tools import DimsToolExecutor as DimsTools
    inv, a, b = inv_with_projects()
    from types import SimpleNamespace
    t = DimsTools(lambda: SimpleNamespace(inv=inv))
    t._commit = lambda *a, **k: None
    out = json.loads(t._dims_project_edit({"project": "Orpheus", "preview": True}))
    assert out["preview"] and len(out["parts_that_would_go"]) == 4 and len(out["parts_kept"]) == 2
    out = json.loads(t._dims_project_edit({"project": "Orpheus stand", "delete": True, "delete_parts": True}))
    assert out["deleted"] and len(inv.parts) == 3 and not any(p["name"] == "Orpheus stand" for p in inv.projects)
