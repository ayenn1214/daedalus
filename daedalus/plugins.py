"""Plugins: Python code that extends Daedalus — menu actions and ribbon buttons, features, file importers and
exporters, DIMS reports, Icarus / MCP tools, and handlers for events (save, check-in, release, stock change, PO
created, export…).

Where plugins come from
  Documents/Daedalus/plugins/<name>.py           a single file
  Documents/Daedalus/plugins/<name>/__init__.py  a package
  pip packages with an entry point in the group "daedalus.plugins"  (name = "module:object" or "module")

What a plugin looks like
    NAME = "Stamp part numbers"          # optional; defaults to the file name
    VERSION = "1.0"
    DESCRIPTION = "Adds the DIMS part number to every STEP export."
    def register(api):                    # called once at start-up
        api.on("export", lambda doc, path, **_: api.log(f"exported {path}"))
        api.add_action("Stamp", lambda window: ..., menu="Tools/Stamp part numbers")

Crash guard: a plugin whose register() raises is turned off with the error kept (Tools ▸ Plugins… shows it).
If Daedalus dies while a plugin is starting, that plugin is turned off at the next start.
Qt-free except where a window is handed to an action.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import re
import sys
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ENTRY_GROUP = "daedalus.plugins"

EVENTS = {
    "startup": "A window has opened (window)",
    "shutdown": "Daedalus is closing (window)",
    "open": "A part was opened (doc, path)",
    "save": "A part was saved (doc, path)",
    "export": "A file was exported (doc, path)",
    "check_in": "A version was checked in (doc, path, version, entry)",
    "release": "A version was released (path, version, letter, entry)",
    "stock_change": "Stock went up or down (inv, part, mode, qty, transaction)",
    "order_placed": "A part order was placed (inv, order)",
    "order_received": "A part order was received (inv, order, qty)",
    "po_created": "A purchase order PDF was written (po, path)",
    "gcode_sent": "A program was sent to a machine (machine, program)",
}


class PluginError(RuntimeError):
    pass


def home() -> Path:
    return Path(os.path.expanduser("~")) / "Documents" / "Daedalus"


def plugin_dir() -> Path:
    d = Path(os.environ.get("DAEDALUS_PLUGINS") or home() / "plugins")
    return d


# ------------------------------------------------------------------ settings (QSettings when Qt is there)
_mem: dict = {}


def _settings():
    try:
        from PySide6.QtCore import QSettings
        return QSettings("Daedalus", "Daedalus")
    except Exception:  # noqa: BLE001
        return None


def setting(key, default=None):
    s = _settings()
    if s is None:
        return _mem.get(key, default)
    v = s.value(key, default)
    return default if v is None else v


def set_setting(key, value):
    s = _settings()
    if s is None:
        _mem[key] = value
    else:
        s.setValue(key, value)
        s.sync()


def _json_setting(key) -> dict:
    try:
        v = json.loads(setting(key, "{}") or "{}")
        return v if isinstance(v, dict) else {}
    except (TypeError, ValueError):
        return {}


def disabled() -> set:
    return set(_json_setting("plugins/state").get("disabled", []))


def errors() -> dict:
    return _json_setting("plugins/state").get("errors", {})


def _save_state(dis: set | None = None, errs: dict | None = None):
    st = _json_setting("plugins/state")
    if dis is not None:
        st["disabled"] = sorted(dis)
    if errs is not None:
        st["errors"] = errs
    set_setting("plugins/state", json.dumps(st))


def set_enabled(key: str, on: bool):
    dis = disabled()
    errs = errors()
    if on:
        dis.discard(key)
        errs.pop(key, None)
    else:
        dis.add(key)
    _save_state(dis, errs)


# ------------------------------------------------------------------ what was found
@dataclass
class Plugin:
    key: str                      # file / package / entry-point name
    path: str                     # file or folder ("" for pip)
    source: str                   # "folder" | "pip"
    name: str = ""
    version: str = ""
    description: str = ""
    author: str = ""
    module: Any = None
    loaded: bool = False
    error: str = ""
    entry: str = ""               # pip: "module:object"
    dist: str = ""                # pip: distribution name (for update / remove)
    added: dict = field(default_factory=lambda: {"actions": 0, "tools": 0, "features": 0, "importers": 0,
                                                 "exporters": 0, "reports": 0, "handlers": 0})

    @property
    def enabled(self) -> bool:
        return self.key not in disabled()

    def info(self) -> dict:
        return {"key": self.key, "name": self.name or self.key, "version": self.version,
                "description": self.description, "author": self.author, "source": self.source, "path": self.path,
                "enabled": self.enabled, "loaded": self.loaded, "error": self.error or errors().get(self.key, ""),
                "added": dict(self.added), "dist": self.dist}


def _key_ok(k: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_\-]*", k))


def discover(folder: Path | None = None, entry_points: bool = True) -> list[Plugin]:
    out: list[Plugin] = []
    d = Path(folder) if folder else plugin_dir()
    if d.is_dir():
        for p in sorted(d.iterdir()):
            if p.name.startswith((".", "_")):
                continue
            if p.is_file() and p.suffix == ".py" and _key_ok(p.stem):
                out.append(Plugin(p.stem, str(p), "folder"))
            elif p.is_dir() and (p / "__init__.py").exists() and _key_ok(p.name):
                out.append(Plugin(p.name, str(p), "folder"))
    if entry_points:
        try:
            from importlib.metadata import entry_points as eps
            group = eps(group=ENTRY_GROUP)
        except Exception:  # noqa: BLE001
            group = []
        seen = {x.key for x in out}
        for ep in group:
            if ep.name in seen:
                continue
            dist = getattr(getattr(ep, "dist", None), "name", "") or ""
            out.append(Plugin(ep.name, "", "pip", entry=ep.value, dist=dist))
    return out


def _import(pl: Plugin):
    if pl.source == "pip":
        mod_name, _, obj = pl.entry.partition(":")
        mod = importlib.import_module(mod_name)
        return getattr(mod, obj) if obj else mod
    p = Path(pl.path)
    modname = f"daedalus_plugin_{pl.key}"
    if p.is_dir():
        spec = importlib.util.spec_from_file_location(modname, p / "__init__.py", submodule_search_locations=[str(p)])
    else:
        spec = importlib.util.spec_from_file_location(modname, p)
    if spec is None or spec.loader is None:
        raise PluginError(f"Can't load {p}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(modname, None)
        raise
    return mod


# ------------------------------------------------------------------ registry of what plugins added
class Registry:
    def __init__(self):
        self.plugins: dict[str, Plugin] = {}
        self.actions: list[dict] = []          # {plugin, label, fn, menu, shortcut, where, ribbon, tip}
        self.tools: dict[str, dict] = {}       # name -> {plugin, spec, fn, scope}
        self.features: dict[str, Any] = {}     # type -> Feature class
        self.importers: dict[str, dict] = {}   # ".ext" -> {plugin, fn, label}
        self.exporters: dict[str, dict] = {}   # ".ext" -> {plugin, fn, label}
        self.reports: dict[str, dict] = {}     # title -> {plugin, fn}
        self.handlers: dict[str, list] = {}    # event -> [(plugin, fn)]
        self.log: list[str] = []
        self.windows: list = []

    def clear_plugin(self, key: str):
        self.actions = [a for a in self.actions if a["plugin"] != key]
        for name in [n for n, t in self.tools.items() if t["plugin"] == key]:
            _unpublish_tool(name)
            del self.tools[name]
        for ext in [e for e, x in self.importers.items() if x["plugin"] == key]:
            del self.importers[ext]
        for ext in [e for e, x in self.exporters.items() if x["plugin"] == key]:
            del self.exporters[ext]
        for t in [t for t, x in self.reports.items() if x["plugin"] == key]:
            del self.reports[t]
        for ev in self.handlers:
            self.handlers[ev] = [h for h in self.handlers[ev] if h[0] != key]


REG = Registry()


def _publish_tool(spec: dict, scope: str):
    """Make the tool visible to Icarus, Claude Desktop and the AI apps (the tool lists are shared lists)."""
    try:
        if scope in ("model", "both"):
            from .ai.tools import TOOLS
            if not any(t["name"] == spec["name"] for t in TOOLS):
                TOOLS.append(spec)
        if scope in ("dims", "both"):
            from .ai.dims_tools import DIMS_NAMES, DIMS_TOOLS
            if not any(t["name"] == spec["name"] for t in DIMS_TOOLS):
                DIMS_TOOLS.append(spec)
                DIMS_NAMES.add(spec["name"])
    except Exception:  # noqa: BLE001  (no AI module, e.g. a stripped build)
        pass


def _unpublish_tool(name: str):
    try:
        from .ai.dims_tools import DIMS_NAMES, DIMS_TOOLS
        from .ai.tools import TOOLS
        for lst in (TOOLS, DIMS_TOOLS):
            lst[:] = [t for t in lst if t["name"] != name]
        DIMS_NAMES.discard(name)
    except Exception:  # noqa: BLE001
        pass


class API:
    """What a plugin's register(api) gets."""

    def __init__(self, plugin: Plugin, reg: Registry | None = None):
        self.plugin = plugin
        self._reg = reg or REG

    # -- information
    @property
    def version(self) -> str:
        from . import __version__
        return __version__

    @property
    def folder(self) -> Path:
        """A folder for this plugin's own files (Documents/Daedalus/plugin-data/<key>)."""
        d = home() / "plugin-data" / self.plugin.key
        d.mkdir(parents=True, exist_ok=True)
        return d

    def log(self, msg: str):
        line = f"{time.strftime('%H:%M:%S')} [{self.plugin.key}] {msg}"
        self._reg.log.append(line)
        del self._reg.log[:-500]

    def get(self, key: str, default=None):
        return setting(f"plugin/{self.plugin.key}/{key}", default)

    def set(self, key: str, value):
        set_setting(f"plugin/{self.plugin.key}/{key}", value)

    # -- UI
    def add_action(self, label: str, fn: Callable, menu: str = "", shortcut: str = "", where: str = "any",
                   ribbon: bool = False, tip: str = ""):
        """A command. fn(window). menu: "Tools/My plugin" (default) — the path of submenus under the menu bar.
        where: any | 3d | dims. ribbon: also a button on the Plugins ribbon tab (3D workspace)."""
        if not callable(fn):
            raise PluginError("add_action needs a function")
        menu = menu or f"Tools/{self.plugin.name or self.plugin.key}"
        a = {"plugin": self.plugin.key, "label": str(label), "fn": fn, "menu": menu, "shortcut": shortcut,
             "where": where, "ribbon": bool(ribbon), "tip": tip}
        self._reg.actions.append(a)
        self.plugin.added["actions"] += 1
        for w in list(self._reg.windows):          # windows already open get it straight away
            try:
                install_action(w, a)
            except Exception:  # noqa: BLE001
                pass
        return a

    def add_ribbon_button(self, label: str, fn: Callable, tip: str = ""):
        return self.add_action(label, fn, ribbon=True, where="3d", tip=tip)

    # -- modelling
    def add_feature(self, cls):
        """A Feature subclass (TYPE, LABEL, DESCRIPTION, PARAMS, build(ctx) → ctx.apply(solid, op, self.name)).
        Gets an add_<TYPE> tool for Icarus and saves with the part (the plugin must be installed to rebuild it)."""
        from .core.features import FEATURE_TYPES, Feature
        if not (isinstance(cls, type) and issubclass(cls, Feature)):
            raise PluginError("add_feature needs a Feature subclass")
        t = getattr(cls, "TYPE", "")
        if not _key_ok(t) or (t in FEATURE_TYPES and t not in self._reg.features):
            raise PluginError(f"Feature type '{t}' is taken or not a valid name")
        FEATURE_TYPES[t] = cls
        self._reg.features[t] = cls
        try:
            from .ai.tools import TOOLS, _feature_tool
            if not getattr(cls, "INTERNAL", False) and not any(x["name"] == f"add_{t}" for x in TOOLS):
                TOOLS.append(_feature_tool(cls))
        except Exception:  # noqa: BLE001
            pass
        self.plugin.added["features"] += 1
        return cls

    def add_importer(self, extensions, fn: Callable, label: str = ""):
        """fn(path) → an ImportResult, or the path of a STEP / IGES / BREP / STL file to import instead."""
        for e in ([extensions] if isinstance(extensions, str) else extensions):
            e = "." + e.lower().lstrip(".")
            self._reg.importers[e] = {"plugin": self.plugin.key, "fn": fn, "label": label or e[1:].upper()}
            try:
                from .io import formats
                formats.IMPORT_EXT.setdefault(e, "plugin")
            except Exception:  # noqa: BLE001
                pass
        self.plugin.added["importers"] += 1

    def add_exporter(self, extensions, fn: Callable, label: str = ""):
        """fn(doc, path, options) writes the file."""
        for e in ([extensions] if isinstance(extensions, str) else extensions):
            e = "." + e.lower().lstrip(".")
            self._reg.exporters[e] = {"plugin": self.plugin.key, "fn": fn, "label": label or e[1:].upper()}
            try:
                from .io import formats
                formats.EXPORT_EXT.setdefault(e, "plugin")
            except Exception:  # noqa: BLE001
                pass
        self.plugin.added["exporters"] += 1

    # -- DIMS
    def add_dims_report(self, title: str, fn: Callable):
        """fn(inv) → {"headers": [...], "rows": [[...]]} or an HTML string. Listed under Tools ▸ DIMS reports."""
        self._reg.reports[str(title)] = {"plugin": self.plugin.key, "fn": fn}
        self.plugin.added["reports"] += 1

    # -- AI
    def add_tool(self, name: str, description: str, fn: Callable, schema: dict | None = None, scope: str = "both"):
        """A tool Icarus, Claude Desktop and the connected AI apps can call. fn(args, ctx) → str | dict | list;
        ctx = {"doc": Document | None, "inv": Inventory | None, "store": store | None}. scope: model | dims | both."""
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,62}", name or ""):
            raise PluginError("Tool names are lower_snake_case")
        if name in self._reg.tools and self._reg.tools[name]["plugin"] != self.plugin.key:
            raise PluginError(f"Tool {name} is taken by another plugin")
        try:
            from .ai.dims_tools import DIMS_NAMES
            from .ai.tools import TOOLS
            if name not in self._reg.tools and (name in DIMS_NAMES or any(t["name"] == name for t in TOOLS)):
                raise PluginError(f"Tool {name} already exists in Daedalus")
        except ImportError:
            pass
        spec = {"name": name, "description": f"[plugin {self.plugin.name or self.plugin.key}] {description}",
                "input_schema": schema or {"type": "object", "properties": {}}}
        self._reg.tools[name] = {"plugin": self.plugin.key, "spec": spec, "fn": fn, "scope": scope}
        _publish_tool(spec, scope)
        self.plugin.added["tools"] += 1

    # -- events
    def on(self, event: str, fn: Callable):
        if event not in EVENTS:
            raise PluginError(f"Unknown event '{event}'. Events: {', '.join(EVENTS)}")
        self._reg.handlers.setdefault(event, []).append((self.plugin.key, fn))
        self.plugin.added["handlers"] += 1


