"""Circuit maker workspace: Schematic · Simulate · PCB.

Schematic: pick a part in the palette and click to place it (R rotates, M mirrors before or after placing), W draws
wires (click points, double-click or Esc to finish; a click on a pin or wire ends the wire there), L places a net
label, Del deletes, drag to move (wires stay attached), wheel zooms, right / middle drag pans. Properties edit the
selected part. ERC lists unconnected pins and conflicts.
Simulate: DC operating point (voltages shown on the schematic), transient and AC sweeps with plots.
PCB: board size, auto-place, drag / R rotate / F flip footprints, manual routing (click a pad, click corners,
double-click to finish; L switches layer and drops a via), autoroute, DRC, Gerber + drill zip, and the board as a
solid in the 3D model.
"""
from __future__ import annotations

import copy
import json
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from ..circuit import parts as P
from ..circuit import pcb as PCB
from ..circuit.model import Circuit, circuits, delete_circuit, fmt_value, new_circuit, put_circuit

SNAP = 0.5


def _snap(v, s=SNAP):
    return round(v / s) * s


# ====================================================================== schematic canvas
class SchematicCanvas(QWidget):
    changed = Signal(str)            # description (for undo)
    selected = Signal(object)        # ("part", ref) | ("wire", i) | ("label", i) | None
    status = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.c = Circuit()
        self.scale = 22.0
        self.ox, self.oy = 400.0, 300.0
        self.tool = "select"
        self.place_kind = None
        self.ghost_rot, self.ghost_mirror = 0, False
        self.wire_pts: list = []
        self.sel = None
        self.mouse = (0.0, 0.0)
        self._drag = None
        self._pan = None
        self.overlay: dict = {}
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(400, 300)

    # ---------------------------------------------------- coordinates
    def w2s(self, x, y):
        return QPointF(self.ox + x * self.scale, self.oy - y * self.scale)

    def s2w(self, p):
        return ((p.x() - self.ox) / self.scale, (self.oy - p.y()) / self.scale)

    def fit(self):
        x0, y0, x1, y1 = self.c.bounds()
        w, h = max(x1 - x0, 10), max(y1 - y0, 8)
        self.scale = max(6.0, min(60.0, min(self.width() / w, self.height() / h) * 0.9))
        self.ox = self.width() / 2 - (x0 + x1) / 2 * self.scale
        self.oy = self.height() / 2 + (y0 + y1) / 2 * self.scale
        self.update()

    def set_circuit(self, c: Circuit):
        self.c = c
        self.sel = None
        self.wire_pts = []
        self.overlay = {}
        self.update()

    def set_tool(self, tool, kind=None):
        self.tool = tool
        self.place_kind = kind
        self.wire_pts = []
        self.setCursor(Qt.CrossCursor if tool != "select" else Qt.ArrowCursor)
        hints = {"select": "Select / drag · R rotate · M mirror · Del delete · W wire · L label",
                 "wire": "Wire: click points, double-click or Esc to finish",
                 "label": "Click a wire or pin to put a net label on it",
                 "place": f"Place {P.get(kind).label if kind else ''}: click · R rotate · M mirror · Esc done"}
        self.status.emit(hints.get(tool, ""))
        self.update()

    # ---------------------------------------------------- painting
    def paintEvent(self, _e):
        p = QPainter(self)
        self.paint(p, self.width(), self.height())
        p.end()

    def paint(self, p: QPainter, width, height, export=False):
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        bg = QColor("white") if export else pal.base().color()
        p.fillRect(QRectF(0, 0, width, height), bg)
        fg = pal.text().color()
        dark = bg.lightness() < 128
        grid = QColor(fg)
        grid.setAlpha(45)
        fg = QColor("black") if export else fg
        dark = False if export else dark
        if self.scale >= 9 and not export:
            p.setPen(QPen(grid, 1.6))
            x0, y1 = self.s2w(QPointF(0, 0))
            x1, y0 = self.s2w(QPointF(width, height))
            for gx in range(int(math.floor(x0)), int(math.ceil(x1)) + 1):
                for gy in range(int(math.floor(y0)), int(math.ceil(y1)) + 1):
                    p.drawPoint(self.w2s(gx, gy))
        wire_c = QColor("#3aa65a") if dark else QColor("#1d7a3a")
        part_c = QColor("#e8a040") if dark else QColor("#a8321e")
        sel_c = QColor("#3d8bfd")
        # wires
        for i, w in enumerate(self.c.wires):
            p.setPen(QPen(sel_c if self.sel == ("wire", i) else wire_c, max(1.5, self.scale * 0.08)))
            for a, b in zip(w, w[1:]):
                p.drawLine(self.w2s(*a), self.w2s(*b))
        # junctions: wire vertices / pins where 3+ things meet
        counts = {}
        for w in self.c.wires:
            for i, pt in enumerate(w):
                k = (round(pt[0], 3), round(pt[1], 3))
                counts[k] = counts.get(k, 0) + (1 if i in (0, len(w) - 1) else 2)
        for part in self.c.parts:
            for _n, _nm, x, y, _k in part.pin_points():
                k = (round(x, 3), round(y, 3))
                if k in counts:
                    counts[k] += 1
        p.setBrush(wire_c)
        p.setPen(Qt.NoPen)
        for (x, y), n in counts.items():
            if n >= 3:
                p.drawEllipse(self.w2s(x, y), self.scale * 0.18, self.scale * 0.18)
        # parts (a red ring marks a pin that connects to nothing)
        nets, pin_net = self.c._connectivity()
        named = {lb["name"] for lb in self.c.labels} | {"GND"} | \
            {q.prm().get("net") for q in self.c.parts if q.defn.model == "NET"}
        connected = {k for k, n in pin_net.items() if len(nets.get(n, [])) > 1 or n in named}
        for part in self.c.parts:
            self._draw_symbol(p, part, sel_c if self.sel == ("part", part.ref) else part_c, fg, connected)
        # labels
        f = QFont(self.font())
        f.setPixelSize(max(9, int(self.scale * 0.6)))
        p.setFont(f)
        for i, lb in enumerate(self.c.labels):
            pt = self.w2s(lb["x"], lb["y"])
            p.setPen(QPen(sel_c if self.sel == ("label", i) else QColor("#2f7dd1"), 1.5))
            p.setBrush(Qt.NoBrush)
            w = p.fontMetrics().horizontalAdvance(lb["name"]) + 8
            h = p.fontMetrics().height() + 2
            path = QPainterPath(pt)
            path.lineTo(pt.x() + 6, pt.y() - h / 2)
            path.lineTo(pt.x() + 6 + w, pt.y() - h / 2)
            path.lineTo(pt.x() + 6 + w, pt.y() + h / 2)
            path.lineTo(pt.x() + 6, pt.y() + h / 2)
            path.closeSubpath()
            p.drawPath(path)
            p.drawText(QPointF(pt.x() + 10, pt.y() + h / 2 - 5), lb["name"])
        for nt in self.c.notes:
            p.setPen(fg)
            p.drawText(self.w2s(nt["x"], nt["y"]), nt["text"])
        # simulation overlay: net voltages
        if self.overlay:
            pin_net = self.c.pin_net()
            shown = set()
            f2 = QFont(self.font())
            f2.setPixelSize(max(9, int(self.scale * 0.55)))
            f2.setBold(True)
            p.setFont(f2)
            for part in self.c.parts:
                for num, _nm, x, y, _k in part.pin_points():
                    n = pin_net.get((part.ref, num))
                    if n in shown or n not in self.overlay or n == "GND":
                        continue
                    shown.add(n)
                    txt = f"{self.overlay[n]:.3g} V"
                    pt = self.w2s(x, y)
                    w = p.fontMetrics().horizontalAdvance(txt) + 8
                    r = QRectF(pt.x() + 4, pt.y() - 22, w, 16)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(255, 235, 120, 230))
                    p.drawRoundedRect(r, 4, 4)
                    p.setPen(QColor("#202020"))
                    p.drawText(r, Qt.AlignCenter, txt)
        # ghost part / wire in progress
        if self.tool == "place" and self.place_kind:
            from ..circuit.model import Part
            gx, gy = _snap(self.mouse[0], 1.0), _snap(self.mouse[1], 1.0)
            ghost = Part("?", self.place_kind, gx, gy, self.ghost_rot, self.ghost_mirror, P.get(self.place_kind).value)
            col = QColor(sel_c)
            col.setAlpha(150)
            self._draw_symbol(p, ghost, col, col, None)
        if self.tool == "wire" and self.wire_pts:
            p.setPen(QPen(sel_c, max(1.5, self.scale * 0.08), Qt.DashLine))
            pts = self.wire_pts + [self._ortho(self.wire_pts[-1], (_snap(self.mouse[0]), _snap(self.mouse[1])))]
            for a, b in zip(pts, pts[1:]):
                p.drawLine(self.w2s(*a), self.w2s(*b))

    def _ortho(self, a, b):
        return [b[0], a[1]] if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else [a[0], b[1]]

    def _draw_symbol(self, p: QPainter, part, col, fg, connected):
        d = part.defn
        pen = QPen(col, max(1.4, self.scale * 0.07))
        f = QFont(self.font())
        for prim in d.symbol:
            k = prim[0]
            if k == "l":
                p.setPen(pen)
                p.drawLine(self.w2s(*part.xf(prim[1], prim[2])), self.w2s(*part.xf(prim[3], prim[4])))
            elif k == "c":
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(self.w2s(*part.xf(prim[1], prim[2])), prim[3] * self.scale, prim[3] * self.scale)
            elif k == "a":
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                cx, cy, r, a0, a1 = prim[1:]
                pts = []
                n = 12
                for i in range(n + 1):
                    a = math.radians(a0 + (a1 - a0) * i / n)
                    pts.append(self.w2s(*part.xf(cx + r * math.cos(a), cy + r * math.sin(a))))
                for a, b in zip(pts, pts[1:]):
                    p.drawLine(a, b)
            elif k == "p":
                path = QPainterPath(self.w2s(*part.xf(*prim[1][0])))
                for pt in prim[1][1:]:
                    path.lineTo(self.w2s(*part.xf(*pt)))
                path.closeSubpath()
                p.setPen(pen)
                p.setBrush(col if prim[2] else Qt.NoBrush)
                p.drawPath(path)
                p.setBrush(Qt.NoBrush)
            elif k == "t":
                txt = prim[3].replace("{ref}", part.ref).replace("{value}", part.value)
                if not txt or (part.ref.startswith("#") and "{ref}" in prim[3]):
                    continue
                f.setPixelSize(max(8, int(prim[4] * self.scale)))
                p.setFont(f)
                p.setPen(col if "{" not in prim[3] else fg)
                x, y = part.xf(prim[1], prim[2])
                w = p.fontMetrics().horizontalAdvance(txt)
                left = False
                if part.rot in (90, 270) and "{" in prim[3]:      # ref / value stay upright, beside a turned part
                    x, y, left = part.x + 1.4, part.y + (0.5 if "{ref}" in prim[3] else -0.7), True
                pt = self.w2s(x, y)
                p.drawText(QPointF(pt.x() - (0 if left else w / 2), pt.y() + p.fontMetrics().ascent() / 2 - 1), txt)
        for num, _nm, x, y, _k in part.pin_points():
            if connected is not None and part.defn.model not in ("GND", "NET") and part.defn.category != "Modules" \
                    and (part.ref, num) not in connected:
                p.setPen(QPen(QColor("#c03030"), 1))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(self.w2s(x, y), self.scale * 0.12, self.scale * 0.12)

    # ---------------------------------------------------- hit testing
    def hit(self, wx, wy):
        tol = 8 / self.scale
        for i, lb in enumerate(self.c.labels):
            if abs(lb["x"] - wx) < 1.0 and abs(lb["y"] - wy) < 0.5 or (0 < wx - lb["x"] < 3 and abs(wy - lb["y"]) < 0.5):
                return ("label", i)
        for part in reversed(self.c.parts):
            xs, ys = [], []
            for prim in part.defn.symbol:
                if prim[0] == "l":
                    for x, y in ((prim[1], prim[2]), (prim[3], prim[4])):
                        X, Y = part.xf(x, y)
                        xs.append(X)
                        ys.append(Y)
                elif prim[0] in ("c", "a"):
                    X, Y = part.xf(prim[1], prim[2])
                    xs += [X - prim[3], X + prim[3]]
                    ys += [Y - prim[3], Y + prim[3]]
                elif prim[0] == "p":
                    for x, y in prim[1]:
                        X, Y = part.xf(x, y)
                        xs.append(X)
                        ys.append(Y)
            if xs and min(xs) - 0.3 <= wx <= max(xs) + 0.3 and min(ys) - 0.3 <= wy <= max(ys) + 0.3:
                return ("part", part.ref)
        for i, w in enumerate(self.c.wires):
            for (x1, y1), (x2, y2) in zip(w, w[1:]):
                if _seg_dist(wx, wy, x1, y1, x2, y2) < tol:
                    return ("wire", i)
        return None

    def pin_at(self, wx, wy):
        for part in self.c.parts:
            for num, name, x, y, _k in part.pin_points():
                if abs(x - wx) < 0.3 and abs(y - wy) < 0.3:
                    return part, num, x, y
        return None

    def on_wire(self, wx, wy):
        for w in self.c.wires:
            for (x1, y1), (x2, y2) in zip(w, w[1:]):
                if _seg_dist(wx, wy, x1, y1, x2, y2) < 1e-6:
                    return True
        return False

    # ---------------------------------------------------- mouse / keys
    def wheelEvent(self, e):
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        pos = e.position()
        wx, wy = self.s2w(pos)
        self.scale = max(4.0, min(120.0, self.scale * f))
        self.ox = pos.x() - wx * self.scale
        self.oy = pos.y() + wy * self.scale
        self.update()

    def mousePressEvent(self, e):
        self.setFocus()
        if e.button() in (Qt.MiddleButton, Qt.RightButton):
            if self.tool == "wire" and e.button() == Qt.RightButton and self.wire_pts:
                return self._finish_wire()
            self._pan = (e.position(), self.ox, self.oy)
            return
        wx, wy = self.s2w(e.position())
        sx, sy = _snap(wx), _snap(wy)
        if self.tool == "place" and self.place_kind:
            ref = self.c.add_part(self.place_kind, _snap(wx, 1.0), _snap(wy, 1.0), self.ghost_rot,
                                  mirror=self.ghost_mirror).ref
            self.sel = ("part", ref)
            self.changed.emit(f"Place {ref}")
            self.selected.emit(self.sel)
            self.update()
            return
        if self.tool == "wire":
            pt = [sx, sy]
            hitpin = self.pin_at(sx, sy)
            if self.wire_pts:
                corner = self._ortho(self.wire_pts[-1], pt)
                if corner != self.wire_pts[-1]:
                    self.wire_pts.append(corner)
                if corner != pt:
                    self.wire_pts.append(pt)
                if hitpin or self.on_wire(sx, sy):
                    return self._finish_wire()
            else:
                self.wire_pts = [pt]
            self.update()
            return
        if self.tool == "label":
            name, ok = QInputDialog.getText(self, "Net label", "Net name:", text="NET1")
            if ok and name.strip():
                self.c.add_label(name.strip(), sx, sy)
                self.changed.emit(f"Label {name}")
            self.update()
            return
        self.sel = self.hit(wx, wy)
        self.selected.emit(self.sel)
        if self.sel and self.sel[0] == "part":
            part = self.c.part(self.sel[1])
            pins = {(round(x, 3), round(y, 3)) for _n, _nm, x, y, _k in part.pin_points()}
            attached = [(wi, vi) for wi, w in enumerate(self.c.wires) for vi in (0, len(w) - 1)
                        if (round(w[vi][0], 3), round(w[vi][1], 3)) in pins]
            self._drag = ("part", part, part.x, part.y, wx, wy, attached, copy.deepcopy(self.c.wires))
        elif self.sel and self.sel[0] == "label":
            lb = self.c.labels[self.sel[1]]
            self._drag = ("label", lb, lb["x"], lb["y"], wx, wy)
        self.update()

    def mouseMoveEvent(self, e):
        self.mouse = self.s2w(e.position())
        if self._pan:
            p0, ox, oy = self._pan
            d = e.position() - p0
            self.ox, self.oy = ox + d.x(), oy + d.y()
        elif self._drag and self._drag[0] == "part":
            _k, part, x0, y0, mx, my, attached, wires0 = self._drag
            dx, dy = _snap(self.mouse[0] - mx, 1.0), _snap(self.mouse[1] - my, 1.0)
            part.x, part.y = x0 + dx, y0 + dy
            for wi, vi in attached:                       # drag wire ends with the pins, keep them square
                w, w0 = self.c.wires[wi], wires0[wi]
                w[vi] = [w0[vi][0] + dx, w0[vi][1] + dy]
                nb = 1 if vi == 0 else len(w) - 2
                if 0 < nb < len(w) - 1 or len(w) > 2:
                    if abs(w0[nb][1] - w0[vi][1]) < 1e-9:
                        w[nb] = [w0[nb][0], w0[nb][1] + dy]
                    elif abs(w0[nb][0] - w0[vi][0]) < 1e-9:
                        w[nb] = [w0[nb][0] + dx, w0[nb][1]]
        elif self._drag and self._drag[0] == "label":
            _k, lb, x0, y0, mx, my = self._drag
            lb["x"], lb["y"] = _snap(x0 + self.mouse[0] - mx), _snap(y0 + self.mouse[1] - my)
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag:
            k = self._drag[0]
            moved = (k == "part" and (self._drag[1].x, self._drag[1].y) != (self._drag[2], self._drag[3])) or \
                    (k == "label" and (self._drag[1]["x"], self._drag[1]["y"]) != (self._drag[2], self._drag[3]))
            self._drag = None
            if moved:
                self.changed.emit("Move")
        self._pan = None

    def mouseDoubleClickEvent(self, e):
        if self.tool == "wire":
            self._finish_wire()
        elif self.sel and self.sel[0] == "part":
            self.selected.emit(self.sel)

    def _finish_wire(self):
        pts = [p for i, p in enumerate(self.wire_pts) if i == 0 or p != self.wire_pts[i - 1]]
        self.wire_pts = []
        if len(pts) >= 2:
            self.c.add_wire(pts)
            self.changed.emit("Wire")
        self.update()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Escape:
            if self.tool == "wire" and self.wire_pts:
                return self._finish_wire()
            self.set_tool("select")
        elif k == Qt.Key_R:
            if self.tool == "place":
                self.ghost_rot = (self.ghost_rot + 90) % 360
            elif self.sel and self.sel[0] == "part":
                part = self.c.part(self.sel[1])
                part.rot = (part.rot + 90) % 360
                self.changed.emit(f"Rotate {part.ref}")
        elif k == Qt.Key_M:
            if self.tool == "place":
                self.ghost_mirror = not self.ghost_mirror
            elif self.sel and self.sel[0] == "part":
                part = self.c.part(self.sel[1])
                part.mirror = not part.mirror
                self.changed.emit(f"Mirror {part.ref}")
        elif k in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_selected()
        elif k == Qt.Key_W:
            self.set_tool("wire")
        elif k == Qt.Key_L:
            self.set_tool("label")
        elif k == Qt.Key_F:
            self.fit()
        else:
            return super().keyPressEvent(e)
        self.update()

    def delete_selected(self):
        if not self.sel:
            return
        kind, key = self.sel
        if kind == "part":
            self.c.remove_part(key)
        elif kind == "wire":
            self.c.wires.pop(key)
        elif kind == "label":
            self.c.labels.pop(key)
        self.sel = None
        self.selected.emit(None)
        self.changed.emit("Delete")
        self.update()

    # ---------------------------------------------------- export
    def render_to(self, painter_device, w, h):
        old = (self.scale, self.ox, self.oy, self.sel, self.tool, self.overlay)
        self.sel, self.tool, self.overlay = None, "select", {}
        x0, y0, x1, y1 = self.c.bounds()
        self.scale = min(w / max(x1 - x0, 1), h / max(y1 - y0, 1)) * 0.95
        self.ox = w / 2 - (x0 + x1) / 2 * self.scale
        self.oy = h / 2 + (y0 + y1) / 2 * self.scale
        p = QPainter(painter_device)
        self.paint(p, w, h, export=True)
        p.end()
        self.scale, self.ox, self.oy, self.sel, self.tool, self.overlay = old
        self.update()


