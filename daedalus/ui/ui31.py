"""User-interface additions (3.1): command search, the S-key shortcut bar, mouse gestures, a custom "My tools"
toolbar, more windows of the same model (new window, two / four views with linked orthographic views),
breadcrumbs and the confirmation corner, a nudge triad, lasso and vertex selection, screen video recording,
appearances / scenes / decals in the viewport, zebra stripes and curvature, touch gestures, the design library
and view palette, comments, markups and the design journal."""
from __future__ import annotations

import math
import os
import tempfile
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QImage, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDockWidget, QFileDialog, QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QSplitter, QToolBar, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from .forms import ask, guarded, show_result

try:
    import vtk
except Exception:  # noqa: BLE001
    vtk = None


def _setting(key, default=None):
    from ..links import setting
    return setting(key, default)


def _set_setting(key, value):
    from ..links import set_setting
    set_setting(key, value)


# ====================================================================== command catalogue
def commands(win) -> list[tuple[str, str, object]]:
    """(name, where, callable) for every menu action and ribbon tool."""
    out, seen = [], set()

    def walk(menu, path):
        for a in menu.actions():
            if a.menu():
                walk(a.menu(), path + [a.text().replace("&", "")])
            elif a.text() and not a.isSeparator():
                name = a.text().replace("&", "").split("\t")[0]
                key = (name, tuple(path))
                if key in seen:
                    continue
                seen.add(key)
                out.append((name, " ▸ ".join(path), a.trigger))
    walk(win.menuBar(), [])
    for tab, items in getattr(win, "tool_groups", []) or []:
        for it in items or []:
            if isinstance(it, (list, tuple)) and len(it) >= 4 and it[0] and callable(it[3]):
                key = (it[0], (tab,))
                if key not in seen:
                    seen.add(key)
                    out.append((it[0], tab, it[3]))
    return out


class CommandSearch(QDialog):
    """Search every command by name (Ctrl+Shift+F / the S bar's search) and run it."""

    def __init__(self, win, prefilter: str = ""):
        super().__init__(win, Qt.Popup)
        self.win = win
        self.cmds = commands(win)
        self.resize(480, 360)
        v = QVBoxLayout(self)
        self.q = QLineEdit(prefilter)
        self.q.setPlaceholderText("Search commands…")
        self.list = QListWidget()
        v.addWidget(self.q)
        v.addWidget(self.list)
        self.q.textChanged.connect(self.fill)
        self.q.returnPressed.connect(self.run)
        self.list.itemActivated.connect(lambda _i: self.run())
        self.fill()
        self.q.setFocus()

    def fill(self):
        words = self.q.text().lower().split()
        self.list.clear()
        hits = [c for c in self.cmds if all(w in (c[0] + " " + c[1]).lower() for w in words)]
        hits.sort(key=lambda c: (not c[0].lower().startswith(words[0]) if words else False, len(c[0])))
        for name, where, fn in hits[:200]:
            it = QListWidgetItem(f"{name}    —  {where}")
            it.setData(Qt.UserRole, fn)
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    def run(self):
        it = self.list.currentItem()
        if it is None:
            return
        fn = it.data(Qt.UserRole)
        self.accept()
        QTimer.singleShot(0, fn)


# ====================================================================== shortcut bar (S)
SKETCH_WORDS = ("line", "rect", "circle", "arc", "slot", "spline", "point", "trim", "offset", "mirror", "fillet",
                "dimension", "constraint", "polygon", "construction", "finish")
MODEL_WORDS = ("extrude", "revolve", "cut", "fillet", "chamfer", "hole", "shell", "pattern", "mirror", "sketch",
               "plane", "measure", "mate", "section")


def shortcut_bar(win):
    """Context tools at the cursor: sketch tools while sketching, modelling tools otherwise (+ search)."""
    words = SKETCH_WORDS if getattr(win, "_sketching", None) else MODEL_WORDS
    custom = _setting("ui/shortcut_bar", None)
    m = QMenu(win)
    added = 0
    for name, where, fn in commands(win):
        n = name.lower()
        if (custom and name in custom) or (not custom and any(n.startswith(w) or f" {w}" in n for w in words)):
            m.addAction(name, fn)
            added += 1
            if added >= 18:
                break
    m.addSeparator()
    m.addAction("Search commands…", lambda: CommandSearch(win).exec())
    m.addAction("Customize this bar…", lambda: customize_shortcut_bar(win))
    from PySide6.QtGui import QCursor
    m.exec(QCursor.pos())


def customize_shortcut_bar(win):
    names = sorted({c[0] for c in commands(win)})
    cur = _setting("ui/shortcut_bar", None) or []
    v = ask(win, "Shortcut bar", [("names", "Commands on the S bar (none = automatic)", "objects", cur)], names)
    if v is not None:
        _set_setting("ui/shortcut_bar", v["names"] or None)


# ====================================================================== mouse gestures
GESTURE_DEFAULT = ["Front", "Right", "Top", "Isometric", "Normal to", "Zoom to fit", "Section view", "Measure"]


class GesturePie(QWidget):
    """The radial guide shown while right-dragging (8 sectors)."""

    def __init__(self, parent, names):
        super().__init__(parent)
        self.names = names
        self.sector = -1
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.resize(220, 220)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        n = len(self.names)
        for i, name in enumerate(self.names):
            ang = -math.pi / 2 + 2 * math.pi * i / n
            pt = QPointF(c.x() + 80 * math.cos(ang), c.y() + 80 * math.sin(ang))
            p.setBrush(QColor("#2f6fdf" if i == self.sector else "#ffffff"))
            p.setPen(QPen(QColor("#555"), 1))
            p.drawRoundedRect(int(pt.x() - 40), int(pt.y() - 11), 80, 22, 6, 6)
            p.setPen(QColor("#fff" if i == self.sector else "#222"))
            p.drawText(int(pt.x() - 38), int(pt.y() - 11), 76, 22, Qt.AlignCenter, name)
        p.end()


