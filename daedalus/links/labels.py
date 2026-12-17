"""Part and bin labels for label printers.

Printers (Settings ▸ Label printers, kept as a list):
  zebra    ZPL sent straight to the printer — over the network (host or host:port, port 9100) or, on Windows, to an
           installed Zebra printer by name (raw, no driver rendering). QR code made by the printer (^BQ).
  driver   Any printer with a Windows driver (Brother QL / TD / PT, DYMO, Zebra with ZDesigner…): the label is drawn
           at the label size and printed through the driver.
  sheet    Label sheets in an ordinary office printer (Avery 5163 — 10 per Letter sheet, L7173 — 10 per A4, …),
           or a PDF of those sheets. Start part-way into a used sheet with start= (label 1 = top left, across first).
  pdf      A PDF to print yourself (one label per page at the label size).

A label: QR code + up to three lines. Part labels carry  dims:part:<id>, bin labels  dims:bin:<id>. With the DIMS Mobile
address set (Label printers ▸ QR codes open), the code is a link — <address>#scan=dims:part:<id> — so any phone camera
opens DIMS Mobile on that part (its projects, bin, stock) or bin; DIMS Mobile's own scanner reads both forms.
"""
from __future__ import annotations

import re
import socket
import sys
from pathlib import Path

from . import LinkError, json_setting, set_json_setting

KINDS = {"zebra": "Zebra (ZPL)", "driver": "Windows printer (Brother, DYMO, …)",
         "sheet": "Label sheets on an office printer (Avery 5163, …)", "pdf": "PDF file"}

IN = 25.4
# Label sheets: page, columns × rows, label w × h, left / top margin to the first label, pitch across / down (mm).
SHEET_TEMPLATES = {
    "Avery 5163": dict(desc="2 × 4 in, 10 per sheet (also 8163, 5263, 5963, 15163, 18163)", page="Letter",
                       cols=2, rows=5, w=4 * IN, h=2 * IN, left=0.15625 * IN, top=0.5 * IN, dx=4.1875 * IN, dy=2 * IN),
    "Avery L7173": dict(desc="99.1 × 57 mm, 10 per A4 sheet (also J8173)", page="A4",
                        cols=2, rows=5, w=99.1, h=57.0, left=4.65, top=6.0, dx=101.6, dy=57.0),
    "Avery 5160": dict(desc="1 × 2-5/8 in, 30 per sheet (also 8160, 5260, 5960)", page="Letter",
                       cols=3, rows=10, w=2.625 * IN, h=1 * IN, left=0.1875 * IN, top=0.5 * IN, dx=2.75 * IN,
                       dy=1 * IN),
    "Avery 5161": dict(desc="1 × 4 in, 20 per sheet (also 8161)", page="Letter",
                       cols=2, rows=10, w=4 * IN, h=1 * IN, left=0.15625 * IN, top=0.5 * IN, dx=4.1875 * IN,
                       dy=1 * IN),
    "Avery 5162": dict(desc="1-1/3 × 4 in, 14 per sheet (also 8162)", page="Letter",
                       cols=2, rows=7, w=4 * IN, h=4 / 3 * IN, left=0.15625 * IN, top=0.83 * IN, dx=4.1875 * IN,
                       dy=4 / 3 * IN),
    "Avery 5164": dict(desc="3-1/3 × 4 in, 6 per sheet (also 8164)", page="Letter",
                       cols=2, rows=3, w=4 * IN, h=10 / 3 * IN, left=0.15625 * IN, top=0.5 * IN, dx=4.1875 * IN,
                       dy=10 / 3 * IN),
    "Avery 5167": dict(desc="1/2 × 1-3/4 in, 80 per sheet (also 8167)", page="Letter",
                       cols=4, rows=20, w=1.75 * IN, h=0.5 * IN, left=0.28125 * IN, top=0.5 * IN, dx=2.0625 * IN,
                       dy=0.5 * IN),
    "Avery L7160": dict(desc="63.5 × 38.1 mm, 21 per A4 sheet", page="A4",
                        cols=3, rows=7, w=63.5, h=38.1, left=7.2, top=15.1, dx=66.0, dy=38.1),
    "Avery L7163": dict(desc="99.1 × 38.1 mm, 14 per A4 sheet", page="A4",
                        cols=2, rows=7, w=99.1, h=38.1, left=4.65, top=15.1, dx=101.6, dy=38.1),
    "Avery L7165": dict(desc="99.1 × 67.7 mm, 8 per A4 sheet", page="A4",
                        cols=2, rows=4, w=99.1, h=67.7, left=4.65, top=13.1, dx=101.6, dy=67.7),
    "Avery L7651": dict(desc="38.1 × 21.2 mm, 65 per A4 sheet", page="A4",
                        cols=5, rows=13, w=38.1, h=21.2, left=4.7, top=10.7, dx=40.6, dy=21.2),
}
DEFAULT_SHEET = "Avery 5163"
PAGES = {"Letter": (215.9, 279.4), "A4": (210.0, 297.0)}
SIZES = {"2x1": (50.8, 25.4), "2.25x1.25": (57.15, 31.75), "3x2": (76.2, 50.8), "4x2": (101.6, 50.8),
         "4x6": (101.6, 152.4), "62x29 (Brother DK-11209)": (62.0, 29.0), "62x100 (Brother DK-11202)": (62.0, 100.0),
         "29x90 (Brother DK-11201)": (90.0, 29.0)}


