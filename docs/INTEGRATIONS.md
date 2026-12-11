<p align="center"><img src="logo.png" width="96" alt="Daedalus logo"></p>

# CAD Link and the shop floor

Working with SolidWorks, Fusion, Rhino, Inventor, Solid Edge, Onshape, KeyCreator, Mastercam, PDM, machines and printers.

[← Back to the README](../README.md)

---

## CAD Link

Daedalus can act as an add-on to your main CAD program. Start it with **CAD Link ▸ …** or with a flag:
`--sw`, `--fusion`, `--rhino`, `--inventor` or `--solidedge`. Add `--demo` for a simulated session.

| | SolidWorks | Fusion | Rhino | Inventor | Solid Edge |
|---|---|---|---|---|---|
| Properties / BOM / inventory | ✓ | ✓ | ✓ (user text) | ✓ | ✓ |
| Library parts & fasteners (mated) | ✓ | ✓ (joints) | ✓ | ✓ | ✓ |
| Round trip (STEP + mates) | ✓ | ✓ | ✓ | ✓ | ✓ |
| Views, commands, macros | ✓ | ✓ | ✓ | ✓ | ✓ |

- **Link window:** a document tab, BOM and inventory, the library, a copilot, and a δ hotbar that floats over the CAD window.
- **Review for DIMS:** every BOM level checked against the inventory, shop-structure part numbers for new parts,
  profiles, BOMs and project allocation created in DIMS, and the part number written back into the CAD file.
- **Claude Desktop:** while the Link window is open, Claude can work in the CAD program too (see [Claude Desktop](AI.md#claude-desktop)).
- **Send between programs:** with two programs linked, Send to Fusion / Send to SolidWorks moves the document across with its properties.
- **SolidWorks setup:** `pip install pywin32`.
- **Fusion setup:**
  1. Run `python -m daedalus --install-fusion-addin`.
  2. In Fusion, run **DaedalusLink** from Add-Ins and tick *Run on Startup*.
  The add-in listens on 127.0.0.1 only, with a per-session token.
- **Rhino setup:** CAD Link ▸ Install Rhino link.
- **Mastercam for SolidWorks:** send the part with CAD Link ▸ From Daedalus, save it as .SLDPRT, then program it in SolidWorks.

**SolidWorks files without the Link:**
- With SolidWorks on the same PC (and pywin32), import `.sldprt`/`.sldasm` directly; parts and mates come across.
- With SolidWorks on another PC, run `python -m daedalus.io.swbridge <file>` there, then import here.
- With no SolidWorks at all, save as STEP AP214 in SolidWorks and import that.

- **Onshape** (Tools ▸ Other CAD and CAM ▸ Onshape): search your documents, open a Part Studio or Assembly in
  Daedalus (translated to STEP by Onshape), send the open part into a document or a new one. API keys go in
  Settings ▸ Onshape.
- **KeyCreator:** an exchange folder. *Send* writes STEP and opens it in KeyCreator. What KeyCreator exports into
  *from KeyCreator* opens in Daedalus, either on demand or automatically with *Watch*.
- **Mastercam:** *Hand off* writes a folder Mastercam reads:
  - the part as machined
  - the stock block
  - `tools.csv`
  - `setup.json`, with the work offset and operations
  - a printable setup sheet

  *Load a Mastercam program* shows a posted NC file on the model.
- **PDM:** SolidWorks PDM (your Windows sign-in) or Autodesk Vault, at Tools ▸ PDM vault:
  - status, check out, check in, undo check out and get latest
  - with *Check in to the vault too*, every Daedalus check-in and release package goes to the vault

> The COM and add-in bridges were written against the documented APIs and tested against mocks. The first session
> on a real install is the real test, and each failure names the API call involved.

## Shop floor

- **Machines** (Tools ▸ Shop floor ▸ Machines) take the part's CAM program or any G-code file. Daedalus normalises the program (O-number, `%`, M30). Connections:
  - Fanuc FOCAS over Ethernet, with Fanuc's Fwlib64.dll: the program goes into memory, and mode / running / alarm status comes back
  - LinuxCNC (linuxcncrsh): the program is loaded
  - a DNC / network folder
  - Ethernet DNC through a serial adapter

  Pick a production order and the send is logged on it; Not Started becomes In Fab, and each finished cycle is counted.
  Daedalus never presses Cycle Start.
- **3D printing:**
  - open the part (3MF) in PrusaSlicer, OrcaSlicer, Bambu Studio or Cura
  - slice with PrusaSlicer's command line and your exported profile
  - upload to OctoPrint or Moonraker / Klipper (optionally starting the print) and watch the job
- **Labels:** QR part and bin labels (`dims:part:<id>`, which DIMS Mobile scans) print in these ways:
  - on Zebra printers as ZPL (network or installed printer)
  - on Brother, DYMO or any label printer through its driver
  - as a PDF

  Right-click parts ▸ Print labels, or DIMS ▸ Locations ▸ Bin labels. Icarus: `dims_print_labels`.
