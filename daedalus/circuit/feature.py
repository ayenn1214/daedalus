"""The 3D board as a model feature: a snapshot of the circuit (board, placements, routing) built into a solid."""
from __future__ import annotations

import json

from ..core.pcb_feature import NEW_TYPES, PcbBoard  # noqa: F401



def board_to_model(doc, circuit, what: str = "both", copper: bool = True, object_name: str | None = None):
    """Add (or update) the board in its own object: 'PCB <circuit>'. Returns the feature."""
    from .model import Circuit
    c = circuit if isinstance(circuit, Circuit) else None
    if c is None:
        from .model import get_circuit
        c = get_circuit(doc, circuit)
    data = json.dumps(c.to_dict())
    for f in doc.features:
        if f.TYPE == "pcb_board" and f.params.get("circuit") == c.name and f.params.get("what") == what:
            doc.edit(f.name, {"data": data, "copper": copper})
            return doc.get(f.name)
    obj = object_name or f"PCB {c.name}"
    prev = doc.active_object
    if not doc.has_obj(obj):
        doc.add_object(obj, color="#2e7d32")
    doc.active_object = obj
    try:
        f = doc.add("pcb_board", {"circuit": c.name, "what": what, "copper": copper, "data": data})
    finally:
        doc.active_object = prev if doc.has_obj(prev) else obj
    return f
