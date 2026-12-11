<p align="center"><img src="logo.png" width="96" alt="Daedalus logo"></p>

# Installing and updating Daedalus

Installers, startup modules, updates, optional extras and uninstalling.

[← Back to the README](../README.md)

---

## Install

**Windows installer (easiest):** download **`DaedalusSetup-<version>.exe`** from the
[latest release](https://github.com/ayenn1214/daedalus/releases/latest) and run it. No Python needed — it brings its
own (Python 3.11 with every package), installs for you only (no administrator rights; *Install for all users* is
offered), and adds Start-menu and Desktop shortcuts (**Daedalus**, plus DIMS, Drawings, CAD Link and Setup check),
opens `.daedalus` files from Explorer, and can set up Icarus's local AI (Ollama + a model) at the end. Updates arrive
in the app as usual; an all-users copy updates by running the new installer. Uninstall from Settings ▸ Apps — your
parts, settings and DIMS data stay. **`Daedalus-<version>-win64.zip`** is the same thing as a portable folder: unzip
anywhere and run `Daedalus.exe`.

Windows may warn that the installer is from an unknown publisher (it isn't code-signed yet): *More info ▸ Run anyway*.

Building them yourself: `powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1` on Windows (Inno Setup
6 for the installer); publishing a GitHub Release builds both and attaches them automatically
(`.github/workflows/windows-release.yml`).

**Windows from source:** unzip the source, then double-click **`install.bat`**. It:
1. Finds or installs **Python 3.11 64-bit** for the current user. The sketch solver ships Windows wheels for 3.10/3.11 only.
2. Builds `.venv`, installs the requirements and pre-compiles the code.
3. Adds Desktop and Start-menu shortcuts.
4. Sets up Icarus: installs and starts Ollama, then downloads a model that fits your NVIDIA graphics card (12 GB+ →
   `qwen2.5:14b`, 6 GB+ → 7b, else 3b) and your RAM. Without an NVIDIA card it picks at most the 7b.

Installer options: `-NoAgent`, `-AgentOnly`, `-Model <name>`, `-NoShortcut`, `-Yes`, `-CheckOnly`.
After installing, start Daedalus from the shortcut or with `run_windows.bat`.

**Manual install (any OS):**
```bash
py -3.11 -m venv .venv              # macOS/Linux: python3.11 -m venv .venv
.venv\Scripts\activate              # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-optional.txt   # CoACD (exact physics shapes), pywin32 (CAD Link) — optional
python -m daedalus                  # or: python -m daedalus part.daedalus
```

**Startup modules:** Daedalus can load only the parts you need.

| Command | Opens | Loads the CAD kernel? |
|---|---|---|
| `python -m daedalus` | Everything (or your saved choice) | Yes |
| `--only 3d` | Modelling, assemblies, CAM, Icarus | Yes |
| `--only sim` | 3D view with the Simulation and Evaluate tools; modelling tools hidden | Yes |
| `--only drawing` | 2D drawings: DXF/DWG/SVG/HPGL editing, blank sheets, title blocks, export | No (~1 s start) |
| `--only inventory` | DIMS inventory | No (~1 s start) |
| `--only circuit` | Circuits: schematic, simulation, PCB, Gerbers, simulated Arduino; `.dcircuit` files | No (~1 s start) |
| `--only drawing,inventory` | Both, as tabs | No |

- **Saving a choice:** Help ▸ Startup modules… saves the set to use when no flag is given.
- **Shortcuts:** the installer adds Start ▸ Daedalus ▸ 3D / Simulation / Drawings / Inventory.
- **From the light window:** File ▸ Open 3D workspace loads the rest when you need it.
- **Model views:** the drawings module on its own can't create views of a 3D model. It can still open the drawings saved in a `.daedalus` file.

**Setup check:** run `python -m daedalus --check` (add `--json` for machine-readable output), or open
**Help ▸ Setup check**. It installs missing packages, starts Ollama and downloads models.

**Updates:** each start checks GitHub (`ayenn1214/daedalus`) at most once a day; a status-bar button appears when a
newer version is out (a running Daedalus checks again every 2 h). **Help ▸ Check for updates…** checks now. The update
window lists what's new in every version between yours and the latest.
- **Channels** (Help ▸ Update channel): *Stable* (default, GitHub Releases / `v*` tags), *Beta* (the `beta` branch:
  test builds a step ahead of the releases) or *Development* (every commit on `main`).
- **Test versions side by side** (Help ▸ Try a test version side by side…): downloads the newest beta or development
  version into `~/.daedalus/side-by-side/<channel>` and starts it next to your install. It uses your settings and
  data, says TEST COPY in the title bar, never updates itself and leaves your install untouched.
- **Git checkout:** updates with `git pull` (refused if you have local edits). **Zip / installer copy:** downloads,
  closes, swaps the files (settings, data and `.venv` untouched), runs `pip install` if requirements changed,
  restarts. Replaced files go to `.update/backup-<version>` — Help ▸ Check for updates ▸ Roll back.
- **Private fork:** set `DAEDALUS_GITHUB_TOKEN`. Skip a version or turn the start check off in the update dialog.

## Optional extras

**Optional extras**
- **DWG:** install the free ODA File Converter; Daedalus finds it automatically. DXF, PDF, SVG and STEP need nothing extra.
- **Scanned handbooks:** install Tesseract OCR to add them to the Design Data reference library.
- **Claude:** click **API key** in the Icarus panel, or set `ANTHROPIC_API_KEY`. The model defaults to `claude-opus-5-5` (`DAEDALUS_MODEL` overrides it).

## Uninstall

**Remove copies of Daedalus…** (Help menu, or `python -m daedalus --remove-copies`, add `--list`, `--yes`,
`--include-checkouts`, `--include-downloads`, `--all`) finds every copy on the computer:
- DaedalusSetup installs and unzipped or install.ps1 folders
- git checkouts and old Strata CAD folders
- pip packages and downloaded zips / installers

It removes the ones you tick: folders go to the Recycle Bin, installs run their own uninstaller, and shortcuts that
point into a removed copy are deleted. The copy you're running is only removed when you also choose to uninstall it.

Help ▸ **Uninstall Daedalus…**, or `python -m daedalus --uninstall` (add `--yes`, `--keep-settings`, `--delete-data`).

If you installed with DaedalusSetup, its own uninstaller runs. Otherwise Daedalus removes what it set up:

- Daedalus's entry in Claude Desktop and the connected AI apps (their other settings stay)
- the Fusion add-in and the Rhino link
- shortcuts and the `.daedalus` file type
- caches
- your Daedalus settings, unless you keep them
- the program folder, once Daedalus has closed (never a git checkout)

Your plugins, macros, sheet formats and handbooks are removed only if you tick that option.

These are never touched:

- your parts and drawings
- DIMS data
- `Documents/DIMS`
- Ollama and its models