def _Point(x, y):
    from shapely.geometry import Point
    return Point(x, y)


def _seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


# ====================================================================== PCB canvas
class PcbCanvas(QWidget):
    changed = Signal(str)
    status = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.c = Circuit()
        self.scale = 8.0
        self.ox, self.oy = 40.0, 400.0
        self.sel = None
        self.tool = "select"
        self.layer = "top"
        self.route: list = []
        self.route_net = ""
        self.markers: list = []
        self._drag = None
        self._pan = None
        self.mouse = (0.0, 0.0)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(400, 300)

    def w2s(self, x, y):
        return QPointF(self.ox + x * self.scale, self.oy - y * self.scale)

    def s2w(self, p):
        return ((p.x() - self.ox) / self.scale, (self.oy - p.y()) / self.scale)

    def fit(self):
        b = self.c.board
        self.scale = max(2.0, min(self.width() / (b.w + 10), self.height() / (b.h + 10)))
        self.ox = (self.width() - b.w * self.scale) / 2
        self.oy = (self.height() + b.h * self.scale) / 2
        self.update()

    def set_circuit(self, c):
        self.c = c
        self.sel = None
        self.route = []
        self.markers = []
        self.update()

    def set_tool(self, t):
        self.tool = t
        self.route = []
        self.status.emit({"select": "Drag footprints · R rotate · F flip to the bottom · Del removes a track",
                          "route": f"Route on {self.layer}: click a pad, click corners, double-click to finish · "
                                   "L switches layer (via) · Esc cancels"}.get(t, ""))
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#101418"))
        b = self.c.board
        p.setPen(QPen(QColor("#d0c040"), 1.5))
        p.setBrush(QColor("#0d3b1f"))
        shp = b.shape()
        path = QPainterPath()
        for ring in [shp.exterior, *shp.interiors]:
            pts = [self.w2s(x, y) for x, y in ring.coords]
            path.moveTo(pts[0])
            for q in pts[1:]:
                path.lineTo(q)
            path.closeSubpath()
        p.drawPath(path)
        for hx, hy, hd in b.holes:
            p.setBrush(QColor("#101418"))
            p.drawEllipse(self.w2s(hx, hy), hd / 2 * self.scale, hd / 2 * self.scale)
        pads = PCB.pads(self.c)
        cols = {"top": QColor(200, 60, 50, 220), "bottom": QColor(60, 110, 220, 200)}
        for layer in ("bottom", "top"):
            for i, t in enumerate(self.c.traces):
                if t["layer"] != layer or len(t["pts"]) < 2:
                    continue
                col = QColor("#ffffff") if self.sel == ("trace", i) else cols[layer]
                pen = QPen(col, max(1.0, t.get("width", b.track) * self.scale), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
                p.setPen(pen)
                for a, c in zip(t["pts"], t["pts"][1:]):
                    p.drawLine(self.w2s(*a), self.w2s(*c))
        for part in PCB.placed(self.c):
            if not part.pcb:
                continue
            g = PCB.courtyard(part)
            pts = [self.w2s(x, y) for x, y in g.exterior.coords]
            path = QPainterPath(pts[0])
            for q in pts[1:]:
                path.lineTo(q)
            selp = self.sel == ("part", part.ref)
            p.setPen(QPen(QColor("#ffffff") if selp else QColor("#e8e8e8") if part.pcb.get("side") != "bottom"
                          else QColor("#8898c8"), 1.6 if selp else 1, Qt.SolidLine if part.pcb.get("side") != "bottom"
                          else Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            f = QFont(self.font())
            f.setPixelSize(max(9, int(self.scale * 1.4)))
            p.setFont(f)
            bb = g.bounds
            p.drawText(self.w2s(bb[0], bb[3] + 0.3), part.ref)
        for pd in pads:
            col = QColor("#d4a020") if pd.drill > 0 else cols["top"]
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            w, h = pd.w * self.scale, pd.h * self.scale
            if pd.rot % 180 == 90:
                w, h = h, w
            c = self.w2s(pd.x, pd.y)
            r = QRectF(c.x() - w / 2, c.y() - h / 2, w, h)
            if pd.shape == "round":
                p.drawEllipse(r)
            elif pd.shape == "oval":
                p.drawRoundedRect(r, min(w, h) / 2, min(w, h) / 2)
            else:
                p.drawRect(r)
            if pd.drill > 0:
                p.setBrush(QColor("#101418"))
                p.drawEllipse(c, pd.drill / 2 * self.scale, pd.drill / 2 * self.scale)
        for v in self.c.vias:
            c = self.w2s(v["x"], v["y"])
            p.setBrush(QColor("#c0c0c0"))
            p.drawEllipse(c, v.get("dia", b.via_dia) / 2 * self.scale, v.get("dia", b.via_dia) / 2 * self.scale)
            p.setBrush(QColor("#101418"))
            p.drawEllipse(c, v.get("drill", b.via_drill) / 2 * self.scale, v.get("drill", b.via_drill) / 2 * self.scale)
        p.setPen(QPen(QColor(240, 230, 90, 200), 1, Qt.DashLine))
        for _net, a, c, _ra, _rb in PCB.ratsnest(self.c):
            p.drawLine(self.w2s(*a), self.w2s(*c))
        if self.route:
            p.setPen(QPen(cols[self.layer], max(1.0, b.track * self.scale), Qt.SolidLine, Qt.RoundCap))
            pts = self.route + [self._ortho(self.route[-1], self.mouse)]
            for a, c in zip(pts, pts[1:]):
                p.drawLine(self.w2s(*a), self.w2s(*c))
        p.setPen(QPen(QColor("#ff40ff"), 2))
        p.setBrush(Qt.NoBrush)
        for m in self.markers:
            if "x" in m:
                p.drawEllipse(self.w2s(m["x"], m["y"]), 8, 8)
        p.setPen(QColor("#a0a0a0"))
        p.drawText(10, self.height() - 10, f"Board {b.w:g} × {b.h:g} mm · layer: {self.layer} · "
                                          f"{len(self.c.traces)} tracks, {len(self.c.vias)} vias")
        p.end()

    def _ortho(self, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        if abs(dx) > 2 * abs(dy):
            return [b[0], a[1]]
        if abs(dy) > 2 * abs(dx):
            return [a[0], b[1]]
        d = min(abs(dx), abs(dy))
        return [a[0] + math.copysign(d, dx), a[1] + math.copysign(d, dy)]     # 45°

    def wheelEvent(self, e):
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        pos = e.position()
        wx, wy = self.s2w(pos)
        self.scale = max(1.0, min(80.0, self.scale * f))
        self.ox = pos.x() - wx * self.scale
        self.oy = pos.y() + wy * self.scale
        self.update()

    def _pad_at(self, wx, wy):
        for pd in PCB.pads(self.c):
            if math.hypot(pd.x - wx, pd.y - wy) <= max(pd.w, pd.h) / 2:
                return pd
        return None

    def mousePressEvent(self, e):
        self.setFocus()
        if e.button() in (Qt.MiddleButton, Qt.RightButton):
            self._pan = (e.position(), self.ox, self.oy)
            return
        wx, wy = self.s2w(e.position())
        if self.tool == "route":
            pd = self._pad_at(wx, wy)
            if not self.route:
                if pd is None:
                    return self.status.emit("Start a track on a pad")
                self.route = [[pd.x, pd.y]]
                self.route_net = pd.net
            else:
                q = [pd.x, pd.y] if pd else self._ortho(self.route[-1], [round(wx * 4) / 4, round(wy * 4) / 4])
                self.route.append(q)
                if pd:
                    self._finish_route()
            self.update()
            return
        self.sel = None
        for part in PCB.placed(self.c):
            if part.pcb and PCB.courtyard(part).buffer(0.2).contains(_Point(wx, wy)):
                self.sel = ("part", part.ref)
                self._drag = (part, part.pcb["x"], part.pcb["y"], wx, wy)
                break
        if not self.sel:
            for i, t in enumerate(self.c.traces):
                for a, c in zip(t["pts"], t["pts"][1:]):
                    if _seg_dist(wx, wy, *a, *c) < t.get("width", 0.4) / 2 + 2 / self.scale:
                        self.sel = ("trace", i)
                        break
                if self.sel:
                    break
        self.update()

    def mouseMoveEvent(self, e):
        self.mouse = list(self.s2w(e.position()))
        if self._pan:
            p0, ox, oy = self._pan
            d = e.position() - p0
            self.ox, self.oy = ox + d.x(), oy + d.y()
        elif self._drag:
            part, x0, y0, mx, my = self._drag
            part.pcb["x"] = round((x0 + self.mouse[0] - mx) / 0.635) * 0.635
            part.pcb["y"] = round((y0 + self.mouse[1] - my) / 0.635) * 0.635
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag:
            part, x0, y0, *_ = self._drag
            self._drag = None
            if (part.pcb["x"], part.pcb["y"]) != (x0, y0):
                self.changed.emit(f"Move {part.ref}")
        self._pan = None

    def mouseDoubleClickEvent(self, e):
        if self.tool == "route" and self.route:
            self._finish_route()

    def _finish_route(self):
        pts = [q for i, q in enumerate(self.route) if i == 0 or q != self.route[i - 1]]
        self.route = []
        if len(pts) >= 2:
            self.c.traces.append({"net": self.route_net, "layer": self.layer, "width": self.c.board.track,
                                  "pts": [[round(x, 3), round(y, 3)] for x, y in pts]})
            self.changed.emit("Track")
        self.update()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Escape:
            self.route = []
            self.set_tool("select")
        elif k == Qt.Key_L:
            if self.route:                                  # finish this layer's segment, drop a via, carry on
                last = self.route[-1]
                pts = self.route
                if len(pts) >= 2:
                    self.c.traces.append({"net": self.route_net, "layer": self.layer, "width": self.c.board.track,
                                          "pts": [[round(x, 3), round(y, 3)] for x, y in pts]})
                self.c.vias.append({"net": self.route_net, "x": round(last[0], 3), "y": round(last[1], 3),
                                    "drill": self.c.board.via_drill, "dia": self.c.board.via_dia})
                self.route = [last]
                self.changed.emit("Via")
            self.layer = "bottom" if self.layer == "top" else "top"
            self.status.emit(f"Routing on the {self.layer} layer")
        elif k in (Qt.Key_R, Qt.Key_F) and self.sel and self.sel[0] == "part":
            part = self.c.part(self.sel[1])
            if k == Qt.Key_R:
                part.pcb["rot"] = (part.pcb.get("rot", 0) + 90) % 360
            else:
                part.pcb["side"] = "bottom" if part.pcb.get("side") != "bottom" else "top"
            self.changed.emit(f"{'Rotate' if k == Qt.Key_R else 'Flip'} {part.ref}")
        elif k in (Qt.Key_Delete, Qt.Key_Backspace) and self.sel and self.sel[0] == "trace":
            self.c.traces.pop(self.sel[1])
            self.sel = None
            self.changed.emit("Delete track")
        elif k == Qt.Key_Home:
            self.fit()
        else:
            return super().keyPressEvent(e)
        self.update()


# ====================================================================== simulation panel
class SimPanel(QWidget):
    ran = Signal(dict)
    status = Signal(str)

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page
        self.result = None
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.kind = QComboBox()
        self.kind.addItem("DC operating point", "op")
        self.kind.addItem("Transient", "tran")
        self.kind.addItem("AC sweep", "ac")
        top.addWidget(QLabel("Analysis"))
        top.addWidget(self.kind)
        self.tstop = QLineEdit("auto")
        self.tstop.setToolTip("Stop time: 10m, 5u … or 'auto' (5 periods / 5 RC)")
        self.steps = QSpinBox()
        self.steps.setRange(50, 20000)
        self.steps.setValue(1000)
        self.fr = QLineEdit("10 1meg")
        self.fr.setToolTip("AC: start and stop frequency")
        for lab, w in (("Stop", self.tstop), ("Steps", self.steps), ("Freq", self.fr)):
            top.addWidget(QLabel(lab))
            top.addWidget(w)
        run = QPushButton("▶ Run")
        run.clicked.connect(self.run)
        top.addWidget(run)
        self.show_v = QCheckBox("Voltages on schematic")
        self.show_v.setChecked(True)
        top.addWidget(self.show_v)
        spice = QPushButton("SPICE netlist…")
        spice.clicked.connect(self.export_spice)
        top.addWidget(spice)
        top.addStretch(1)
        v.addLayout(top)
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Net / part", "Value", "Note"])
        self.table.horizontalHeader().setStretchLastSection(True)
        lv.addWidget(QLabel("Results (operating point)"))
        lv.addWidget(self.table, 2)
        lv.addWidget(QLabel("Plot"))
        self.traces = QListWidget()
        self.traces.itemChanged.connect(lambda _i: self.plot())
        lv.addWidget(self.traces, 1)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("color:#c07020")
        lv.addWidget(self.warn)
        from PySide6.QtWidgets import QPlainTextEdit
        self.serial_lab = QLabel("Serial monitor")
        self.serial = QPlainTextEdit()
        self.serial.setReadOnly(True)
        self.serial.setStyleSheet("font-family: Consolas, monospace;")
        self.serial.setMaximumHeight(160)
        lv.addWidget(self.serial_lab)
        lv.addWidget(self.serial)
        self.serial_lab.hide()
        self.serial.hide()
        split.addWidget(left)
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure
        self.fig = Figure(figsize=(6, 4), tight_layout=True)
        self.canvas = FigureCanvasQTAgg(self.fig)
        split.addWidget(self.canvas)
        split.setSizes([320, 700])
        v.addWidget(split, 1)

    def run(self):
        from ..circuit.model import parse_value
        from ..circuit.sim import SimError, simulate
        c = self.page.c
        kind = self.kind.currentData()
        opts = {}
        if kind == "tran":
            t = self.tstop.text().strip().lower()
            opts = {"tstop": 0.0 if t in ("", "auto") else parse_value(t), "steps": self.steps.value()}
        elif kind == "ac":
            a = (self.fr.text().split() + ["10", "1meg"])[:2]
            opts = {"fstart": parse_value(a[0], 10), "fstop": parse_value(a[1], 1e6)}
        self.status.emit("Simulating…")
        try:
            r = simulate(c, kind, **opts)
        except SimError as e:
            self.warn.setText(str(e))
            self.status.emit(str(e))
            return
        self.result = r
        c.sim = {"analysis": kind, **opts}
        self.warn.setText("\n".join(r["warnings"]))
        mcu = r.get("mcu") or {}
        self.serial_lab.setVisible(bool(mcu))
        self.serial.setVisible(bool(mcu))
        if mcu:
            lines = []
            for ref, m in mcu.items():
                lines += [f"[{ref} {t * 1000:9.1f} ms] {txt}" for t, txt in m["serial"]]
                if m["error"]:
                    lines.append(f"[{ref}] ⛔ {m['error']}")
            self.serial.setPlainText("\n".join(lines) or "(no serial output)")
        op = r["op"]
        nets = c.nets()
        rows = [(n, f"{v:.4g} V", "") for n, v in sorted(op["v"].items())
                if n != "GND" and len(nets.get(n, [])) > 1]
        for ref, i in sorted(op["i"].items()):
            if ":" in ref:
                continue
            note = f"{fmt_value(op['p'][ref], 'W')}" if ref in op["p"] else ""
            rows.append((ref, fmt_value(i, "A"), note))
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, val in enumerate(row):
                self.table.setItem(i, j, QTableWidgetItem(val))
        self.table.resizeColumnsToContents()
        self.traces.blockSignals(True)
        self.traces.clear()
        if kind in ("tran", "ac"):
            nets = c.nets()
            keys = [f"V({n})" for n in sorted(r["v"]) if n != "GND" and len(nets.get(n, [])) > 1]
            if kind == "tran":
                keys += [f"I({k})" for k in sorted(r["i"]) if ":" not in k]
            for i, k in enumerate(keys):
                it = QListWidgetItem(k)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if i < 3 else Qt.Unchecked)
                self.traces.addItem(it)
        self.traces.blockSignals(False)
        self.plot()
        self.ran.emit(r)
        self.status.emit({"op": "Operating point solved", "tran": f"Transient to {fmt_value(r.get('tstop', 0), 's')}",
                          "ac": f"AC sweep driven by {r.get('source')}"}[kind])

    def plot(self):
        self.fig.clear()
        r = self.result
        if not r or r["analysis"] == "op":
            ax = self.fig.add_subplot(111)
            ax.axis("off")
            ax.text(0.5, 0.5, "Run a transient or AC analysis to plot", ha="center", va="center")
            self.canvas.draw_idle()
            return
        sel = [self.traces.item(i).text() for i in range(self.traces.count())
               if self.traces.item(i).checkState() == Qt.Checked]
        if r["analysis"] == "tran":
            ax = self.fig.add_subplot(111)
            ax2 = None
            for ci, k in enumerate(sel):
                kind, name = k[0], k[2:-1]
                if kind == "V":
                    ax.plot(r["t"], r["v"][name], label=k, color=f"C{ci % 10}")
                else:
                    ax2 = ax2 or ax.twinx()
                    ax2.plot(r["t"], r["i"][name], "--", label=k, color=f"C{ci % 10}")
            ax.set_xlabel("time (s)")
            ax.set_ylabel("V")
            if ax2:
                ax2.set_ylabel("A")
                h1, l1 = ax.get_legend_handles_labels()
                h2, l2 = ax2.get_legend_handles_labels()
                ax.legend(h1 + h2, l1 + l2, fontsize=8)
            elif sel:
                ax.legend(fontsize=8)
            ax.grid(alpha=0.3)
        else:
            ax = self.fig.add_subplot(211)
            axp = self.fig.add_subplot(212, sharex=ax)
            import numpy as np
            for k in sel:
                name = k[2:-1]
                mag = np.maximum(np.array(r["v"][name]), 1e-12)
                ax.semilogx(r["f"], 20 * np.log10(mag), label=k)
                axp.semilogx(r["f"], r["phase"][name], label=k)
            ax.set_ylabel("dB")
            axp.set_ylabel("phase (°)")
            axp.set_xlabel("frequency (Hz)")
            ax.grid(alpha=0.3, which="both")
            axp.grid(alpha=0.3, which="both")
            if sel:
                ax.legend(fontsize=8)
        self.canvas.draw_idle()

    def export_spice(self):
        p, _ = QFileDialog.getSaveFileName(self, "SPICE netlist", f"{self.page.c.name}.cir", "SPICE (*.cir *.sp *.net)")
        if p:
            with open(p, "w") as f:
                f.write(self.page.c.spice())
            self.status.emit(f"Saved {p}")


# ====================================================================== the page
class CircuitPage(QWidget):
    closed = Signal()
    status = Signal(str)
    board_requested = Signal(str)

    def __init__(self, doc_getter, parent=None, lite=False):
        super().__init__(parent)
        self._doc = doc_getter
        self.lite = lite                   # Circuits module on its own: no 3D model to link to
        self.c = Circuit()
        self.undo_stack: list = []
        self.redo_stack: list = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        bar = QWidget()
        h = QHBoxLayout(bar)
        h.setContentsMargins(6, 3, 6, 3)
        back = QPushButton("◀ 3D model")
        back.clicked.connect(self.leave)
        back.setVisible(not lite)
        h.addWidget(back)
        self.box = QComboBox()
        self.box.setMinimumWidth(140)
        self.box.activated.connect(lambda _i: self.load(self.box.currentText()))
        h.addWidget(self.box)
        for text, tip, fn in (("New", "New circuit", self.new), ("Rename", "Rename this circuit", self.rename),
                              ("Delete", "Delete this circuit", self.delete), ("↶", "Undo (Ctrl+Z)", self.undo),
                              ("↷", "Redo (Ctrl+Y)", self.redo)) + (() if lite else (
                              ("Import…", "Add the circuits from a .dcircuit file", self.import_file),
                              ("Export…", "Save this circuit as a .dcircuit file", self.export_file))):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        self.hint = QLabel()
        self.hint.setStyleSheet("color:gray")
        h.addWidget(self.hint)
        self.icarus_btn = QToolButton()
        self.icarus_btn.setText("Icarus")
        self.icarus_btn.setCheckable(True)
        self.icarus_btn.setToolTip("Icarus co-pilot: describe a circuit and it builds, checks and simulates it — "
                                   "or lays out and routes the PCB (Ctrl+I)")
        self.icarus_btn.clicked.connect(self.toggle_icarus)
        h.addWidget(self.icarus_btn)
        v.addWidget(bar)
        self.icarus = None
        self.dims_page = lambda: None                   # set by the main window: DIMS for stock / linking
        self.tabs = QTabWidget()
        self.split = QSplitter(Qt.Horizontal)
        self.split.addWidget(self.tabs)
        v.addWidget(self.split, 1)
        self.tabs.addTab(self._schematic_tab(), "Schematic")
        self.sim = SimPanel(self)
        self.sim.status.connect(self._status)
        self.sim.ran.connect(self._sim_ran)
        self.tabs.addTab(self.sim, "Simulate")
        self.tabs.addTab(self._pcb_tab(), "PCB")
        self.tabs.currentChanged.connect(self._tab_changed)
        QShortcut(QKeySequence.Undo, self, self.undo)
        QShortcut(QKeySequence.Redo, self, self.redo)
        QShortcut(QKeySequence("Ctrl+I"), self, lambda: self.toggle_icarus())

    # ------------------------------------------------------------ tabs
    def _schematic_tab(self):
        w = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(4, 4, 4, 4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search parts…")
        self.search.textChanged.connect(self._fill_palette)
        lv.addWidget(self.search)
        self.palette = QTreeWidget()
        self.palette.setHeaderHidden(True)
        self.palette.itemClicked.connect(self._palette_pick)
        lv.addWidget(self.palette, 1)
        tools = QHBoxLayout()
        for text, tip, fn in (("Select", "Select / move (Esc)", lambda: self.sch.set_tool("select")),
                              ("Wire", "Draw wires (W)", lambda: self.sch.set_tool("wire")),
                              ("Label", "Net label (L)", lambda: self.sch.set_tool("label"))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            tools.addWidget(b)
        lv.addLayout(tools)
        w.addWidget(left)
        self.sch = SchematicCanvas()
        self.sch.changed.connect(self._changed)
        self.sch.selected.connect(self._show_props)
        self.sch.status.connect(self.hint.setText)
        w.addWidget(self.sch)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(4, 4, 4, 4)
        self.props_box = QWidget()
        self.props = QFormLayout(self.props_box)
        rv.addWidget(QLabel("<b>Properties</b>"))
        rv.addWidget(self.props_box)
        row = QHBoxLayout()
        for text, fn in (("ERC", self.run_erc), ("Annotate", self.annotate), ("BOM…", self.bom)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        rv.addLayout(row)
        row = QHBoxLayout()
        for text, fn in (("Export SVG/PDF…", self.export_schematic), ("DIMS…", self.dims_dialog)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        rv.addLayout(row)
        rv.addWidget(QLabel("<b>Checks</b>"))
        self.erc_list = QListWidget()
        self.erc_list.itemClicked.connect(self._erc_pick)
        rv.addWidget(self.erc_list, 1)
        w.addWidget(right)
        w.setSizes([210, 900, 260])
        self._fill_palette()
        return w

    def _pcb_tab(self):
        w = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(4, 4, 4, 4)
        f = QFormLayout()
        self.bw = QDoubleSpinBox()
        self.bh = QDoubleSpinBox()
        for sb in (self.bw, self.bh):
            sb.setRange(5, 1000)
            sb.setSuffix(" mm")
            sb.setDecimals(1)
            sb.editingFinished.connect(self._board_size)
        self.track = QDoubleSpinBox()
        self.track.setRange(0.1, 5)
        self.track.setSingleStep(0.05)
        self.track.setSuffix(" mm")
        self.track.editingFinished.connect(self._board_size)
        self.clear = QDoubleSpinBox()
        self.clear.setRange(0.1, 2)
        self.clear.setSingleStep(0.05)
        self.clear.setSuffix(" mm")
        self.clear.editingFinished.connect(self._board_size)
        f.addRow("Width", self.bw)
        f.addRow("Height", self.bh)
        f.addRow("Track", self.track)
        f.addRow("Clearance", self.clear)
        lv.addLayout(f)
        for text, tip, fn in (
                ("Auto-place", "Place every footprint in rows, connected parts together", self.auto_place),
                ("Route tracks", "Draw a track by hand (click a pad, corners, double-click)", lambda: self.pcbv.set_tool("route")),
                ("Autoroute", "Route every unrouted connection on two layers", self.autoroute),
                ("Optimise size…", "Find the smallest board that still routes and passes DRC", self.optimize_size),
                ("Clear routing", "Remove all tracks and vias", self.clear_routing),
                ("DRC", "Design rule check: clearances, unrouted, off-board, overlaps", self.drc),
                ("Gerbers + drill…", "Zip of Gerber RS-274X layers and Excellon drill, for a board house", self.gerbers),
                ("Outline from sketch…", "Shape the board from a sketch in the 3D model (circles become mounting "
                 "holes)", self.outline_from_sketch),
                ("Corner holes", "M3 mounting holes at the corners", self.corner_holes),
                ("Board → 3D model", "Add the board (with parts) to the 3D model as its own object", self.to_3d),
                ("Mount on part…", "Place the 3D board on a face of another part, with standoffs", self.mount)):
            if self.lite and fn in (self.outline_from_sketch, self.to_3d, self.mount):
                continue                    # these need the 3D model
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            lv.addWidget(b)
        lv.addWidget(QLabel("<b>DRC</b>"))
        self.drc_list = QListWidget()
        lv.addWidget(self.drc_list, 1)
        w.addWidget(left)
        self.pcbv = PcbCanvas()
        self.pcbv.changed.connect(self._changed)
        self.pcbv.status.connect(self.hint.setText)
        w.addWidget(self.pcbv)
        w.setSizes([230, 1000])
        return w

    def _tab_changed(self, i):
        if i == 2:
            if not any(p.pcb for p in PCB.placed(self.c)) and PCB.placed(self.c):
                PCB.auto_place(self.c, keep_placed=True)
                self._save("Place footprints")
            self._sync_board_fields()
            self.pcbv.set_circuit(self.c)
            self.pcbv.fit()
            self.pcbv.set_tool("select")
        elif i == 0:
            self.sch.update()

    # ------------------------------------------------------------ circuit list
    # ------------------------------------------------------------ Icarus co-pilot
    def toggle_icarus(self, on=None):
        if on is None or not isinstance(on, bool):
            on = self.icarus is None or not self.icarus.isVisible()
        if on and self.icarus is None:
            from ..ai.tools_circuit import CIRCUIT_EXAMPLES, CIRCUIT_SYSTEM, TOOL, CircuitToolExecutor
            from .copilot_panel import CopilotPanel
            ex = CircuitToolExecutor(self, self._doc, lambda: self.dims_page())
            self.icarus = CopilotPanel(None, executor=ex, tools=[TOOL], system=CIRCUIT_SYSTEM,
                                       examples=CIRCUIT_EXAMPLES,
                                       welcome=("Design a circuit with Icarus",
                                                "Icarus ({who}) builds the schematic, sizes the parts, checks it "
                                                "(ERC + simulation) and lays out the PCB — each change can be "
                                                "undone with ↶. Try one:"))
            self.icarus.setMinimumWidth(320)
            self.split.addWidget(self.icarus)
            tot = max(self.split.width(), 1200)
            self.split.setSizes([tot - 420, 420])
        if self.icarus is not None:
            self.icarus.setVisible(on)
        self.icarus_btn.setChecked(on)

    def refresh(self):
        doc = self._doc()
        names = [c.name for c in circuits(doc)]
        if not names:
            new_circuit(doc, "Circuit1")
            names = ["Circuit1"]
        cur = self.c.name if self.c.name in names else names[0]
        self.box.blockSignals(True)
        self.box.clear()
        self.box.addItems(names)
        self.box.setCurrentText(cur)
        self.box.blockSignals(False)
        self.load(cur)

    def load(self, name):
        doc = self._doc()
        for c in circuits(doc):
            if c.name == name:
                self.c = c
                break
        self.undo_stack, self.redo_stack = [], []
        self._last = json.dumps(self.c.to_dict())
        self.sch.set_circuit(self.c)
        self.pcbv.set_circuit(self.c)
        self._sync_board_fields()
        self._show_props(None)
        self.run_erc(quiet=True)
        self.sch.fit()

    def new(self):
        name, ok = QInputDialog.getText(self, "New circuit", "Name:", text=f"Circuit{len(circuits(self._doc())) + 1}")
        if not ok or not name.strip():
            return
        try:
            self.c = new_circuit(self._doc(), name.strip())
        except ValueError as e:
            return QMessageBox.warning(self, "Circuit", str(e))
        self.refresh()

    def rename(self):
        name, ok = QInputDialog.getText(self, "Rename circuit", "Name:", text=self.c.name)
        if ok and name.strip() and name.strip() != self.c.name:
            old = self.c.name
            self.c.name = name.strip()
            put_circuit(self._doc(), self.c, old_name=old)
            self.refresh()

    def delete(self):
        if QMessageBox.question(self, "Delete circuit", f"Delete {self.c.name}? This can't be undone.") != \
                QMessageBox.Yes:
            return
        delete_circuit(self._doc(), self.c.name)
        self.c = Circuit()
        self.refresh()

    # ------------------------------------------------------------ editing plumbing
    def _save(self, what=""):
        put_circuit(self._doc(), self.c)
        if what:
            self._status(what)

    def _changed(self, what):
        if getattr(self, "_last", None):
            self.undo_stack.append(self._last)
            self.undo_stack = self.undo_stack[-100:]
        self.redo_stack.clear()
        self._save(what)
        self._last = json.dumps(self.c.to_dict())
        self.sch.overlay = {}
        self.run_erc(quiet=True)
        if self.sch.sel and self.sch.sel[0] == "part":
            self._show_props(self.sch.sel)
        self.pcbv.update()

    def _snapshot_baseline(self):
        self._last = json.dumps(self.c.to_dict())

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(json.dumps(self.c.to_dict()))
        self._restore(self.undo_stack.pop())

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(json.dumps(self.c.to_dict()))
        self._restore(self.redo_stack.pop())

    def _restore(self, snap):
        self.c = Circuit.from_dict(json.loads(snap))
        self._last = snap
        put_circuit(self._doc(), self.c)
        self.sch.set_circuit(self.c)
        self.pcbv.set_circuit(self.c)
        self.run_erc(quiet=True)

    def _status(self, t):
        self.status.emit(t)

    # ------------------------------------------------------------ palette / properties
    def _fill_palette(self):
        self.palette.clear()
        found = P.search(self.search.text() if hasattr(self, "search") else "")
        for cat in P.CATEGORIES:
            items = [p for p in found if p.category == cat]
            if not items:
                continue
            top = QTreeWidgetItem([cat])
            for p in items:
                it = QTreeWidgetItem([f"{p.label}  ·  {p.value}" if p.value and p.category != "Power" else p.label])
                it.setData(0, Qt.UserRole, p.kind)
                it.setToolTip(0, p.description)
                top.addChild(it)
            self.palette.addTopLevelItem(top)
            top.setExpanded(bool(self.search.text()) or cat in ("Passives", "Sources", "Power", "Semiconductors"))

    def _palette_pick(self, it, _col):
        kind = it.data(0, Qt.UserRole)
        if kind:
            self.sch.set_tool("place", kind)
            self.sch.setFocus()

    def _show_props(self, sel):
        while self.props.rowCount():
            self.props.removeRow(0)
        if not sel or sel[0] != "part":
            self.props.addRow(QLabel("Select a part to edit it.\nPlace parts from the list on the left."))
            return
        try:
            p = self.c.part(sel[1])
        except KeyError:
            return
        d = p.defn
        self.props.addRow(QLabel(f"<b>{d.label}</b><br><span style='color:gray'>{d.description}</span>"))
        ref = QLineEdit(p.ref)
        ref.editingFinished.connect(lambda: self._set_prop(p, "ref", ref.text().strip()))
        self.props.addRow("Reference", ref)
        if d.model not in ("GND",):
            val = QLineEdit(p.value)
            val.setToolTip("Values take SI prefixes: 4k7, 100n, 2.2u, 1meg")
            val.editingFinished.connect(lambda: self._set_prop(p, "value", val.text().strip()))
            self.props.addRow("Value", val)
        rot = QComboBox()
        rot.addItems(["0", "90", "180", "270"])
        rot.setCurrentText(str(p.rot))
        rot.currentTextChanged.connect(lambda t: self._set_prop(p, "rot", int(t)))
        self.props.addRow("Rotation", rot)
        mir = QCheckBox()
        mir.setChecked(p.mirror)
        mir.toggled.connect(lambda on: self._set_prop(p, "mirror", on))
        self.props.addRow("Mirror", mir)
        if d.model == "MCU":
            prog = QPushButton("Program…")
            prog.setToolTip("Write the program this board runs in the simulation (Arduino sketch or Python)")
            prog.clicked.connect(lambda: self.edit_program(p))
            lines = len((p.prm().get("code") or "").strip().splitlines())
            self.props.addRow("Program", prog)
            self.props.addRow(QLabel(f"<span style='color:gray'>{lines} lines</span>" if lines else
                                     "<span style='color:gray'>none yet (runs an idle loop)</span>"))
        for k, dv in d.params.items():
            if k in ("color", "net", "code", "pwm"):
                continue
            cur = p.prm().get(k, dv)
            if isinstance(dv, bool):
                cb = QCheckBox()
                cb.setChecked(bool(cur))
                cb.toggled.connect(lambda on, k=k: self._set_param(p, k, on))
                self.props.addRow(k, cb)
            elif isinstance(dv, (int, float)):
                le = QLineEdit(f"{cur:g}")
                le.editingFinished.connect(lambda le=le, k=k: self._set_param(p, k, _num(le.text(), dv)))
                self.props.addRow(k, le)
            else:
                le = QLineEdit(str(cur))
                le.editingFinished.connect(lambda le=le, k=k: self._set_param(p, k, le.text().strip()))
                self.props.addRow(k, le)
        if d.model not in ("GND", "NET"):
            inv = self._inv()
            did = p.params.get("dims_id")
            hit = next((q for q in inv.parts if q.get("id") == did), None) if (inv and did) else None
            txt = (f"<b>{hit.get('name')}</b> · stock {hit.get('currentStock', 0):g}"
                   + (f" · {inv.location_label_for(hit.get('locationId'))}" if hit.get("locationId") else "")) if hit \
                else ("<span style='color:gray'>not linked</span>" if inv else "<span style='color:gray'>DIMS not open</span>")
            row = QWidget()
            rh = QHBoxLayout(row)
            rh.setContentsMargins(0, 0, 0, 0)
            lab = QLabel(txt)
            lab.setWordWrap(True)
            rh.addWidget(lab, 1)
            if inv:
                lk = QToolButton()
                lk.setText("Link…")
                lk.clicked.connect(lambda: self.link_part(p.ref))
                rh.addWidget(lk)
            self.props.addRow("DIMS", row)
        pins = ", ".join(f"{n}:{nm}" for n, nm, *_ in d.pins)
        lab = QLabel(f"Pins {pins}<br>Footprint {d.footprint or '—'}")
        lab.setWordWrap(True)
        lab.setStyleSheet("color:gray")
        self.props.addRow(lab)

    def _set_prop(self, p, key, val):
        if getattr(p, key) == val or (key == "ref" and not val):
            return
        if key == "ref" and any(q.ref == val for q in self.c.parts):
            return QMessageBox.warning(self, "Circuit", f"{val} is already used")
        setattr(p, key, val)
        if key == "ref":
            self.sch.sel = ("part", val)
        self._changed(f"{p.ref}: {key}")
        self.sch.update()

    def edit_program(self, part):
        dlg = ProgramDialog(part.prm().get("code", ""), part.prm().get("pwm", "average"), self)
        if dlg.exec():
            part.params["code"] = dlg.code()
            part.params["pwm"] = dlg.pwm.currentData()
            self._changed(f"{part.ref}: program")
            self._show_props(("part", part.ref))

    def _set_param(self, p, key, val):
        p.params[key] = val
        self._changed(f"{p.ref}: {key}")
        self.sch.update()

    # ------------------------------------------------------------ schematic actions
    def run_erc(self, quiet=False):
        self.erc_list.clear()
        items = self.c.erc()
        for e in items:
            it = QListWidgetItem(("⛔ " if e["level"] == "error" else "⚠ ") + e["message"])
            it.setData(Qt.UserRole, e.get("ref"))
            self.erc_list.addItem(it)
        if not items:
            self.erc_list.addItem("✓ No problems")
        if not quiet:
            self._status(f"ERC: {sum(e['level'] == 'error' for e in items)} errors, "
                         f"{sum(e['level'] == 'warning' for e in items)} warnings")

    def _erc_pick(self, it):
        ref = it.data(Qt.UserRole)
        if ref:
            self.sch.sel = ("part", ref)
            self._show_props(self.sch.sel)
            self.sch.update()

    def annotate(self):
        self.c.annotate()
        self._changed("Annotate")
        self.sch.update()

    def bom(self):
        rows = self.c.bom()
        d = QTableWidget(len(rows), 5)
        d.setWindowTitle(f"BOM — {self.c.name}")
        d.setHorizontalHeaderLabels(["Qty", "References", "Part", "Value", "Footprint"])
        for i, r in enumerate(rows):
            for j, k in enumerate(("qty", "refs", "part", "value", "footprint")):
                d.setItem(i, j, QTableWidgetItem(str(r[k])))
        d.resizeColumnsToContents()
        d.resize(720, 360)
        d.setWindowFlag(Qt.Window)
        d.setParent(self, Qt.Window)
        d.show()
        p, _ = QFileDialog.getSaveFileName(self, "Save BOM as CSV (or cancel)", f"{self.c.name}-BOM.csv", "CSV (*.csv)")
        if p:
            import csv
            with open(p, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["Qty", "References", "Part", "Value", "Footprint", "Description"])
                for r in rows:
                    w.writerow([r["qty"], r["refs"], r["part"], r["value"], r["footprint"], r["description"]])
            self._status(f"Saved {p}")

    def bom_to_dims(self):
        win = self.window()
        page = getattr(win, "inventory_page", None)
        if page is None:
            return QMessageBox.information(self, "DIMS", "DIMS isn't available in this window.")
        name, ok = QInputDialog.getText(self, "BOM → DIMS", "Project:", text=self.c.name)
        if not ok or not name.strip():
            return
        from ..circuit.dims import send_bom
        before = page.inv.dump_values()
        try:
            r = send_bom(page.inv, self.c, name.strip())
        except ValueError as e:
            return QMessageBox.warning(self, "DIMS", str(e))

        def undo():
            page.inv.load_values(before)
            page.commit("Circuit BOM undone")
        page.commit(f"Circuit BOM → {r['project']}: {len(r['added'])} new parts, {len(r['linked'])} linked", undo)
        self._status(f"BOM sent to DIMS project {r['project']}")

    # ------------------------------------------------------------ DIMS
    def _inv(self):
        page = getattr(self.window(), "inventory_page", None)
        return getattr(page, "inv", None)

    def _dims_commit(self, what, before):
        page = getattr(self.window(), "inventory_page", None)
        if page is None:
            return

        def undo():
            page.inv.load_values(before)
            page.commit(f"{what} undone")
        page.commit(what, undo)

    def link_part(self, ref):
        inv = self._inv()
        if inv is None:
            return
        part = self.c.part(ref)
        dlg = DimsPickDialog(inv, f"{part.defn.label} {part.value}", self)
        if dlg.exec():
            from ..circuit.dims import link
            link(self.c, ref, dlg.picked)
            self._changed(f"{ref}: DIMS link")
            self._show_props(("part", ref))

    def dims_dialog(self):
        inv = self._inv()
        if inv is None:
            return QMessageBox.information(self, "DIMS", "DIMS isn't available in this window.")
        DimsDialog(self, inv).exec()
        self._show_props(self.sch.sel)

    def export_schematic(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export schematic", f"{self.c.name}.svg", "SVG (*.svg);;PDF (*.pdf)")
        if not p:
            return
        export_schematic(self.sch, p)
        self._status(f"Saved {p}")

    # ------------------------------------------------------------ simulation
    def _sim_ran(self, r):
        self.sch.overlay = r["op"]["v"] if self.sim.show_v.isChecked() else {}
        self.sch.update()

    # ------------------------------------------------------------ PCB actions
    def _sync_board_fields(self):
        b = self.c.board
        for sb, val in ((self.bw, b.w), (self.bh, b.h), (self.track, b.track), (self.clear, b.clearance)):
            sb.blockSignals(True)
            sb.setValue(val)
            sb.blockSignals(False)

    def _board_size(self):
        b = self.c.board
        new = (self.bw.value(), self.bh.value(), self.track.value(), self.clear.value())
        if new != (b.w, b.h, b.track, b.clearance):
            b.w, b.h, b.track, b.clearance = new
            self._changed("Board")
            self.pcbv.fit()

    def auto_place(self):
        PCB.clear_routing(self.c)
        PCB.auto_place(self.c)
        self._sync_board_fields()
        self._changed("Auto-place")
        self.pcbv.fit()

    def autoroute(self):
        self._status("Routing…")
        r = PCB.autoroute(self.c)
        self._changed(f"Autoroute: {r['routed']} routed" + (f", {len(r['failed'])} failed" if r["failed"] else ""))
        if r["failed"]:
            self.drc_list.clear()
            for f in r["failed"]:
                self.drc_list.addItem("⛔ not routed: " + f)
        self.pcbv.update()

    def optimize_size(self):
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        d = QDialog(self)
        d.setWindowTitle("Optimise board size")
        f = QFormLayout(d)
        margin, gap, aspect = QDoubleSpinBox(), QDoubleSpinBox(), QDoubleSpinBox()
        for sb, val, lo, hi, suf in ((margin, 1.5, 0.5, 20, " mm"), (gap, 1.0, 0.2, 10, " mm"), (aspect, 2.0, 1.0, 10, " : 1")):
            sb.setRange(lo, hi)
            sb.setValue(val)
            sb.setSingleStep(0.25)
            sb.setSuffix(suf)
        effort = QComboBox()
        effort.addItems(["Quick", "Normal", "Thorough"])
        effort.setCurrentIndex(1)
        rot = QCheckBox("Rotate parts")
        rot.setChecked(True)
        f.addRow(QLabel("Anneals the placement (area + wire length), shrinks the board around it and autoroutes to "
                        "check it. Needs no overlaps and a clean DRC; spreads parts out and retries if routing fails."))
        f.addRow("Edge margin", margin)
        f.addRow("Min. gap between parts", gap)
        f.addRow("Max. aspect ratio", aspect)
        f.addRow("Effort", effort)
        f.addRow(rot)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if not d.exec():
            return
        self._status("Optimising board size…")
        try:
            r = PCB.optimize_size(self.c, margin=margin.value(), gap=gap.value(), max_aspect=aspect.value(),
                                  effort=(1200, 3000, 8000)[effort.currentIndex()], rotate=rot.isChecked())
        except ValueError as e:
            return QMessageBox.warning(self, "Optimise", str(e))
        if r.get("message"):
            QMessageBox.information(self, "Optimise", r["message"])
            return
        self._sync_board_fields()
        self._changed(f"Board {r['before'][0]:g}×{r['before'][1]:g} → {r['after'][0]:g}×{r['after'][1]:g} mm "
                      f"(−{r['area_saved_pct']:g} %)")
        self.pcbv.fit()
        self.drc()

    def clear_routing(self):
        PCB.clear_routing(self.c)
        self._changed("Clear routing")

    def drc(self):
        items = PCB.drc(self.c)
        self.drc_list.clear()
        for e in items:
            self.drc_list.addItem(("⛔ " if e["level"] == "error" else "⚠ ") + e["message"])
        if not items:
            self.drc_list.addItem("✓ DRC clean")
        self.pcbv.markers = items
        self.pcbv.update()
        self._status(f"DRC: {len(items)} item(s)")

    def gerbers(self):
        p, _ = QFileDialog.getSaveFileName(self, "Gerbers + drill", f"{self.c.name}-gerbers.zip", "Zip (*.zip)")
        if p:
            PCB.export_gerbers(self.c, p)
            self._status(f"Saved {p}")

    # ------------------------------------------------------------ 3D model links
    def leave(self):
        self.sync_3d()
        self.closed.emit()

    def import_file(self, path=None):
        from ..circuit import files as CF
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Import circuits", "", CF.FILTER)
        if not path:
            return []
        try:
            names = CF.import_into(self._doc(), path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Import circuits", str(e))
            return []
        if names:
            self.c = Circuit(names[0])
            self.refresh()
            self._status(f"Imported {', '.join(names)}")
        return names

    def export_file(self, path=None):
        from ..circuit import files as CF
        self._save()
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Export circuit", f"{self.c.name}{CF.EXT}", CF.FILTER)
        if not path:
            return None
        p = CF.export_from(self._doc(), path, [self.c.name])
        self._status(f"Saved {p}")
        return p

    def sync_3d(self):
        if self.lite:
            return
        from ..circuit.link3d import sync_boards
        try:
            done = sync_boards(self._doc(), self.c)
        except Exception as e:  # noqa: BLE001
            return self._status(f"3D board not updated: {e}")
        if done:
            self._status(f"3D board updated ({', '.join(done)})")

    def outline_from_sketch(self):
        from ..circuit.link3d import apply_outline, clear_outline, outline_from_sketch, sketches
        names = sketches(self._doc())
        items = ["(rectangle — no sketch)"] + names
        cur = self.c.board.source if self.c.board.source in names else items[0]
        name, ok = QInputDialog.getItem(self, "Board outline", "Sketch (its closed profile becomes the board; "
                                        "small circles become mounting holes):", items, items.index(cur), False)
        if not ok:
            return
        if name == items[0]:
            clear_outline(self.c)
            self._changed("Board outline cleared")
        else:
            try:
                o = outline_from_sketch(self._doc(), name)
            except ValueError as e:
                return QMessageBox.warning(self, "Board outline", str(e))
            apply_outline(self.c, o, name)
            self._changed(f"Board outline from {name}: {o['w']:g} × {o['h']:g} mm, {len(o['holes'])} holes")
        self._sync_board_fields()
        self.pcbv.fit()

    def corner_holes(self):
        from ..circuit.link3d import corner_holes
        corner_holes(self.c)
        self._changed("Corner mounting holes")

    def mount(self):
        from ..circuit.link3d import board_features
        doc = self._doc()
        if not board_features(doc, self.c.name):
            self.to_3d()
        dlg = MountDialog(doc, self.c, self)
        if not dlg.exec():
            return
        from ..circuit.link3d import mount_board
        try:
            r = mount_board(doc, self.c, **dlg.values())
        except Exception as e:  # noqa: BLE001
            return QMessageBox.warning(self, "Mount board", str(e))
        self._status(f"{r['object']} on {dlg.values()['target']} ({r['face']})"
                     + (f", standoffs in {r['standoffs']}" if r["standoffs"] else ""))
        self.board_requested.emit(r["object"])

    def to_3d(self):
        if not any(p.pcb for p in PCB.placed(self.c)):
            return QMessageBox.information(self, "Board", "Place the footprints first (Auto-place).")
        from ..circuit.feature import board_to_model
        try:
            f = board_to_model(self._doc(), self.c)
        except Exception as e:  # noqa: BLE001
            return QMessageBox.warning(self, "Board", str(e))
        self._status(f"{f.name} in object {f.obj}")
        self.board_requested.emit(f.obj)


from PySide6.QtWidgets import QDialog as _QDialog  # noqa: E402


class ProgramDialog(_QDialog):
    """Edit the program a microcontroller runs in the simulation."""

    def __init__(self, code: str, pwm: str = "average", parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QDialogButtonBox, QPlainTextEdit
        from ..circuit.mcu import EXAMPLES
        self.setWindowTitle("Microcontroller program")
        self.resize(820, 640)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Example"))
        self.ex = QComboBox()
        self.ex.addItem("—")
        self.ex.addItems(list(EXAMPLES))
        self.ex.activated.connect(self._example)
        top.addWidget(self.ex)
        top.addWidget(QLabel("PWM"))
        self.pwm = QComboBox()
        self.pwm.addItem("Average voltage (fast)", "average")
        self.pwm.addItem("Real 490 Hz pulses (needs small steps)", "real")
        self.pwm.setCurrentIndex(max(0, self.pwm.findData(pwm)))
        top.addWidget(self.pwm)
        chk = QPushButton("Check")
        chk.clicked.connect(self.check)
        top.addWidget(chk)
        imp = QPushButton("Open .ino…")
        imp.clicked.connect(self._open)
        top.addWidget(imp)
        top.addStretch(1)
        v.addLayout(top)
        self.ed = QPlainTextEdit(code or EXAMPLES["Blink"])
        f = QFont("Consolas")
        f.setStyleHint(QFont.Monospace)
        f.setPointSize(10)
        self.ed.setFont(f)
        self.ed.setTabStopDistance(28)
        v.addWidget(self.ed, 1)
        self.msg = QLabel("Arduino sketch (setup / loop, pinMode, digitalWrite/Read, analogWrite/Read, delay, millis, "
                          "Serial.print…) or Python with def setup() / def loop().")
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet("color:gray")
        v.addWidget(self.msg)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def code(self):
        return self.ed.toPlainText()

    def _example(self, i):
        from ..circuit.mcu import EXAMPLES
        if i > 0:
            self.ed.setPlainText(EXAMPLES[self.ex.currentText()])

    def _open(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open sketch", "", "Arduino sketch (*.ino *.cpp *.c *.py)")
        if p:
            with open(p, encoding="utf-8", errors="replace") as f:
                self.ed.setPlainText(f.read())

    def check(self):
        from ..circuit.mcu import Mcu, McuError
        try:
            m = Mcu("check", self.code(), [])
            compile(m.py, "<sketch>", "exec")
            n = len([ln for ln in m.py.splitlines() if ln.strip() and ln.strip() != "pass"])
            self.msg.setStyleSheet("color:#2e8b57")
            self.msg.setText(f"✓ Reads fine ({n} statements).")
            return True
        except (McuError, SyntaxError) as e:
            self.msg.setStyleSheet("color:#c0392b")
            self.msg.setText(f"⛔ {e}")
            return False


class DimsPickDialog(_QDialog):
    """Pick an inventory part to link a schematic part to."""

    def __init__(self, inv, hint: str, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QDialogButtonBox
        self.inv, self.picked = inv, None
        self.setWindowTitle("Link to a DIMS part")
        self.resize(560, 480)
        v = QVBoxLayout(self)
        self.q = QLineEdit(hint.split()[-1] if hint else "")
        self.q.setPlaceholderText("Search name, part number, category…")
        self.q.textChanged.connect(self.fill)
        v.addWidget(self.q)
        self.lst = QListWidget()
        self.lst.itemDoubleClicked.connect(lambda _i: self.accept())
        v.addWidget(self.lst, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        unlink = bb.addButton("Unlink", QDialogButtonBox.ResetRole)
        unlink.clicked.connect(self._unlink)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.fill()

    def fill(self):
        t = self.q.text().lower().strip()
        self.lst.clear()
        for p in sorted(self.inv.parts, key=lambda p: (p.get("category") != "Electronics", p.get("name", "").lower())):
            hay = " ".join(str(p.get(k, "")) for k in ("name", "partNumber", "category", "notes")).lower()
            if t and t not in hay:
                continue
            it = QListWidgetItem(f"{p.get('name')}  ·  {p.get('partNumber') or '—'}  ·  stock {p.get('currentStock', 0):g}")
            it.setData(Qt.UserRole, p["id"])
            self.lst.addItem(it)
            if self.lst.count() >= 400:
                break

    def _unlink(self):
        self.picked = None
        self.done(1)

    def accept(self):
        it = self.lst.currentItem()
        if it is None:
            return
        self.picked = it.data(Qt.UserRole)
        super().accept()


class DimsDialog(_QDialog):
    """Stock check of the circuit's BOM against DIMS, with linking, creating parts and allocation to a project."""

    def __init__(self, page, inv):
        super().__init__(page)
        from PySide6.QtWidgets import QDialogButtonBox
        self.page, self.inv = page, inv
        self.setWindowTitle(f"DIMS — {page.c.name}")
        self.resize(1050, 560)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Boards to build"))
        self.n = QSpinBox()
        self.n.setRange(1, 100000)
        self.n.valueChanged.connect(self.fill)
        top.addWidget(self.n)
        for text, tip, fn in (("Auto-link", "Link every part DIMS already has (part number or name)", self.auto),
                              ("Create missing", "Add the parts DIMS doesn't have (0 stock) and link them", self.create),
                              ("Send to project…", "Allocate the BOM × boards to a DIMS project", self.send)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            top.addWidget(b)
        top.addStretch(1)
        v.addLayout(top)
        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(["Refs", "Part", "Value", "Need", "DIMS part", "In stock", "Bin", "Short",
                                              "Unit", "Line"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.cellDoubleClicked.connect(self._row_link)
        v.addWidget(self.table, 1)
        self.sum = QLabel()
        v.addWidget(self.sum)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        v.addWidget(bb)
        self.fill()

    def fill(self):
        from ..circuit.dims import stock_check
        r = stock_check(self.inv, self.page.c, self.n.value())
        self.rows = r["rows"]
        self.table.setRowCount(len(self.rows))
        cols = {"ok": QColor(60, 170, 90, 60), "short": QColor(230, 170, 40, 80), "not in DIMS": QColor(220, 70, 60, 70)}
        for i, row in enumerate(self.rows):
            vals = [row["refs"], row["part"], row["value"], f"{row['needed']:g}", row["dims_part"] or "— double-click to link",
                    "" if row["in_stock"] is None else f"{row['in_stock']:g}", row["bin"],
                    f"{row['short']:g}" if row["short"] else "", f"{row['unit_cost']:.2f}" if row["unit_cost"] else "",
                    f"{row['line_cost']:.2f}" if row["line_cost"] else ""]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(val)
                it.setBackground(cols[row["status"]])
                self.table.setItem(i, j, it)
        self.table.resizeColumnsToContents()
        self.sum.setText(f"<b>{r['problems']}</b> line(s) short or missing · buildable now: <b>{r['buildable']}</b> "
                         f"board(s) · parts cost <b>{r['total_cost']:.2f}</b> ({r['cost_per_board']:.2f} per board)")

    def _row_link(self, i, _j):
        self.page.link_part(self.rows[i]["refs"].split(", ")[0])
        self.fill()

    def auto(self):
        from ..circuit.dims import auto_link
        r = auto_link(self.inv, self.page.c)
        self.page._changed(f"DIMS: {len(r['linked'])} linked, {len(r['missing'])} not in DIMS")
        self.fill()

    def create(self):
        from ..circuit.dims import create_missing
        before = self.inv.dump_values()
        made = create_missing(self.inv, self.page.c)
        if made:
            self.page._dims_commit(f"Circuit {self.page.c.name}: {len(made)} parts added to DIMS", before)
            self.page._changed("DIMS links")
        self.fill()

    def send(self):
        from ..circuit.dims import send_bom
        name, ok = QInputDialog.getText(self, "Send to project", "DIMS project:", text=self.page.c.name)
        if not ok or not name.strip():
            return
        before = self.inv.dump_values()
        try:
            r = send_bom(self.inv, self.page.c, name.strip(), float(self.n.value()))
        except ValueError as e:
            return QMessageBox.warning(self, "DIMS", str(e))
        self.page._dims_commit(f"Circuit BOM → {r['project']}: {len(r['added'])} new, {len(r['linked'])} linked", before)
        self.page._changed("DIMS links")
        self.fill()


class MountDialog(_QDialog):
    """Pick the part and face to mount the 3D board on."""

    def __init__(self, doc, c, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QDialogButtonBox
        from ..circuit.link3d import board_features
        self.doc, self.c = doc, c
        self.setWindowTitle("Mount board on a part")
        f = QFormLayout(self)
        own = {x.obj for x in board_features(doc, c.name)} | {f"Standoffs {c.name}"}
        self.obj = QComboBox()
        self.obj.addItems([o.name for o in doc.objects if o.name not in own and o.name in doc.result.bodies])
        self.obj.currentTextChanged.connect(self._faces)
        self.face = QComboBox()
        self.standoff = QDoubleSpinBox()
        self.standoff.setRange(0, 200)
        self.standoff.setValue(5.0)
        self.standoff.setSuffix(" mm")
        self.spin = QComboBox()
        self.spin.addItems(["0", "90", "180", "270"])
        self.dx, self.dy = QDoubleSpinBox(), QDoubleSpinBox()
        for sb in (self.dx, self.dy):
            sb.setRange(-2000, 2000)
            sb.setSuffix(" mm")
        self.posts = QCheckBox("Make standoffs at the mounting holes")
        self.posts.setChecked(bool(c.board.holes))
        self.posts.setEnabled(bool(c.board.holes))
        f.addRow("Part", self.obj)
        f.addRow("Face", self.face)
        f.addRow("Standoff height", self.standoff)
        f.addRow("Turn (°)", self.spin)
        f.addRow("Shift along board X", self.dx)
        f.addRow("Shift along board Y", self.dy)
        f.addRow(self.posts)
        if not c.board.holes:
            f.addRow(QLabel("<span style='color:gray'>No mounting holes — add Corner holes for standoffs.</span>"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self._faces(self.obj.currentText())

    def _faces(self, obj):
        from ..circuit.link3d import planar_faces
        self.face.clear()
        for r in planar_faces(self.doc, obj):
            self.face.addItem(f"{r['label']}  (#{r['index']})", r["index"])

    def values(self):
        return {"target": self.obj.currentText(), "face_index": self.face.currentData(),
                "standoff": self.standoff.value(), "spin": float(self.spin.currentText()),
                "offset": (self.dx.value(), self.dy.value()), "standoffs": self.posts.isChecked()}


def _num(text, default):
    from ..circuit.model import parse_value
    try:
        return parse_value(text, default)
    except Exception:  # noqa: BLE001
        return default


def export_schematic(canvas: SchematicCanvas, path: str, w: int = 1600, h: int = 1100):
    if path.lower().endswith(".pdf"):
        from PySide6.QtGui import QPageSize, QPdfWriter
        pw = QPdfWriter(path)
        pw.setPageSize(QPageSize(QPageSize.A4))
        from PySide6.QtGui import QPageLayout
        pw.setPageOrientation(QPageLayout.Landscape)
        pw.setResolution(150)
        canvas.render_to(pw, pw.width(), pw.height())
    else:
        from PySide6.QtCore import QSize
        from PySide6.QtSvg import QSvgGenerator
        g = QSvgGenerator()
        g.setFileName(path)
        g.setSize(QSize(w, h))
        g.setViewBox(QRectF(0, 0, w, h))
        g.setTitle(canvas.c.name)
        canvas.render_to(g, w, h)
    return path