# ------------------------------------------------------------------ loading
_loaded = False


def load_all(folder: Path | None = None, reg: Registry | None = None, entry_points: bool = True) -> list[Plugin]:
    """Discover and start every enabled plugin. Safe to call once at start-up (later calls reload new ones)."""
    reg = reg or REG
    global _loaded
    _loaded = True
    starting = setting("plugins/starting", "") or ""
    dis, errs = disabled(), errors()
    if starting:                                   # the last start died inside this plugin's register()
        dis.add(starting)
        errs[starting] = "Daedalus closed unexpectedly while this plugin was starting — turned off"
        _save_state(dis, errs)
        set_setting("plugins/starting", "")
    for pl in discover(folder, entry_points):
        if pl.key in reg.plugins and reg.plugins[pl.key].loaded:
            continue
        reg.plugins[pl.key] = pl
        if pl.key in dis:
            pl.error = errs.get(pl.key, "")
            continue
        start(pl, reg)
    return list(reg.plugins.values())


def start(pl: Plugin, reg: Registry | None = None) -> bool:
    reg = reg or REG
    set_setting("plugins/starting", pl.key)
    try:
        mod = _import(pl)
        pl.module = mod
        pl.name = str(getattr(mod, "NAME", "") or pl.key)
        pl.version = str(getattr(mod, "VERSION", "") or "")
        pl.description = str(getattr(mod, "DESCRIPTION", "") or (mod.__doc__ or "").strip().split("\n")[0])
        pl.author = str(getattr(mod, "AUTHOR", "") or "")
        reg_fn = getattr(mod, "register", None)
        if not callable(reg_fn):
            raise PluginError("No register(api) function")
        reg_fn(API(pl, reg))
        pl.loaded, pl.error = True, ""
        return True
    except Exception as e:  # noqa: BLE001
        reg.clear_plugin(pl.key)
        pl.loaded = False
        pl.error = f"{e.__class__.__name__}: {e}\n" + "".join(traceback.format_exc(limit=6).splitlines(True)[-6:])
        dis, errs = disabled(), errors()
        dis.add(pl.key)
        errs[pl.key] = pl.error
        _save_state(dis, errs)
        return False
    finally:
        set_setting("plugins/starting", "")


