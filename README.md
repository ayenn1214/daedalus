<p align="center">
  <img src="docs/logo.png" width="140" alt="Daedalus logo">
</p>

<h1 align="center">Daedalus</h1>

<p align="center">
<b>From sketch to shop floor.</b> Parametric CAD, simulation, CAM, circuits and inventory in one desktop app,<br>
with an AI engineer built in.
</p>

<p align="center"><b>v3.2.5</b> · Windows (also runs on Linux/macOS) · <a href="#version-history">Version history</a></p>

<p align="center">
<a href="https://github.com/ayenn1214/daedalus/releases/latest"><img src="https://img.shields.io/github/v/release/ayenn1214/daedalus?label=download&color=0B3B36" alt="Latest release"></a>
<a href="https://github.com/ayenn1214/daedalus/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/ayenn1214/daedalus/tests.yml?label=tests" alt="Tests"></a>
<img src="https://img.shields.io/badge/python-3.11-12504A" alt="Python 3.11">
<a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-E58A2E" alt="GPL-3.0"></a>
</p>

<p align="center"><img src="docs/screenshot.png" width="860" alt="Daedalus main window"></p>

Daedalus takes a small manufacturer from the first sketch to the parts on the shelf. The same model drives the
simulation, the drawing, the toolpath, the laser nest, the bill of materials and the purchase order — nothing is
re-typed. **Icarus**, the built-in copilot, builds parts, circuits and inventory records with the same tools you use,
as editable history.

