"""Windows taskbar identity: Daedalus's own taskbar button with its logo, and pins that relaunch Daedalus.

Daedalus runs under pythonw.exe and gives its windows their own taskbar ID (Daedalus.CAD) so they don't group with
other Python programs. Windows then needs to be told, per window, which icon, name and command go with that ID —
otherwise the taskbar button (and anything pinned from it) shows a blank page. set_identity(window) does that
through the window's property store; write_ico() makes the multi-size logo file it points to.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

APP_ID = "Daedalus.CAD"
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def write_ico(path) -> Path:
    """The logo as a real multi-size .ico (PNG entries 16…256 px), so every taskbar / Explorer size is sharp."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from .ui.splash import logo_pixmap
    pngs = []
    for s in ICON_SIZES:
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        logo_pixmap(s).toImage().save(buf, "PNG")
        buf.close()
        pngs.append((s, bytes(ba)))
    head = struct.pack("<HHH", 0, 1, len(pngs))
    off = 6 + 16 * len(pngs)
    dirs, data = b"", b""
    for s, png in pngs:
        dirs += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(png), off + len(data))
        data += png
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(head + dirs + data)
    return p


def icon_file() -> Path:
    """daedalus.ico next to the program (made by the installer); written to ~/.daedalus when it's missing or old."""
    from .updater import root
    p = root() / "daedalus.ico"
    if p.exists() and p.stat().st_size and _multi_size(p):
        return p
    alt = Path.home() / ".daedalus" / "daedalus.ico"
    if not (alt.exists() and _multi_size(alt)):
        write_ico(alt)
    return alt


def _multi_size(p: Path) -> bool:
    try:
        b = p.read_bytes()[:6]
        return len(b) == 6 and struct.unpack("<HHH", b)[2] >= 4
    except OSError:
        return False


def relaunch_command(args: str = "") -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe" and (exe.parent / "pythonw.exe").exists():
        exe = exe.parent / "pythonw.exe"                          # no console window
    if getattr(sys, "frozen", False) or exe.name.lower() == "daedalus.exe":
        return f'"{exe}"' + (f" {args}" if args else "")
    return f'"{exe}" -m daedalus' + (f" {args}" if args else "")


def set_app_id():
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        return True
    except Exception:  # noqa: BLE001
        return False


def set_identity(window, name: str = "Daedalus", args: str = "") -> bool:
    """Tell the taskbar this window is Daedalus: its ID, logo, name and how to start it again (for pins)."""
    if sys.platform != "win32":
        return False
    try:
        return _set_props(int(window.winId()), {5: APP_ID, 2: relaunch_command(args),
                                                3: f"{icon_file()},0", 4: name})
    except Exception:  # noqa: BLE001
        return False


def _set_props(hwnd: int, values: dict) -> bool:
    """IPropertyStore on the window: System.AppUserModel.{ID 5, RelaunchCommand 2, RelaunchIconResource 3,
    RelaunchDisplayNameResource 4} as VT_LPWSTR."""
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]

    def guid(s):
        s = s.strip("{}").replace("-", "")
        b = bytes.fromhex(s[16:])
        return GUID(int(s[:8], 16), int(s[8:12], 16), int(s[12:16], 16), (ctypes.c_ubyte * 8)(*b))

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                    ("r3", ctypes.c_ushort), ("p", ctypes.c_void_p), ("p2", ctypes.c_void_p)]

    fmt = guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")
    iid = guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")              # IID_IPropertyStore
    store = ctypes.c_void_p()
    ctypes.windll.ole32.CoInitialize(None)
    hr = ctypes.windll.shell32.SHGetPropertyStoreForWindow(wintypes.HWND(hwnd), ctypes.byref(iid),
                                                           ctypes.byref(store))
    if hr != 0 or not store:
        return False
    vtbl = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    set_value = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PROPERTYKEY),
                                   ctypes.POINTER(PROPVARIANT))(vtbl[6])
    commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[7])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
    keep, ok = [], True
    try:
        # the ID goes last: Windows reads the relaunch values when the ID is set
        for pid in sorted(values, key=lambda k: k == 5):
            buf = ctypes.create_unicode_buffer(str(values[pid]))
            keep.append(buf)
            pv = PROPVARIANT(31, 0, 0, 0, ctypes.cast(buf, ctypes.c_void_p), None)      # VT_LPWSTR
            ok = set_value(store, ctypes.byref(PROPERTYKEY(fmt, pid)), ctypes.byref(pv)) == 0 and ok
        ok = commit(store) == 0 and ok
    finally:
        release(store)
    return ok