# ------------------------------------------------------------------ what goes on a label
def qr_url() -> str:
    """The DIMS Mobile address QR codes link to ('' = plain dims: codes)."""
    return str(json_setting("labels/qr_url", "") or "").strip()


def hosted_url() -> str:
    """DIMS Mobile on GitHub Pages for this app's repo (docs/shop): https://<owner>.github.io/<repo>/shop/ —
    reachable from any phone with internet once Pages is on for the repo (Settings ▸ Pages ▸ main /docs)."""
    from .. import updater as U
    repo = U.DEFAULT_REPO
    try:
        from PySide6.QtCore import QSettings
        repo = QSettings("Daedalus", "Daedalus").value("update/repo") or repo
    except Exception:  # noqa: BLE001
        pass
    owner, _, name = str(repo).partition("/")
    return f"https://{owner.lower()}.github.io/{name}/shop/" if owner and name else ""


def relink(labels: list[dict]):
    """Rebuild the QR payload of labels made before the QR address changed."""
    for lab in labels:
        m = re.search(r"dims:(part|bin):([^&#?\s]+)", code_from(lab.get("qr", "")))
        if m:
            lab["qr"] = qr_payload(m.group(1), m.group(2))


def set_qr_url(url: str):
    url = (url or "").strip()
    if url and not url.lower().startswith(("https://", "http://")):
        raise LinkError("The DIMS Mobile address starts with https://")
    set_json_setting("labels/qr_url", url)


QR_FRAC = 0.40                                            # QR code side as a share of the label height

# Thread family → text colour of each part on a bin label (office / sheet printers): metric red, inch blue
# (UNC, UNF and unthreaded alike). Borders are always black.
FAMILIES = {"metric": ("METRIC", "#D32F2F"), "imperial": ("IMP", "#1E5BD8"), "unc": ("UNC", "#1E5BD8"),
            "unf": ("UNF", "#1E5BD8"), "mixed": ("MIX", "#222222")}       # metric red, every inch part blue
KEY_SEP = "\t"                                             # item text: key info (size × length) TAB the rest

_NO_THREAD = re.compile(r"\b(washer|spacer|shim|pin|ring|rivet|bushing|grommet|clip)\b", re.I)
_IMP_SIZE = re.compile(r'(#\d+|\d+-\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)"?')


def _tpi_key(size: str) -> str:
    """'3/8' / '3/8"' / '#10' → the UNC/UNF table key."""
    size = size.strip().rstrip('"')
    return size if size.startswith("#") else size + '"'


def thread_family(p) -> str | None:
    """metric | unc | unf | imperial (inch, not threaded: washers, pins …) | None (not a fastener / unknown)."""
    from ..inventory import model as M
    ts = str(p.get("threadStandard") or "")
    size = str(p.get("size") or "").strip()
    name = str(p.get("name") or "")
    text = f"{size} {name} {p.get('category') or ''} {p.get('headStyle') or ''}"
    if ts.startswith("Metric") or re.match(r"^M\d", size) or re.search(r"\bM\d+(\s*x\s*[\d.]+)?\b", name):
        return "metric"
    imperial = bool(size and not re.match(r"^M\d", size)) or bool(re.search(r'(#\d+|\d+/\d+)', name))
    if not imperial and not ts.startswith("Imperial"):
        return None
    if _NO_THREAD.search(text) or p.get("category") == "Washer":
        return "imperial"
    if "UNF" in ts or re.search(r"\bUNF\b", name):
        return "unf"
    if "UNC" in ts and size:
        return "unc"
    m = re.search(r'(#\d+|\d+(?:-\d+/\d+)?(?:/\d+)?)"?\s*-\s*(\d+)\b', name)      # 3/8-16 → TPI 16
    if m:
        k, tpi = _tpi_key(m.group(1)), int(m.group(2))
        if M.UNC_TPI.get(k) == tpi:
            return "unc"
        if M.UNF_TPI.get(k) == tpi:
            return "unf"
    if re.search(r"\bUNC\b", name) or "UNC" in ts:
        return "unc"
    return "imperial"


def _clean(t: str) -> str:
    t = re.sub(r"\bSAE\b", "", t)                       # the SAE tag adds nothing on a label
    return re.sub(r"\s{2,}", " ", t).strip(" ,-·")


