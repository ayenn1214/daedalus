"""Tools ▸ Shop floor ▸ Machines… — CNC machines: send the CAM program (or any G-code file), watch status, and log
sends / finished cycles on a DIMS production order."""
from __future__ import annotations

import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QMessageBox, QPushButton, QSpinBox, QVBoxLayout)

from .. import plugins
from ..links import LinkError
from ..links import machines as MA


class MachineEditor(QDialog):
    FIELDS = {"folder": ("folder", "ext", "crlf"), "tcp": ("address", "port"),
              "linuxcnc": ("address", "port", "folder", "remote_dir", "password"),
              "focas": ("address", "port", "dll")}

    def __init__(self, cfg=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Machine")
        cfg = dict(cfg or {"kind": "focas", "port": 8193})
        f = QFormLayout(self)
        self.w = {}
        self.name = QLineEdit(cfg.get("name", ""))
        self.kind = QComboBox()
        for k, lab in MA.KINDS.items():
            self.kind.addItem(lab, k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(cfg.get("kind"))))
        f.addRow("Name", self.name)
        f.addRow("Connection", self.kind)
        specs = {"address": ("IP address", ""), "port": ("Port", ""), "folder": ("Program folder (share)", ""),
                 "ext": ("File extension", ".nc"), "remote_dir": ("Folder on the machine", "~/linuxcnc/nc_files"),
                 "password": ("linuxcncrsh password", "EMC"), "dll": ("Fwlib64.dll", "")}
        for key, (lab, ph) in specs.items():
            le = QLineEdit(str(cfg.get(key, "") or ""))
            le.setPlaceholderText(ph)
            self.w[key] = le
            row = QHBoxLayout()
            row.addWidget(le)
            if key in ("folder", "dll"):
                b = QPushButton("…")
                b.setFixedWidth(28)
                b.clicked.connect(lambda _=False, k=key: self.browse(k))
                row.addWidget(b)
            f.addRow(lab, row)
        self.crlf = QCheckBox("Windows line ends (CR LF)")
        self.crlf.setChecked(bool(cfg.get("crlf")))
        self.w["crlf"] = self.crlf
        f.addRow("", self.crlf)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        f.addRow(self.note)
        row = QHBoxLayout()
        for text, fn in (("Test connection", self.test), ("OK", self.accept), ("Cancel", self.reject)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        f.addRow(row)
        self.kind.currentIndexChanged.connect(self._kind)
        self._kind()

    def browse(self, key):
        if key == "folder":
            d = QFileDialog.getExistingDirectory(self, "Program folder")
        else:
            d, _ = QFileDialog.getOpenFileName(self, "Fwlib64.dll", "", "DLL (*.dll)")
        if d:
            self.w[key].setText(d)

    def _kind(self):
        k = self.kind.currentData()
        show = self.FIELDS[k]
        for key, w in self.w.items():
            on = key in show
            w.setEnabled(on)
        default_port = {"tcp": "4001", "linuxcnc": "5007", "focas": "8193"}.get(k, "")
        if k != "folder" and not self.w["port"].text():
            self.w["port"].setText(default_port)
        self.note.setText({
            "folder": "The control (or its data server / DNC PC) reads programs from this folder.",
            "tcp": "Serial-to-Ethernet adapter on the control's RS-232 port. Put the control in EDIT and start READ "
                   "before sending.",
            "linuxcnc": "Run linuxcncrsh on the machine. The program folder is a share of its nc_files folder; "
                        "Daedalus copies the program there and loads it.",
            "focas": "Fanuc with the Ethernet / FOCAS option (port 8193). Needs Fwlib64.dll from Fanuc's FOCAS2 "
                     "library. The program goes into the control's memory (its O-number must be free)."}[k])

    def value(self) -> dict:
        v = {"name": self.name.text().strip() or self.kind.currentText(), "kind": self.kind.currentData()}
        for key in self.FIELDS[v["kind"]]:
            w = self.w[key]
            v[key] = w.isChecked() if isinstance(w, QCheckBox) else w.text().strip()
        return v

    def test(self):
        cfg = self.value()
        try:
            m = MA.connect(cfg)
            st = m.status()
            m.close()
        except LinkError as e:
            return QMessageBox.warning(self, "Machine", str(e))
        if cfg["kind"] == "folder":
            ok = Path(cfg.get("folder", "")).is_dir()
            return QMessageBox.information(self, "Machine", "Folder reachable." if ok else "Folder not reachable.")
        (QMessageBox.information if st.get("ok") else QMessageBox.warning)(self, "Machine", st.get("text", ""))


class MachinesDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.setWindowTitle("Machines")
        self.resize(720, 480)
        self.items = MA.machines()
        self.live: dict = {}
        self.counters: dict = {}
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(lambda _r: self.poll())
        top.addWidget(self.list, 1)
        side = QVBoxLayout()
        for text, fn in (("Add…", self.add), ("Edit…", self.edit), ("Remove", self.remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            side.addWidget(b)
        side.addStretch(1)
        top.addLayout(side)
        v.addLayout(top, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        f = QFormLayout()
        self.src = QComboBox()
        self.src.addItem("This part's CAM program", "cam")
        self.src.addItem("A G-code file…", "file")
        self.onum = QSpinBox()
        self.onum.setRange(0, 9999)
        self.onum.setSpecialValueText("keep the program's own")
        self.order = QComboBox()
        self.order.addItem("— none —", "")
        inv = self._inv()
        if inv is not None:
            for o in inv.productionOrders:
                if o.get("status") not in ("Complete", "Cancelled"):
                    self.order.addItem(f"{inv.project_name(o.get('projectId'))} ×{o.get('qty')} · {o.get('status')}",
                                       o["id"])
        f.addRow("Program", self.src)
        f.addRow("O-number", self.onum)
        f.addRow("Production order", self.order)
        v.addLayout(f)
        row = QHBoxLayout()
        self.b_send = QPushButton("Send to machine")
        self.b_send.clicked.connect(self.send)
        row.addWidget(self.b_send)
        row.addWidget(QLabel("Programs are sent and loaded — start them at the machine."))
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        v.addLayout(row)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(3000)
        self.fill()

    def _inv(self):
        pg = getattr(self.win, "inventory_page", None)
        return getattr(getattr(pg, "store", None), "inv", None)

    def fill(self):
        self.list.clear()
        for m in self.items:
            self.list.addItem(f"{m['name']} — {MA.KINDS.get(m['kind'])} {m.get('address') or m.get('folder') or ''}")
        if self.items:
            self.list.setCurrentRow(0)
        else:
            self.status.setText("No machines yet — Add… one.")

    def cur(self):
        i = self.list.currentRow()
        return self.items[i] if 0 <= i < len(self.items) else None

    def _store(self):
        MA.save_machines(self.items)
        self.fill()

    def add(self):
        d = MachineEditor(None, self)
        if d.exec():
            self.items.append(d.value())
            self._store()

    def edit(self):
        i = self.list.currentRow()
        if i >= 0:
            d = MachineEditor(self.items[i], self)
            if d.exec():
                self.items[i] = d.value()
                self.live.pop(self.items[i]["name"], None)
                self._store()

    def remove(self):
        i = self.list.currentRow()
        if i >= 0 and QMessageBox.question(self, "Machines", f"Remove {self.items[i]['name']}?") == QMessageBox.Yes:
            del self.items[i]
            self._store()

    def machine(self, cfg):
        m = self.live.get(cfg["name"])
        if m is None:
            m = self.live[cfg["name"]] = MA.connect(cfg)
        return m

    def poll(self):
        cfg = self.cur()
        if cfg is None or cfg["kind"] in ("folder", "tcp") or getattr(self, "_polling", False):
            if cfg is not None and cfg["kind"] in ("folder", "tcp"):
                self.status.setText(f"{cfg['name']}: no status over this connection")
            return
        self._polling = True
        box = {}

        def run():
            try:
                box["st"] = self.machine(cfg).status()
            except LinkError as e:
                box["st"] = {"ok": False, "state": "offline", "text": str(e)}
        th = threading.Thread(target=run, daemon=True)
        th.start()

        def done():
            if th.is_alive():
                return QTimer.singleShot(200, done)
            self._polling = False
            st = box.get("st", {})
            self.status.setText(f"{cfg['name']}: {st.get('text', '')}")
            c = self.counters.setdefault(cfg["name"], MA.CycleCounter())
            if c.feed(st) and self.order.currentData():
                inv = self._inv()
                if inv is not None and MA.log_cycle(inv, self.order.currentData(), cfg["name"]):
                    self.win.inventory_page.commit(f"{cfg['name']}: cycle complete")
        done()

    def program_text(self) -> tuple[str, str]:
        if self.src.currentData() == "file":
            fn, _ = QFileDialog.getOpenFileName(self, "G-code", "", "G-code (*.nc *.ngc *.tap *.txt *.gcode *.cnc);;"
                                                                    "All files (*)")
            if not fn:
                return "", ""
            return Path(fn).read_text(errors="replace"), Path(fn).stem
        doc = getattr(self.win, "doc", None)
        if doc is None or not hasattr(doc, "export_gcode"):
            raise LinkError("Open the part in the 3D workspace, or send a G-code file")
        p = Path(tempfile.mkdtemp(prefix="cam-")) / "program.nc"
        doc.export_gcode(p)
        return p.read_text(), (doc.path.stem if doc.path else "program")

    def send(self):
        cfg = self.cur()
        if cfg is None:
            return QMessageBox.information(self, "Machines", "Add a machine first.")
        try:
            text, name = self.program_text()
            if not text:
                return
            prog = MA.prepare(text, self.onum.value() or None, name)
            where = self.machine(cfg).send(prog)
        except Exception as e:  # noqa: BLE001
            return QMessageBox.warning(self, "Send to machine", str(e))
        n = MA.program_number(prog)
        plugins.emit("gcode_sent", machine=cfg, program=prog)
        inv = self._inv()
        if self.order.currentData() and inv is not None:
            if MA.log_send(inv, self.order.currentData(), cfg["name"], f"O{n:04d}" if n is not None else name):
                self.win.inventory_page.commit(f"Sent to {cfg['name']}")
        self.status.setText(f"Sent O{n:04d} → {where}" if n is not None else f"Sent → {where}")

    def done(self, r):
        self.timer.stop()
        for m in self.live.values():
            try:
                m.close()
            except Exception:  # noqa: BLE001
                pass
        super().done(r)


def open_machines(window):
    MachinesDialog(window).exec()
