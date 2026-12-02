"""Part and bin labels for label printers.

Printers (Settings ▸ Label printers, kept as a list):
  zebra    ZPL sent straight to the printer — over the network (host or host:port, port 9100) or, on Windows, to an
           installed Zebra printer by name (raw, no driver rendering). QR code made by the printer (^BQ).
  driver   Any printer with a Windows driver (Brother QL / TD / PT, DYMO, Zebra with ZDesigner…): the label is drawn
           at the label size and printed through the driver.
  pdf      A PDF to print yourself (one label per page at the label size).

A label: QR code + up to three lines. Part labels carry  dims:part:<id>  (DIMS Mobile's scanner opens the part);
bin labels carry  dims:bin:<id>.
"""
from __future__ import annotations

import socket
import sys
from pathlib import Path

from . import LinkError, json_setting, set_json_setting

KINDS = {"zebra": "Zebra (ZPL)", "driver": "Windows printer (Brother, DYMO, …)", "pdf": "PDF file"}
SIZES = {"2x1": (50.8, 25.4), "2.25x1.25": (57.15, 31.75), "3x2": (76.2, 50.8), "4x2": (101.6, 50.8),
         "4x6": (101.6, 152.4), "62x29 (Brother DK-11209)": (62.0, 29.0), "62x100 (Brother DK-11202)": (62.0, 100.0),
         "29x90 (Brother DK-11201)": (90.0, 29.0)}


# ------------------------------------------------------------------ what goes on a label
def part_label(inv, p) -> dict:
    from ..inventory import model as M
    bin_ = inv.location_label_for(p.get("locationId")) if p.get("locationId") else ""
    rev = f"Rev {p['revision']}" if p.get("revision") else ""
    return {"qr": f"dims:part:{p['id']}", "title": M.label(p),
            "line2": (p.get("description") or M.TYPE_LABEL.get(p.get("type"), ""))[:60],
            "line3": "  ·  ".join(x for x in (f"Bin {bin_}" if bin_ else "", rev) if x)}


def bin_label(inv, loc) -> dict:
    name = inv.location_label(loc) if hasattr(inv, "location_label") else loc.get("name", "")
    n = sum(1 for p in inv.parts if str(p.get("locationId") or "").split("::")[0] == loc["id"])
    return {"qr": f"dims:bin:{loc['id']}", "title": name, "line2": loc.get("description", "") or "",
            "line3": f"{n} part{'s' if n != 1 else ''}"}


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
    mag = max(1, min(10, int((H - 2 * m) / n)))
    qr_w = n * mag
    x_txt = m + qr_w + m
    tw = W - x_txt - m
    h1 = max(18, round(H * 0.20))
    h2 = max(14, round(H * 0.13))
    rows = [("title", h1), ("line2", h2), ("line3", h2)]
    lines = [f"^XA^CI28^PW{W}^LL{H}^LH0,0",
             f"^FO{m},{m}^BQN,2,{mag}^FH^FDMA,{_zpl_text(label.get('qr', ''))}^FS"]
    y = m + 2
    for key, h in rows:
        if label.get(key):
            nlines = 2 if key == "title" else 1
            lines.append(f"^FO{x_txt},{y}^A0N,{h},{h}^FB{tw},{nlines},0,L^FH^FD{_zpl_text(label[key])}^FS")
            y += h * nlines + round(h * 0.25)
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
    """Draw a label with a QPainter into a w×h pixel box."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont
    painter.fillRect(QRectF(0, 0, w_px, h_px), QColor("white"))
    mat = qr_matrix(label.get("qr") or "x")
    n = len(mat)
    m = h_px * 0.06
    side = h_px - 2 * m
    cell = side / (n + 2)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("black"))
    for r, row in enumerate(mat):
        for c, dark in enumerate(row):
            if dark:
                painter.drawRect(QRectF(m + (c + 1) * cell, m + (r + 1) * cell, cell * 1.02, cell * 1.02))
    x = m + side + m
    tw = w_px - x - m
    painter.setPen(QColor("black"))
    y = m
    from PySide6.QtGui import QFontMetricsF
    for key, frac, bold in (("title", 0.20, True), ("line2", 0.13, False), ("line3", 0.13, False)):
        if not label.get(key):
            continue
        lines = 2 if key == "title" else 1
        box_h = h_px * frac * 1.25 * lines
        f = QFont("Arial")
        f.setBold(bold)
        size = h_px * frac
        while True:                                       # shrink until it fits its lines
            f.setPixelSize(max(6, int(size)))
            br = QFontMetricsF(f).boundingRect(QRectF(0, 0, tw, 10 * box_h),
                                               int(Qt.AlignLeft | Qt.TextWordWrap), label[key])
            if (br.height() <= box_h + 1 and br.width() <= tw + 1) or size <= h_px * 0.07:
                break
            size *= 0.92
        painter.setFont(f)
        painter.save()
        painter.setClipRect(QRectF(x, y, tw, box_h))
        painter.drawText(QRectF(x, y, tw, box_h), int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), label[key])
        painter.restore()
        y += box_h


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
                 send=send_raw) -> str:
    """→ what happened, for the status bar."""
    pr = printer or default_printer() or {"kind": "pdf", "name": "PDF"}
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