def fastener_text(p) -> str:
    """'3/8-16 × 1"<TAB>HHCS FT' — size and length first (printed large and bold), then the rest; plain name for
    parts that aren't fasteners."""
    from ..inventory import model as M
    name = str(p.get("name") or p.get("partNumber") or "?")
    fam = thread_family(p)
    if fam is None:
        return _clean(name)
    size, length = str(p.get("size") or "").strip(), str(p.get("length") or "").strip()
    rest = name
    if size:
        callout = M.size_callout(size, p.get("threadStandard") or "")
        key = re.sub(r"\s*\b(UNC|UNF)\b", "", callout) if fam in ("unc", "unf", "metric") else size
        key = key.replace('"-', "-")                      # 3/8"-16 → 3/8-16
        if fam == "metric" and (p.get("threadStandard") or "") != "Metric Fine":
            key = size                                    # coarse is the default pitch: M10, not M10x1.5
        for t in (callout, key, size, size.rstrip('"')):
            if t:
                rest = rest.replace(t, " ")
    else:
        m = re.search(r'(M\d+(?:\s*x\s*[\d.]+)?|(?:#\d+|\d+(?:-\d+/\d+)?(?:/\d+)?)"?(?:\s*-\s*\d+)?)', name)
        if not m:
            return _clean(name)
        key = m.group(1).replace(" ", "")
        rest = rest.replace(m.group(1), " ")
    if not length:
        lm = re.search(r'\bx\s*([\d][\d\-/\.]*\s*(?:mm|")?)', rest)
        if lm:
            length = lm.group(1).strip()
    if length:
        rest = re.sub(r'\bx\s*' + re.escape(length) + r'(mm|")?', " ", rest)
        unit = "" if re.search(r'(mm|")$', length) else ("mm" if fam == "metric" else '"')
        key = f"{key} × {length}{unit}"
    rest = re.sub(r"\b(UNC|UNF)\b", "", rest)
    return key + KEY_SEP + _clean(rest)


def plain(item: str) -> str:
    return item.replace(KEY_SEP, "  ")


def qr_payload(kind: str, rid: str, base: str | None = None) -> str:
    from urllib.parse import quote
    code = f"dims:{kind}:{rid}"
    base = qr_url() if base is None else base
    return f"{base.split('#')[0]}#scan={quote(code, safe=':')}" if base else code   # plain colons: a smaller QR


def code_from(text: str) -> str:
    """dims:part:<id> / dims:bin:<id> out of a scanned code or label link."""
    import re
    from urllib.parse import unquote
    t = unquote(str(text or "").strip())
    m = re.search(r"dims:(part|bin):([^&#?\s]+)", t, re.I)
    return f"dims:{m.group(1).lower()}:{m.group(2)}" if m else t


def part_label(inv, p) -> dict:
    from ..inventory import model as M
    bin_ = inv.location_label_for(p.get("locationId")) if p.get("locationId") else ""
    rev = f"Rev {p['revision']}" if p.get("revision") else ""
    return {"qr": qr_payload("part", p["id"]), "title": M.label(p),
            "line2": (p.get("description") or M.TYPE_LABEL.get(p.get("type"), ""))[:60],
            "line3": "  ·  ".join(x for x in (f"Bin {bin_}" if bin_ else "", rev) if x)}


def bin_label(inv, loc) -> dict:
    """Bin label: the bin and every part in it on three lines, .F / .M / .B (front, middle, back)."""
    from ..inventory import model as M
    from ..inventory.model import bin_serial
    # title: the bin serial first (A2-03 / A2-W01), then where it is — a custom bin name stays as it is
    name = loc.get("name") or (f"{bin_serial(loc)} · {loc.get('rack')} · Shelf {loc.get('shelf')}"
                               if loc.get("rack") else loc.get("name", ""))
    here = [p for p in inv.parts if str(p.get("locationId") or "").split("::")[0] == loc["id"]
            and not p.get("discontinued")]

    def key(p):
        sec = str(p.get("locationId") or "").partition("::")[2]
        return (sec, (p.get("size") or "~").lower(), M.length_key(p.get("length")), (p.get("name") or "").lower())
    items = []
    nm = fastener_text
    ordered = sorted(here, key=key)
    item_fams = []
    # Every bin label has the same three slots, .F / .M / .B (front, middle, back — stored as sections a / b / c): a
    # sectioned bin fills them by section, any other bin in order. An empty slot shows —; parts past three follow.
    if loc.get("sections"):
        slots = {sec: [p for p in ordered if str(p.get("locationId") or "").partition("::")[2] == sec]
                 for sec in M.SECTION_ORDER}
        extra = [p for p in ordered if not str(p.get("locationId") or "").partition("::")[2]]
    else:
        slots = {sec: ordered[i:i + 1] for i, sec in enumerate(M.SECTION_ORDER)}   # top line first
        extra = ordered[3:]
    for sec in M.SECTION_ORDER:                           # B, M, F top to bottom, as the bin reads
        sl = M.sec_label(sec)
        items += [f"{sl}:  {nm(p)}" for p in slots[sec]] or [f"{sl}:  —"]
        item_fams += [thread_family(p) for p in slots[sec]] or [None]
    items += [f"    {nm(p)}" for p in extra]
    item_fams += [thread_family(p) for p in extra]
    fams = {thread_family(p) for p in here} - {None}
    family = (fams.pop() if len(fams) == 1 else "mixed") if fams else None
    return {"qr": qr_payload("bin", loc["id"]), "title": name, "line2": loc.get("description", "") or "",
            "items": items, "line3": "" if here else "Empty", "bin_id": loc["id"],
            "border": bool(loc.get("labelBorder") or loc.get("wBin")), "w_bin": bool(loc.get("wBin")),
            "family": family, "item_families": item_fams}