def gesture_names():
    return _setting("ui/gestures_map", None) or GESTURE_DEFAULT


def _sector(dx, dy, n):
    ang = math.atan2(dy, dx)                        # screen coordinates, y down; sector 0 is up, clockwise
    k = (ang + math.pi / 2) / (2 * math.pi) * n
    return int(round(k)) % n


def enable_gestures(win, on: bool):
    v = win.view
    v.gestures = bool(on)
    _set_setting("ui/gestures", bool(on))
    if getattr(win, "_gesture_wired", False):
        return
    win._gesture_wired = True
    pie = GesturePie(v, gesture_names())
    pie.hide()
    win._gesture_pie = pie

    def moved(dx, dy):
        names = gesture_names()
        pie.names = names
        if not pie.isVisible():
            from PySide6.QtGui import QCursor
            pos = v.mapFromGlobal(QCursor.pos())
            pie.move(pos.x() - dx - pie.width() // 2, pos.y() + dy - pie.height() // 2)
            pie.show()
            pie.raise_()
        pie.sector = _sector(dx, -dy, len(names)) if abs(dx) + abs(dy) > 25 else -1
        pie.update()

    def done(dx, dy):
        pie.hide()
        if abs(dx) + abs(dy) < 25:
            return
        names = gesture_names()
        name = names[_sector(dx, -dy, len(names))]
        for n, _w, fn in commands(win):
            if n == name or n.startswith(name):
                QTimer.singleShot(0, fn)
                return
        win.statusBar().showMessage(f"No command '{name}'", 5000)
    v.gesture_moved.connect(moved)
    v.gesture_done.connect(done)


def customize_gestures(win):
    names = sorted({c[0] for c in commands(win)})
    cur = gesture_names()
    fields = [(f"g{i}", f"{['Up', 'Up-right', 'Right', 'Down-right', 'Down', 'Down-left', 'Left', 'Up-left'][i]}",
               "choice", cur[i] if i < len(cur) else names[0], names) for i in range(8)]
    v = ask(win, "Mouse gestures (right-drag)", fields)
    if v:
        _set_setting("ui/gestures_map", [v[f"g{i}"] for i in range(8)])


# ====================================================================== custom toolbar
def build_custom_toolbar(win):
    names = _setting("ui/custom_tools", None) or []
    tb = getattr(win, "_custom_tb", None)
    if tb is None:
        tb = QToolBar("My tools", win)
        tb.setObjectName("my_tools")
        win.addToolBar(Qt.TopToolBarArea, tb)
        win._custom_tb = tb
    tb.clear()
    cat = {c[0]: c[2] for c in commands(win)}
    for n in names:
        if n in cat:
            tb.addAction(n, cat[n])
    tb.addAction("＋", lambda: customize_toolbar(win))
    tb.setVisible(bool(names) or bool(_setting("ui/custom_tools_show", False)))


def customize_toolbar(win):
    names = sorted({c[0] for c in commands(win)})
    cur = _setting("ui/custom_tools", None) or []
    v = ask(win, "My tools", [("names", "Commands on the My tools bar", "objects", cur)], names)
    if v is not None:
        _set_setting("ui/custom_tools", v["names"])
        _set_setting("ui/custom_tools_show", True)
        build_custom_toolbar(win)


# ====================================================================== more views
class ModelView(QWidget):
    """Another viewport on the same document (follows its changes)."""

    def __init__(self, win, view_name="Isometric", parent=None):
        super().__init__(parent)
        from .viewport import Viewport
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(view_name)
        self.label.setStyleSheet("padding:2px 6px; font-size:11px")
        lay.addWidget(self.label)
        self.view = Viewport(self)
        lay.addWidget(self.view, 1)
        self.view_name = view_name
        self.view.start() if hasattr(self.view, "start") else None
        self.refresh()
        self.view.set_view(view_name, fit=True, animate=False)

    def refresh(self):
        d = self.win.doc
        poses = d.display_poses()
        objs = [(o.name, poses.get(o.name, o.pose), o.visible and not o.suppressed, _rgb(o.color)) for o in d.objects]
        self.view.show_result(d.result, objects=objs)
        self.view.apply_display_mode(self.win.view.display_mode)


def _rgb(h):
    from ..core.layers import hex_to_rgb
    return hex_to_rgb(h)


class MultiView(QDialog):
    """Two or four views of the model; orthographic ones share zoom and pan (linked)."""

    def __init__(self, win, layout="four"):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Views")
        self.resize(1100, 800)
        g = QGridLayout(self)
        names = ["Front", "Top", "Right", "Isometric"] if layout == "four" else ["Front", "Isometric"]
        self.panes = []
        for i, n in enumerate(names):
            mv = ModelView(win, n, self)
            g.addWidget(mv, i // 2, i % 2)
            self.panes.append(mv)
        self._sync = False
        for mv in self.panes:
            if mv.view_name != "Isometric":
                mv.view.view_changed.connect(lambda mv=mv: self.link(mv))
        if hasattr(win.doc, "_listeners"):
            pass
        self._t = QTimer(self, interval=700)
        self._t.timeout.connect(self._poll)
        self._t.start()
        self._sig = None

    def _poll(self):
        sig = id(self.win.doc.result)
        if sig != self._sig:
            self._sig = sig
            for p in self.panes:
                p.refresh()

    def link(self, src):
        """Linked orthographic views: same scale and the shared axis panned together."""
        if self._sync:
            return
        self._sync = True
        try:
            c0 = src.view.ren.GetActiveCamera()
            scale, fp = c0.GetParallelScale(), np.array(c0.GetFocalPoint())
            for p in self.panes:
                if p is src or p.view_name == "Isometric":
                    continue
                c = p.view.ren.GetActiveCamera()
                f = np.array(c.GetFocalPoint())
                d = np.array(c.GetDirectionOfProjection())
                shift = (fp - f) - d * float((fp - f) @ d)          # pan in this view's plane only
                c.SetFocalPoint(*(f + shift))
                c.SetPosition(*(np.array(c.GetPosition()) + shift))
                c.SetParallelScale(scale)
                p.view.render()
        finally:
            self._sync = False


def new_window(win):
    d = QDialog(win)
    d.setWindowTitle(f"{getattr(win.doc, 'path', None) and Path(win.doc.path).name or 'Model'} — window 2")
    d.resize(900, 700)
    lay = QVBoxLayout(d)
    mv = ModelView(win, "Isometric", d)
    lay.addWidget(mv)
    t = QTimer(d, interval=700)
    sig = [None]

    def poll():
        if sig[0] != id(win.doc.result):
            sig[0] = id(win.doc.result)
            mv.refresh()
    t.timeout.connect(poll)
    t.start()
    d.show()
    return d


# ====================================================================== breadcrumbs, confirmation corner, triad
class Breadcrumbs(QLabel):
    def __init__(self, win):
        super().__init__(win.view)
        self.win = win
        self.setStyleSheet("background: rgba(255,255,255,200); border-radius:4px; padding:2px 8px; color:#222")
        self.move(10, 8)
        self.hide()
        win.view.selection_changed.connect(lambda _s: self.update_text())
        win.view.entities_changed.connect(lambda _e: self.update_text())

    def update_text(self):
        v, d = self.win.view, self.win.doc
        parts = []
        ents = list(getattr(v, "entities", []) or [])
        if ents:
            e = ents[-1]
            owner = ""
            try:
                fl = d.result.face_owner_by_obj.get(e["object"], [])
                if e["kind"] == "face" and e["index"] < len(fl):
                    owner = fl[e["index"]] or ""
            except Exception:  # noqa: BLE001
                pass
            parts = [e["object"]] + ([owner] if owner else []) + [f"{e['kind'].title()} {e['index']}"]
            if len(ents) > 1:
                parts[-1] += f" (+{len(ents) - 1})"
        elif v.selected:
            o = v.selected[-1]
            grp = d.obj(o).group if d.has_obj(o) else None
            parts = ([grp] if grp else []) + [o] + ([f"+{len(v.selected) - 1}"] if len(v.selected) > 1 else [])
        if parts:
            self.setText("  ▸  ".join(parts))
            self.adjustSize()
            self.show()
            self.raise_()
        else:
            self.hide()


class ConfirmationCorner(QWidget):
    """✓ / ✕ at the top right of the view while a sketch is open."""

    def __init__(self, win):
        super().__init__(getattr(win, "stack", None) or win.view)
        self.win = win
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.ok = QToolButton(text="✓")
        self.no = QToolButton(text="✕")
        for b, col in ((self.ok, "#2e9d4f"), (self.no, "#c8382f")):
            b.setStyleSheet(f"QToolButton{{font-size:20px; color:{col}; background:rgba(255,255,255,210); "
                            "border:1px solid #bbb; border-radius:6px; padding:2px 8px}}")
            h.addWidget(b)
        self.ok.clicked.connect(self.accept)
        self.no.clicked.connect(self.cancel)
        self.hide()
        t = QTimer(self, interval=400)
        t.timeout.connect(self.poll)
        t.start()

    def poll(self):
        on = bool(getattr(self.win, "_sketching", None))
        if on != self.isVisible():
            self.setVisible(on)
        if on:
            self.adjustSize()
            self.move(self.parentWidget().width() - self.width() - 12, 8)
            self.raise_()

    def _is3d(self):
        w = self.win
        try:
            return w.doc.get(w._sketching[0]).TYPE == "sketch3d"
        except Exception:  # noqa: BLE001
            return False

    def accept(self):
        w = self.win
        if not getattr(w, "_sketching", None):
            return
        if self._is3d():
            ctl = getattr(w, "s3d", None)
            if ctl is not None and hasattr(ctl, "geometry"):
                w.s3d_bar.finished.emit(ctl.geometry())
        elif hasattr(w, "sketch_editor"):
            w.sketch_editor._finish()

    def cancel(self):
        w = self.win
        if not getattr(w, "_sketching", None):
            return
        if self._is3d() and hasattr(w, "_cancel_sketch3d"):
            w._cancel_sketch3d()
        elif hasattr(w, "_cancel_sketch"):
            w._cancel_sketch()


class TriadPanel(QDialog):
    """Move / rotate the selected components by steps along X, Y, Z (stops at collisions when asked)."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Triad")
        g = QGridLayout(self)
        self.step = QLineEdit("10")
        self.ang = QLineEdit("15")
        self.coll = QPushButton("Stop at collisions: on")
        self.coll.setCheckable(True)
        self.coll.setChecked(True)
        self.coll.toggled.connect(lambda on: self.coll.setText(f"Stop at collisions: {'on' if on else 'off'}"))
        g.addWidget(QLabel("Step (mm)"), 0, 0)
        g.addWidget(self.step, 0, 1)
        g.addWidget(QLabel("Angle (°)"), 0, 2)
        g.addWidget(self.ang, 0, 3)
        for r, (ax, col) in enumerate((("X", "#d9534f"), ("Y", "#4cae4c"), ("Z", "#3b7ddd")), 1):
            lab = QLabel(ax)
            lab.setStyleSheet(f"color:{col}; font-weight:bold")
            g.addWidget(lab, r, 0)
            for c, (txt, fn) in enumerate((("−", lambda _=False, a=ax: self.move(a, -1)),
                                           ("+", lambda _=False, a=ax: self.move(a, 1)),
                                           ("⟲", lambda _=False, a=ax: self.rot(a, 1)),
                                           ("⟳", lambda _=False, a=ax: self.rot(a, -1))), 1):
                b = QPushButton(txt)
                b.clicked.connect(fn)
                g.addWidget(b, r, c)
        g.addWidget(self.coll, 4, 0, 1, 5)

    def targets(self):
        sel = list(self.win.view.selected) or [self.win.doc.active_object]
        return [n for n in sel if self.win.doc.has_obj(n)]

    def move(self, ax, sgn):
        try:
            s = float(self.step.text())
        except ValueError:
            return
        d = [0.0, 0.0, 0.0]
        d["XYZ".index(ax)] = s * sgn
        for n in self.targets():
            r = guarded(self, "Triad", lambda n=n: self.win.doc.move_component(
                n, d, collision="stop" if self.coll.isChecked() else "ignore"))
            if r and r.get("hit"):
                self.win.statusBar().showMessage(f"{n} touches {r['hit']}", 5000)

    def rot(self, ax, sgn):
        try:
            a = float(self.ang.text())
        except ValueError:
            return
        axis = [0.0, 0.0, 0.0]
        axis["XYZ".index(ax)] = 1.0
        for n in self.targets():
            guarded(self, "Triad", lambda n=n: self.win.doc.move_component(
                n, (0, 0, 0), axis, a * sgn, collision="stop" if self.coll.isChecked() else "ignore"))


# ====================================================================== lasso
class LassoOverlay(QWidget):
    """Draw a freehand loop over the view; what's inside it is selected (parts, faces, edges or vertices by the
    selection filter)."""
    done = Signal(list)

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setGeometry(view.rect())
        self.pts = []
        self.setCursor(Qt.CrossCursor)
        self.show()
        self.raise_()
        self.setFocus()

    def mousePressEvent(self, e):
        self.pts = [e.position()]

    def mouseMoveEvent(self, e):
        if self.pts:
            self.pts.append(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        h = self.height()
        r = self.devicePixelRatioF()
        poly = [(p.x() * r, (h - p.y()) * r) for p in self.pts]          # VTK display coordinates
        self.close()
        if len(poly) >= 3:
            got = self.view.lasso_select(poly, add=bool(e.modifiers() & Qt.ShiftModifier))
            self.done.emit(got)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close()

    def paintEvent(self, _e):
        if len(self.pts) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#2f6fdf"), 1.6, Qt.DashLine))
        p.setBrush(QColor(47, 111, 223, 30))
        path = QPainterPath(self.pts[0])
        for q in self.pts[1:]:
            path.lineTo(q)
        path.closeSubpath()
        p.drawPath(path)
        p.end()


# ====================================================================== recording
class ScreenRecorder(QObject):
    """Record the 3D view to MP4 (imageio-ffmpeg) or an animated GIF."""

    def __init__(self, view, fps=12):
        super().__init__(view)
        self.view, self.fps = view, fps
        self.frames = []
        self.t = QTimer(self, interval=int(1000 / fps))
        self.t.timeout.connect(self.grab)

    def start(self):
        self.frames = []
        self.t0 = time.time()
        self.t.start()

    def grab(self):
        from vtkmodules.util.numpy_support import vtk_to_numpy
        f = vtk.vtkWindowToImageFilter()
        f.SetInput(self.view.vtk.GetRenderWindow())
        f.ReadFrontBufferOff()
        f.Update()
        img = f.GetOutput()
        w, h, _ = img.GetDimensions()
        a = vtk_to_numpy(img.GetPointData().GetScalars()).reshape(h, w, -1)[::-1, :, :3]
        if self.frames and self.frames[0].shape != a.shape:
            return
        self.frames.append(np.ascontiguousarray(a))
        if len(self.frames) > self.fps * 600:                      # 10 minutes max
            self.t.stop()

    def stop(self, path) -> str:
        self.t.stop()
        if not self.frames:
            raise RuntimeError("Nothing recorded")
        path = Path(path)
        if path.suffix.lower() == ".mp4":
            try:
                import imageio.v2 as iio
                with iio.get_writer(str(path), fps=self.fps, codec="libx264", quality=7) as w:
                    for fr in self.frames:
                        w.append_data(fr[: fr.shape[0] // 2 * 2, : fr.shape[1] // 2 * 2])
                return str(path)
            except Exception:  # noqa: BLE001
                path = path.with_suffix(".gif")
        from PIL import Image
        ims = [Image.fromarray(fr).convert("P", palette=Image.ADAPTIVE) for fr in self.frames]
        ims[0].save(str(path), save_all=True, append_images=ims[1:], duration=int(1000 / self.fps), loop=0)
        return str(path)


def toggle_recording(win):
    rec = getattr(win, "_recorder", None)
    if rec is None or not rec.t.isActive():
        win._recorder = ScreenRecorder(win.view)
        win._recorder.start()
        win.statusBar().showMessage("● Recording the view — View ▸ Record video again to stop", 0)
        return
    fn, _ = QFileDialog.getSaveFileName(win, "Save video", "Daedalus.mp4", "Video (*.mp4);;GIF (*.gif)")
    rec.t.stop()
    if fn:
        out = guarded(win, "Video", lambda: rec.stop(fn))
        if out:
            win.statusBar().showMessage(f"Saved {out}", 8000)
    else:
        win.statusBar().showMessage("Recording discarded", 4000)


# ====================================================================== appearances, scenes, analysis
def apply_scene(view, doc):
    from ..core.tree31 import SCENES
    name = (getattr(doc, "ext", {}) or {}).get("scene")
    if not name or name not in SCENES:
        return
    sc = SCENES[name]
    from ..core.layers import hex_to_rgb
    view.ren.GradientBackgroundOn()
    view.ren.SetBackground(*hex_to_rgb(sc["bottom"]))
    view.ren.SetBackground2(*hex_to_rgb(sc["top"]))


def apply_appearances(view, doc):
    """PBR colour / metal / roughness, image textures and decals from doc.ext['appearances']."""
    if vtk is None:
        return
    for a in getattr(view, "_decal_actors", []):
        view.ren.RemoveActor(a)
    view._decal_actors = []
    apps = (getattr(doc, "ext", {}) or {}).get("appearances", {})
    for name, ap in apps.items():
        oa = view.objs.get(name)
        if oa is None or oa.pd is None:
            continue
        p = oa.body.GetProperty()
        if ap.get("metallic") is not None or ap.get("roughness") is not None:
            try:
                p.SetInterpolationToPBR()
                p.SetMetallic(float(ap.get("metallic", 0.0)))
                p.SetRoughness(float(ap.get("roughness", 0.5)))
            except AttributeError:
                p.SetSpecular(0.2 + 0.6 * float(ap.get("metallic", 0)))
                p.SetSpecularPower(10 + 90 * (1 - float(ap.get("roughness", 0.5))))
        if ap.get("texture") and os.path.exists(ap["texture"]):
            try:
                tm = vtk.vtkTextureMapToPlane()
                tm.SetInputData(oa.pd)
                tm.AutomaticPlaneGenerationOn()
                tm.Update()
                oa.body.GetMapper().SetInputConnection(tm.GetOutputPort())
                oa.body.SetTexture(_texture(ap["texture"]))
            except Exception:  # noqa: BLE001
                pass
        dc = ap.get("decal")
        if dc and os.path.exists(dc.get("image", "")):
            try:
                view._decal_actors.append(_decal_actor(view, oa, doc, name, dc))
            except Exception:  # noqa: BLE001
                pass
    view.render()


def _texture(path):
    r = vtk.vtkImageReader2Factory.CreateImageReader2(str(path))
    r.SetFileName(str(path))
    r.Update()
    t = vtk.vtkTexture()
    t.SetInputConnection(r.GetOutputPort())
    t.InterpolateOn()
    t.RepeatOn()
    return t


def _decal_actor(view, oa, doc, name, dc):
    body = doc.result.bodies.get(name)
    near = dc.get("face_near") or [0, 0, 0]
    face = min(body.faces(), key=lambda f: f.distance_to(tuple(near)))
    c = face.center()
    n = face.normal_at(c)
    w, h = (dc.get("size") or [50, 50])[:2]
    src = vtk.vtkPlaneSource()
    src.SetCenter(0, 0, 0)
    src.SetPoint1(w, 0, 0)
    src.SetPoint2(0, h, 0)
    src.SetCenter(0, 0, 0)
    src.SetNormal(n.X, n.Y, n.Z)
    src.SetCenter(c.X + n.X * 0.05, c.Y + n.Y * 0.05, c.Z + n.Z * 0.05)
    if dc.get("angle"):
        src.Rotate(float(dc["angle"]))
    m = vtk.vtkPolyDataMapper()
    m.SetInputConnection(src.GetOutputPort())
    a = vtk.vtkActor()
    a.SetMapper(m)
    a.SetTexture(_texture(dc["image"]))
    a.GetProperty().SetLighting(False)
    from .viewport import vtk_matrix
    a.SetUserMatrix(vtk_matrix(oa.pose))
    a.PickableOff()
    view.ren.AddActor(a)
    return a


def surface_analysis(view, kind: str | None):
    """kind 'zebra' | 'curvature' | None (back to normal)."""
    if vtk is None:
        return
    for name, oa in view.objs.items():
        if oa.pd is None:
            continue
        m = oa.body.GetMapper()
        if kind is None:
            m.SetInputData(oa.pd)
            m.ScalarVisibilityOff() if not getattr(oa, "has_colors", False) else m.ScalarVisibilityOn()
            oa.body.GetProperty().SetInterpolationToPhong()
            continue
        nrm = vtk.vtkPolyDataNormals()
        nrm.SetInputData(oa.pd)
        nrm.ComputePointNormalsOn()
        nrm.SplittingOff()
        nrm.Update()
        pd = nrm.GetOutput()
        from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
        if kind == "zebra":
            N = vtk_to_numpy(pd.GetPointData().GetNormals())
            cam = view.ren.GetActiveCamera()
            d = np.array(cam.GetDirectionOfProjection())
            up = np.array(cam.GetViewUp())
            # stripes from the reflection of the view direction, like light tubes over the part
            R = d[None, :] - 2 * (N @ d)[:, None] * N
            s = (np.sin((R @ up) * 14.0) > 0).astype(float)
            arr = numpy_to_vtk(s, deep=True)
            lut = vtk.vtkLookupTable()
            lut.SetNumberOfTableValues(2)
            lut.SetTableValue(0, 0.05, 0.05, 0.05, 1)
            lut.SetTableValue(1, 0.97, 0.97, 0.97, 1)
            lut.Build()
            rng = (0, 1)
        else:
            cv = vtk.vtkCurvatures()
            cv.SetInputData(pd)
            cv.SetCurvatureTypeToMean()
            cv.Update()
            pd = cv.GetOutput()
            c = vtk_to_numpy(pd.GetPointData().GetScalars())
            lim = float(np.percentile(np.abs(c), 95)) or 1.0
            arr = numpy_to_vtk(np.clip(c, -lim, lim), deep=True)
            lut = vtk.vtkLookupTable()
            lut.SetHueRange(0.66, 0.0)
            lut.Build()
            rng = (-lim, lim)
        pd.GetPointData().SetScalars(arr)
        m.SetInputData(pd)
        m.SetLookupTable(lut)
        m.SetScalarRange(*rng)
        m.SetScalarModeToUsePointData()
        m.SetColorModeToMapScalars()
        m.ScalarVisibilityOn()
    view._analysis = kind
    view.render()


# ====================================================================== touch
class TouchFilter(QObject):
    """Pinch to zoom, two-finger drag to pan / rotate in the 3D view."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        view.vtk.setAttribute(Qt.WA_AcceptTouchEvents, True)
        view.vtk.grabGesture(Qt.PinchGesture)
        view.vtk.installEventFilter(self)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Gesture:
            g = e.gesture(Qt.PinchGesture)
            if g is not None:
                cam = self.view.ren.GetActiveCamera()
                f = g.scaleFactor()
                if f and abs(f - 1) > 1e-3:
                    if cam.GetParallelProjection():
                        cam.SetParallelScale(cam.GetParallelScale() / f)
                    else:
                        cam.Dolly(f)
                ang = g.rotationAngle() - g.lastRotationAngle()
                if ang:
                    cam.Roll(-ang)
                self.view.render()
                return True
        return False


def touch_mode(win, on):
    _set_setting("ui/touch", bool(on))
    if on and not getattr(win, "_touch", None):
        win._touch = TouchFilter(win.view)
    try:
        win.settings.setValue("ui/toolbar_size", "full" if on else "auto")
    except Exception:  # noqa: BLE001
        pass
    win.statusBar().showMessage("Touch mode on: pinch to zoom, twist to roll, large buttons" if on else
                                "Touch mode off", 6000)


# ====================================================================== design library, view palette
def library_dir() -> Path:
    return Path(os.environ.get("DAEDALUS_LIBRARY") or Path(os.path.expanduser("~")) / "Documents" / "Daedalus" /
                "Library")


class DesignLibrary(QDockWidget):
    """Parts and assemblies you reuse: double-click (or drag) to insert into the open model."""

    EXT = (".daedalus", ".step", ".stp", ".iges", ".igs", ".stl", ".sldprt")

    def __init__(self, win):
        super().__init__("Design library", win)
        self.win = win
        self.setObjectName("design_library")
        w = QWidget()
        v = QVBoxLayout(w)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemDoubleClicked.connect(self.insert)
        self.tree.setDragEnabled(True)
        v.addWidget(self.tree)
        row = QHBoxLayout()
        for text, fn in (("Insert", lambda: self.insert(self.tree.currentItem())), ("Add current…", self.add_current),
                         ("Folder", self.open_folder), ("↻", self.fill)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.setWidget(w)
        self.fill()

    def fill(self):
        self.tree.clear()
        root = library_dir()
        root.mkdir(parents=True, exist_ok=True)

        def add(parent, folder):
            for p in sorted(folder.iterdir(), key=lambda q: (q.is_file(), q.name.lower())):
                if p.is_dir():
                    it = QTreeWidgetItem([p.name])
                    (parent.addChild(it) if parent else self.tree.addTopLevelItem(it))
                    add(it, p)
                elif p.suffix.lower() in self.EXT:
                    it = QTreeWidgetItem([p.stem])
                    it.setData(0, Qt.UserRole, str(p))
                    it.setToolTip(0, str(p))
                    (parent.addChild(it) if parent else self.tree.addTopLevelItem(it))
        add(None, root)

    def insert(self, it, _col=0):
        if it is None or not it.data(0, Qt.UserRole):
            return
        p = it.data(0, Qt.UserRole)
        d = self.win.doc
        if p.endswith(".daedalus"):
            n = guarded(self, "Insert", lambda: d.insert_part_file(p, link=True))
        else:
            n = guarded(self, "Insert", lambda: d.import_part(p) if hasattr(d, "import_part") else
                        d.insert_part_file(p, link=False))
        if n:
            self.win.statusBar().showMessage(f"Inserted {Path(p).name}", 5000)

    def add_current(self):
        d = self.win.doc
        name, ok = QInputDialog.getText(self, "Add to library", "Name:", text=Path(d.path).stem if d.path else "Part")
        if ok and name.strip():
            p = library_dir() / f"{name.strip()}.daedalus"
            d.snapshot_to(p) if hasattr(d, "snapshot_to") else d.save(p)
            self.fill()

    def open_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(library_dir())))


