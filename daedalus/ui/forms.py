"""Small form dialogs built from field specs — for the many one-shot commands (3.1 assembly, configuration and
weldment tools). A spec is (key, label, kind, default[, choices]) with kind text | float | int | bool | choice |
objects (multi-pick of components) | object | vec (x, y, z) | file | savefile."""
from __future__ import annotations

import json

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLineEdit, QListWidget, QAbstractItemView, QMessageBox,
                               QPushButton, QSpinBox, QTextBrowser, QVBoxLayout, QWidget)


class FormDialog(QDialog):
    def __init__(self, title, fields, parent=None, objects=(), note=""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.fields = fields
        self.w = {}
        f = QFormLayout(self)
        if note:
            from PySide6.QtWidgets import QLabel
            lb = QLabel(note)
            lb.setWordWrap(True)
            f.addRow(lb)
        for spec in fields:
            key, label, kind, default = spec[:4]
            choices = spec[4] if len(spec) > 4 else None
            if kind == "float":
                w = QDoubleSpinBox()
                w.setRange(-1e6, 1e6)
                w.setDecimals(3)
                w.setValue(float(default or 0))
            elif kind == "int":
                w = QSpinBox()
                w.setRange(-100000, 100000)
                w.setValue(int(default or 0))
            elif kind == "bool":
                w = QCheckBox()
                w.setChecked(bool(default))
            elif kind in ("choice", "object"):
                w = QComboBox()
                w.addItems([str(c) for c in (choices if kind == "choice" else objects)])
                if default is not None:
                    w.setCurrentText(str(default))
            elif kind == "objects":
                w = QListWidget()
                w.setSelectionMode(QAbstractItemView.MultiSelection)
                w.addItems(list(objects))
                w.setMaximumHeight(120)
                for i in range(w.count()):
                    if w.item(i).text() in (default or []):
                        w.item(i).setSelected(True)
            elif kind == "vec":
                w = QWidget()
                h = QHBoxLayout(w)
                h.setContentsMargins(0, 0, 0, 0)
                w.parts = []
                for v in (default or (0, 0, 0)):
                    s = QDoubleSpinBox()
                    s.setRange(-1e6, 1e6)
                    s.setDecimals(3)
                    s.setValue(float(v))
                    h.addWidget(s)
                    w.parts.append(s)
            elif kind in ("file", "savefile"):
                w = QWidget()
                h = QHBoxLayout(w)
                h.setContentsMargins(0, 0, 0, 0)
                w.edit = QLineEdit(str(default or ""))
                b = QPushButton("…")
                b.clicked.connect(lambda _=False, e=w.edit, sv=(kind == "savefile"): self._browse(e, sv))
                h.addWidget(w.edit, 1)
                h.addWidget(b)
            else:
                w = QLineEdit(str(default or ""))
            self.w[key] = (kind, w)
            f.addRow(label, w)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _browse(self, edit, save):
        fn = (QFileDialog.getSaveFileName if save else QFileDialog.getOpenFileName)(self, "File", edit.text())[0]
        if fn:
            edit.setText(fn)

    def values(self) -> dict:
        out = {}
        for key, (kind, w) in self.w.items():
            if kind in ("float", "int"):
                out[key] = w.value()
            elif kind == "bool":
                out[key] = w.isChecked()
            elif kind in ("choice", "object"):
                out[key] = w.currentText()
            elif kind == "objects":
                out[key] = [i.text() for i in w.selectedItems()]
            elif kind == "vec":
                out[key] = [s.value() for s in w.parts]
            elif kind in ("file", "savefile"):
                out[key] = w.edit.text().strip()
            else:
                out[key] = w.text().strip()
        return out


def ask(parent, title, fields, objects=(), note=""):
    d = FormDialog(title, fields, parent, objects, note)
    return d.values() if d.exec() == QDialog.Accepted else None


def show_result(parent, title, data):
    """Readable result: a table for lists of dicts, otherwise indented JSON."""
    d = QDialog(parent)
    d.setWindowTitle(title)
    d.resize(640, 420)
    v = QVBoxLayout(d)
    b = QTextBrowser()
    rows = None
    if isinstance(data, list) and data and isinstance(data[0], dict):
        rows = data
    elif isinstance(data, dict) and len(data) == 1 and isinstance(next(iter(data.values())), list):
        lst = next(iter(data.values()))
        rows = lst if lst and isinstance(lst[0], dict) else None
    if rows:
        cols = list(dict.fromkeys(k for r in rows for k in r))
        html = "<table border=1 cellspacing=0 cellpadding=3><tr>" + "".join(f"<th>{c}</th>" for c in cols) + "</tr>"
        for r in rows:
            html += "<tr>" + "".join(f"<td>{_fmt(r.get(c, ''))}</td>" for c in cols) + "</tr>"
        b.setHtml(html + "</table>")
    elif isinstance(data, (list, dict)) and not data:
        b.setPlainText("Nothing found.")
    else:
        b.setPlainText(json.dumps(data, indent=2, default=str))
    v.addWidget(b)
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    bb.rejected.connect(d.reject)
    v.addWidget(bb)
    d.exec()


def _fmt(v):
    if isinstance(v, float):
        return f"{v:.4g}"
    if isinstance(v, (list, tuple)):
        return ", ".join(_fmt(x) for x in v)
    return str(v)


def guarded(parent, title, fn):
    """Run fn(); show FeatureError / ValueError as a warning instead of a traceback."""
    from ..core.features import FeatureError
    try:
        return fn()
    except (FeatureError, ValueError, KeyError) as e:
        QMessageBox.warning(parent, title, str(e))
        return None
