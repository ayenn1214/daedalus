import sys


def main():
    from . import modules as MOD
    try:
        mods_flag = MOD.from_argv(sys.argv[1:])
    except MOD.ModuleError as e:
        print(e)
        sys.exit(2)
    argv = MOD.strip_args(sys.argv[1:])
    args = [a for a in argv if not a.startswith("--")]
    flags = {a for a in argv if a.startswith("--")}
    if flags & {"--check", "--set-model", "--recommended-model"}:     # setup check (no window, no CAD kernel)
        from .setup_check import main as check
        sys.exit(check(sys.argv[1:]))
    if "--make-icon" in flags:                       # installer: write the logo as an .ico for shortcuts
        from PySide6.QtGui import QGuiApplication
        _app = QGuiApplication(sys.argv[:1])
        from .winshell import write_ico
        out = sys.argv[sys.argv.index("--make-icon") + 1]
        try:
            print(write_ico(out))                    # every size 16…256 px, so the taskbar icon is sharp
            sys.exit(0)
        except OSError as e:
            print(f"could not write the icon: {e}")
            sys.exit(1)
    cad = next((a for a in ("fusion", "rhino", "inventor", "solidedge") if f"--{a}" in flags),
               "solidworks" if "--sw" in flags else None)
    if cad:                                          # CAD Link (add --demo for a simulated session)
        from .sw.ui import run
        sys.exit(run(demo="--demo" in flags, app=cad))
    if "--remove-copies" in flags:                   # every copy on this computer: --remove-copies [--list] [--all] [--yes]
        from .copies import cli as _copies
        sys.exit(_copies(sys.argv[1:]))
    if "--uninstall" in flags:                       # remove Daedalus: --uninstall [--yes] [--keep-settings] [--delete-data]
        from .uninstall import cli as _uninstall
        sys.exit(_uninstall(sys.argv[1:]))
    if "--new-plugin" in flags:                      # scaffold a plugin: --new-plugin "Name" [folder]
        from .plugins import cli_new
        i = sys.argv.index("--new-plugin")
        sys.exit(cli_new(sys.argv[i + 1:]))
    if "--install-fusion-addin" in flags:
        from .fusion import install
        print(f"Installed: {install()}")
        return

    from PySide6.QtWidgets import QApplication

    from . import APP_NAME, __version__

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    try:
        from . import compute
        compute.apply_threads()                      # Settings ▸ Compute: how many CPU threads simulations use
    except Exception:  # noqa: BLE001
        pass
    _win = {}
    if "--pdf" in flags:                             # PDF window only (no CAD kernel): python -m daedalus --pdf [file]
        try:
            from .ui.crash_ui import install as _crash
            _crash(lambda: _win.get("w"))
        except Exception:  # noqa: BLE001
            pass
        from .ui import theme as _theme
        _theme.apply(app)
        from .ui.pdf_ui import open_pdf
        w = open_pdf(args[0] if args else None)
        _win["w"] = w
        sys.exit(app.exec() if w else 1)
    try:                                              # crash reports: any unhandled error → report + window
        from .ui.crash_ui import install as _crash
        _crash(lambda: _win.get("w"))
    except Exception:  # noqa: BLE001
        pass
    try:
        from .ui.splash import logo_icon
        app.setWindowIcon(logo_icon())
    except Exception:  # noqa: BLE001
        pass
    from .winshell import set_app_id, set_identity      # own taskbar group + logo instead of python.exe's
    set_app_id()
    splash = _splash(__version__)

    def step(msg):
        if splash is not None:
            splash.showMessage(msg)
            app.processEvents()

    from .ui import theme
    from .migrate import migrate_settings
    migrate_settings()
    theme.apply(app)
    if "--no-plugins" not in flags:                   # Documents/Daedalus/plugins + pip plugins
        step("Starting plugins…")
        try:
            from . import plugins
            plugins.load_all()
        except Exception:  # noqa: BLE001
            pass
    try:                                              # DIMS Mobile served to phones on the Wi-Fi, if left on
        from .ui.mobile_ui import autostart as _mobile
        _mobile()
    except Exception:  # noqa: BLE001
        pass
    try:                                              # Settings ▸ PDM: Daedalus check-ins go to the vault too
        from .links import pdm
        pdm.install_hooks()
    except Exception:  # noqa: BLE001
        pass
    if mods_flag is None:
        from PySide6.QtCore import QSettings
        mods = MOD.load(QSettings("Daedalus", "Daedalus"))
    else:
        mods = mods_flag
    if not MOD.needs_3d(mods):                         # drawings / inventory only: no CAD kernel, no 3D view
        from .ui.lite_window import LiteWindow
        step(f"Opening {MOD.describe(mods)}…")
        w = LiteWindow(mods)
        w.show()
        set_identity(w)                                  # taskbar logo + pins that start Daedalus again
        if splash is not None:
            splash.finish(w)
        _win["w"] = w
        _startup_lite(w, args)
        _auto_update(w)
        _last_crash(w)
        sys.exit(app.exec())
    step("Loading geometry kernel…")
    from .ui.main_window import MainWindow
    step("Building workspace…")
    w = MainWindow(modules=mods)
    w.show()
    set_identity(w)                                      # taskbar logo + pins that start Daedalus again
    w.view.start()
    if splash is not None:
        splash.finish(w)
    _win["w"] = w
    _startup(w, args)
    _auto_update(w)
    _last_crash(w)
    sys.exit(app.exec())


def _last_crash(w):
    try:
        from .ui.crash_ui import offer_last_crash
        offer_last_crash(w)
    except Exception:  # noqa: BLE001
        pass


def _auto_update(w):
    """Quiet daily check of the GitHub repo; a status-bar button when a newer Daedalus is out."""
    from PySide6.QtCore import QTimer

    def go():
        try:
            from .ui.update_ui import start_auto_check
            start_auto_check(w)
        except Exception:  # noqa: BLE001
            pass
    QTimer.singleShot(3000, go)


def _startup_lite(w, args):
    """A 2D file or a .daedalus file on the command line → its drawings; a PDF → the PDF window."""
    if args and args[0].lower().endswith(".pdf"):
        from .ui.pdf_ui import open_pdf
        open_pdf(args[0], w)
        return
    if args and args[0].lower().endswith(".dcircuit") and getattr(w, "circuit_page", None) is not None:
        w.open_circuit(args[0])
        return
    if not args or w.drawing_page is None:
        return
    from pathlib import Path
    p = Path(args[0])
    try:
        if p.suffix.lower() in (".daedalus", ".strata"):
            got = w.doc.load_drawings(p)
            w.drawing_page.refresh(fit=True, select=got[0].name)
        else:
            dr = w.doc.open_2d(p)
            w.drawing_page.refresh(fit=True, select=dr.name)
    except Exception as e:  # noqa: BLE001
        w.statusBar().showMessage(f"Couldn't open {p.name}: {e}", 10000)


def _startup(w, args):
    """File on the command line → open it; else reopen the last file if asked; else the Home screen."""
    from pathlib import Path
    s = w.settings
    if args:
        w.open_path(args[0], confirmed=True)
        return
    try:
        orphans = w.autosave.orphans()
    except Exception:  # noqa: BLE001
        orphans = []
    last = s.value("home/last")
    if not orphans and s.value("home/reopen_last", False, type=bool) and last and Path(last).exists():
        w.open_path(last, confirmed=True)
        return
    if orphans or s.value("home/show", True, type=bool):
        w.show_home()


def _splash(version):
    try:
        from .ui.splash import Splash
        return Splash(version)
    except Exception:  # noqa: BLE001
        return None

if __name__ == "__main__":
    main()