def unload(key: str, reg: Registry | None = None):
    reg = reg or REG
    pl = reg.plugins.get(key)
    if pl is None:
        return
    fn = getattr(pl.module, "unregister", None)
    if callable(fn):
        try:
            fn()
        except Exception:  # noqa: BLE001
            pass
    reg.clear_plugin(key)
    for t in [t for t, c in reg.features.items() if getattr(c, "__module__", "") == getattr(pl.module, "__name__", "")]:
        reg.features.pop(t, None)          # FEATURE_TYPES keeps the class so open parts still rebuild
    pl.loaded = False
    for w in list(reg.windows):
        try:
            rebuild_menus(w)
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ events
def emit(event: str, reg: Registry | None = None, **data) -> int:
    """Call every handler of an event; a failing handler is logged, never raised. Returns how many ran."""
    reg = reg or REG
    n = 0
    for key, fn in list(reg.handlers.get(event, [])):
        try:
            fn(**data)
            n += 1
        except TypeError:
            try:
                fn(data)
                n += 1
            except Exception as e:  # noqa: BLE001
                reg.log.append(f"{time.strftime('%H:%M:%S')} [{key}] {event} failed: {e}")
        except Exception as e:  # noqa: BLE001
            reg.log.append(f"{time.strftime('%H:%M:%S')} [{key}] {event} failed: {e}")
    return n


