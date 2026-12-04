"""Circuit maker: schematic capture, circuit simulation, PCB layout and 3D boards inside Daedalus.

circuit.parts   — the part library (symbol, pins, footprint, simulation model, 3D body)
circuit.model   — a circuit (parts, wires, labels, board), nets, ERC, BOM, netlists
circuit.sim     — DC operating point, transient and AC analysis (modified nodal analysis, Newton–Raphson)
circuit.pcb     — footprints placed on a board, ratsnest, routing, DRC, Gerber / Excellon export
circuit.board3d — the board as a solid with component bodies, for the 3D model
"""
