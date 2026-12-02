"""Help ▸ Uninstall Daedalus…"""
from __future__ import annotations

from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
                               QPushButton, QVBoxLayout)

from .. import uninstall as U


class UninstallDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Uninstall Daedalus")
        self.resize(600, 460)
        v = QVBoxLayout(self)
        unins = U.setup_uninstaller()
        v.addWidget(QLabel("Removes Daedalus from this computer. Your parts, drawings and DIMS data stay."
                           + ("<br>Daedalus was installed with DaedalusSetup — its uninstaller finishes the job."
                              if unins else "")))
        self.keep = QCheckBox("Keep my settings (for a reinstall later)")
        self.data = QCheckBox("Also delete my Daedalus files — plugins, macros, exchange folders, sheet formats, "
                              "handbooks, shop rates")
        self.prog = QCheckBox("Remove the program" + (" (a git checkout — kept)" if U.is_checkout() and not unins
                                                      else ""))
        self.prog.setChecked(True)
        for cb in (self.keep, self.data, self.prog):
            cb.toggled.connect(self.refresh)
            v.addWidget(cb)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        v.addWidget(self.text, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.go = QPushButton("Uninstall")
        self.go.setObjectName("danger")
        self.go.clicked.connect(self.run)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(self.go)
        row.addWidget(cancel)
        v.addLayout(row)
        self.refresh()

    def steps(self):
        return U.plan(keep_settings=self.keep.isChecked(), delete_data=self.data.isChecked(),
                      remove_program=self.prog.isChecked())

    def refresh(self, *_):
        self.text.setPlainText(U.describe(self.steps()))

    def run(self):
        dirty = [w for w in QApplication.topLevelWidgets() if getattr(getattr(w, "doc", None), "dirty", False)]
        if dirty:
            return QMessageBox.information(self, "Uninstall Daedalus", "Save or close the part you're working on "
                                           "first.")
        steps = self.steps()
        if QMessageBox.question(self, "Uninstall Daedalus", "Uninstall now? Daedalus closes when it's done."
                                + ("\n\nYour Daedalus files (plugins, macros…) are deleted too." if
                                   self.data.isChecked() else "")) != QMessageBox.Yes:
            return
        U.run(steps)
        bad = [s for s in steps if s.error]
        msg = "Daedalus has been uninstalled." if not bad else (
            "Uninstalled, except:\n" + "\n".join(f"• {s.what}: {s.error}" for s in bad))
        QMessageBox.information(self, "Uninstall Daedalus", msg + "\n\nDaedalus will close now.")
        self.accept()
        for w in QApplication.topLevelWidgets():
            if hasattr(w, "autosave"):
                try:
                    w.autosave.discard()
                except Exception:  # noqa: BLE001
                    pass
        QApplication.instance().exit(0)


def open_uninstall(parent):
    UninstallDialog(parent).exec()