def view_palette(win):
    """Pick standard views to drop on the current drawing sheet."""
    d = win.doc
    if not getattr(d, "drawings", None):
        if QMessageBox.question(win, "View palette", "No drawing yet — make one?") != QMessageBox.Yes:
            return
        d.new_drawing(views=[])
    names = ["front", "top", "right", "left", "back", "bottom", "iso", "dimetric", "trimetric"]
    v = ask(win, "View palette", [("views", "Views to place", "objects", ["front", "top", "right", "iso"]),
                                  ("drawing", "Drawing", "choice", d.drawings[-1].name, [x.name for x in d.drawings])],
            names)
    if v:
        for n in v["views"]:
            guarded(win, "View palette", lambda n=n: d.add_drawing_view(v["drawing"], kind="iso" if n in
                                                                        ("iso", "dimetric", "trimetric") else
                                                                        "projected", dir=n))
        if hasattr(win, "show_drawings"):
            win.show_drawings()


# ====================================================================== comments, journal, markups
def comment_dialog(win, target=None):
    d = win.doc
    target = target or (win.history.current() if hasattr(win, "history") else None) or "__doc__"
    text, ok = QInputDialog.getMultiLineText(win, "Comment", f"Comment on {target}:")
    if ok and text.strip():
        d.add_comment(target, text)


