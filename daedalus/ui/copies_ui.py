"""Help ▸ Remove copies of Daedalus…: find every copy on this computer and remove the ones you tick."""
from __future__ import annotations

import os
import subprocess
import sys
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .. import copies as C


class _Bus(QObject):
    progress = Signal(str)
    done = Signal(list)


class CopiesDialog(QDialog):
    COLS = ["", "Copy", "Version", "Size", "Last changed", "Folder"]

    def __init__(self, parent=None, finder=None, autostart=True):
        super().__init__(parent)
        self.setWindowTitle("Remove copies of Daedalus")
        self.resize(940, 520)
        self.finder = finder or C.find
        self.copies: list[C.Copy] = []
        self.results: list[dict] = []
        self._stop = False
        v = QVBoxLayout(self)
        intro = QLabel("Every copy of Daedalus found on this computer — installs, unzipped folders, old Strata CAD "
                       "folders, pip packages and downloaded zips / installers. Ticked copies go to the Recycle "
                       "Bin (installs run their own uninstaller), with any shortcuts that point to them. Your parts, "
                       "drawings, DIMS data and settings are not touched.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.status = QLabel("")
        v.addWidget(self.status)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        h = self.table.horizontalHeader()
        for c in range(len(self.COLS) - 1):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(len(self.COLS) - 1, QHeaderView.Stretch)
        self.table.itemChanged.connect(lambda *_: self._count())
        self.table.cellDoubleClicked.connect(self._open_row)
        v.addWidget(self.table, 1)
        sel = QHBoxLayout()
        for text, fn in (("Other copies", self.select_others), ("None", self.select_none),
                         ("Search again", self.scan)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            sel.addWidget(b)
        self.inc_dl = QCheckBox("Include downloaded zips / installers")
        self.inc_dl.toggled.connect(lambda *_: self.select_others())
        self.inc_git = QCheckBox("Include git checkouts")
        self.inc_git.toggled.connect(lambda *_: self.select_others())
        sel.addWidget(self.inc_dl)
        sel.addWidget(self.inc_git)
        sel.addStretch(1)
        self.count = QLabel()
        sel.addWidget(self.count)
        v.addLayout(sel)
        self.this_too = QCheckBox("Also uninstall this copy (the one running) — Daedalus closes afterwards")
        v.addWidget(self.this_too)
        row = QHBoxLayout()
        row.addStretch(1)
        self.go = QPushButton("Remove selected")
        self.go.setObjectName("danger")
        self.go.clicked.connect(self.run)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        row.addWidget(self.go)
        row.addWidget(close)
        v.addLayout(row)
        self.bus = _Bus()
        self.bus.progress.connect(lambda p: self.status.setText(f"Searching… {p[-90:]}"))
        self.bus.done.connect(self._found)
        if autostart:
            self.scan()

    # ------------------------------------------------------------------ search
    def scan(self):
        self.go.setEnabled(False)
        self.table.setRowCount(0)
        self.status.setText("Searching…")
        self._stop = False
        last = [0.0]

        def prog(p):
            import time
            t = time.monotonic()
            if t - last[0] > 0.15:
                last[0] = t
                self.bus.progress.emit(p)

        def work():
            try:
                res = self.finder(progress=prog, cancel=lambda: self._stop)
            except Exception as e:  # noqa: BLE001
                res = [e]
            self.bus.done.emit(res)

        threading.Thread(target=work, daemon=True).start()

    def _found(self, res):
        if res and isinstance(res[0], Exception):
            self.status.setText(f"Search failed: {res[0]}")
            return
        self.set_copies(res)

    def set_copies(self, copies):
        self.copies = list(copies)
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.copies))
        for r, c in enumerate(self.copies):
            chk = QTableWidgetItem()
            chk.setFlags((chk.flags() | Qt.ItemIsUserCheckable) if not c.current else Qt.ItemIsEnabled)
            chk.setCheckState(Qt.Unchecked)
            self.table.setItem(r, 0, chk)
            vals = [c.label + ("  — this copy" if c.current else ""), c.version or "?",
                    f"{c.size / 1e6:.0f} MB" if c.size >= 1e6 else f"{c.size / 1e3:.0f} kB",
                    c.to_dict()["modified"], c.path]
            for k, val in enumerate(vals, 1):
                it = QTableWidgetItem(val)
                if c.current:
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                it.setToolTip(c.path)
                self.table.setItem(r, k, it)
        self.table.blockSignals(False)
        n_other = sum(1 for c in self.copies if not c.current)
        total = sum(c.size for c in self.copies if not c.current)
        self.status.setText(f"Found {len(self.copies)} cop{'y' if len(self.copies) == 1 else 'ies'}"
                            + (f" — {n_other} besides this one, {total / 1e6:.0f} MB" if n_other else
                               " — just this one"))
        self.select_others()
        self.go.setEnabled(True)

    # ------------------------------------------------------------------ selection
    def select_others(self):
        pick = {id(c) for c in C.default_selection(self.copies, self.inc_git.isChecked(), self.inc_dl.isChecked())}
        self.table.blockSignals(True)
        for r, c in enumerate(self.copies):
            if not c.current:
                self.table.item(r, 0).setCheckState(Qt.Checked if id(c) in pick else Qt.Unchecked)
        self.table.blockSignals(False)
        self._count()

    def select_none(self):
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(Qt.Unchecked)
        self.table.blockSignals(False)
        self._count()

    def chosen(self) -> list:
        return [c for r, c in enumerate(self.copies)
                if not c.current and self.table.item(r, 0).checkState() == Qt.Checked]

    def _count(self):
        ch = self.chosen()
        self.count.setText(f"{len(ch)} selected · {sum(c.size for c in ch) / 1e6:.0f} MB")

    def _open_row(self, r, _c):
        p = self.copies[r].path
        folder = p if os.path.isdir(p) else os.path.dirname(p)
        try:
            if sys.platform == "win32":
                os.startfile(folder)  # noqa: S606
            else:
                subprocess.Popen(["xdg-open", folder])
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------ remove
    def run(self):
        pick = self.chosen()
        this = self.this_too.isChecked()
        if not pick and not this:
            return QMessageBox.information(self, "Remove copies", "Tick the copies to remove.")
        gits = [c for c in pick if c.kind == "checkout"]
        msg = "Remove these copies of Daedalus?\n\n" + "\n".join(f"• {c.path}" for c in pick[:12]) + (
            f"\n… and {len(pick) - 12} more" if len(pick) > 12 else "")
        if gits:
            msg += f"\n\n{len(gits)} of them {'is a git checkout' if len(gits) == 1 else 'are git checkouts'} — " \
                   "uncommitted work in them goes to the Recycle Bin with the folder."
        if this:
            msg += "\n\nThen this copy is uninstalled and Daedalus closes."
        msg += "\n\nFolders go to the Recycle Bin, so you can restore them."
        if QMessageBox.question(self, "Remove copies", msg) != QMessageBox.Yes:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.results = C.remove(pick)
        finally:
            QApplication.restoreOverrideCursor()
        bad = [r for r in self.results if not r["ok"]]
        done = [r for r in self.results if r["ok"] and r["kind"] != "shortcut"]
        sc = [r for r in self.results if r["ok"] and r["kind"] == "shortcut"]
        text = f"Removed {len(done)} cop{'y' if len(done) == 1 else 'ies'}" + (
            f" and {len(sc)} shortcut{'s' if len(sc) != 1 else ''}" if sc else "") + "."
        if any(r["how"] == "its uninstaller is running" for r in done):
            text += "\nDaedalusSetup installs are finishing in their own uninstaller."
        if bad:
            text += "\n\nNot removed:\n" + "\n".join(f"• {r['path']}: {r['error']}" for r in bad)
        QMessageBox.information(self, "Remove copies", text)
        if this:
            self.accept()
            from .uninstall_ui import open_uninstall
            open_uninstall(self.parent())
            return
        self.scan()


def open_copies(parent):
    CopiesDialog(parent).exec()