**[Download for Windows](https://github.com/ayenn1214/daedalus/releases/latest)** ·
[Install guide](docs/INSTALL.md) · [Features](docs/FEATURES.md) · [DIMS](docs/DIMS.md) · [Icarus and AI apps](docs/AI.md) ·
[CAD Link and shop floor](docs/INTEGRATIONS.md) · [Development](docs/DEVELOPMENT.md)

---

## What's inside

| | |
|---|---|
| 📐 **Parametric CAD** | Constrained sketches, 3D sketches, 40+ features, surfaces, configurations and equations, sheet metal with flat patterns, assemblies with standard, advanced and mechanical mates. |
| 🏗️ **Frames and weldments** | Members along 3D sketches, AISC / CSA / EN HSS sizes, mitres and copes, gussets, AWS weld beads and symbols, cut lists with weights. |
| 🔬 **Simulation** | FEA (static, frequency, buckling, thermal, fatigue, harmonic), assembly FEA with bolts, drop tests, CFD through the ports you pick, MuJoCo physics, topology optimisation. |
| 📄 **Production drawings** | ISO and ASME sheets, sections, GD&T, drawing numbers, revision tables, a drawing for every component in one click. PDF, DXF and DWG. |
| 🛠️ **Manufacturing** | Auto CAM and G-code (Fanuc, Haas, Siemens, LinuxCNC, GRBL), backplot, quoting with raw material from stock, **laser nesting** on your own sheets, programs sent straight to the machine. |
| 🔌 **Circuits** | Schematic, simulation (DC, transient, AC, a simulated Arduino), PCB with autorouter and Gerbers, the board as a 3D solid. |
| 📦 **DIMS inventory** | BOM to project, stock, shortages, purchase orders, production, team server with roles, and **DIMS Mobile** on the shop floor with QR bin labels. |
| 🤖 **Icarus copilot** | Describe a part or a circuit and it builds it. Runs free on local models, or on Claude, ChatGPT or Gemini. One prompt is one undo step. |
| 💬 **Claude Desktop and AI apps** | Claude Desktop, ChatGPT / Codex, Gemini CLI, Cursor, VS Code and LM Studio get 180+ Daedalus tools and work in your open window. |
| 🔗 **Works with your CAD** | CAD Link to SolidWorks, Fusion, Rhino, Inventor and Solid Edge; Onshape, KeyCreator, Mastercam, SolidWorks PDM and Vault. |
| 📏 **Units for the shop** | SI, US customary and ft-in fractions. Type `3' 4-1/2"`, `25 mm + 2` or `4/12` into any field. |
| 🧩 **Plugins and scripting** | Python plugins, a macro recorder and a Python console with the part and the inventory loaded. |

<table>
<tr>
<td align="center" width="50%"><img src="docs/circuits.png" width="410"><br><sub>Circuits with the Icarus copilot</sub></td>
<td align="center" width="50%"><img src="docs/nesting.png" width="410"><br><sub>Laser nesting on a 4×8 plate from stock</sub></td>
</tr>
</table>

<table>
<tr>
<td align="center"><img src="docs/sketcher.png" width="270"><br><sub>Constrained sketcher</sub></td>
<td align="center"><img src="docs/sketch3d_frame.png" width="270"><br><sub>3D sketch → frame</sub></td>
<td align="center"><img src="docs/assembly.png" width="270"><br><sub>Mates and motion</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/v09_static.png" width="270"><br><sub>Static FEA</sub></td>
<td align="center"><img src="docs/v09_flow.png" width="270"><br><sub>CFD flow</sub></td>
<td align="center"><img src="docs/v10_topology.png" width="270"><br><sub>Topology optimisation</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/v11_sheetmetal.png" width="270"><br><sub>Sheet metal</sub></td>
<td align="center"><img src="docs/v10_drawing.png" width="270"><br><sub>Production drawings</sub></td>
<td align="center"><img src="docs/v10_cam.png" width="270"><br><sub>CAM toolpaths</sub></td>
</tr>
</table>

---

## Get started

**Windows installer** — download **`DaedalusSetup-<version>.exe`** from the
[latest release](https://github.com/ayenn1214/daedalus/releases/latest) and run it. It brings its own Python, needs no
administrator rights, adds shortcuts and can set up Icarus's local AI. Windows may warn about an unknown publisher (the
installer isn't code-signed yet): *More info ▸ Run anyway*. Prefer a portable folder? Unzip
**`Daedalus-<version>-win64.zip`** and run `Daedalus.exe`.

**From source** (any OS, Python 3.11):

```bash
python3.11 -m venv .venv
source .venv/bin/activate          # Windows: py -3.11 -m venv .venv, then .venv\Scripts\activate
pip install -r requirements.txt
python -m daedalus                 # or: python -m daedalus part.daedalus
```

On Windows, `install.bat` does all of this and sets up Ollama with a model sized to your graphics card.

**Open only what you need** — modules without the CAD kernel start in about a second:

| Command | Opens |
|---|---|
| `python -m daedalus` | Everything (or your saved choice) |
| `--only 3d` · `--only sim` | Modelling, assemblies, CAM · simulation only |
| `--only drawing` · `--only inventory` · `--only circuit` | 2D drawings · DIMS · Circuits |

**Updates** arrive in the app. Help ▸ Update channel picks *Stable*, *Beta* or *Development*, and
Help ▸ Try a test version side by side runs a beta next to your install without touching it.
Details: [Install guide](docs/INSTALL.md).

---

## How it fits together

```
 Sketch ─▶ Part / assembly ─▶ Simulation        (FEA · CFD · physics · topology)
                    │
                    ├──────▶ Drawings            (ISO / ASME · every component · PDF / DXF / DWG)
                    ├──────▶ CAM · laser nest    (G-code ─▶ machine)
                    ├──────▶ Circuits · PCB      (Gerber ─▶ board as a 3D solid)
                    └──────▶ BOM ─▶ DIMS         (stock · orders · production · phone)

                 Icarus / Claude Desktop drive every step through the same 180+ tools
```

Files save as `.daedalus` (a JSON feature history). Formerly **Strata CAD**: `.strata` files open as before.

---

## Documentation

| Guide | Covers |
|---|---|
| [Install and update](docs/INSTALL.md) | Installer, source install, startup modules, setup check, update channels, side-by-side test versions, optional extras, uninstall |
| [Features](docs/FEATURES.md) | Modelling, weldments, units and measure, assemblies, simulation, drawings, PDF, circuits, CAM, quoting, laser nesting, file formats, interface, versions and release, keys and mouse, tips |
| [DIMS](docs/DIMS.md) | Team server, part numbers, BOMs, projects, production, purchase orders, bins and labels, DIMS Mobile, raw material, supplier catalogs, Microsoft 365, accounting |
| [Icarus and AI apps](docs/AI.md) | Icarus engines (Ollama, OpenAI-compatible, Claude, your Claude / ChatGPT / Gemini plan), Claude Desktop, other AI apps |
| [CAD Link and shop floor](docs/INTEGRATIONS.md) | SolidWorks, Fusion, Rhino, Inventor, Solid Edge, Onshape, KeyCreator, Mastercam, PDM; machines, 3D printers, labels |
| [Development](docs/DEVELOPMENT.md) · [Plugins](docs/PLUGINS.md) | Architecture, plugins, macros, Python console, tests, releases |

---

## Development

```bash
pip install pytest
QT_QPA_PLATFORM=offscreen pytest -q tests/     # 749 tests, ~8 min
```

GitHub Actions runs the suite on every push. To add a feature, write one class in `daedalus/core/`: it shows up in
the Inspector, the file format and Icarus's tools. See [Development](docs/DEVELOPMENT.md).

**Design rule:** the workflow is familiar, but the naming, layout, visuals and file format are Daedalus's own. No
SolidWorks code, icons, assets or trade dress are used — don't add any.

---

## Roadmap

- Live link to game engines (Godot / Unity): meshes, joints from mates, colliders.
- Contact (no-penetration) FEA and nonlinear materials.
- 3D adaptive CAM.
- Background rebuild with progress for heavy parts.
- Selection-aware prompts ("fillet these"); 3D doodle for frame layouts.
- Code-signed Windows installer.

---

## Version history

<details>
<summary><b>Every release, newest first</b> (release notes and the user guide are on the <a href="../../releases">Releases</a> page)</summary>

| Version | Highlights |
|---|---|
| **3.2.5** | DIMS Mobile scanner: reads through fine stripes and texture (moiré) by also trying a softened picture, smaller square so the phone is held far enough to focus, message and Photo / Close buttons at the top where browser toolbars can't cover them |
| **3.2.4** | DIMS Mobile scanner rebuilt for iPhone: reads only the square at full camera resolution (jsQR where Safari has no barcode reader, ZXing for vendor barcodes), readers bundled so it works on the shop Wi-Fi, continuous focus, Photo button reads a still from the phone's own camera · Scan shortcut (long-press the home-screen icon, or #scan) opens straight into the scanner · Bin labels warn when QR codes aren't links and set the DIMS Mobile address in one click (GitHub Pages or this PC); shorter QR links |
| **3.2.3** | DIMS Mobile scanner: reads only the code inside the square (nearest its middle when several labels are in view), waits for the camera to settle and locks after a steady half-second read — yellow while holding, green and a buzz when it locks |
| **3.2.2** | Bin labels: every inch part in blue (UNC, UNF and washers alike), metric in red · Pick which bins to print — Print ticks, filter by serial / rack / part, Tick / Untick shown, what's in each bin; Label button on each bin in Locations · Bin sections read B, M, F top to bottom on labels, Locations, binning list, bin pickers and DIMS Mobile |
| **3.2.1** | Bin labels redesigned: small QR in the bottom right, size × length large and bold, F: / M: / B: lines (front, middle, back) on every bin label at one text size, 10 blank circles to mark by hand, metric in red and inch-only parts in blue, SAE dropped · Label border per bin · W bins: bordered bins out of the numbering with their own W number (A2-W01) · Bin sections shown as F / M / B everywhere (stored a / b / c unchanged) · Home and Open Recent: Remove missing · Manufacture checks renamed Draft angle / Wall thickness / Clear analysis |
| **3.2.0** | Laser nesting: sheet cut profiles from the flat pattern, true-shape placement on raw sheet (DIMS stock or standard sizes), sheet-size optimisation, remnant, cut order with lead-ins, DXF / G-code, use stock · Circuits: Icarus co-pilot (Ctrl+I) builds, wires and simulates the open circuit · New Modules menu; duplicates removed from menus and toolbar; Open Recent de-duplicated · Help ▸ Update channel (Stable / Beta / Development) and Try a test version side by side · Shortcuts: Circuits Ctrl+Alt+E, Search commands Ctrl+K |
| **3.1.9** | Raw material in DIMS (Settings toggle; Raw Material part type with form, material, grade, stock size, unit lb/kg/ft/in/m/mm/sheet/pc) used by Quote: needed, on hand, left after, short, cost, price from stock, use from inventory · Windows taskbar shows the Daedalus logo (window identity, relaunch for pins, multi-size .ico) |
| **3.1.8** | DIMS: assign fasteners to bins from Locations (per bin, or every fastener with a Bin column); Projects section on the part form (new and existing parts, qty per unit); bin lock (a locked bin takes no new parts — desktop and DIMS Mobile); bin labels list every part's name |
| **3.1.7** | Remove copies of Daedalus (find every install, folder, checkout, pip package and download; Recycle Bin; --remove-copies) · Label sheets for office printers (Avery 5163 10 per sheet, L7173, 5160/5161/5162/5164/5167, L7160/L7163/L7165/L7651; start part-way into a sheet) · DIMS Mobile: label QR links open the part or bin from any phone camera; scanned part shows projects using it and its bin; editors add, edit and delete bins and put / move / remove parts (search or scan) |
| **3.1.6** | Drawings for all components: a detail drawing per subassembly and distinct part from the assembly (numbered from drawing numbering, parts in their own frame, subassemblies with balloons and their own parts list, QTY per assy, auto sheet size, flat-pattern sheets, one drawing with a sheet each, replace, PDF export); Drawing ribbon All parts, New menu, Objects panel right-click, Icarus component_drawings |
| **3.1.5** | Circuits module: own startup module (--only circuit) in the light window, no CAD kernel; .dcircuit files (new, open, save, import into / export from a model); Home ▸ New circuit and Open circuit, Circuits filter in Recent; File ▸ New circuit / Circuits… / Open circuit file; Electrical tab hidden when the module is off |
| **3.1.4** | Circuit maker: schematic capture (55 parts, ERC, BOM, SPICE), simulation (DC op point, transient, AC; diodes, BJTs, MOSFETs, op-amps, regulators), PCB (auto-place, autorouter, DRC, Gerber + Excellon), board as a 3D solid; PCB size optimiser; simulated Arduino Uno/Nano running sketches in the transient sim with Serial monitor; circuit ↔ DIMS (part links, stock check, create missing, project allocation) and 3D (outline from sketch, mounting holes, mount on a face with standoffs, PCB in model BOM) |
| **3.1.3** | Weld on picked edges: dialog with all 16 AWS A2.4 weld types, presets, live symbol, field guide, edge check (D1.1 minimum fillet); solid fillet beads; groove welds cut the joint prep and fill with bead and crown (show welded / joint prep); contour shapes the bead; intermittent welds per AWS (weld at each end); weld tools follow document units (fractional inches, per-measurement units); DIMS: delete a project, optionally with its parts |
| **3.1.2** | Fix: 3.1 didn't start on Python 3.11 (the installer's version) — two f-strings rewritten; tests now run on 3.11 |
| **3.1.1** | Fix: matplotlib added to the requirements (configuration previews, shaded drawing views, lasso select) — the updater installs it |
| **3.1.0** | Weldments: pierce points, custom profiles, per-corner mitre / butt, simple and coped trims, end-cap options, polygonal gussets, weld beads with symbols and weld table, cut-list editor, As Welded / As Machined · Assemblies (new Assembly menu): display states, visualization, hole / sketch / curve / chain patterns, collision moves, clearance and hole-alignment checks, MateXpert, new mates, copy with mates, replace, external references, Mate Controller, mate references, advanced selection, large-assembly mode, envelopes, smart fasteners, assembly cuts · Configurations (new Configure menu): derived configurations, design-table editor with Excel, Configuration Publisher, Defeature, SpeedPak, BOM types, sensors, templates, Pack and Go · Interface: tree folders / tags / freeze bar, command search, S bar, gestures, linked views, lasso and vertex select, video recording, appearances and decals, zebra and curvature · Drawings: hole / bend / design tables, weld symbols, datum targets, revision clouds, balloon stacks, crop / rotate / relative / alternate views, print to scale |
| **3.0.47** | DIMS Mobile: the phone / tablet app (Home, Parts with scanning, Build with kits, Buy with reorder / receive / purchase orders, Chat) with binning (bins, bin counts, put-away of received orders) — served from your PC over Wi-Fi (Tools ▸ Shop floor ▸ DIMS Mobile on your phone) or GitHub Pages · Drawings: Dimension all (ordinate dimensions to every feature, radius / slot / hole callouts, centre lines) · Fix: arcs inflated a view's overall dimensions · DIMS speed on large inventories (duplicate check, tables build rows as you scroll) · Windows installer and Daedalus.exe (release workflow) |
| **3.0.46** | Plugins: Python plugins (folder or pip) add commands, ribbon buttons, features, importers / exporters, DIMS reports, AI tools and event handlers; Tools ▸ Plugins manager with a crash guard; --new-plugin scaffold · Macro recorder and Python console · Onshape, KeyCreator, Mastercam hand-off, SolidWorks PDM / Autodesk Vault · CNC machines (Fanuc FOCAS, LinuxCNC, DNC) with status into production · 3D printing (slicers, OctoPrint / Moonraker) · Zebra / Brother QR labels · Digi-Key and Mouser APIs, vendor price files · shipment tracking (UPS, FedEx, Canada Post) · Uninstall (Help ▸ Uninstall Daedalus…, --uninstall) · Fix: PO PDF company block no longer overlaps the Vendor / Ship To boxes |
| **3.0.45** | Fix: the cryptography package is now a requirement (McMaster-Carr client certificates; GitHub test runs pass again) — existing installs get it with this update · Catalog lookup says to run Setup check if it's missing |
| **3.0.44** | Icarus engines: Claude, ChatGPT and Gemini on your own plan (Claude Code, Codex, Gemini CLI), any OpenAI-compatible server (GPT, LM Studio, Jan, OpenRouter…), Ollama with any model (prompted tools, thinking, Models… manager) · Connect AI apps (ChatGPT desktop / Codex, Gemini CLI, Claude Code, LM Studio, Cursor, Windsurf, VS Code) · DIMS: request-for-quote emails and Quotes, McMaster-Carr catalog lookup and price refresh · Versions and release (check in, compare, review, revision letters, release package) · Microsoft 365: Teams alerts, OneDrive workbook pull / push · Accounting link (QuickBooks Online / Xero, off by default) · Compute: CUDA flow on NVIDIA graphics cards, multithreaded CPU, GPU / PARDISO solves |
| **3.0.43** | Fix: Create PO… on fresh installs (reportlab and Pillow added to the requirements; existing installs get them with this update) · GitHub test runs no longer fail on a crash at shutdown after every test passed |
| **3.0.42** | README brought up to date with every feature through 3.0.41: Claude Desktop and the CAD Link bridge, DIMS projects / orders / production / purchase orders / team chat, CFD through chosen openings, working drawings (sheet formats, dimensioning standards, sections, notes, drawing numbers), Settings, themes, Icarus on Ollama, PDF tools |
| **3.0.41** | Working drawings: sheet formats (ISO 5457, ASME Y14.1, Compact or your own — margins, zones, title block rows and cells, labels, logo; saved as templates; custom sheet sizes) with a full title block (drawn / checked / approved / issued with dates, projection symbol, tolerances, finish, units, mass, CAD and file names) · dimensioning standards (ISO 129, ASME Y14.5 inch / metric / dual, DIN 406, JIS, BS 8888): decimal sign, leading / trailing zeros, unidirectional text, DMS angles, dual, reference, not-to-scale and incomplete dimensions, chain / baseline sets · numbered notes with templates · customisable drawing numbers (XXXXX.AA.BB…) in the title block and parts list · half, offset, aligned, removed, revolved and broken-out sections, cutting-plane arrows, hatching by material, fasteners left uncut · oblique views · explode lines · Flow: streamlines start at the chosen inlet |
| **3.0.40** | Flow: choose where the flow enters and leaves — Find openings lists the part's ports and bores, pick the inlet (e.g. a side port) and outlets (or all the others), results show the flow split per outlet · Claude Desktop ⇄ CAD Link: Claude works in SolidWorks / Fusion / Inventor / Solid Edge / Rhino alongside Daedalus and DIMS and moves parts and BOMs between them (sw_open_file, sw_insert_file, daedalus_open(cad=…)) · Material window shows property values again |
| **3.0.39** | Settings window (File ▸ Settings…, Ctrl+, · gear in CAD Link): every setting in one place — General, 3D view, Sketch, Units, Icarus, Claude Desktop, DIMS, Company profile, Folders, CAD Link, Updates, Advanced · search finds any setting · changes apply as you make them · reset per section · export / import all settings (keys and tokens never exported) · Ollama Test connection and recommended model |
| **3.0.38** | Claude Desktop: Connect finds the settings of newer installs (AppData\Local\Claude-Data\<id>) · edit the settings file by hand in the Connect window (path, contents with a JSON check, Insert Daedalus entry, Save with backup) · Choose settings file… · Copy settings |
| **3.0.37** | Claude Desktop: Help ▸ Connect to Claude Desktop… gives Claude Icarus's tools (3D modelling + DIMS) — parts build live in your window, one undo step per request, Claude can open Daedalus · Updates: the update window shows what's new in every version since yours |
| **3.0.36** | Icarus on Ollama: checks Ollama is running and the model is downloaded before sending (clear message instead of spinning) · replies stream with progress and elapsed time · tells you when the model runs on the CPU · bypasses the system proxy · keeps the model loaded · 16k context · model recommended by graphics-card memory (setup check, installer) |
| **3.0.35** | Projects: parts inside a project part's BOM (weldment pieces, sub-weldments, assembly parts — any depth) are on that project; a weldment used by several projects is the same part on all of them · Unassigned lists only parts on no project · project column and filters follow · demand unchanged · Fix: production completion dates use your local day (evening completions were dated the next day) |
| **3.0.34** | Parts ▸ Components (renamed from Parts): the Sort box works again (it could crash the page), and clicking a column header sorts by it (numbers by value) |
| **3.0.33** | Speed: team-server saves go up in the background (several records at once, kept-open connections) so the window never waits for the server · lookups worked out once per page build · Parts sub-tabs built when opened · the Shift-click link check only runs while DIMS is on screen · Fix: table rows no longer stay extra tall |
| **3.0.32** | Dashboard: company profile card — Edit company profile… and Create PO… for any vendor (+ Part… adds inventory parts with the vendor's part number and price, + Line for free lines) · Part profile: 3D view is a compact panel beside the top of the form (View ▾ / Orient ▾) |
| **3.0.31** | Orders: each line configured when added — qty per unit of the project's top-level MFG parts (weldments and parts not in one) plus custom options; Edit options… moved here from Projects · Part profile: 3D model wireframe beside the form · Orient ▾: turn a model that was drawn with another axis up (saved with it) · Buy List ▸ Create PO…: purchase order PDF per vendor with your company details and logo (PO settings, or fill from an existing PO PDF), PO numbering, editable lines, parts marked as ordered |
| **3.0.30** | Project Profile: 3D model edges drawn light on dark viewports (Black / Sith / Midnight themes) so the model is visible |
| **3.0.29** | Project Profile (Projects ▸ Profile): 3D preview of the linked STEP/STL (drag to turn, Iso / Front / Top / Right) with overall size, total weight and approx budget rolled up through the BOM with coverage, longest lead, options with what each adds, vendors with open POs, breakdown by type, assemblies with drawing rev status, production and drawings needing a look |
| **3.0.28** | Projects ▸ Unassigned: right-click one or several parts → Assign to project / + New project…, qty per unit asked once, with Undo |
| **3.0.27** | Activity Log ▸ Updates: every part profile change (who, when, field old → new) from the server's audit trail or the file's updates log · Parts: parts changed in the last 7 days highlighted (bold until you open them, changes in the tooltip) |
| **3.0.26** | Part profile: Update button on revision warnings (file changed → same or next revision; newer Rev in the folder → switch to it; rev mismatch → take the file's letter) |
| **3.0.25** | DIMS chat: direct messages and group chats (members only, enforced on the server) · tabs in work order (Projects → Parts → Orders → Production → Reorder → Time-Phased → Vendors → Finishing → Locations) · Read drawings: whole folders, newest Rev only, bulk tick / select, projects for new parts · revisions checked in automatically, no false 'changed' from Dropbox · file links saved as ~/… so they open from everyone's folder · revision history on every part · profile Save / Revert / Delete under the last field |
| **3.0.24** | DIMS Read drawings… (title block, BOM, revisions and notes from drawing PDFs, matched to parts by part number; pick what goes into the profile) · Projects: Weldments Nested / Flat / Hidden, straight connected tree lines · Chat pops out into its own window (remembered, keep on top, dock back) |
| **3.0.23** | PDF: open PDFs natively (File ▸ PDF, File ▸ Open, command line, drag-drop, `--pdf` window + Start-menu shortcut) · combine, reorder, rotate, delete, duplicate, blank pages, extract, split · mark-ups (text, highlight, box, arrow, line, pen, cover, signature) saved into the pages · undo, find, zoom, print |
| **3.0.22** | Crash reports (saved + shown once; Email report, details, copy, Report… pre-filled; hard crashes offered at next start; Help ▸ Crash reports folder…) · DIMS user guide rewritten for every tab, scrollable · Projects: Qty/Unit boxes all the same size, Unit Cost right-aligned |
| **3.0.21** | Project customizer (pick-one options e.g. 1006 / 1308 / short, add-ons e.g. 4th beam; configurations on orders, production, kits, BOM export, finishing) · Finishing tab: Zinc Plating ($/lb × weight) and Powder Coating (reused quotes), Excel export · Row actions as icons with hover labels · Projects: Collapse / Expand all · Fix: Job Order & Kit Build doing nothing · Part profile spacing · Running app checks for updates every 2 h |
| **3.0.20** | Projects: weldment as one row with its parts inside (├─ / └─) · Job Order & Kit by project: kit split into Fasteners / Purchased (bin items) / Other, MFG on a toggle · plain-text material / finish no longer crashes Job Order / Material Needs |
| **3.0.19** | Fix: crash when folding a weldment in Projects (also Where Used / production inbox double-click) · Updater reads the version from the released code (no update loop when a release is tagged on older code) |
| **3.0.17** | Project BOM window (MFG hierarchy, fasteners, purchased, buy list; copy as table; Excel export) · Export Projects… · Reorder Buy List view (copy / export) · Projects: weldments nested (fold ▾ / ▸) or flat |
| **3.0.16** | Chat: Shift-click anything in DIMS (rows and labels resolve to part / project / vendor / bin / order links, otherwise quoted) · team-server chat timestamp fixes · Projects: one table per project with type header rows |
| **3.0.15** | DIMS team chat with Shift-click item links (rarity colours, live hover card, click to open) · Production Dates card with typed dates (11/20, fri, +10, 2w) and calendar · Projects grouped into MFG / Purchased / Fasteners / Other |
| **3.0.14** | Ribbon: tabs filled on first show start at the Model tab's height with an icon + label floor, re-measured after styling (Windows showed clipped / empty strips) |
| **3.0.13** | DIMS Part Numbers merged into Part Profile: + New Part reserves the next number for a prefix and opens a blank profile inline; registry as a Part Numbers list beside Parts; Add Part removed from the Parts tab · Shop quote cost labels |
| **3.0.12** | DIMS Part Profile search filters: text (all words), type, project, vendor, part-number prefix, structure, stock |
| **3.0.11** | DIMS Part Profile: part list on the left (Part No., Description, Project, Used In, find box), editable profile on the right |
| **3.0.10** | DIMS: Parts list and Part Profile on separate tabs (double-click / Enter opens the profile) |
| **3.0.9** | Ribbon tabs (Surfaces, Features, …) no longer show an empty strip · sketch toolbar wraps onto more rows instead of scrolling · Close part (Ctrl+W, Close button by Home) |
| **3.0.8** | DIMS: Orders (PO, name, projects; confirm → demand + production; logged change orders) · Production inbox (unread per person, fab PO, PO checklist by vendor for fasteners / powder coat / zinc / purchased with Yes / No / Not needed and split POs, finish estimate) · projects describe one unit · Parts + Engineering in one tab with an editable profile pane, components as their own rows, select all · received qty confirmed and locked, changes logged · fastener grade / material / finish · Icarus Kill (Esc, Esc), history repair, orders / production / calculators in DIMS |
| **3.0.7** | DIMS Reorder: filter by part type (manufactured / fasteners / purchased); Export List follows every filter |
| **3.0.6** | DIMS: part numbers shown in front of names in Parts and Reorder · same name + different part number = different parts (duplicates, import, SolidWorks / CAD BOM matching, Icarus) · weldment Components can name parts by number |
| **3.0.4** | SolidWorks Link: Review for DIMS (every BOM level vs inventory, shop-structure numbers for new parts, profiles + BOMs + project allocation, PartNo / DIMSId written back), Icarus in Link gets the BOM review and every DIMS tool · DIMS tables adjust like a spreadsheet (drag / double-click column edges, right-click autofit / width / hide, row numbers and row height, spacing, grid lines, text size) · reliable restart after updates and theme changes |
| 3.0.3 | Reorder and Shortages merged: one Reorder tab with every project shortage and every part at its reorder point, a Why column and competing projects · Icarus accepts Excel / CSV and PDF attachments (attach or drop), reads long sheets on demand and imports vendors, prices, parts or stock counts with a preview first |
| 3.0.2 | Themes: Light, Rangate Blue and Rangate Blue Light (RAL 5003 Sapphire blue), Midnight, Sith (red on black); View ▸ Theme in the inventory-only window too |
| 3.0.1 | Vendors: shop categories (Manufacturing/Machining, Parts Supplier, Raw Material, One-Stop …) and status, second contact / phone, area, full company name; every category shows on the Vendors tab; vendor import matches existing short names |
| 3.0.0 | **DIMS (Daedalus Inventory Management System) as an MRP-lite:** part-number registry (C10/C20/C30, P00–P04, 1000-001), item profiles with vendor options and lead times, BOM workbench with raw material and finishing, job orders split into one PO draft per vendor, kits and pick lists, material needs, time-phased incoming / projected stock / order log · team server on Supabase (per-record sync, roles, audit trail) · weekly Excel backup reminder · analytics (trends, cost, vendor prices, production history) · binning list · discontinued parts · MFG revision check · part thumbnails · Icarus inside DIMS · auto-update from GitHub · startup modules (3D / sim / drawings / inventory) · bug reports |
| 2.9.0 | Unit systems (SI, US customary, construction ft-in), any-unit input, unit converter · Measure panel (points, entities, bodies) · HSS builder (AISC, CSA, EN, custom) · cut-list weights |
| 2.8.2 | Speed: edits on large models 6–15× faster (300 parts: edit 1.34 s → 0.09 s, undo 1.35 s → 0.10 s), redraw 230 → 25 ms, faster start-up |
| 2.8.1 | Design Data: 27 calculators + searchable handbook library |
| 2.8 | Configurations and equations · subassemblies and component patterns · curves, helix, spring, modelled threads · fillet/chamfer/extrude options · GD&T, ordinate dims, revision table, auxiliary and broken views · advanced and mechanical mates · miter flange, sketched bend, convert, forming tools · surfaces |
| 2.7 | Full sketch entity set (rectangle/slot/arc/ellipse/conic/spline flyouts, text, equation curves) and sketch tools |
| 2.6 – 2.6.2 | FXAA and big-model speed-ups · floor grid · sidebar islands · Icarus name and logo · Rhino, Inventor and Solid Edge links · Windows installer and setup check · sketch-plane chooser |
| 2.5 – 2.5.1 | Auto CAM · canvas selection filter and hover highlight · teal accent |
| 2.4 – 2.4.3 | Native quoting and machine schedule · G-code backplot · Siemens post · canned cycles · adaptive toolbars · up-axis on import · SolidWorks part names in STEP |
| 2.3 – 2.3.4 | Display modes · SolidWorks-style selection and mouse · view wheel · section view · face and edge selection drive fillet/chamfer/shell · CAD Link reconnect and diagnostics |
| 2.2 | Large STEP files in the background (36 MB / 1,620 parts in ~15 s), mesh cache · 40 % faster start-up · Home screen · autosave and recovery |
| 2.1 | Fusion link · two-way SolidWorks ⇄ Fusion transfer |
| 2.0 | SolidWorks Link: BOM and inventory, library, copilot, δ hotbar, round trip |
| 1.12 | Local copilot on Ollama |
| 1.11 | Import hub |
| 1.10 | Rotate, turntable, orient, drop to floor |
| 1.9 | Full design tree |
| 1.8 | δ tool hub · Claude panel toggle |
| 1.7 – 1.7.2 | Black theme · incremental rebuild and vectorised snapping |
| 1.6 | Dark interface, Phosphor icons |
| 1.0 | Reference geometry, loft/rib/draft/thread · sheet metal · parts library, hole wizard, BOM · 2D drawings and DXF/DWG · CAM and G-code · assembly FEA, drop test, topology |
| 0.9 | Materials · FEA (static, modal, buckling, thermal, fatigue, harmonic) · CFD |
| 0.8 | Rigid-body physics |
| 0.7 | Import/export: STEP assemblies, IGES, meshes, DXF, SolidWorks bridge |
| 0.6 | Multiple objects, mates, constrained motion |
| 0.5 | Layers |
| 0.4 | Doodle / photo to model |
| 0.3 | 3D sketch, sweep, frames with cut list |
| 0.2 | Constrained 2D sketcher |

</details>

---

## License

Copyright © 2026 Ankur Narula.

Daedalus is free software: you can redistribute it and/or modify it under the terms of the **GNU General Public
License v3.0 or later** — see [LICENSE](LICENSE). It comes with no warranty.

Daedalus builds on these open-source packages, which keep their own licenses:

| Package | License |
|---|---|
| python-solvespace (sketch solver) | GPL-3.0-or-later |
| gmsh (FEA meshing) | GPL-2.0-or-later |
| PySide6 / Qt | LGPL-3.0 |
| build123d, OCP | Apache-2.0 |
| OpenCASCADE | LGPL-2.1 with exception |
| MuJoCo | Apache-2.0 |
| VTK, SciPy, numba, shapely, scikit-fem | BSD |
| ezdxf, openpyxl, qtawesome (Phosphor icons), CoACD, svgelements, anthropic | MIT |

SolidWorks, Fusion, Rhino, Inventor, Solid Edge, Unity, Mastercam and AISC are trademarks of their respective
owners; Daedalus is not affiliated with them.