def all_comments(win):
    rows = win.doc.all_comments()
    show_result(win, "Comments", rows or [{"comments": "None yet"}])


class JournalDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        d = win.doc
        self.setWindowTitle("Design journal")
        self.resize(720, 520)
        v = QVBoxLayout(self)
        self.text = QPlainTextEdit(d.journal().get("text", ""))
        v.addWidget(QLabel("Notes"))
        v.addWidget(self.text, 1)
        v.addWidget(QLabel("Attachments (design binder)"))
        self.att = QListWidget()
        self.att.itemDoubleClicked.connect(self.open_att)
        v.addWidget(self.att)
        row = QHBoxLayout()
        for t, fn in (("Attach file…", self.add), ("Save", self.save), ("Close", self.close_)):
            b = QPushButton(t)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.fill()

    def fill(self):
        self.att.clear()
        for a in self.win.doc.journal()["attachments"]:
            self.att.addItem(a["name"] + ("  (embedded)" if a.get("data") else ""))

    def add(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Attach", "")
        if fn:
            embed = os.path.getsize(fn) < 5_000_000 and QMessageBox.question(
                self, "Attach", "Embed a copy in the document (otherwise linked)?") == QMessageBox.Yes
            guarded(self, "Attach", lambda: self.win.doc.attach(fn, embed))
            self.fill()

    def open_att(self, it):
        name = it.text().replace("  (embedded)", "")
        out = guarded(self, "Open", lambda: self.win.doc.extract_attachment(name, tempfile.mkdtemp()))
        if out:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(out))

    def save(self):
        self.win.doc.set_journal(self.text.toPlainText())
        self.win.doc.dirty = True

    def close_(self):
        self.save()
        self.accept()


