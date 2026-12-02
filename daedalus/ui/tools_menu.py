"""The Tools menu shared by the 3D workspace and the DIMS / drawings window: plugins, the Python console, macros,
DIMS reports from plugins, and the shop integrations (machines, 3D printers, labels, Onshape, KeyCreator,
Mastercam, PDM)."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QInputDialog, QListWidget, QMessageBox,
                               QPushButton, QTextBrowser, QVBoxLayout)

from .. import macros as MC
from .. import plugins as P


def _is_3d(window) -> bool:
    return hasattr(window, "view") and hasattr(window, "toolbelt")


def _doc(window):
    d = getattr(window, "doc", None)
    return d if d is not None and hasattr(d, "features") else None


def _inv(window):
    pg = getattr(window, "inventory_page", None)
    st = getattr(pg, "store", None) if pg is not None else None
    return getattr(st, "inv", None)


def _executor(window):
    from .console_ui import executor_for
    return executor_for(window)


def build(window):
    """Add the Tools menu (before Help) and the macro key bindings."""
    mb = window.menuBar()
    help_a = next((a for a in mb.actions() if a.text().replace("&", "") == "Help"), None)
    from PySide6.QtWidgets import QMenu
    t = QMenu("&Tools", mb)
    mb.insertMenu(help_a, t) if help_a else mb.addMenu(t)
    window.tools_menu = t

    def act(menu, text, fn, key=None, tip=""):
        a = QAction(text, window)
        if key:
            a.setShortcut(QKeySequence(key))
        if tip:
            a.setStatusTip(tip)
        a.triggered.connect(lambda _=False: fn())
        menu.addAction(a)
        return a

    act(t, "Plugins…", lambda: __import__("daedalus.ui.plugins_ui", fromlist=["x"]).PluginsDialog(window).exec())
    act(t, "Python console", lambda: __import__("daedalus.ui.console_ui", fromlist=["x"]).toggle(window),
        "Ctrl+Alt+P")
    if _is_3d(window):
        mm = t.addMenu("Macros")
        window._macro_rec_action = act(mm, "Record macro", lambda: toggle_recording(window), "Ctrl+Alt+R")
        act(mm, "Run macro…", lambda: run_macro_file(window))
        act(mm, "Macros…", lambda: MacrosDialog(window).exec())
        bind_keys(window)
    rm = t.addMenu("DIMS reports")
    rm.aboutToShow.connect(lambda m=rm: _fill_reports(window, m))
    t.addSeparator()
    _integrations(window, t, act)
    return t


def _integrations(window, t, act):
    def lazy(mod, fn):
        return lambda: getattr(__import__(f"daedalus.ui.{mod}", fromlist=["x"]), fn)(window)
    shop = t.addMenu("Shop floor")
    act(shop, "DIMS Mobile on your phone…", lazy("mobile_ui", "open_mobile"))
    act(shop, "Machines (CNC)…", lazy("machines_ui", "open_machines"))
    act(shop, "3D printing…", lazy("printing_ui", "open_printing"))
    act(shop, "Label printers…", lazy("labels_ui", "open_printers"))
    cad = t.addMenu("Other CAD and CAM")
    act(cad, "Onshape…", lazy("onshape_ui", "open_onshape"))
    act(cad, "KeyCreator…", lazy("keycreator_ui", "open_keycreator"))
    act(cad, "Mastercam…", lazy("mastercam_ui", "open_mastercam"))
    act(cad, "PDM vault (SolidWorks PDM / Autodesk Vault)…", lazy("pdm_ui", "open_pdm"))


def _fill_reports(window, m):
    m.clear()
    if not P.REG.reports:
        a = m.addAction("No plugin reports — plugins add them with api.add_dims_report")
        a.setEnabled(False)
        return
    for title in sorted(P.REG.reports):
        m.addAction(title, lambda t=title: show_report(window, t))


def show_report(window, title):
    inv = _inv(window)
    if inv is None:
        return QMessageBox.information(window, title, "Open DIMS first (the inventory isn't loaded).")
    try:
        html = P.report_html(title, P.run_report(title, inv))
    except Exception as e:  # noqa: BLE001
        return QMessageBox.warning(window, title, f"The report failed: {e}")
    d = QDialog(window)
    d.setWindowTitle(title)
    d.resize(800, 560)
    v = QVBoxLayout(d)
    b = QTextBrowser()
    b.setHtml(html)
    v.addWidget(b)
    row = QHBoxLayout()
    row.addStretch(1)

    def save():
        fn, _ = QFileDialog.getSaveFileName(d, "Save report", f"{title}.html", "HTML (*.html)")
        if fn:
            Path(fn).write_text(html, encoding="utf-8")
    for text, fn in (("Save…", save), ("Close", d.accept)):
        x = QPushButton(text)
        x.clicked.connect(fn)
        row.addWidget(x)
    v.addLayout(row)
    d.exec()


# ------------------------------------------------------------------ macros
def toggle_recording(window):
    rec = getattr(window, "_macro_rec", None)
    a = getattr(window, "_macro_rec_action", None)
    if rec is None or not rec.active:
        doc = _doc(window)
        if doc is None:
            return
        window._macro_rec = MC.Recorder(doc)
        window._macro_rec.start()
        if a:
            a.setText("Stop recording")
        window.statusBar().showMessage("● Recording a macro — Tools ▸ Macros ▸ Stop recording (Ctrl+Alt+R) when done",
                                       0)
        return
    lines = rec.stop()
    if a:
        a.setText("Record macro")
    window.statusBar().showMessage(f"Recorded {len(lines)} step(s)", 6000)
    if not lines:
        return QMessageBox.information(window, "Macro", "Nothing was recorded.")
    name, ok = QInputDialog.getText(window, "Save macro", f"{len(lines)} step(s) recorded. Name:",
                                    text=f"Macro {time.strftime('%Y-%m-%d %H%M')}")
    if ok and name.strip():
        p = MC.save(name, MC.render(name.strip(), lines))
        window.statusBar().showMessage(f"Saved {p}", 8000)


def run_macro(window, path):
    doc = _doc(window)
    try:
        MC.run_file(path, doc=doc, inv=_inv(window), window=window, executor=_executor(window))
    except Exception as e:  # noqa: BLE001
        QMessageBox.warning(window, "Macro", f"{Path(path).name} stopped: {e.__class__.__name__}: {e}")
        return False
    window.statusBar().showMessage(f"Ran {Path(path).stem}", 6000)
    return True


def run_macro_file(window):
    d = MC.macro_dir()
    d.mkdir(parents=True, exist_ok=True)
    fn, _ = QFileDialog.getOpenFileName(window, "Run macro", str(d), "Python (*.py)")
    if fn:
        run_macro(window, fn)


def bind_keys(window):
    for sc in getattr(window, "_macro_shortcuts", []):
        sc.setEnabled(False)
        sc.deleteLater()
    window._macro_shortcuts = []
    d = MC.macro_dir()
    for name, keys in MC.bindings().items():
        p = d / name
        if keys and p.exists():
            sc = QShortcut(QKeySequence(keys), window)
            sc.activated.connect(lambda p=p: run_macro(window, p))
            window._macro_shortcuts.append(sc)


class MacrosDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.setWindowTitle("Macros")
        self.resize(560, 380)
        v = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self.run())
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text, fn in (("Run", self.run), ("Edit", self.edit), ("Key…", self.key), ("Delete", self.delete),
                         ("Folder", self.folder), ("Close", self.accept)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.fill()

    def fill(self):
        self.list.clear()
        keys = MC.bindings()
        self.paths = MC.list_macros()
        for p in self.paths:
            self.list.addItem(p.stem + (f"    [{keys[p.name]}]" if keys.get(p.name) else ""))
        if self.paths:
            self.list.setCurrentRow(0)

    def cur(self):
        r = self.list.currentRow()
        return self.paths[r] if 0 <= r < len(self.paths) else None

    def run(self):
        p = self.cur()
        if p and run_macro(self.win, p):
            self.accept()

    def edit(self):
        p = self.cur()
        if p:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def key(self):
        p = self.cur()
        if not p:
            return
        keys, ok = QInputDialog.getText(self, "Shortcut", f"Keys for {p.stem} (e.g. Ctrl+Alt+1; empty = none):",
                                        text=MC.bindings().get(p.name, ""))
        if ok:
            k = QKeySequence(keys.strip()).toString() if keys.strip() else ""
            if keys.strip() and not k:
                return QMessageBox.warning(self, "Shortcut", f"'{keys}' isn't a key combination")
            MC.bind(p.name, k)
            bind_keys(self.win)
            self.fill()

    def delete(self):
        p = self.cur()
        if p and QMessageBox.question(self, "Delete macro", f"Delete {p.name}?") == QMessageBox.Yes:
            MC.bind(p.name, "")
            p.unlink(missing_ok=True)
            bind_keys(self.win)
            self.fill()

    def folder(self):
        d = MC.macro_dir()
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))
