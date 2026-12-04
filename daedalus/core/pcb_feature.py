"""The PCB board feature (see daedalus.circuit): a circuit snapshot built into a solid."""
from __future__ import annotations

import json

from .features import Feature, FeatureError, Param


class PcbBoard(Feature):
    TYPE = "pcb_board"
    LABEL = "PCB board"
    DESCRIPTION = ("A circuit's printed circuit board as a solid: FR-4 blank with drilled pads and vias, copper traces "
                   "and component bodies, placed at the object's origin (board lower-left corner, top face up). "
                   "Made from the Circuit workspace (PCB ▸ Board to 3D model); 'Update' re-reads the circuit.")
    INTERNAL = True
    HIDDEN = {"data"}
    PARAMS = [
        Param("circuit", "text", "", "Circuit name"),
        Param("what", "choice", "both", "board | components | both", ["both", "board", "components"]),
        Param("copper", "bool", True, "Show copper traces and pads"),
        Param("data", "text", "", "Circuit snapshot (JSON)"),
    ]

    def summary(self):
        return f"{self.params.get('circuit') or 'circuit'} ({self.params.get('what')})"

    def build(self, ctx):
        from build123d import Part
        from ..circuit.board3d import board_solid
        from ..circuit.model import Circuit
        if not self.params.get("data"):
            raise FeatureError("No circuit data: make the board from the Circuit workspace")
        c = Circuit.from_dict(json.loads(self.params["data"]))
        try:
            shape = board_solid(c, self.params.get("what", "both"), bool(self.params.get("copper", True)))
        except ValueError as e:
            raise FeatureError(str(e)) from e
        ctx.apply(shape if isinstance(shape, Part) else Part(shape.wrapped), "join", self.name)


NEW_TYPES = (PcbBoard,)
