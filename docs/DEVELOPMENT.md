<p align="center"><img src="logo.png" width="96" alt="Daedalus logo"></p>

# Developing Daedalus

Architecture, plugins, scripting, tests and the release procedure.

[← Back to the README](../README.md)

---

## Architecture

```
daedalus/
  core/        features.py (registry: PARAMS drive the Inspector, file format and AI tools) · features2/3.py
               (reference geometry, loft, threads, curves, surfaces) · features_hss.py · sheetmetal*.py ·
               sketch2d.py / sketch3d.py (SolveSpace) · assembly.py (mates, LM/Gauss-Newton solver) ·
               document.py + doc_v28.py (history, rebuild cache, undo, configs, equations, units) ·
               units.py · hss.py · measure.py · materials.py · standards.py · physics.py (MuJoCo) · selectors.py
  sim/         FEA (gmsh + scikit-fem), fatigue, CFD (LBM, numba; openings, inlet / outlets), assembly FEA, drop
               test, topology, studies
  drawing/     sheet model, HLR views and sections, annotations (GD&T, ordinate, revisions), practice.py (sheet
               formats, dimensioning standards, notes, drawing numbers, hatch patterns), Qt render, DXF/DWG/SVG/HPGL
  manufacturing/  CAM toolpaths + posts, Auto CAM, quoting, laser nesting, printability
  design/      machine-design calculators, reference library (BM25 search)
  io/          importers/exporters, background STEP reader, SolidWorks bridge
  stdparts/    standard parts library, metadata, similarity, where-used
  inventory/   DIMS model, file / team-server stores, configurations, purchase orders, CAD sync
  sw/ fusion/ rhino/   CAD Link backends and add-ins
  circuit/     circuits: schematic, simulation, PCB, Gerber / Excellon, simulated Arduino
  ai/          tool schemas + executor, agent loops (Ollama, OpenAI-compatible, Claude, your-plan CLIs)
  mcp.py · claude_link.py   Claude Desktop: MCP server, tool-server links (Daedalus and CAD Link), settings file
  ui/          main window, viewport, sketchers, panels, dialogs
```

To add a feature, write one class in `core/`. It then shows up in the Inspector, the file format and Icarus's tools.

## Plugins and scripting

- **Plugins** are Python files or folders in `Documents/Daedalus/plugins`, or pip packages with a `daedalus.plugins`
  entry point. They can add:
  - menu commands and ribbon buttons
  - features (with an Icarus tool each)
  - file importers and exporters
  - DIMS reports
  - Icarus / Claude Desktop tools
  - handlers for events: save, export, check-in, release, stock change, order placed / received, PO created and G-code sent
- **Tools ▸ Plugins…** turns plugins on and off; installs them from a file, a zip or pip; updates and removes them; and shows the log.
- **Crash guard:** a plugin that fails at start-up is turned off, with its error kept.
- **Start a plugin** with `python -m daedalus --new-plugin "Name"`, which writes a working example. See
  [docs/PLUGINS.md](docs/PLUGINS.md).
- **Macros** (Tools ▸ Macros): *Record* writes what you do to the part as Python (`doc.add("extrude", {...})`). This
  covers the ribbon, dialogs and Icarus alike. Replay is one undo step, and a macro can be bound to a key.
- **Python console** (Ctrl+Alt+P) has these names loaded:
  - `doc`: the part
  - `dims`: the inventory
  - `ui`: the window
  - `run(tool, args)`: any Icarus tool

  Each command that changes the part is one undo step.

## Tests

```bash
pip install pytest
QT_QPA_PLATFORM=offscreen pytest -q tests/     # 749 tests, ~8 min
```
GitHub Actions runs the suite on every push (`.github/workflows/tests.yml`).

**Design rule (not SolidWorks):** the workflow is familiar, but the naming, layout, visuals and file format are
Daedalus's own. No SolidWorks code, icons, assets or trade dress are used — don't add any.

## Releases

- Each release bumps the version in `daedalus/__init__.py`, `pyproject.toml` and the README, and adds a row to the
  README's version history (the updater reads that table for release notes).
- A **beta** is published by pushing the `beta` branch; users on the Beta channel, or running a side-by-side test
  copy, get it. Publishing a GitHub Release builds the Windows installer and zip.