class MarkupOverlay(QWidget):
    """Freehand markup over a snapshot of the view; saved in the document with the camera."""

    def __init__(self, win):
        super().__init__(win.view)
        self.win = win
        self.setGeometry(win.view.rect())
        path = os.path.join(tempfile.mkdtemp(), "shot.png")
        win.view.screenshot(path)
        self.png = Path(path).read_bytes()
        self.bg = QImage(path)
        self.strokes, self.cur = [], None
        self.color = "#e0302a"
        bar = QHBoxLayout()
        box = QWidget(self)
        box.setLayout(bar)
        for t, fn in (("Red", lambda: setattr(self, "color", "#e0302a")), ("Blue", lambda: setattr(self, "color",
                                                                                                   "#2f6fdf")),
                      ("Undo", self.undo), ("Save", self.save), ("Cancel", self.close)):
            b = QPushButton(t)
            b.clicked.connect(fn)
            bar.addWidget(b)
        box.move(10, 10)
        self.show()
        self.raise_()

    def mousePressEvent(self, e):
        self.cur = {"color": self.color, "width": 3, "pts": [self._n(e.position())]}

    def mouseMoveEvent(self, e):
        if self.cur:
            self.cur["pts"].append(self._n(e.position()))
            self.update()

    def mouseReleaseEvent(self, _e):
        if self.cur and len(self.cur["pts"]) > 1:
            self.strokes.append(self.cur)
        self.cur = None
        self.update()

    def _n(self, p):
        return [p.x() / max(self.width(), 1), p.y() / max(self.height(), 1)]

    def undo(self):
        if self.strokes:
            self.strokes.pop()
            self.update()

    def save(self):
        name, ok = QInputDialog.getText(self, "Markup", "Name:", text=f"Markup {len(self.win.doc.markups()) + 1}")
        if ok and name.strip():
            cam = self.win.view.ren.GetActiveCamera()
            self.win.doc.add_markup(name.strip(), self.strokes, {"position": cam.GetPosition(),
                                                                "focal": cam.GetFocalPoint(),
                                                                "up": cam.GetViewUp()}, self.png)
            self.win.doc.dirty = True
            self.close()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.bg.isNull():
            p.drawImage(self.rect(), self.bg)
        for s in self.strokes + ([self.cur] if self.cur else []):
            pen = QPen(QColor(s["color"]), s["width"])
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            pts = [QPointF(x * self.width(), y * self.height()) for x, y in s["pts"]]
            for a, b in zip(pts, pts[1:]):
                p.drawLine(a, b)
        p.end()