# ------------------------------------------------------------------ tools / import / export hooks
def has_tool(name: str, reg: Registry | None = None) -> bool:
    reg = reg or REG
    return name in reg.tools


def call_tool(name: str, args: dict, doc=None, inv=None, store=None, reg: Registry | None = None) -> tuple[str, bool]:
    reg = reg or REG
    t = reg.tools.get(name)
    if t is None:
        return f"Unknown tool {name}", True
    try:
        out = t["fn"](dict(args or {}), {"doc": doc, "inv": inv, "store": store})
        if not isinstance(out, str):
            out = json.dumps(out, default=str)
        return out, False
    except Exception as e:  # noqa: BLE001
        return f"{e.__class__.__name__}: {e}", True


def import_with_plugin(path, reg: Registry | None = None):
    """→ ImportResult, or None when no plugin handles the extension."""
    reg = reg or REG
    x = reg.importers.get(Path(path).suffix.lower())
    if x is None:
        return None
    out = x["fn"](str(path))
    if isinstance(out, (str, Path)):
        if Path(out).suffix.lower() == Path(path).suffix.lower():
            raise PluginError("The importer returned a file of the same type")
        from .io.formats import import_file
        return import_file(out)
    return out


def export_with_plugin(doc, path, options=None, reg: Registry | None = None) -> bool:
    reg = reg or REG
    x = reg.exporters.get(Path(path).suffix.lower())
    if x is None:
        return False
    x["fn"](doc, str(path), options or {})
    return True