def fit_items(items: list[str], max_lines: int) -> list[str]:
    """As many part names as fit, the rest as '+N more'."""
    if len(items) <= max_lines:
        return list(items)
    keep = max(0, max_lines - 1)
    return list(items[:keep]) + [f"+{len(items) - keep} more"]


# ------------------------------------------------------------------ QR (reportlab's encoder, no extra package)
def qr_matrix(data: str) -> list[list[bool]]:
    from reportlab.graphics.barcode import qrencoder as Q
    for t in range(1, 41):
        try:
            c = Q.QRCode(t, Q.QRErrorCorrectLevel.M)
            c.addData(data)
            c.make()
        except Exception:  # noqa: BLE001  (too much data for this version)
            continue
        n = c.getModuleCount()
        return [[bool(c.isDark(r, col)) for col in range(n)] for r in range(n)]
    raise LinkError("Too much data for a QR code")


# ------------------------------------------------------------------ ZPL
def _zpl_text(s: str) -> str:
    """ZPL field data: ^ and ~ are commands — use the hex escape (^FH)."""
    out = []
    for ch in str(s):
        if ch in "^~_" or ord(ch) > 126:
            out.extend(f"_{b:02X}" for b in ch.encode("utf-8"))
        else:
            out.append(ch)
    return "".join(out)