def markups_menu(win):
    d = win.doc
    items = ["New markup on the view…"] + [f"Show: {m['name']}" for m in d.markups()] + \
        (["Export all as PNG…"] if d.markups() else [])
    it, ok = QInputDialog.getItem(win, "Markups", "", items, 0, False)
    if not ok:
        return
    if it.startswith("New"):
        win._markup = MarkupOverlay(win)
    elif it.startswith("Show: "):
        m = next(x for x in d.markups() if x["name"] == it[6:])
        cam = win.view.ren.GetActiveCamera()
        c = m.get("camera") or {}
        if c:
            cam.SetPosition(*c["position"])
            cam.SetFocalPoint(*c["focal"])
            cam.SetViewUp(*c["up"])
            win.view.render()
        folder = tempfile.mkdtemp()
        paths = d.export_markups(folder)
        hit = next((p for p in paths if Path(p).stem == m["name"]), None)
        if hit:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(hit))
    else:
        folder = QFileDialog.getExistingDirectory(win, "Export markups to")
        if folder:
            show_result(win, "Markups", {"files": [{"file": p} for p in d.export_markups(folder)]})


# ====================================================================== appearance UI
def appearance_dialog(win):
    from ..core.tree31 import APPEARANCES, SCENES
    d = win.doc
    objs = [o.name for o in d.objects]
    sel = list(win.view.selected) or [d.active_object]
    v = ask(win, "Appearance", [("objects", "Components", "objects", sel),
                                ("preset", "Appearance", "choice", "Brushed aluminium", ["(keep)"] + list(APPEARANCES)),
                                ("metallic", "Metallic (−1 = keep)", "float", -1.0),
                                ("roughness", "Roughness (−1 = keep)", "float", -1.0),
                                ("texture", "Texture image (optional)", "file", ""),
                                ("decal", "Decal image (optional)", "file", ""),
                                ("decal_w", "Decal width (mm)", "float", 50.0),
                                ("decal_h", "Decal height (mm)", "float", 50.0),
                                ("scene", "Scene", "choice", d.ext.get("scene") or "(keep)", ["(keep)"] + list(SCENES))],
            objs)
    if not v:
        return
    for n in v["objects"]:
        kw = {}
        if v["preset"] != "(keep)":
            kw["preset"] = v["preset"]
        if v["metallic"] >= 0:
            kw["metallic"] = v["metallic"]
        if v["roughness"] >= 0:
            kw["roughness"] = v["roughness"]
        if v["texture"]:
            kw["texture"] = v["texture"]
        if v["decal"]:
            ents = [e for e in win.view.entities if e["object"] == n and e["kind"] == "face"]
            near = list(ents[-1]["local"]) if ents else list(d.object_center(n)) if hasattr(d, "object_center") else [0, 0, 0]
            kw["decal"] = {"image": v["decal"], "face_near": near, "size": [v["decal_w"], v["decal_h"]]}
        guarded(win, "Appearance", lambda n=n, kw=kw: d.set_appearance(n, **kw))
    if v["scene"] != "(keep)":
        d.set_scene(v["scene"])
    d.dirty = True
    QTimer.singleShot(50, lambda: (apply_appearances(win.view, d), apply_scene(win.view, d)))