def run_report(title: str, inv, reg: Registry | None = None):
    reg = reg or REG
    r = reg.reports[title]
    return r["fn"](inv)


def report_html(title: str, out) -> str:
    import html as H
    if isinstance(out, str):
        return out
    heads = out.get("headers") or []
    rows = out.get("rows") or []
    th = "".join(f"<th>{H.escape(str(h))}</th>" for h in heads)
    tr = "".join("<tr>" + "".join(f"<td>{H.escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return (f"<h2>{H.escape(title)}</h2><table border=1 cellspacing=0 cellpadding=4><tr>{th}</tr>{tr}</table>"
            f"<p>{len(rows)} row(s)</p>")


# ------------------------------------------------------------------ windows: menus and ribbon
def _kind(window) -> str:
    return "3d" if hasattr(window, "view") and hasattr(window, "toolbelt") else "dims"


def attach_window(window, reg: Registry | None = None):
    """Called by each window once its menus exist: installs plugin actions and fires 'startup'."""
    reg = reg or REG
    if window not in reg.windows:
        reg.windows.append(window)
    rebuild_menus(window, reg)
    emit("startup", reg, window=window)


def detach_window(window, reg: Registry | None = None):
    reg = reg or REG
    emit("shutdown", reg, window=window)
    if window in reg.windows:
        reg.windows.remove(window)


def _menu_at(window, path: str):
    from PySide6.QtWidgets import QMenu
    mb = window.menuBar()
    parts = [p for p in path.split("/") if p]
    top = parts[0] if parts else "Tools"
    menu = None
    for a in mb.actions():
        if a.menu() is not None and a.text().replace("&", "") == top:
            menu = a.menu()
            break
    if menu is None:
        menu = QMenu("&" + top, mb)
        help_a = next((a for a in mb.actions() if a.text().replace("&", "") == "Help"), None)
        mb.insertMenu(help_a, menu) if help_a else mb.addMenu(menu)
    for sub in parts[1:]:
        nxt = next((a.menu() for a in menu.actions() if a.menu() is not None and a.text() == sub), None)
        if nxt is None:
            nxt = menu.addMenu(sub)
            nxt.setProperty("daedalus_plugin", True)
        menu = nxt
    return menu


def install_action(window, a: dict):
    from PySide6.QtGui import QAction, QKeySequence
    if a["where"] not in ("any", _kind(window)):
        return None
    menu = _menu_at(window, a["menu"])
    act = QAction(a["label"], window)
    act.setProperty("daedalus_plugin", a["plugin"])
    if a.get("tip"):
        act.setToolTip(a["tip"])
        act.setStatusTip(a["tip"])
    if a.get("shortcut"):
        act.setShortcut(QKeySequence(a["shortcut"]))

    def run(_=False, fn=a["fn"], key=a["plugin"]):
        try:
            fn(window)
        except Exception as e:  # noqa: BLE001
            REG.log.append(f"{time.strftime('%H:%M:%S')} [{key}] {a['label']} failed: {e}")
            try:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.warning(window, a["label"], f"The plugin '{key}' failed:\n{e}")
            except Exception:  # noqa: BLE001
                pass
    act.triggered.connect(run)
    menu.addAction(act)
    if a.get("ribbon") and _kind(window) == "3d":
        _ribbon_button(window, a, run)
    return act


def _ribbon_button(window, a, run):
    from PySide6.QtWidgets import QHBoxLayout, QToolButton, QWidget
    tabs = window.toolbelt
    page = getattr(window, "_plugin_ribbon", None)
    if page is None:
        page = QWidget()
        h = QHBoxLayout(page)
        h.setContentsMargins(8, 3, 8, 3)
        h.setSpacing(1)
        h.addStretch(1)
        tabs.addTab(page, "Plugins")
        window._plugin_ribbon = page
    b = QToolButton()
    b.setObjectName("tool")
    b.setText(f"⚙\n{a['label']}")
    b.setToolTip(f"<b>{a['label']}</b><br>{a.get('tip') or a['plugin']}")
    b.setMinimumWidth(62)
    b.setAutoRaise(True)
    b.setProperty("daedalus_plugin", a["plugin"])
    b.clicked.connect(run)
    lay = page.layout()
    lay.insertWidget(lay.count() - 1, b)


def rebuild_menus(window, reg: Registry | None = None):
    """Remove every plugin action from the window and add the current ones."""
    reg = reg or REG
    for act in window.findChildren(__import__("PySide6.QtGui", fromlist=["QAction"]).QAction):
        if act.property("daedalus_plugin"):
            for w in act.associatedObjects() if hasattr(act, "associatedObjects") else []:
                try:
                    w.removeAction(act)
                except Exception:  # noqa: BLE001
                    pass
            act.deleteLater()
    page = getattr(window, "_plugin_ribbon", None)
    if page is not None:
        i = window.toolbelt.indexOf(page)
        if i >= 0:
            window.toolbelt.removeTab(i)
        page.deleteLater()
        window._plugin_ribbon = None
    for a in reg.actions:
        install_action(window, a)


# ------------------------------------------------------------------ install / remove / new
def install_file(src: str | Path, folder: Path | None = None) -> Path:
    """Copy a plugin .py file, a plugin folder, or a .zip holding one into the plugins folder."""
    import shutil
    import zipfile
    src = Path(src)
    d = Path(folder) if folder else plugin_dir()
    d.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".zip":
        with zipfile.ZipFile(src) as z:
            names = [n for n in z.namelist() if not n.startswith(("/", "\\")) and ".." not in Path(n).parts]
            tops = {Path(n).parts[0] for n in names if Path(n).parts}
            if len(tops) != 1:
                raise PluginError("The zip should hold one plugin folder (or one .py file)")
            top = tops.pop()
            dest = d / top
            if dest.exists():
                shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
            for n in names:
                z.extract(n, d)
            return dest
    if src.is_dir():
        if not (src / "__init__.py").exists():
            raise PluginError("A plugin folder needs an __init__.py with register(api)")
        dest = d / src.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        return dest
    if src.suffix != ".py":
        raise PluginError("Choose a .py file, a plugin folder or a .zip")
    dest = d / src.name
    shutil.copy2(src, dest)
    return dest


def remove(key: str, reg: Registry | None = None) -> str:
    """Delete a folder plugin's files, or pip-uninstall a pip one. Returns what was done."""
    reg = reg or REG
    import shutil
    import subprocess
    pl = reg.plugins.get(key) or next((p for p in discover() if p.key == key), None)
    if pl is None:
        raise PluginError(f"No plugin {key}")
    unload(key, reg)
    reg.plugins.pop(key, None)
    st_dis, st_err = disabled(), errors()
    st_dis.discard(key)
    st_err.pop(key, None)
    _save_state(st_dis, st_err)
    if pl.source == "pip":
        if not pl.dist:
            raise PluginError("Unknown pip package — remove it with pip")
        r = subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", pl.dist], capture_output=True, text=True)
        if r.returncode:
            raise PluginError(r.stderr.strip()[-400:] or "pip uninstall failed")
        return f"pip uninstalled {pl.dist}"
    p = Path(pl.path)
    shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)
    return f"Deleted {p}"


