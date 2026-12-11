"""One place that says where every menu command lives.

The menus are built by several modules (the main window, Configure, Assembly, Tools, plugins); organise(window)
runs once they all exist and moves each command into the menu the LAYOUT gives it — matched by its text — so related
commands sit together and nothing is listed twice. Commands the layout doesn't name stay where their module put
them (plugins keep working). Separators are rebuilt; empty menus disappear.

Bar: File · Edit · View · Modules · Assembly · Configure · Tools · CAD Link · Help
"""
from __future__ import annotations

import re

SEP = "-"

LAYOUT: list[tuple[str, list]] = [
    ("&File", [
        "Home", SEP, "New", "Open", "Open Recent", "Close part", SEP,
        "Save", "Save As", "Check in", "Versions", "Save as template", "Pack and Go", SEP,
        "Import part (projects, library, inventory)", "Import geometry into this part", SEP,
        "Export", "Export sketch as DXF", "Export options", "Save view as image", "Copy view to clipboard", SEP,
        ("Properties", ["Custom properties", "Property form setup", "Auto-naming"]),
        "Search files", "Where used", SEP,
        "Settings", SEP, "Quit"]),
    ("&Edit", [
        "Undo", "Redo", "Rebuild", SEP,
        ("Select", ["Select all parts", "Clear selection", "Invert selection", "Select all instances of this part",
                    "Advanced component selection", SEP, "Select parts", "Select faces", "Select edges",
                    "Select faces and edges", "Selection filter", "Lasso select", "Highlight under the cursor"]),
        "Hide selected", "Show all", "Isolate selected", "Delete selected parts", SEP,
        "Units", "Which way is up", SEP,
        ("Sketch and import options", ["Rapid Sketch (click a flat face to sketch on it)", "Ask for the sketch plane",
                                       "Ask which way is up on import"])]),
    ("&View", [
        "Orientation", "View wheel…  (Space in the view)", "Previous view", "Zoom to fit", "Zoom to selection", SEP,
        "Display mode", "Section view", "Perspective", "Show sketches", "Floor grid", SEP,
        "Icarus panel", "Tool hub", "Sidebar", "Toolbar size", "Touch mode",
        "Triad (move / rotate selected)", SEP,
        "Windows", "Appearance, decals and scene", "Surface analysis", "Record video (start / stop)", SEP,
        "Mouse", "Mouse gestures (right-drag)", "Customize mouse gestures", "Display quality", "Performance",
        "Theme"]),
    ("&Modules", [
        "Drawings", "Open 2D drawing (DXF/DWG/SVG)", SEP,
        "Circuits", "New circuit (schematic · simulate · PCB)", "Open circuit file (.dcircuit)", SEP,
        "Inventory", "Send BOM to inventory", "DIMS reports", SEP,
        "Quote", "Nest on sheet (laser cut placement)", "Simulate G-code file", SEP,
        "Standard parts library", "Save object as standard part", "Design library", SEP,
        "PDF"]),
    ("&Assembly", [
        "Bill of materials (parts / top level / indented)", "Display states", "Visualize by property", SEP,
        "Component pattern", "Copy with mates", "Replace component", "Smart fasteners", "Assembly cut / hole", SEP,
        "Move with collision detection", "Clearance verification", "Hole alignment", SEP,
        "MateXpert (diagnose mates)", "Mate Controller", "Add mate reference", SEP,
        "Large assembly mode", "Envelope on / off", "External references", "Save component to its own file",
        "Reorder components"]),
    ("Con&figure", [
        "Design table", "Derived configuration", "Configuration options (BOM, part number, display)",
        "Configuration Publisher", "Configure from the Publisher form", "Sort configurations", SEP,
        "Rebuild all configurations (with previews)", "Purge cached configuration data",
        "Save a copy with some configurations", "Defeature configuration", "SpeedPak configuration", SEP,
        "Mass properties (inertia, override)", "Sensors"]),
    ("&Tools", [
        "Search commands", SEP,
        "Unit converter", "Design data calculators", "Reference library (your handbooks)", SEP,
        "Python console", "Macros", "Plugins", SEP,
        "Shop floor", "Other CAD and CAM", SEP,
        ("Icarus and AI apps", ["Setup check (Python + Icarus)", "Connect to Claude Desktop",
                                "Connect AI apps (ChatGPT, Gemini, LM Studio…)"]),
        SEP, "Design journal", "Comment", "All comments", "Markups", "View palette (drawings)", SEP,
        "Customize My tools bar", "Customize the S shortcut bar", "Startup modules", "Splash screen"]),
    ("&CAD Link", None),                          # left as built
    ("&Help", [
        "Check for updates", "Update channel", "Try a test version side by side", SEP,
        "Report a bug", "Crash reports folder", SEP,
        "Remove copies of Daedalus", "Uninstall Daedalus", SEP, "About"]),
]


def norm(text: str) -> str:
    t = (text or "").split("\t")[0].replace("&", "")
    t = re.sub(r"[\s.…]+$", "", t.strip())
    return t.lower()