# ====================================================================== wiring
def build(win):
    """Hook everything into the main window: View and Tools menu entries, shortcuts, overlays."""
    mb = win.menuBar()
    view_m = next((a.menu() for a in mb.actions() if a.text().replace("&", "") == "View"), None)
    tools_m = getattr(win, "tools_menu", None)
    if view_m is not None:
        view_m.addSeparator()
        wm = view_m.addMenu("Windows")
        wm.addAction("New window", lambda: new_window(win))
        wm.addAction("Two views", lambda: MultiView(win, "two").show())
        wm.addAction("Four views (linked)", lambda: MultiView(win, "four").show())
        am = view_m.addMenu("Surface analysis")
        am.addAction("Zebra stripes", lambda: surface_analysis(win.view, "zebra"))
        am.addAction("Curvature", lambda: surface_analysis(win.view, "curvature"))
        am.addAction("Off", lambda: surface_analysis(win.view, None))
        view_m.addAction("Appearance, decals and scene…", lambda: appearance_dialog(win))
        view_m.addAction("Record video (start / stop)", lambda: toggle_recording(win))
        sf = view_m.addMenu("Selection filter")
        for lab, mode in (("Components", "part"), ("Faces", "face"), ("Edges", "edge"), ("Vertices", "vertex"),
                          ("Faces and edges", "any")):
            sf.addAction(lab, lambda m=mode: win.view.set_sel_mode(m))
        view_m.addAction("Lasso select", lambda: LassoOverlay(win.view))
        a = QAction("Mouse gestures (right-drag)", win, checkable=True)
        a.setChecked(bool(_setting("ui/gestures", False)))
        a.toggled.connect(lambda on: enable_gestures(win, on))
        view_m.addAction(a)
        view_m.addAction("Customize mouse gestures…", lambda: customize_gestures(win))
        t = QAction("Touch mode", win, checkable=True)
        t.setChecked(bool(_setting("ui/touch", False)))
        t.toggled.connect(lambda on: touch_mode(win, on))
        view_m.addAction(t)
        view_m.addAction("Triad (move / rotate selected)…", lambda: TriadPanel(win).show())
    if tools_m is not None:
        tools_m.addSeparator()
        tools_m.addAction("Search commands…\tCtrl+Shift+F", lambda: CommandSearch(win).exec())
        tools_m.addAction("Customize My tools bar…", lambda: customize_toolbar(win))
        tools_m.addAction("Customize the S shortcut bar…", lambda: customize_shortcut_bar(win))
        tools_m.addAction("Design library", lambda: _library(win))
        tools_m.addAction("View palette (drawings)…", lambda: view_palette(win))
        tools_m.addAction("Design journal…", lambda: JournalDialog(win).exec())
        tools_m.addAction("Comment…", lambda: comment_dialog(win))
        tools_m.addAction("All comments", lambda: all_comments(win))
        tools_m.addAction("Markups…", lambda: markups_menu(win))
    QShortcut(QKeySequence("Ctrl+Shift+F"), win, activated=lambda: CommandSearch(win).exec())
    s = QShortcut(QKeySequence("S"), win.view, activated=lambda: shortcut_bar(win))
    s.setContext(Qt.WidgetWithChildrenShortcut)
    win._breadcrumbs = Breadcrumbs(win)
    win._confirm = ConfirmationCorner(win)
    if _setting("ui/gestures", False):
        enable_gestures(win, True)
    if _setting("ui/touch", False):
        win._touch = TouchFilter(win.view)
    build_custom_toolbar(win)


def _library(win):
    dock = getattr(win, "_library_dock", None)
    if dock is None:
        dock = win._library_dock = DesignLibrary(win)
        win.addDockWidget(Qt.RightDockWidgetArea, dock)
    dock.show()
    dock.raise_()
