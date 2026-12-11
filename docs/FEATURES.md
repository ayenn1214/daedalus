<p align="center"><img src="logo.png" width="96" alt="Daedalus logo"></p>

# Features

Everything Daedalus does, module by module.

[← Back to the README](../README.md)

---

### Modelling
- **Feature history:** rollback bar, suppress, reorder, rename (references follow), and per-feature error isolation.
  Incremental rebuild means only features from the edit point down re-run.
- **Sketcher:**
  - Entities: lines, rectangles (5 kinds), slots (4), circles, arcs, polygons, ellipses, conics, splines, points, text with property fields, equation-driven curves.
  - Relations, smart dimensions, live solving, and DOF colouring.
  - Snaps that add relations automatically.
  - Tools: trim, extend, offset, fillet, chamfer, split, mirror, patterns, convert edges, move/rotate/scale, belt/chain.
- **3D sketch:** lines, splines and arcs on any plane or along X/Y/Z, with 3D snaps, relations and dimensions.
- **Features:**
  - Extrude (seven end conditions, two directions, draft), revolve, sweep (Frenet), loft, rib, draft, shell.
  - Hole wizard (M3–M24, #4-40–3/4-10), cosmetic and modelled threads.
  - Fillets (constant, variable, face, full-round) and chamfers (distance, distance-distance, distance-angle, vertex).
  - Linear, circular and mirror patterns; reference planes and axes.
- **Curves and surfaces:**
  - Curves: helix, spiral, spring, XYZ curve, projected and composite curves.
  - Surfaces: extruded, revolved, lofted, planar, offset and filled surfaces; knit, thicken, delete face.
- **Configurations and equations:** global variables, equations driving any parameter or sketch dimension, and a design table (.xlsx/.csv).
- **Sheet metal:**
  - Base and edge flanges, miter flanges, hems, sketched bends.
  - Gauge tables; K-factor, bend allowance or bend deduction; reliefs.
  - Forming tools (dimple, rib, louver, extruded hole).
  - Convert a shelled solid to sheet metal; fold/unfold; flat pattern to DXF.
- **Frames and HSS:**
  - Members along a 3D sketch, with mitred chains, coped T-joints, end caps, gussets, and a cut list with weights.
  - **HSS builder:**
    - Sizes: AISC/A500, CSA G40.20/21, EN 10219/10210, or any custom size and corner radius.
    - Section properties (A, I, S, Z, r, J) are within 1–2 % of the AISC Manual.
    - Inserts as a straight member or a frame.
- **Doodle to model:** draw or photograph a rough sketch, and Daedalus turns it into a constrained sketch offline, or Icarus models it.
- **Layers:** colour, visibility, lock and in-model flags per layer.

### Weldments
- **Structural members** along sketches and 3D sketches, with pierce points, custom profiles and HSS sizes
  (AISC, CSA, EN or custom).
- **Corners and trims:** mitre or butt per corner, simple and coped trims, end caps, polygonal gussets.
- **Weld beads on picked edges:** all 16 AWS A2.4 weld types with presets, a live weld symbol and a field guide;
  the edge check flags fillets under the AWS D1.1 minimum. Groove welds cut the joint prep and fill it with bead and
  crown; intermittent welds follow AWS.
- **Cut list and weld table** with lengths and weights; *As Welded* and *As Machined* configurations.

### Units and measure
- **Unit systems:**
  - SI: MMGS, mm·kg·N·MPa, MKS, CGS.
  - US customary: inch, fractional inch, foot.
  - Construction:
    - ft-in-fraction (`5'-6 1/4"`, slopes as x/12, plf, psf, kips, yd³);
    - decimal feet;
    - metric construction.
- **30+ measurement types**, each with its own unit, decimals and fraction rounding.
  You can switch in the status bar or under Edit ▸ Units, and there's a built-in unit converter.
- **Any field takes any unit or an expression:** `3' 4-1/2"`, `1/2"`, `25 mm + 2`, `45°`, `4/12`, `72°F`.
  Geometry is always stored exactly.
- **Measure panel:**
  - Points: distance, ΔX/ΔY/ΔZ, plan length, rise, slope.
  - Entities:
    - One edge or face: length, radius, arc angle, area, perimeter, tilt.
    - Two picks: min, centre, max and normal distance, plus angles.
    - More picks: totals.
  - Bodies: mass, weight, centre of mass, board feet.

### Assemblies
- **Objects and mates:** multiple bodies per file, each with its own history.
  - Standard mates: coincident, distance, parallel, perpendicular, angle, concentric, hinge, lock, tangent.
  - Advanced mates: limit distance and angle, width, symmetric, path.
  - Mechanical mates: gear, rack, screw, cam, slot.
  - Mates store geometry, not face numbers, so they survive design changes.
- **Subassemblies** (rigid or flexible, nested) and **component patterns** (linear, circular, mirror).
- **Moving parts:** Move (with snapping and SmartMates), rotate, turntable, orient, drop to floor, Drive a mate, interference check, exploded view.
- **Physics** (MuJoCo):
  - Gravity, contact and friction; mates become joints.
  - Motors, servos and springs.
  - Exact convex-piece collision shapes; playback with traces; "Keep position" writes a frame back to the model.

### Simulation
- **FEA** (quadratic tets, gmsh and scikit-fem):
  - Static, frequency, buckling, thermal (steady and transient), fatigue and harmonic studies.
  - Assembly static with bolt connectors; drop test; topology optimisation; design studies.
  - Checked against beam, column, torsion and conduction theory to within 1–6 %.
- **CFD** (lattice-Boltzmann, Smagorinsky LES at high Reynolds numbers):
  - External flow: drag, lift and drag coefficient.
  - Internal flow end to end, or through the openings you choose: **Find openings** lists the part's ports and bores;
    pick the inlet (e.g. a side port) and the outlets, or let every other opening be one. Walls thinner than a cell
    stay sealed.
  - Results: pressure drop, flow rate, mass flow, the split between outlets, peak velocity; moving slices and
    streamlines from the inlet.
- **Materials:** 60+ standard engineering materials with full properties, plus custom and per-object materials.
- **Design data:**
  - 27 machine-design calculators: shafts, keys, gears, couplings, clutches, brakes, fatigue, columns, contact, cylinders.
  - A searchable reference library for your own handbooks (OCR for scans).

### Drawings
- **Sheets:** A4–A0, Letter–ANSI E or a custom size; first- or third-angle projection; automatic views with hidden lines.
- **Sheet format** (Sheet ▾ ▸ Sheet format): ISO 5457 (20 mm filing margin), ASME Y14.1, Compact, or your own —
  margins, zones, frame weight, and the title block's rows and cells with your own labels and a logo. Save a format
  as a template for every drawing.
- **Title block:** title, company, drawing number, material, mass; drawn / checked / approved / issued with dates;
  scale, size, sheet *n* of *N*, revision, units, general tolerances, surface finish, the projection symbol, and the
  Daedalus version, file and source. Blank fields are filled in where Daedalus can.
- **Dimensioning standards** (Sheet ▾ ▸ Dimensioning standard): ISO 129-1, ASME Y14.5 (inch, metric, dual mm [in]),
  DIN 406, JIS Z 8317, BS 8888 — decimal sign, leading zero (0.5 / .500), trailing zeros, aligned or unidirectional
  text, decimal or DMS angles. Per dimension: reference (in brackets), not to scale (underlined), incomplete (double
  arrowhead), tolerance, dual units. Chain and baseline dimension sets.
- **Views:** projected, isometric, dimetric, trimetric, oblique, detail, auxiliary, broken, flat-pattern and exploded
  (with explode lines).
- **Sections:** full, half, offset, aligned, removed and revolved section views, and broken-out sections in any
  view; cutting-plane lines with arrows and letters; no hidden lines in sections; hatch pattern by material, adjacent
  parts hatched opposite ways; bolts, nuts, pins and shafts left uncut (optional).
- **Notes:** numbered notes in the lower left, with templates (units, tolerances, heat treatment, welding, plating,
  inspection, fastener torque, deburr, paint…).
- **Drawing numbers** (Sheet ▾ ▸ Drawing numbers): XXXXX for the main assembly, XXXXX.AA for subassemblies,
  XXXXX.AA.BB for their parts — base, prefix / suffix, separator, digits per level, start, step, zero padding,
  ordering and depth are yours to set. Standard parts get none. Numbers go into the title blocks and a DWG NO.
  column in the parts list.
- **Annotation:** dimensions (including ordinate), hole callouts, GD&T frames, datums, surface finish, balloons,
  parts list, revision table.
- **Drawings for all components:** from an assembly, a detail drawing for each subassembly and distinct part —
  numbered from the drawing numbering, subassemblies with balloons and their own parts list, flat-pattern sheets,
  auto sheet size, one PDF.
- Export to vector PDF, DXF (R12–R2018), SVG, PNG and DWG.
- Edit DXF, DWG, SVG and HPGL files directly.

### PDF
- **Open PDFs natively:** File ▸ PDF ▸ Open PDF… (Ctrl+Alt+O), File ▸ Open, drag a PDF in, `python -m daedalus file.pdf`,
  or the PDF window on its own: `python -m daedalus --pdf [file]` (Start ▸ Daedalus ▸ Daedalus PDF).
- **Combine:** File ▸ PDF ▸ Combine PDFs…, *Add files…* in the PDF window, or drop PDFs on it — pages go after the selection.
- **Pages:** drag thumbnails to reorder; rotate, delete, duplicate, insert blank, move up/down, reverse; extract the
  selected pages or split (every page, every N pages, or by ranges).
- **Mark up:** text, highlight, box, arrow, line, freehand pen, cover (white box) and signature / image; select to move,
  Delete to remove, double-click text to edit. Undo / redo for everything.
- **Save** writes the pages and draws the mark-ups into them, so any viewer shows them. Also find text, go to page,
  zoom / fit width, print, properties. The original file is only changed when you save over it.

### Circuits
A module of its own (`--only circuit`, or Modules ▸ Circuits, Ctrl+Alt+E) that starts in about a second without the
CAD kernel. Circuits save as `.dcircuit` files or inside a model.

<p align="center"><img src="circuits.png" width="760" alt="Circuit maker with a simulated LED circuit and the Icarus copilot"></p>

- **Schematic:** 55 parts (passives, semiconductors, ICs, sources, power, connectors, modules), wiring, labels,
  electrical rules check, annotation, BOM and SPICE netlist.
- **Simulation:** DC operating point, transient and AC, with diodes, BJTs, MOSFETs, op-amps and regulators; node
  voltages show on the schematic. A simulated Arduino Uno / Nano runs your sketch in the transient simulation, with a
  Serial monitor.
- **PCB:** auto-place, autorouter, design-rule check, board-size optimiser; Gerber and Excellon drill files; the board
  as a 3D solid.
- **With the model and DIMS:** board outline from a sketch, mounting holes, mount on a face with standoffs, the PCB in
  the model's BOM; parts linked to DIMS with stock check, missing parts created and project allocation.
- **Icarus in Circuits** (Ctrl+I): places parts, wires them, sets values, runs ERC and the simulation, and lays out
  the PCB. Each change is one undo step.

### Manufacturing
- **CAM:**
  - 2.5D operations: facing, pockets, profiles, spot, drill and tap.
  - Canned cycles: G73/74/76/81–89.
  - Posts: Fanuc, Haas, LinuxCNC, GRBL, Siemens 840D.
  - Machine from any side; cycle-time estimates.
- **Auto CAM:**
  - Analyses the part: holes, pockets, inside corners, reachable sides.
  - Picks tools from your lists and writes the whole program, including a second setup.
- **G-code backplot** for any `.nc`/`.tap`/`.mpf` file.
- **Quote:**
  - Machining and sheet/laser quotes from the exact model, with quantity breaks.
  - Machine schedule and quote history.
  - Raw material from DIMS: what the job needs, what's on hand, what's left after and what's short, priced from stock.
- **Manufacturability checks:** draft and undercut, wall thickness, 3D-print overhang.

### Laser nesting
Modules ▸ Nest on sheet, the **Nest** button on the Manufacture tab, or **Nest on sheet…** in Quote (sheet process).

<p align="center"><img src="nesting.png" width="760" alt="Seventy parts nested on a 4×8 plate from inventory"></p>

- **Cut profiles** come from the sheet-metal flat pattern, or the largest flat face, with every hole.
- **True-shape nesting** on raw sheet: sheets from DIMS raw-material stock, standard sizes or a custom size; part
  spacing, edge margin and rotation (none, 180°, 90° steps).
- **Optimise sheet size** tries each sheet and ranks them by parts placed, cost, sheet area and the longest remnant.
- **Cut order:** holes before the outside, nearest part next, with lead-ins; cut length, pierces and cutting time.
- **Export** DXF (sheet and cut layers) or laser G-code; *Use sheets from inventory* takes the sheets out of DIMS.


### Data and files
- **Import:**
  - STEP assemblies (large files read in the background; a 1,600-part file loads in ~15 s), IGES, BREP, STL/OBJ/3MF (converted to solids).
  - DXF to an editable sketch.
  - SolidWorks `.sldprt`/`.sldasm` (through SolidWorks).
  - Up-axis detection on import.
- **Export:** STEP AP203/214/242 (names, colours, assemblies), IGES, BREP, STL, OBJ, 3MF, PLY, VRML and glTF/GLB, with auto-export on save.
- **Standard parts library:**
  - Your own reusable parts with versions and thumbnails; a team library on a shared drive.
  - Duplicate detection by geometry fingerprint; where-used.
  - Built-in ISO/ANSI fasteners and bearings.
- **DIMS — Daedalus Inventory Management System** (native):
  - Projects, production Gantt, locations, parts, vendors, reorder and shortages.
  - Excel import/export.
  - **Send BOM** turns a design into a project.
  - **Team mode:** a shared Supabase database with a sign-in per person, and no web hosting. Simultaneous edits merge, and stock counts add up. Edits made offline are kept and sent later. Shared-drive file mode merges the same way.
  - **Weekly Excel backup:** a reminder to everyone from Friday until one person downloads the full workbook, which clears it for the whole team.
- **Import hub:** one search across projects, the standard library, inventory and fasteners, with linked or embedded imports.

### Interface
- **Menus:** File · Edit · View · **Modules** (Drawings, Circuits, Inventory, Quote, Nest on sheet, libraries, PDF) ·
  Assembly · Configure · Tools · CAD Link · Help. Every command appears once; Search commands (Ctrl+K) finds any of them.
- **Layout:** Home screen with recent-file cards, a ribbon that adapts to the window width, a draggable δ tool hub, and sidebar islands you can rearrange.
- **Viewing:** six display modes; a view wheel (Space); section view; floor grid (G).
- **Selection:** SolidWorks-style part/face/edge selection with box select and hover highlight.
- **Settings** (File ▸ Settings…, Ctrl+,): every setting in one window — General, 3D view, Sketch, Units, Icarus,
  Claude Desktop, DIMS, Company profile, Folders, CAD Link, Updates, Advanced. Search finds any setting, changes
  apply as you make them, reset per section, export / import all settings (keys and tokens are never exported).
- **Themes:** Graphite, Black, Light, Rangate Blue, Rangate Blue Light, Midnight and Sith.
- **Recovery:** autosave with crash recovery; crash reports.


### Versions and release

**File ▸ Check in…** (Ctrl+Alt+S) saves the part and records it as the next version with your message; the history
sits beside the file in `Name.history/`, so it works on a shared drive with no server. **File ▸ Versions…**
(Ctrl+Alt+H) lists every version (who, when, why, mass) and:

- **Compare** two versions, or one with the working file: features added / removed / changed (which parameters),
  objects, materials, variables, drawings, mass and volume.
- **Restore** a version into the working file (undoable), or **Open copy** read-only in a new window.
- **Review and release:** WIP → In review (approve / reject with a note; optionally required before release) →
  Released → Obsolete. Release gives the next revision letter (A, B, C … skipping I O Q S X Z), writes the release
  package to `Name Rev X/` (STEP, a PDF of each drawing, BOM, release note), adds the row to each drawing's revision
  table, makes the previous release obsolete and updates the matching DIMS part's revision. Released versions never
  change.

The status bar shows the version and released revision, and *modified* once you've changed it since. Settings ▸
General ▸ *Your name* signs check-ins and approvals.

### Compute: every CPU core or the graphics card

Flow simulations run on every CPU core (numba) or, with an NVIDIA graphics card, on the card (CUDA kernels — the same
lattice-Boltzmann method, typically many times faster on large grids). Structural and thermal solves use the GPU
sparse solver (CuPy) or Intel MKL PARDISO on all cores when installed, else SciPy. **Settings ▸ Compute** picks
Automatic / CPU / graphics card and how many CPU threads to use, and shows what was found; each flow result notes
where it ran and how fast (cell updates per second). If the grid doesn't fit in the card's memory, it runs on the CPU.

Optional installs: `pip install numba-cuda[cu12]` (CUDA flow), `pip install cupy-cuda12x` (GPU solves),
`pip install pypardiso` (faster CPU solves).

## Keys and mouse

| Context | Keys |
|---|---|
| View | Middle-drag rotate · Ctrl+middle / right-drag pan · wheel zoom to cursor · Space view wheel · Ctrl+1…7 standard views · Ctrl+8 normal to · Shift+F zoom to selection · Alt+1…6 display mode · G floor grid · Ctrl+Shift+X section |
| Selection | Click part/face/edge (Ctrl toggle, Shift add) · drag left→right window, right→left crossing · Ctrl+Shift+P/F/E/J filter · H hide · Shift+H show all · I isolate · Esc clear |
| Sketch | S select · L line · R rectangle · C circle · A arc · G slot · O polygon · N spline · P point · D dimension · H/V · X construction · T trim · E extend · Ctrl+Enter finish |
| 3D sketch | L line · P spline · A arc · Tab next plane · X/Y/Z lock axis · right-click end chain |
| App | Ctrl+Alt+O open PDF · Ctrl+D drawing · Ctrl+I import · Ctrl+E export · Ctrl+L standard parts · Ctrl+Shift+I inventory · Ctrl+Alt+Q quote · Ctrl+Shift+W CAD Link · Ctrl+Shift+K Icarus panel · Ctrl+Shift+H tool hub · Ctrl+K search commands · Ctrl+Alt+E circuits · Ctrl+Shift+0 Home |

View ▸ Mouse ▸ Classic switches to left-drag rotate.

## Tips

- **Assemblies:** model each part at its own origin in its own object, keep one object fixed, then mate.
  A hinge is concentric plus a face mate; a slider is two face mates.
- **Simulation:**
  1. Set the material first.
  2. Add fixtures that stop all rigid motion.
  3. Refine the mesh where stresses concentrate until the peak stops changing.
- **Physics:**
  - Put a drive on the mate you want to power.
  - Check interference first, because overlapping parts are pushed apart violently.
- **Doodle:**
  - Ends within ~12 px are joined.
  - Set *Size* to the real longest side.
  - Dimension the sketch afterwards.
- **Units:** pick the unit system before drawing. Anything typed with a unit converts on entry.