def pip_install(spec: str, upgrade: bool = True) -> str:
    """pip install (or upgrade) a plugin package into Daedalus's Python."""
    import subprocess
    if not re.fullmatch(r"[A-Za-z0-9_.\-\[\],=<>!~ ]+|(git\+)?https://\S+|[A-Za-z]:\\\S+|/\S+", spec.strip()):
        raise PluginError("That doesn't look like a pip package name, URL or file")
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"] + (["--upgrade"] if upgrade else [])
    r = subprocess.run(cmd + [spec.strip()], capture_output=True, text=True)
    if r.returncode:
        raise PluginError(r.stderr.strip()[-600:] or "pip install failed")
    return r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "Installed"


TEMPLATE = '''"""{name} — a Daedalus plugin.

Put this file (or its folder) in Documents/Daedalus/plugins and restart Daedalus, or use Tools ▸ Plugins ▸ Reload.
Docs: docs/PLUGINS.md in the Daedalus folder.
"""
NAME = "{name}"
VERSION = "0.1"
DESCRIPTION = "What it does, in one line."
AUTHOR = "{author}"


def register(api):
    # A menu command (Tools ▸ {name} ▸ Say hello) and a button on the Plugins ribbon tab
    api.add_action("Say hello", say_hello, ribbon=True, tip="Shows the open part's name")

    # A tool Icarus / Claude can call
    api.add_tool("{key}_count_features", "Count the features in the open part", count_features,
                 {{"type": "object", "properties": {{}}}}, scope="model")

    # React to events: startup, save, export, check_in, release, stock_change, order_placed, po_created …
    api.on("save", lambda doc, path, **_: api.log(f"saved {{path}}"))

    # A DIMS report (Tools ▸ DIMS reports)
    api.add_dims_report("Parts without a supplier", lambda inv: {{
        "headers": ["Part", "Type"],
        "rows": [[p["name"], p.get("type", "")] for p in inv.parts if not p.get("suppliers")]}})


def say_hello(window):
    from PySide6.QtWidgets import QMessageBox
    doc = getattr(window, "doc", None)
    QMessageBox.information(window, NAME, f"Hello from {{NAME}} — {{getattr(doc, 'path', None) or 'no part open'}}")


def count_features(args, ctx):
    doc = ctx["doc"]
    return {{"features": len(doc.features) if doc else 0}}
'''


def new_plugin(name: str, folder: Path | None = None, author: str = "") -> Path:
    """Scaffold a plugin package: <folder>/<key>/__init__.py from the template, plus a README."""
    key = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_") or "my_plugin"
    if key[0].isdigit():
        key = "p_" + key
    d = (Path(folder) if folder else plugin_dir()) / key
    if d.exists():
        raise PluginError(f"{d} already exists")
    d.mkdir(parents=True)
    (d / "__init__.py").write_text(TEMPLATE.format(name=name, key=key, author=author or ""), encoding="utf-8")
    (d / "README.md").write_text(f"# {name}\n\nA Daedalus plugin. Edit `__init__.py`; see docs/PLUGINS.md.\n",
                                 encoding="utf-8")
    return d


def cli_new(argv: list[str]) -> int:
    """daedalus --new-plugin "Name" [folder]"""
    if not argv:
        print('Usage: python -m daedalus --new-plugin "My plugin" [folder]')
        return 2
    try:
        d = new_plugin(argv[0], Path(argv[1]) if len(argv) > 1 else None)
    except PluginError as e:
        print(e)
        return 1
    print(f"Created {d}")
    return 0
