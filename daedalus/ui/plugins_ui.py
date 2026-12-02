"""Tools ▸ Plugins… — turn plugins on and off, install (file, folder, zip or pip), update, remove, scaffold a new one,
see errors and the plugin log."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog,
                               QLabel, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)

from .. import plugins as P


def _adds(info) -> str:
    a = info["added"]
    names = {"actions": "command", "tools": "AI tool", "features": "feature", "importers": "importer",
             "exporters": "exporter", "reports": "report", "handlers": "event handler"}
    return ", ".join(f"{n} {lab}{'s' if n != 1 else ''}" for k, lab in names.items() if (n := a.get(k)))


class PluginsDialog(QDialog):
    def __init__(self, window=None, parent=None):
        super().__init__(parent or window)
        self.window = window
        self.setWindowTitle("Plugins")
        self.resize(900, 520)
        v = QVBoxLayout(self)
        top = QLabel(f"Plugins folder: <a href='x'>{P.plugin_dir()}</a> · pip packages with a "
                     f"<code>{P.ENTRY_GROUP}</code> entry point are found too.")
        top.linkActivated.connect(lambda _l: self.open_folder())
        v.addWidget(top)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Plugin", "Version", "Source", "Status", "Adds"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.itemSelectionChanged.connect(self.selected)
        self.table.cellDoubleClicked.connect(lambda *_: self.toggle())
        v.addWidget(self.table, 1)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(130)
        v.addWidget(self.detail)
        row = QHBoxLayout()
        self.b_toggle = self._b(row, "Turn off", self.toggle)
        self._b(row, "Reload", self.reload)
        self._b(row, "Install from file…", self.install_file)
        self._b(row, "Install from pip…", self.install_pip)
        self.b_update = self._b(row, "Update", self.update_pip)
        self.b_remove = self._b(row, "Remove", self.remove)
        row.addStretch(1)
        self._b(row, "New plugin…", self.new)
        self._b(row, "Log", self.show_log)
        self._b(row, "Docs", self.docs)
        self._b(row, "Close", self.accept)
        v.addLayout(row)
        self.fill()

    def _b(self, row, text, fn):
        b = QPushButton(text)
        b.clicked.connect(fn)
        row.addWidget(b)
        return b

    def items(self) -> list[dict]:
        found = {p.key: p for p in P.discover()}
        for k, p in P.REG.plugins.items():
            found.setdefault(k, p)
        for k, p in found.items():
            if k in P.REG.plugins:
                found[k] = P.REG.plugins[k]
        return [p.info() for p in sorted(found.values(), key=lambda p: (p.name or p.key).lower())]

    def fill(self):
        self.rows = self.items()
        self.table.setRowCount(len(self.rows))
        for r, i in enumerate(self.rows):
            status = ("Error — off" if i["error"] else "Off") if not i["enabled"] else \
                ("Running" if i["loaded"] else ("Error" if i["error"] else "Restart to start"))
            for c, txt in enumerate([i["name"], i["version"], "pip" if i["source"] == "pip" else "folder", status,
                                     _adds(i) if i["loaded"] else ""]):
                it = QTableWidgetItem(txt)
                if c == 3 and "Error" in status:
                    it.setForeground(Qt.red)
                self.table.setItem(r, c, it)
        self.table.resizeColumnsToContents()
        if self.rows:
            self.table.selectRow(0)
        else:
            self.detail.setPlainText("No plugins yet. New plugin… makes a working example in the plugins folder; "
                                     "Install from file… adds a .py, a plugin folder or a .zip.")
        self.selected()

    def current(self) -> dict | None:
        r = self.table.currentRow()
        return self.rows[r] if 0 <= r < len(getattr(self, "rows", [])) else None

    def selected(self):
        i = self.current()
        self.b_toggle.setEnabled(i is not None)
        self.b_remove.setEnabled(i is not None)
        self.b_update.setEnabled(bool(i and i["source"] == "pip"))
        if i is None:
            return
        self.b_toggle.setText("Turn off" if i["enabled"] else "Turn on")
        lines = [i["description"] or "(no description)", f"Key: {i['key']}" + (f" · by {i['author']}" if i["author"]
                                                                               else ""),
                 f"Where: {i['path'] or i['dist'] or 'pip'}"]
        if i["error"]:
            lines += ["", "Error:", i["error"]]
        self.detail.setPlainText("\n".join(lines))

    def _windows(self):
        for w in list(P.REG.windows):
            try:
                P.rebuild_menus(w)
            except Exception:  # noqa: BLE001
                pass

    def toggle(self):
        i = self.current()
        if i is None:
            return
        if i["enabled"]:
            P.set_enabled(i["key"], False)
            P.unload(i["key"])
        else:
            P.set_enabled(i["key"], True)
            pl = P.REG.plugins.get(i["key"]) or next((p for p in P.discover() if p.key == i["key"]), None)
            if pl is not None:
                P.REG.plugins[pl.key] = pl
                if not P.start(pl):
                    QMessageBox.warning(self, "Plugins", f"{i['name']} didn't start:\n\n{pl.error}")
        self._windows()
        self.fill()

    def reload(self):
        """Pick up new plugins; restart ones whose files changed is a restart's job (Python caches modules)."""
        P.load_all()
        self._windows()
        self.fill()

    def install_file(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Install a plugin", str(Path.home()),
                                            "Plugins (*.py *.zip);;All files (*)")
        if not fn:
            d = QFileDialog.getExistingDirectory(self, "…or choose a plugin folder")
            if not d:
                return
            fn = d
        try:
            dest = P.install_file(fn)
        except (P.PluginError, OSError) as e:
            return QMessageBox.warning(self, "Plugins", str(e))
        self.reload()
        QMessageBox.information(self, "Plugins", f"Installed to {dest}.")

    def install_pip(self):
        spec, ok = QInputDialog.getText(self, "Install from pip", "Package name, git URL or wheel file:")
        if not ok or not spec.strip():
            return
        self._pip(lambda: P.pip_install(spec))

    def update_pip(self):
        i = self.current()
        if i and i["dist"]:
            self._pip(lambda: P.pip_install(i["dist"], upgrade=True), restart=True)

    def _pip(self, fn, restart=False):
        from PySide6.QtWidgets import QApplication
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            msg = fn()
        except P.PluginError as e:
            QApplication.restoreOverrideCursor()
            return QMessageBox.warning(self, "pip", str(e))
        QApplication.restoreOverrideCursor()
        self.reload()
        QMessageBox.information(self, "pip", msg + ("\n\nRestart Daedalus to run the new version." if restart else ""))

    def remove(self):
        i = self.current()
        if i is None:
            return
        if QMessageBox.question(self, "Remove plugin", f"Remove {i['name']}?\n\n"
                                + ("Its files are deleted." if i["source"] == "folder" else
                                   f"pip uninstalls {i['dist']}.")) != QMessageBox.Yes:
            return
        try:
            msg = P.remove(i["key"])
        except (P.PluginError, OSError) as e:
            return QMessageBox.warning(self, "Plugins", str(e))
        self._windows()
        self.fill()
        self.detail.setPlainText(msg)

    def new(self):
        name, ok = QInputDialog.getText(self, "New plugin", "Plugin name:")
        if not ok or not name.strip():
            return
        try:
            d = P.new_plugin(name.strip())
        except (P.PluginError, OSError) as e:
            return QMessageBox.warning(self, "New plugin", str(e))
        self.reload()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d / "__init__.py")))
        QMessageBox.information(self, "New plugin", f"Created {d}.\n\nIt's running now — see Tools ▸ {name.strip()}. "
                                "Edit __init__.py and restart Daedalus to load your changes.")

    def show_log(self):
        self.detail.setPlainText("\n".join(P.REG.log[-200:]) or "Nothing logged yet.")

    def open_folder(self):
        d = P.plugin_dir()
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def docs(self):
        p = Path(__file__).resolve().parents[2] / "docs" / "PLUGINS.md"
        if p.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
        else:
            QDesktopServices.openUrl(QUrl("https://github.com/ayenn1214/daedalus/blob/main/docs/PLUGINS.md"))
