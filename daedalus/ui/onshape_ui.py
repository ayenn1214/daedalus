"""Tools ▸ Other CAD and CAM ▸ Onshape… — browse your Onshape documents, open a Part Studio / Assembly in Daedalus,
send the open part to Onshape."""
from __future__ import annotations

import tempfile
import threading

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)

from ..links import onshape as OS


def _bg(parent, label, fn, done):
    """Run fn() off the UI thread; done(result | exception) back on it."""
    box = {}

    def run():
        try:
            box["r"] = fn()
        except Exception as e:  # noqa: BLE001
            box["r"] = e
    th = threading.Thread(target=run, daemon=True)
    th.start()
    t = QTimer(parent)

    def tick():
        if "r" in box:
            t.stop()
            done(box["r"])
    t.timeout.connect(tick)
    t.start(200)
    if hasattr(parent, "say"):
        parent.say(label)


class OnshapeDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.setWindowTitle("Onshape")
        self.resize(760, 520)
        try:
            self.api = OS.Onshape()
        except OS.OnshapeError as e:
            self.api = None
            self._err = str(e)
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search your documents (or paste an Onshape address)")
        self.q.returnPressed.connect(self.search)
        row.addWidget(self.q, 1)
        for text, fn in (("Search", self.search), ("Settings…", self.settings)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        lists = QHBoxLayout()
        self.docs = QListWidget()
        self.docs.currentItemChanged.connect(lambda *_: self.load_elements())
        self.els = QListWidget()
        self.els.itemDoubleClicked.connect(lambda _i: self.pull())
        lists.addWidget(self.docs, 3)
        lists.addWidget(self.els, 2)
        v.addLayout(lists, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        row = QHBoxLayout()
        self.b_pull = QPushButton("Open in Daedalus")
        self.b_pull.clicked.connect(self.pull)
        self.b_push = QPushButton("Send this part to the document")
        self.b_push.clicked.connect(lambda: self.push(new=False))
        self.b_new = QPushButton("Send to a new document…")
        self.b_new.clicked.connect(lambda: self.push(new=True))
        self.b_web = QPushButton("Open in browser")
        self.b_web.clicked.connect(self.web)
        for b in (self.b_pull, self.b_push, self.b_new, self.b_web):
            row.addWidget(b)
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        v.addLayout(row)
        if self.api is None:
            self.say(self._err)
        else:
            self.search()

    def say(self, t):
        self.status.setText(t)

    def settings(self):
        if hasattr(self.win, "show_settings"):
            self.win.show_settings("onshape")
        try:
            self.api = OS.Onshape()
            self.search()
        except OS.OnshapeError as e:
            self.say(str(e))

    def search(self):
        if self.api is None:
            return self.say(self._err)
        q = self.q.text().strip()
        if "/documents/" in q:
            try:
                u = OS.parse_url(q)
            except OS.OnshapeError as e:
                return self.say(str(e))
            self.docs.clear()
            it = QListWidgetItem("(pasted address)")
            it.setData(256, {"did": u["did"], "wid": u["wid"], "wvm": u["wvm"], "name": "Onshape document",
                             "eid": u["eid"]})
            self.docs.addItem(it)
            self.docs.setCurrentRow(0)
            return
        _bg(self, "Searching Onshape…", lambda: self.api.documents(q), self._docs)

    def _docs(self, r):
        if isinstance(r, Exception):
            return self.say(str(r))
        self.docs.clear()
        for d in r:
            it = QListWidgetItem(f"{d['name']}    {d['owner']}  ·  {str(d['modified'])[:10]}")
            it.setData(256, d)
            self.docs.addItem(it)
        self.say(f"{len(r)} document(s)" if r else "No documents found.")
        if r:
            self.docs.setCurrentRow(0)

    def cur_doc(self):
        it = self.docs.currentItem()
        return it.data(256) if it else None

    def cur_el(self):
        it = self.els.currentItem()
        return it.data(256) if it else None

    def load_elements(self):
        d = self.cur_doc()
        self.els.clear()
        if not d or not d.get("wid"):
            return

        def got(r):
            if isinstance(r, Exception):
                return self.say(str(r))
            for e in r:
                it = QListWidgetItem(("▣ " if e["kind"] == "ASSEMBLY" else "◆ ") + e["name"])
                it.setData(256, e)
                self.els.addItem(it)
                if d.get("eid") == e["eid"]:
                    self.els.setCurrentItem(it)
            if self.els.currentRow() < 0 and r:
                self.els.setCurrentRow(0)
            self.say(f"{d['name']}: {len(r)} Part Studio / Assembly tab(s)")
        _bg(self, "Loading tabs…", lambda: self.api.elements(d["did"], d["wid"], d.get("wvm", "w")), got)

    def pull(self):
        d, e = self.cur_doc(), self.cur_el()
        if not d or not e:
            return self.say("Pick a document and a Part Studio / Assembly")
        if not hasattr(self.win, "open_path") or not hasattr(self.win, "view"):
            return self.say("Open the 3D workspace first (File ▸ Open 3D workspace)")
        out = tempfile.mkdtemp(prefix="onshape-")

        def got(r):
            if isinstance(r, Exception):
                return self.say(str(r))
            self.say(f"Opened {r.name}")
            self.win.open_path(str(r))
        _bg(self, f"Onshape is translating {e['name']} to STEP…",
            lambda: self.api.pull(d["did"], d["wid"], e["eid"], e["kind"], out, f"{d['name']} - {e['name']}",
                                  d.get("wvm", "w")), got)

    def push(self, new=False):
        doc = getattr(self.win, "doc", None)
        if doc is None or not getattr(doc.result, "bodies", None):
            return self.say("Nothing modelled to send")
        d = None if new else self.cur_doc()
        name = None
        if new:
            name, ok = QInputDialog.getText(self, "New Onshape document", "Name:",
                                            text=(doc.path.stem if doc.path else "Daedalus part"))
            if not ok or not name.strip():
                return
        elif not d:
            return self.say("Pick a document to send into")
        elif d.get("wvm", "w") != "w":
            return self.say("That's a version — pick the document's workspace")
        step = f"{tempfile.mkdtemp(prefix='onshape-')}/{(doc.path.stem if doc.path else 'part')}.step"
        try:
            doc.export(step)
        except Exception as e:  # noqa: BLE001
            return self.say(f"Couldn't write the STEP: {e}")

        def got(r):
            if isinstance(r, Exception):
                return self.say(str(r))
            self._last = r["url"]
            self.say(f"Sent — {r['url']}")
            if QMessageBox.question(self, "Onshape", "Sent. Open it in the browser?") == QMessageBox.Yes:
                QDesktopServices.openUrl(QUrl(r["url"]))
        _bg(self, "Uploading and translating in Onshape…",
            lambda: self.api.push(step, None if new else d["did"], None if new else d["wid"], name), got)

    def web(self):
        d, e = self.cur_doc(), self.cur_el()
        if d and self.api:
            QDesktopServices.openUrl(QUrl(OS.browser_url(self.api.base, d["did"], d["wid"], e["eid"] if e else "")))


def open_onshape(window):
    OnshapeDialog(window).exec()
