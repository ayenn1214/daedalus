"""Light window for the modules that don't need the 3D model: Drawings, Inventory and/or Circuits. No CAD kernel, no 3D view,
no simulation libraries are loaded — it opens in about a second. File ▸ Open 3D workspace loads the rest later."""
from __future__ import annotations

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QLabel, QMainWindow, QMessageBox, QTabWidget

from .. import APP_NAME, __version__
from .. import modules as MOD


class LiteWindow(QMainWindow):
    def __init__(self, mods, open_full=None):
        super().__init__()
        self.mods = frozenset(mods)
        self.settings = QSettings("Daedalus", "Daedalus")
        self._open_full = open_full
        self.full = None
        self.setWindowTitle("DIMS — Daedalus Inventory Management System" if self.mods == {"inventory"} else
                            f"{APP_NAME} · {MOD.describe(self.mods)}")
        self.resize(1300, 850)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setVisible(len(self.mods & {"drawing", "inventory", "circuit"}) > 1)
        self.drawing_page = self.inventory_page = self.doc = self.circuit_page = self.cdoc = None
        if "drawing" in self.mods:
            from ..drawing.doc2d import Doc2D
            from .drawing_ui import DrawingPage
            self.doc = Doc2D()
            self.drawing_page = DrawingPage(lambda: self.doc, lite=True)
            self.drawing_page.status.connect(lambda t: self.statusBar().showMessage(t, 8000))
            self.tabs.addTab(self.drawing_page, "Drawings")
        if "inventory" in self.mods:
            from .inventory_ui import InventoryPage
            self.inventory_page = InventoryPage(lite=True)
            self.inventory_page.status.connect(lambda t: self.statusBar().showMessage(t, 8000))
            self.inventory_page.send_bom_requested.connect(lambda: self._needs_3d("Send BOM"))
            self.inventory_page.insert_std_requested.connect(lambda _i: self._needs_3d("Insert in model"))
            self.tabs.addTab(self.inventory_page, "Inventory")
        if "circuit" in self.mods:
            from ..circuit.files import CircuitDoc
            from .circuit_ui import CircuitPage
            self.cdoc = CircuitDoc()
            self.circuit_page = CircuitPage(lambda: self.cdoc, lite=True)
            self.circuit_page.status.connect(lambda t: (self.statusBar().showMessage(t, 8000), self._title()))
            self.circuit_page.refresh()
            self.tabs.addTab(self.circuit_page, "Circuits")
        self.setCentralWidget(self.tabs)
        self.claude_bridge = None
        if self.inventory_page is not None:            # Claude Desktop can use the DIMS tools here
            try:
                from ..ai.dims_tools import DIMS_SYSTEM, DIMS_TOOLS, DimsToolExecutor
                from .claude_bridge import start_bridge
                pg = self.inventory_page
                ex = DimsToolExecutor(lambda: pg.store, lambda msg, undo=None: pg.commit(msg, undo))
                self.claude_bridge = start_bridge(self, ex, DIMS_TOOLS, DIMS_SYSTEM, "dims")
            except Exception:  # noqa: BLE001
                self.claude_bridge = None
        self._menus()
        self._title()
        lab = QLabel(f"{MOD.describe(self.mods)} · v{__version__}")
        lab.setObjectName("muted")
        self.statusBar().addPermanentWidget(lab)

    def show_settings(self, section=None):
        from .settings_ui import open_settings
        return open_settings(self, section)

    def _menus(self):
        mb = self.menuBar()

        def act(menu, text, fn, key=None):
            a = QAction(text, self)
            a.triggered.connect(fn)
            if key:
                a.setShortcut(QKeySequence(key))
            menu.addAction(a)
            return a

        f = mb.addMenu("&File")
        if self.drawing_page is not None:
            act(f, "Open 2D file (DXF / DWG / SVG / HPGL)…", self.drawing_page.open_2d, QKeySequence.Open)
            act(f, "Drawings from a .daedalus file…", self.drawing_page.load_drawings)
            f.addSeparator()
        if self.circuit_page is not None:
            act(f, "New circuit file", self.new_circuit_file, "Ctrl+Shift+N")
            act(f, "Open circuit (.dcircuit)…", lambda: self.open_circuit(),
                None if self.drawing_page is not None else QKeySequence.Open)
            act(f, "Save circuits", self.save_circuits, QKeySequence.Save)
            act(f, "Save circuits as…", lambda: self.save_circuits(as_new=True), QKeySequence.SaveAs)
            f.addSeparator()
        act(f, "Open PDF…", lambda: __import__("daedalus.ui.pdf_ui", fromlist=["x"]).open_dialog(self), "Ctrl+Alt+O")
        act(f, "Combine PDFs…", lambda: __import__("daedalus.ui.pdf_ui", fromlist=["x"]).combine_dialog(self))
        f.addSeparator()
        act(f, "Open 3D workspace", self.open_full, "Ctrl+Shift+3")
        f.addSeparator()
        act(f, "Settings…", lambda: self.show_settings(), "Ctrl+,")
        f.addSeparator()
        act(f, "Quit", self.close, QKeySequence.Quit)
        if self.doc is not None:
            e = mb.addMenu("&Edit")
            act(e, "Undo", lambda: self.doc.undo() and self.drawing_page.refresh(), QKeySequence.Undo)
            act(e, "Redo", lambda: self.doc.redo() and self.drawing_page.refresh(), QKeySequence.Redo)
        vw = mb.addMenu("&View")
        from PySide6.QtGui import QActionGroup

        from . import theme as _theme
        tm = vw.addMenu("Theme")
        grp = QActionGroup(self)
        for key, label in _theme.THEMES.items():
            a_ = tm.addAction(label)
            a_.setCheckable(True)
            a_.setChecked(key == _theme.MODE)
            grp.addAction(a_)
            a_.triggered.connect(lambda _=False, k=key: self.switch_theme(k))
        h = mb.addMenu("&Help")
        try:                                                # Tools menu + plugins' commands
            from . import tools_menu
            tools_menu.build(self)
            from .. import plugins
            plugins.attach_window(self)
        except Exception as e:  # noqa: BLE001
            self.statusBar().showMessage(f"Tools menu: {e}", 10000)
        act(h, "Startup modules…", self.startup_modules)
        act(h, "Check for updates…", lambda: __import__("daedalus.ui.update_ui", fromlist=["x"]).check_now(self))
        act(h, "Report a bug…", self.report_bug)
        act(h, "Connect to Claude Desktop…", lambda: __import__("daedalus.ui.claude_bridge", fromlist=["x"])
            .ClaudeDesktopDialog(self.claude_bridge, self).exec())
        act(h, "Connect AI apps (ChatGPT, Gemini, LM Studio…)…", lambda: __import__(
            "daedalus.ui.ai_apps_ui", fromlist=["x"]).AIAppsDialog(self.claude_bridge, self).exec())
        act(h, "Crash reports folder…", lambda: __import__("PySide6.QtGui", fromlist=["x"]).QDesktopServices.openUrl(
            __import__("PySide6.QtCore", fromlist=["x"]).QUrl.fromLocalFile(
                str(__import__("daedalus.crash", fromlist=["x"]).crash_dir()))))
        h.addSeparator()
        act(h, "Remove copies of Daedalus…", lambda: __import__("daedalus.ui.copies_ui", fromlist=["x"])
            .open_copies(self))
        act(h, "Uninstall Daedalus…", lambda: __import__("daedalus.ui.uninstall_ui", fromlist=["x"])
            .open_uninstall(self))

    def report_bug(self):
        if self.inventory_page is not None:
            return self.inventory_page.report_bug()
        from .bug_report import BugReportDialog
        BugReportDialog(self, context={"Area": MOD.describe(self.mods)}).exec()

    def switch_theme(self, mode):
        """Save the theme; colours are read at start-up, so offer a restart."""
        from . import theme
        if mode == theme.MODE:
            return
        theme.set_mode(mode)
        if QMessageBox.question(self, "Theme", f"{theme.THEMES[mode]} applies after a restart.\n\nRestart now?") \
                != QMessageBox.Yes:
            self.statusBar().showMessage(f"{theme.THEMES[mode]} will be used next time", 8000)
            return
        from . import restart as RS
        RS.restart(self)

    # ------------------------------------------------------------ circuits
    def _title(self):
        if self.cdoc is None or self.mods != {"circuit"}:
            return
        self.setWindowTitle(f"{self.cdoc.title}{' •' if self.cdoc.dirty else ''} — {APP_NAME} Circuits")

    def _circuits_unsaved_ok(self) -> bool:
        if self.cdoc is None or not self.cdoc.dirty:
            return True
        r = QMessageBox.question(self, "Circuits", f"Save changes to {self.cdoc.title}?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_circuits()
        return r == QMessageBox.Discard

    def new_circuit_file(self):
        if not self._circuits_unsaved_ok():
            return
        from ..circuit.files import CircuitDoc
        from ..circuit.model import Circuit
        self.cdoc = CircuitDoc()
        self.circuit_page.c = Circuit()
        self.circuit_page.refresh()
        self.cdoc.dirty = False
        self.tabs.setCurrentWidget(self.circuit_page)
        self._title()

    def open_circuit(self, path=None):
        from PySide6.QtWidgets import QFileDialog
        from ..circuit.files import FILTER, CircuitDoc
        from ..circuit.model import Circuit
        if not self._circuits_unsaved_ok():
            return False
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open circuit", "", FILTER)
        if not path:
            return False
        try:
            self.cdoc = CircuitDoc(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Open circuit", str(e))
            return False
        self.circuit_page.c = Circuit()
        self.circuit_page.refresh()
        self.cdoc.dirty = False
        self.tabs.setCurrentWidget(self.circuit_page)
        self._title()
        return True

    def save_circuits(self, as_new=False) -> bool:
        from PySide6.QtWidgets import QFileDialog
        from ..circuit.files import FILTER
        if self.cdoc is None:
            return False
        path = self.cdoc.path
        if as_new or path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save circuits", f"{self.cdoc.title}.dcircuit", FILTER)
            if not path:
                return False
        p = self.cdoc.save(path)
        self.statusBar().showMessage(f"Saved {p}", 6000)
        self._title()
        return True

    def _needs_3d(self, what):
        if QMessageBox.question(self, what, f"{what} needs the 3D workspace. Open it now?") == QMessageBox.Yes:
            self.open_full()

    def open_full(self):
        """Load the CAD kernel and open the full workspace beside this window."""
        if self.full is not None:
            self.full.show()
            self.full.raise_()
            return
        self.statusBar().showMessage("Loading the 3D workspace…")
        from PySide6.QtWidgets import QApplication
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.full = (self._open_full or _default_full)()
        finally:
            QApplication.restoreOverrideCursor()
        self.statusBar().clearMessage()

    def startup_modules(self):
        from .modules_ui import StartupModulesDialog
        StartupModulesDialog(self.settings, self).exec()

    def closeEvent(self, e):
        if not self._circuits_unsaved_ok():
            e.ignore()
            return
        if self.doc is not None and self.doc.dirty and self.doc.drawings:
            r = QMessageBox.question(self, APP_NAME, "Close without exporting the drawings you changed?",
                                     QMessageBox.Yes | QMessageBox.Cancel)
            if r != QMessageBox.Yes:
                e.ignore()
                return
        try:
            __import__("daedalus.plugins", fromlist=["x"]).detach_window(self)
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(e)


def _default_full():
    from .main_window import MainWindow
    w = MainWindow()
    w.show()
    w.view.start()
    return w