def zpl(label: dict, width_mm: float = 50.8, height_mm: float = 25.4, dpi: int = 203, copies: int = 1) -> str:
    dpmm = dpi / 25.4
    W, H = round(width_mm * dpmm), round(height_mm * dpmm)
    m = round(1.5 * dpmm)                                 # margin
    n = len(qr_matrix(label.get("qr") or "x")) + 8        # modules incl. quiet zone
    mag = max(1, min(10, int(min(H - 2 * m, H * QR_FRAC) / n)))
    qr_w = n * mag
    qx, qy = W - m - qr_w, H - m - qr_w                   # QR in the bottom right corner
    x_txt = m
    tw_full = W - x_txt - m
    tw_qr = qx - x_txt - m // 2                           # beside the QR
    h1 = max(20, round(H * 0.26))
    h2 = max(16, round(H * 0.17))
    rows = [("title", h1), ("line2", h2), ("line3", h2)]
    lines = [f"^XA^CI28^PW{W}^LL{H}^LH0,0",
             f"^FO{qx},{qy}^BQN,2,{mag}^FH^FDMA,{_zpl_text(label.get('qr', ''))}^FS"]
    if label.get("border"):                               # a frame inside the label edge, clear of the text
        b, t = round(0.5 * dpmm), max(2, round(0.4 * dpmm))
        lines.append(f"^FO{b},{b}^GB{W - 2 * b},{H - 2 * b},{t},B,0^FS")
    y = m + 2
    items = list(label.get("items") or [])
    if label.get("bin_id"):                               # 10 blank circles along the bottom left, to mark by hand
        d, gap = max(10, round(H * 0.085)), max(4, round(H * 0.04))
        cy = qy + qr_w - d - mag * 4
        for i in range(10):
            lines.append(f"^FO{x_txt + i * (d + gap)},{cy}^GC{d},{max(2, round(H * 0.012))},B^FS")
    if items:
        h1, h2 = max(16, round(H * 0.15)), max(14, round(H * 0.12))
        rows = [("title", h1), ("line2", h2)]
    for key, h in rows:
        if label.get(key):
            nlines = 2 if key == "title" and not items else 1
            txt = _clean(label[key]) if key == "title" else label[key]
            tw = tw_full if y + h * nlines <= qy else tw_qr
            lines.append(f"^FO{x_txt},{y}^A0N,{h},{h}^FB{tw},{nlines},0,L^FH^FD{_zpl_text(txt)}^FS")
            y += h * nlines + round(h * 0.25)
    if items:                                             # part names, one per line, as many as fit
        hi = max(14, round(H * 0.21))
        while hi > 12 and (H - m - y) // hi < min(len(items), 6) and not label.get("bin_id"):
            hi -= 1
        if label.get("bin_id"):                           # bin labels: one size, three slots
            hi = max(14, min(round(H * 0.21), (H - m - y) // 3))
        fit = fit_items(items, max(1, (H - m - y) // hi))
        lines.append(f"^FO{x_txt},{y}^A0N,{hi},{hi}^FB{tw_qr},{len(fit)},0,L^FH^FD"
                     + "\\&".join(_zpl_text(plain(t).replace(" × ", " x ")) for t in fit) + "^FS")
    lines.append(f"^PQ{max(1, int(copies))}^XZ")
    return "\n".join(lines)


def is_network(address: str) -> bool:
    """host, host:port or an IP → network; anything with a space or a \\server\\share → an installed printer."""
    a = (address or "").strip()
    return bool(a) and " " not in a and not a.startswith("\\\\") and ("." in a or ":" in a or a.isalnum())


def send_raw(address: str, data: bytes, timeout: float = 10.0, connect=socket.create_connection,
             network: bool | None = None):
    """address: host[:port] (network, default port 9100) or a Windows printer name (raw spooling)."""
    a = (address or "").strip()
    if not a:
        raise LinkError("The printer has no address — set it in Settings ▸ Label printers")
    if is_network(a) if network is None else network:
        host, _, port = a.partition(":")
        try:
            with connect((host, int(port or 9100)), timeout=timeout) as s:
                s.sendall(data)
        except (OSError, ValueError) as e:
            raise LinkError(f"Couldn't reach the printer at {a}: {e}") from e
        return
    if sys.platform != "win32":
        raise LinkError("Printing to an installed printer by name works on Windows — use the printer's IP address")
    try:
        import win32print
    except ImportError as e:
        raise LinkError("pywin32 is needed to print to an installed printer") from e
    h = win32print.OpenPrinter(a)
    try:
        win32print.StartDocPrinter(h, 1, ("DIMS label", None, "RAW"))
        win32print.StartPagePrinter(h)
        win32print.WritePrinter(h, data)
        win32print.EndPagePrinter(h)
        win32print.EndDocPrinter(h)
    finally:
        win32print.ClosePrinter(h)


# ------------------------------------------------------------------ drawn labels (driver printers, PDF)
def paint(painter, label: dict, w_px: float, h_px: float):
    """Draw a label with a QPainter into a w×h pixel box: the title across the top, a small QR code in the bottom
    right corner, and — on bin labels — the .F / .M / .B lines with each part's key info (size × length) large and
    bold, coloured by thread family (red metric, blue inch, green UNC, orange UNF). Borders are black."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPen
    painter.fillRect(QRectF(0, 0, w_px, h_px), QColor("white"))
    ink = QColor("black")                                 # borders are always black
    if label.get("border"):                               # a frame inside the label edge, clear of the text
        t = max(1.0, h_px * 0.022)
        b = h_px * 0.02 + t / 2
        painter.save()
        painter.setPen(QPen(ink, t))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(b, b, w_px - 2 * b, h_px - 2 * b), h_px * 0.035, h_px * 0.035)
        painter.restore()
    mat = qr_matrix(label.get("qr") or "x")
    n = len(mat)
    m = h_px * 0.07
    side = min(h_px - 2 * m, h_px * QR_FRAC, w_px * 0.3)  # a small QR in the bottom right: the words get the room
    qx, qy = w_px - m - side, h_px - m - side
    cell = side / (n + 2)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("black"))
    for r, row in enumerate(mat):
        for c, dark in enumerate(row):
            if dark:
                painter.drawRect(QRectF(qx + (c + 1) * cell, qy + (r + 1) * cell, cell * 1.02, cell * 1.02))
    x = m * 1.2
    tw_full = w_px - x - m

    def lane(top, bottom):                                # text width at this height: full, or up to the QR
        return (qx + cell - x - m * 0.3) if bottom > qy + cell else tw_full
    painter.setPen(QColor("black"))
    y = m
    items = list(label.get("items") or [])
    rows = ((("title", 0.14, True), ("line2", 0.11, False), ("line3", 0.11, False)) if items else
            (("title", 0.26, True), ("line2", 0.17, False), ("line3", 0.17, False)))
    fixed = bool(label.get("bin_id"))                     # bin labels: one text size on every label
    if fixed:                                             # 10 blank circles along the bottom left, to mark by hand
        d, gap = h_px * 0.085, h_px * 0.04
        cy = qy + side - d - cell
        painter.save()
        painter.setPen(QPen(QColor("black"), max(1.0, h_px * 0.012)))
        painter.setBrush(Qt.NoBrush)
        for i in range(10):
            painter.drawEllipse(QRectF(x + i * (d + gap), cy, d, d))
        painter.restore()
    if fixed:
        rows = (("title", 0.11, True),)
    for key, frac, bold in rows:
        if not label.get(key):
            continue
        lines = 2 if key == "title" and not items else 1      # with a part list: one line each, shrunk to fit
        wrap = int(Qt.TextWordWrap) if lines > 1 else 0
        box_h = h_px * frac * 1.25 * lines
        tw = lane(y, y + box_h)
        f = QFont("Arial")
        f.setBold(bold)
        size = h_px * frac
        txt0 = _clean(label[key]) if key == "title" else label[key]
        while True:                                       # shrink until it fits its lines (part labels)
            f.setPixelSize(max(6, int(size)))
            br = QFontMetricsF(f).boundingRect(QRectF(0, 0, tw, 10 * box_h), int(Qt.AlignLeft) | wrap, txt0)
            if fixed or (br.height() <= box_h + 1 and br.width() <= tw + 1) or size <= h_px * 0.06:
                break
            size *= 0.92
        painter.setFont(f)
        painter.save()
        painter.setClipRect(QRectF(x, y, tw, box_h))
        txt = txt0 if wrap else QFontMetricsF(f).elidedText(txt0, Qt.ElideRight, tw)
        painter.drawText(QRectF(x, y, tw, box_h), int(Qt.AlignLeft | Qt.AlignTop) | wrap, txt)
        painter.restore()
        y += box_h
    if items:                                             # each part: key info big and bold, then the rest
        avail = h_px - m - y
        fb, fr = QFont("Arial"), QFont("Arial")
        fb.setBold(True)
        size = h_px * 0.24
        lo = max(6.0, h_px * 0.075)

        def width(t, mb, mr):
            k, _, rest = t.partition(KEY_SEP)
            return mb.horizontalAdvance(k) + (mr.horizontalAdvance("  " + rest) if rest else 0)
        if fixed:                                         # three slots, always this size; longer text is cut with …
            size = h_px * 0.145
        while True:
            fb.setPixelSize(max(6, int(size)))
            fr.setPixelSize(max(6, int(size * 0.72)))
            mb, mr = QFontMetricsF(fb), QFontMetricsF(fr)
            fit_n = max(1, int(avail // mb.lineSpacing()))
            widest = max(width(t, mb, mr) for t in items)
            if fixed or (fit_n >= len(items) and widest <= lane(y, h_px)) or size <= lo:
                break
            size *= 0.93
        shown = fit_items(items, fit_n)
        painter.save()
        painter.setClipRect(QRectF(x, y, tw_full, avail))
        ls = mb.lineSpacing()
        ifams = list(label.get("item_families") or [])
        for i, t in enumerate(shown):
            k, _, rest = t.partition(KEY_SEP)
            yy = y + i * ls
            tw = lane(yy, yy + ls * 0.8)
            more = i == len(shown) - 1 and len(shown) < len(items)       # the '+N more' line
            ff = FAMILIES.get((ifams[i] if i < len(ifams) and not more else None) or "")
            sm = re.match(r"^([FMB]:|\s{4})\s*", k) if fixed else None
            x0 = x
            if sm:                                        # the slot (.F / .M / .B) in black, a fixed width
                fp = QFont(fr)
                fp.setPixelSize(fb.pixelSize())
                painter.setPen(QColor("black"))
                painter.setFont(fp)
                painter.drawText(QRectF(x, yy, tw, ls), int(Qt.AlignLeft | Qt.AlignVCenter), sm.group(1).strip())
                x0 = x + QFontMetricsF(fp).horizontalAdvance("M:") + fb.pixelSize() * 0.3
                k = k[sm.end():]
            w0 = x + tw - x0
            painter.setPen(QColor(ff[1]) if ff else QColor("black"))
            painter.setFont(fb)
            if fixed:
                k = k.replace(" × ", "\u2009×\u2009")            # thin spaces round × keep long sizes on the line
            kt = mb.elidedText(k, Qt.ElideRight, w0)
            painter.drawText(QRectF(x0, yy, w0, ls), int(Qt.AlignLeft | Qt.AlignVCenter), kt)
            kw = mb.horizontalAdvance(kt)
            if rest and kw < w0:                          # the rest (HHCS, Flat Washer …) shrinks to fit before it
                gap = fb.pixelSize() * 0.3                # is ever cut; the key info keeps its size
                room = w0 - kw - gap
                fx = QFont(fr)
                px = fr.pixelSize()
                while px > fb.pixelSize() * 0.45 and QFontMetricsF(fx).horizontalAdvance(rest) > room:
                    px *= 0.94
                    fx.setPixelSize(max(6, int(px)))
                painter.setFont(fx)
                rr = QRectF(x0 + kw + gap, yy, room, ls)
                painter.drawText(rr, int(Qt.AlignLeft | Qt.AlignVCenter),
                                 QFontMetricsF(fx).elidedText(rest, Qt.ElideRight, room))
        painter.restore()


def image(label: dict, width_mm=50.8, height_mm=25.4, dpi=300):
    from PySide6.QtGui import QImage, QPainter
    w, h = int(width_mm / 25.4 * dpi), int(height_mm / 25.4 * dpi)
    img = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(img)
    try:
        paint(p, label, w, h)
    finally:
        p.end()
    return img


def _printer(name: str, width_mm, height_mm, pdf_path: str = ""):
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize
    from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
    pr = QPrinter(QPrinter.HighResolution)
    if pdf_path:
        pr.setOutputFormat(QPrinter.PdfFormat)
        pr.setOutputFileName(pdf_path)
    else:
        if name and name not in QPrinterInfo.availablePrinterNames():
            raise LinkError(f"No printer called '{name}' on this PC")
        if name:
            pr.setPrinterName(name)
    size = QPageSize(QSizeF(width_mm, height_mm), QPageSize.Millimeter, "Label")
    pr.setPageLayout(QPageLayout(size, QPageLayout.Portrait if height_mm >= width_mm else QPageLayout.Landscape,
                                 QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter))
    pr.setFullPage(True)
    return pr


def print_drawn(labels: list[dict], printer_name: str = "", width_mm=50.8, height_mm=25.4, pdf_path: str = "",
                copies: int = 1):
    from PySide6.QtGui import QPainter
    pr = _printer(printer_name, width_mm, height_mm, pdf_path)
    p = QPainter()
    if not p.begin(pr):
        raise LinkError("The printer didn't start (is it online?)")
    try:
        first = True
        for lab in labels:
            for _ in range(max(1, int(copies))):
                if not first:
                    pr.newPage()
                first = False
                r = pr.pageLayout().fullRectPixels(pr.resolution())
                paint(p, lab, r.width(), r.height())
    finally:
        p.end()


# ------------------------------------------------------------------ label sheets (office printers)
def sheet_template(name: str | None) -> dict:
    t = SHEET_TEMPLATES.get(name or DEFAULT_SHEET)
    if t is None:
        low = (name or "").lower().replace("avery", "").strip()
        t = next((v for k, v in SHEET_TEMPLATES.items() if low and (low in k.lower() or low in v["desc"].lower())),
                 None)
        if t is None:
            raise LinkError(f"No label sheet '{name}' — one of {', '.join(SHEET_TEMPLATES)}")
    return t


def sheet_name(name: str | None) -> str:
    t = sheet_template(name)
    return next(k for k, v in SHEET_TEMPLATES.items() if v is t)


def per_sheet(name: str | None) -> int:
    t = sheet_template(name)
    return t["cols"] * t["rows"]


def sheet_slots(name: str | None) -> list[tuple[float, float, float, float]]:
    """Label rectangles (x, y, w, h) in mm from the page's top-left, in print order: across, then down."""
    t = sheet_template(name)
    return [(t["left"] + c * t["dx"], t["top"] + r * t["dy"], t["w"], t["h"])
            for r in range(t["rows"]) for c in range(t["cols"])]


def sheet_layout(n_labels: int, name: str | None, start: int = 1, copies: int = 1) -> list[list[int]]:
    """Which label goes in which slot, sheet by sheet: [[label index or -1 for skipped/empty, …], …]."""
    per = per_sheet(name)
    start = max(1, min(int(start or 1), per))
    seq = [i for i in range(n_labels) for _ in range(max(1, int(copies)))]
    pages, cur = [], [-1] * (start - 1)
    for i in seq:
        cur.append(i)
        if len(cur) == per:
            pages.append(cur)
            cur = []
    if cur:
        pages.append(cur + [-1] * (per - len(cur)))
    return pages


INSET = 1.6      # mm kept clear inside each label (die-cut corners, printer drift)


def print_sheet(labels: list[dict], template: str | None = None, printer_name: str = "", pdf_path: str = "",
                copies: int = 1, start: int = 1, outlines: bool = False) -> int:
    """Print labels onto label sheets; returns the number of sheets."""
    from PySide6.QtCore import QMarginsF, QRectF
    from PySide6.QtGui import QColor, QPageLayout, QPageSize, QPainter, QPen
    from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
    t = sheet_template(template)
    pages = sheet_layout(len(labels), template, start, copies)
    pr = QPrinter(QPrinter.HighResolution)
    if pdf_path:
        pr.setOutputFormat(QPrinter.PdfFormat)
        pr.setOutputFileName(pdf_path)
    else:
        if printer_name and printer_name not in QPrinterInfo.availablePrinterNames():
            raise LinkError(f"No printer called '{printer_name}' on this PC")
        if printer_name:
            pr.setPrinterName(printer_name)
    page = QPageSize(QPageSize.Letter if t["page"] == "Letter" else QPageSize.A4)
    pr.setPageLayout(QPageLayout(page, QPageLayout.Portrait, QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter))
    pr.setFullPage(True)
    p = QPainter()
    if not p.begin(pr):
        raise LinkError("The printer didn't start (is it online?)")
    try:
        k = pr.resolution() / IN                                  # device px per mm
        slots = sheet_slots(template)
        for n, pg in enumerate(pages):
            if n:
                pr.newPage()
            for (x, y, w, h), li in zip(slots, pg):
                if outlines:
                    p.save()
                    p.setPen(QPen(QColor("#bbbbbb"), max(1.0, 0.2 * k)))
                    p.drawRoundedRect(QRectF(x * k, y * k, w * k, h * k), 2 * k, 2 * k)
                    p.restore()
                if li < 0:
                    continue
                p.save()
                p.translate((x + INSET) * k, (y + INSET) * k)
                paint(p, labels[li], (w - 2 * INSET) * k, (h - 2 * INSET) * k)
                p.restore()
    finally:
        p.end()
    return len(pages)


def sheet_image(labels: list[dict], template: str | None = None, start: int = 1, dpi: int = 40):
    """Preview of the first sheet: label outlines, skipped slots greyed."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter, QPen
    t = sheet_template(template)
    W, H = PAGES[t["page"]]
    k = dpi / IN
    img = QImage(int(W * k), int(H * k), QImage.Format_RGB32)
    img.fill(QColor("white"))
    pg = sheet_layout(max(1, len(labels)), template, start)[0]
    p = QPainter(img)
    try:
        p.setRenderHint(QPainter.Antialiasing)
        for j, ((x, y, w, h), li) in enumerate(zip(sheet_slots(template), pg)):
            r = QRectF(x * k, y * k, w * k, h * k)
            if li >= 0 and labels:
                p.save()
                p.translate((x + INSET) * k, (y + INSET) * k)
                paint(p, labels[li], (w - 2 * INSET) * k, (h - 2 * INSET) * k)
                p.restore()
            elif j < start - 1:
                p.fillRect(r, QColor("#e4e4e4"))             # already used on this sheet
            p.setPen(QPen(QColor("#9a9a9a"), 1))
            p.setBrush(QColor(0, 0, 0, 0))
            p.drawRoundedRect(r, 2 * k, 2 * k)
        p.setPen(QPen(QColor("#666666"), 1))
        p.drawRect(QRectF(0, 0, W * k - 1, H * k - 1))
    finally:
        p.end()
    return img


# ------------------------------------------------------------------ printers (settings)
def printers() -> list[dict]:
    v = json_setting("labels/printers", [])
    return v if isinstance(v, list) else []


def save_printers(lst: list[dict]):
    set_json_setting("labels/printers", lst)


def default_printer() -> dict | None:
    ps = printers()
    return next((p for p in ps if p.get("default")), ps[0] if ps else None)


def print_labels(labels: list[dict], printer: dict | None = None, copies: int = 1, pdf_path: str = "",
                 send=send_raw, sheet: str | None = None, start: int = 1) -> str:
    """→ what happened, for the status bar (the PDF's path for PDF output). sheet= prints on label sheets
    (Avery 5163, …) through a sheet / Windows printer, or as a PDF of sheets."""
    pr = printer or default_printer() or {"kind": "pdf", "name": "PDF"}
    if sheet or pr.get("kind") == "sheet":
        tmpl = sheet_name(sheet or pr.get("template"))
        if not labels:
            raise LinkError("No labels to print")
        name = pr.get("address", "") if pr.get("kind") in ("sheet", "driver") else ""
        if name and not pdf_path:
            n = print_sheet(labels, tmpl, name, copies=copies, start=start)
            return f"Printed {len(labels) * max(1, int(copies))} label(s) on {n} {tmpl} sheet(s) — {name}"
        out = pdf_path or str(Path.home() / "Documents" / "DIMS" / "labels.pdf")
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        print_sheet(labels, tmpl, pdf_path=out, copies=copies, start=start)
        return out
    w, h = float(pr.get("width_mm") or 50.8), float(pr.get("height_mm") or 25.4)
    kind = pr.get("kind", "pdf")
    if not labels:
        raise LinkError("No labels to print")
    if kind == "zebra":
        data = "\n".join(zpl(lab, w, h, int(pr.get("dpi") or 203), copies) for lab in labels)
        send(pr.get("address", ""), data.encode("utf-8"), network=pr.get("connection", "network") == "network")
        return f"Sent {len(labels)} label(s) to {pr.get('name') or pr.get('address')}"
    if kind == "driver":
        print_drawn(labels, pr.get("address", ""), w, h, copies=copies)
        return f"Printed {len(labels)} label(s) on {pr.get('address') or 'the default printer'}"
    out = pdf_path or str(Path.home() / "Documents" / "DIMS" / "labels.pdf")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    print_drawn(labels, "", w, h, pdf_path=out, copies=copies)
    return out