def _collect(menu, into: dict, owner: dict):
    """Every action under menu (submenus by their own action), first one wins."""
    for a in menu.actions():
        if a.isSeparator():
            continue
        k = norm(a.text())
        if not k:
            continue
        if k in into:                                    # a true duplicate — drop it
            menu.removeAction(a)
            _DROPPED.append(f"{menu.title().replace('&', '')} ▸ {a.text()}")
            continue
        into[k] = a
        owner[k] = menu


_DROPPED: list = []


def organise(window) -> dict:
    """Rebuild the menu bar to LAYOUT. Returns {moved, duplicates, unplaced} for tests / logs."""
    from PySide6.QtWidgets import QMenu
    mb = window.menuBar()
    _DROPPED.clear()
    tops = {norm(a.text()): a.menu() for a in mb.actions() if a.menu() is not None}
    found, owner = {}, {}
    dups = 0
    for m in tops.values():
        before = len([a for a in m.actions() if not a.isSeparator()])
        _collect(m, found, owner)
        dups += before - len([a for a in m.actions() if not a.isSeparator()])
    # nested submenus' own entries can also be targets (e.g. Edit's Select items)
    for k, a in list(found.items()):
        if a.menu() is not None and k != "open recent":             # recent files are refilled when opened
            for b in a.menu().actions():
                kb = norm(b.text())
                if b.isSeparator() or not kb:
                    continue
                if kb in found and found[kb] is not b and found[kb] is not a:   # "Macros…" inside Macros is fine
                    _DROPPED.append(f"{a.text()} ▸ {b.text()}")
                    a.menu().removeAction(b)
                    dups += 1
                    continue
                if kb in found and found[kb] is a:
                    continue
                found.setdefault(kb, b)
                owner.setdefault(kb, a.menu())
    placed, moved = set(), 0
    new_tops = []
    for title, items in LAYOUT:
        key = norm(title)
        old = tops.get(key)
        if items is None:
            if old is not None:
                new_tops.append(old)
                placed.add(key)
            continue
        menu = QMenu(title, window)
        menu.setObjectName("menu_" + key.replace(" ", "_"))
        _fill(menu, items, found, owner, placed)
        new_tops.append(menu)
        placed.add(key)
    # what the layout didn't name stays with its old top menu (or goes to Tools)
    leftovers = {}
    for k, a in found.items():
        if k in placed or a.isSeparator():
            continue
        m = owner.get(k)
        if m is None or m not in tops.values():
            continue                                     # inside a moved submenu: travels with it
        top = next(t for t, mm in tops.items() if mm is m)
        leftovers.setdefault(top, []).append(a)
    for top, acts in leftovers.items():
        target = next((m for m in new_tops if norm(m.title()) == top), None)
        if target is None:
            target = next(m for m in new_tops if norm(m.title()) == "tools")
        if acts:
            target.addSeparator()
        for a in acts:
            owner[norm(a.text())].removeAction(a)
            target.addAction(a)
    mb.clear()
    for m in new_tops:
        if any(not a.isSeparator() and a.isVisible() for a in m.actions()):
            mb.addMenu(m)
        _tidy(m)
    window._menu_tops = new_tops                         # keep them alive
    return {"moved": moved, "duplicates": dups, "dropped": list(_DROPPED),
            "unplaced": [k for k in found if k not in placed and owner.get(k) in tops.values()]}


def _fill(menu, items, found, owner, placed):
    from PySide6.QtWidgets import QMenu
    for it in items:
        if it == SEP:
            menu.addSeparator()
            continue
        if isinstance(it, tuple):
            title, sub = it
            k = norm(title)
            if k in found and found[k].menu() is not None:   # an existing submenu: move it and add to it
                sm = found[k].menu()
                owner[k].removeAction(found[k])
                menu.addMenu(sm)
            else:
                sm = QMenu(title, menu)
                menu.addMenu(sm)
            placed.add(k)
            _fill(sm, sub, found, owner, placed)
            continue
        k = norm(it)
        a = found.get(k)
        if a is None or k in placed:
            continue
        m = owner.get(k)
        if m is not None:
            m.removeAction(a)
        menu.addAction(a)
        placed.add(k)


def _tidy(menu):
    """No leading, trailing or doubled separators; empty submenus hidden."""
    acts = menu.actions()
    prev_sep = True
    for a in acts:
        if a.isSeparator():
            if prev_sep:
                menu.removeAction(a)
                continue
            prev_sep = True
        else:
            if a.menu() is not None:
                _tidy(a.menu())
                if not any(not b.isSeparator() for b in a.menu().actions()):
                    a.setVisible(False)
                    continue
            if a.isVisible():
                prev_sep = False
    vis = [a for a in menu.actions() if a.isSeparator() or a.isVisible()]
    while vis and vis[-1].isSeparator():                 # trailing separators (hidden items don't count)
        menu.removeAction(vis.pop())


def shortcuts(window) -> dict:
    """{key sequence: [command, …]} over the menu bar — for spotting clashes."""
    out: dict = {}

    def walk(m):
        for a in m.actions():
            if a.menu() is not None:
                walk(a.menu())
            elif not a.isSeparator() and not a.shortcut().isEmpty():
                out.setdefault(a.shortcut().toString(), []).append(norm(a.text()))
    for a in window.menuBar().actions():
        if a.menu() is not None:
            walk(a.menu())
    return out
