"""Python console: a docked interpreter with the open part, the inventory and the window already loaded.

    doc      the open part (Document)            dims   the inventory (Inventory)     store  its store (save())
    ui       this window                         run(tool, args)  any Icarus tool     plugins, macros, daedalus
Up / Down walk the history; Shift+Enter adds a line; Ctrl+L clears. Changes to doc are one undo step per command.
"""
from __future__ import annotations

import code
import contextlib
import io
import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (QDockWidget, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout,
                               QWidget)

BANNER = ("Daedalus Python console — doc, dims, store, ui, run(tool, args), plugins, macros are loaded. "
          "help(doc) lists what a part can do.")


def executor_for(window):
    """The tool runner of a window: Icarus's (3D workspace) or a DIMS one (DIMS window)."""
    ex = getattr(getattr(window, "copilot", None), "executor", None)
    if ex is not None:
        return ex
    doc = getattr(window, "doc", None)
    try:
        if doc is not None and hasattr(doc, "features"):
            from ..ai.tools import ToolExecutor
            return ToolExecutor(doc)
        pg = getattr(window, "inventory_page", None)
        if pg is not None and getattr(pg, "store", None) is not None:
            from ..ai.dims_tools import DimsToolExecutor
            return DimsToolExecutor(lambda: pg.store, lambda msg, undo=None: pg.commit(msg, undo))
    except Exception:  # noqa: BLE001
        return None
    return None


class _Input(QPlainTextEdit):
    def __init__(self, console):
        super().__init__()
        self.console = console
        self.setMaximumHeight(90)
        self.setPlaceholderText(">>> type Python, Enter runs it (Shift+Enter: new line)")

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.modifiers() & Qt.ShiftModifier:
            self.console.submit()
            return
        if e.key() == Qt.Key_Up and "\n" not in self.toPlainText():
            self.console.history_step(-1)
            return
        if e.key() == Qt.Key_Down and "\n" not in self.toPlainText():
            self.console.history_step(1)
            return
        super().keyPressEvent(e)


class Console(QWidget):
    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.window = window
        self.hist: list[str] = []
        self.hpos = 0
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        f = QFont("Consolas")
        f.setStyleHint(QFont.Monospace)
        self.out.setFont(f)
        self.inp = _Input(self)
        self.inp.setFont(f)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.out, 1)
        lay.addWidget(self.inp)
        row = QHBoxLayout()
        row.addWidget(QLabel("doc · dims · store · ui · run(tool, args)"))
        row.addStretch(1)
        for text, fn in (("Run", self.submit), ("Clear", self.out.clear)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        QShortcut(QKeySequence("Ctrl+L"), self, self.out.clear)
        self.interp = code.InteractiveInterpreter(self.namespace())
        self.write(BANNER + "\n")

    # -- what's loaded
    def _inv(self):
        pg = getattr(self.window, "inventory_page", None)
        st = getattr(pg, "store", None) if pg is not None else None
        return st, getattr(st, "inv", None)

    def _executor(self):
        return executor_for(self.window)

    def namespace(self) -> dict:
        import daedalus

        from .. import macros, plugins
        st, inv = self._inv()
        ns = macros.namespace(getattr(self.window, "doc", None), inv, self.window, self._executor())
        ns.update({"store": st, "daedalus": daedalus, "macros": macros, "json": json, "__name__": "__console__"})
        return ns

    def refresh_namespace(self):
        """The open part / inventory may have changed since the last command."""
        st, inv = self._inv()
        ns = self.interp.locals
        fresh = self.namespace()
        for k in ("doc", "dims", "store", "run"):
            ns[k] = fresh[k]

    # -- running
    def write(self, text):
        self.out.moveCursor(QTextCursor.End)
        self.out.insertPlainText(text)
        self.out.moveCursor(QTextCursor.End)

    def history_step(self, d):
        if not self.hist:
            return
        self.hpos = max(0, min(len(self.hist), self.hpos + d))
        self.inp.setPlainText(self.hist[self.hpos] if self.hpos < len(self.hist) else "")
        self.inp.moveCursor(QTextCursor.End)

    def submit(self):
        src = self.inp.toPlainText().rstrip()
        if not src:
            return
        self.inp.clear()
        self.hist.append(src)
        self.hpos = len(self.hist)
        self.write("".join((">>> " if i == 0 else "... ") + ln + "\n" for i, ln in enumerate(src.splitlines())))
        self.write(self.execute(src))

    def execute(self, src: str) -> str:
        self.refresh_namespace()
        buf = io.StringIO()
        doc = self.interp.locals.get("doc")
        changed_doc = doc is not None and hasattr(doc, "checkpoint")
        before = None
        if changed_doc:                     # one undo step per command, only when it changed the part
            before = json.dumps(doc.to_dict())
            doc._suspend_cp = getattr(doc, "_suspend_cp", 0) + 1
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    c = compile(src, "<console>", "eval")
                except SyntaxError:
                    self.interp.runsource(src, "<console>", "exec")
                else:
                    try:
                        v = eval(c, self.interp.locals)  # noqa: S307  (the user's own console)
                        if v is not None:
                            self.interp.locals["_"] = v
                            print(repr(v))
                    except SystemExit:
                        print("(exit is ignored here — close the panel instead)")
                    except BaseException:  # noqa: BLE001
                        self.interp.showtraceback()
        finally:
            if changed_doc:
                doc._suspend_cp -= 1
                try:
                    if json.dumps(doc.to_dict()) != before:
                        doc._undo.append(before)
                        doc._undo = doc._undo[-200:]
                        doc._redo.clear()
                    doc._emit()
                except Exception:  # noqa: BLE001
                    pass
        return buf.getvalue()


def toggle(window):
    """Show / hide the console dock on a window (created on first use)."""
    dock = getattr(window, "_console_dock", None)
    if dock is None:
        dock = QDockWidget("Python console", window)
        dock.setObjectName("python_console")
        dock.setWidget(Console(window))
        window.addDockWidget(Qt.BottomDockWidgetArea, dock)
        window._console_dock = dock
        dock.show()
    else:
        dock.setVisible(not dock.isVisible())
    if dock.isVisible():
        dock.widget().inp.setFocus()
    return dock
