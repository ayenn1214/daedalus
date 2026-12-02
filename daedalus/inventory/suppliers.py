"""More supplier catalogs for DIMS, next to McMaster-Carr (catalog.py):

  Digi-Key  Product Information API v4 (developer.digikey.com ▸ create an organisation + production app ▸ Client ID
            and Client Secret; client-credentials sign-in, no browser). Prices in your locale's currency.
  Mouser    Search API (mouser.ca ▸ My Mouser ▸ APIs ▸ Search API key).
  Misumi, Fastenal, Grainger (and anyone else): they have no public product API — import the price file your
            account rep sends (CSV or Excel: their part number and your net price; optional description, minimum
            quantity, unit). Every DIMS part with that vendor's part number gets the price.

Each provider has .name and .product(part_number) → the same dict as McMaster's (vendor, partNumber, description,
specs, tiers, currency, active, url …) so Catalog lookup, Add to DIMS, Update a part and Refresh prices work the same.
Qt-free.
"""
from __future__ import annotations

import csv
import re
import time
import urllib.parse
from pathlib import Path

from .catalog import CatalogError, setting


def _http(method, url, body=None, headers=None, form=None, timeout=30):
    from ..links import LinkError, http
    h = dict(headers or {})
    data = body
    ctype = None
    if form is not None:
        data = urllib.parse.urlencode(form)
        ctype = "application/x-www-form-urlencoded"
    try:
        return http(method, url, data, h, timeout=timeout, content_type=ctype)
    except LinkError as e:
        raise CatalogError(str(e)) from None


def _money(v) -> float | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d.,\-]", "", str(v))
    if s.count(",") and s.count(".") == 0 and re.search(r",\d{1,4}$", s):
        s = s.replace(",", ".")                       # 1,23 (decimal comma)
    s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


# ------------------------------------------------------------------ Digi-Key
class DigiKey:
    name = "Digi-Key"
    TOKEN = "https://api.digikey.com/v1/oauth2/token"
    BASE = "https://api.digikey.com/products/v4"

    def __init__(self, client_id=None, client_secret=None, site=None, currency=None, http_fn=None):
        self.client_id = client_id if client_id is not None else setting("digikey/client_id", "")
        self.client_secret = client_secret if client_secret is not None else setting("digikey/client_secret", "")
        self.site = site or setting("digikey/site", "CA") or "CA"
        self.currency = currency or setting("digikey/currency", "CAD") or "CAD"
        self._http = http_fn or _http
        self.token, self.exp = "", 0.0
        if not (self.client_id and self.client_secret):
            raise CatalogError("Add your Digi-Key client ID and secret in Settings ▸ Suppliers")

    def login(self) -> str:
        if self.token and time.time() < self.exp:
            return self.token
        r = self._http("POST", self.TOKEN, form={"client_id": self.client_id, "client_secret": self.client_secret,
                                                 "grant_type": "client_credentials"})
        if not isinstance(r, dict) or not r.get("access_token"):
            raise CatalogError("Digi-Key didn't sign in — check the client ID / secret (production app)")
        self.token, self.exp = r["access_token"], time.time() + int(r.get("expires_in") or 600) - 30
        return self.token

    def product(self, pn: str) -> dict:
        h = {"Authorization": f"Bearer {self.login()}", "X-DIGIKEY-Client-Id": self.client_id,
             "X-DIGIKEY-Locale-Site": self.site, "X-DIGIKEY-Locale-Currency": self.currency,
             "X-DIGIKEY-Locale-Language": "en", "Accept": "application/json"}
        r = self._http("GET", f"{self.BASE}/search/{urllib.parse.quote(pn.strip(), safe='')}/productdetails",
                       headers=h)
        p = (r or {}).get("Product") if isinstance(r, dict) else None
        if not p:
            raise CatalogError(f"Digi-Key has no product {pn}")
        return normalize_digikey(p, pn, self.currency)


def normalize_digikey(p: dict, asked: str = "", currency: str = "CAD") -> dict:
    var = p.get("ProductVariations") or []
    v = next((x for x in var if (x.get("DigiKeyProductNumber") or "").lower() == asked.lower()), None) or \
        next((x for x in var if "cut" in str((x.get("PackageType") or {}).get("Name", "")).lower()), None) or \
        (var[0] if var else {})
    tiers = [{"min": float(t.get("BreakQuantity") or 1), "price": float(t.get("UnitPrice") or 0), "unit": "Each"}
             for t in v.get("StandardPricing") or []]
    if not tiers and p.get("UnitPrice"):
        tiers = [{"min": 1.0, "price": float(p["UnitPrice"]), "unit": "Each"}]
    desc = p.get("Description") or {}
    specs = {x.get("ParameterText"): x.get("ValueText") for x in p.get("Parameters") or [] if x.get("ParameterText")}
    mfr = (p.get("Manufacturer") or {}).get("Name", "")
    if mfr:
        specs = {"Manufacturer": mfr, "Manufacturer part number": p.get("ManufacturerProductNumber", ""), **specs}
    if p.get("QuantityAvailable") is not None:
        specs["In stock"] = str(p.get("QuantityAvailable"))
    status = str((p.get("ProductStatus") or {}).get("Status") or "Active")
    return {"vendor": "Digi-Key", "partNumber": v.get("DigiKeyProductNumber") or asked,
            "family": ((p.get("Category") or {}).get("Name") or ""),
            "description": desc.get("DetailedDescription") or desc.get("ProductDescription") or asked,
            "specs": specs, "tiers": sorted(tiers, key=lambda t: t["min"]), "currency": currency,
            "active": status.lower() in ("active", "not for new designs") and not p.get("Discontinued"),
            "suggested": "", "differences": [], "step": None, "dwg": None, "image": p.get("PhotoUrl"),
            "datasheet": p.get("DatasheetUrl"), "url": p.get("ProductUrl") or ""}


# ------------------------------------------------------------------ Mouser
class Mouser:
    name = "Mouser"
    BASE = "https://api.mouser.com/api/v1"

    def __init__(self, key=None, http_fn=None):
        self.key = key if key is not None else setting("mouser/key", "")
        self._http = http_fn or _http
        if not self.key:
            raise CatalogError("Add your Mouser Search API key in Settings ▸ Suppliers")

    def product(self, pn: str) -> dict:
        r = self._http("POST", f"{self.BASE}/search/partnumber?apiKey={urllib.parse.quote(self.key)}",
                       {"SearchByPartRequest": {"mouserPartNumber": pn.strip(), "partSearchOptions": "Exact"}})
        if not isinstance(r, dict):
            raise CatalogError("Mouser answered oddly")
        if r.get("Errors"):
            raise CatalogError("Mouser: " + "; ".join(str(e.get("Message") or e) for e in r["Errors"]))
        parts = (r.get("SearchResults") or {}).get("Parts") or []
        if not parts:
            raise CatalogError(f"Mouser has no product {pn}")
        x = next((p for p in parts if pn.strip().lower() in (str(p.get("MouserPartNumber", "")).lower(),
                                                            str(p.get("ManufacturerPartNumber", "")).lower())),
                 parts[0])
        return normalize_mouser(x)


def normalize_mouser(x: dict) -> dict:
    tiers = [{"min": float(b.get("Quantity") or 1), "price": _money(b.get("Price")) or 0.0, "unit": "Each"}
             for b in x.get("PriceBreaks") or []]
    cur = next((b.get("Currency") for b in x.get("PriceBreaks") or [] if b.get("Currency")), "USD")
    specs = {a.get("AttributeName"): a.get("AttributeValue") for a in x.get("ProductAttributes") or []
             if a.get("AttributeName")}
    specs = {"Manufacturer": x.get("Manufacturer", ""), "Manufacturer part number": x.get("ManufacturerPartNumber",
                                                                                           ""), **specs}
    if x.get("Availability"):
        specs["Availability"] = x["Availability"]
    life = str(x.get("LifecycleStatus") or "")
    return {"vendor": "Mouser", "partNumber": x.get("MouserPartNumber") or x.get("ManufacturerPartNumber", ""),
            "family": x.get("Category") or "", "description": x.get("Description") or "", "specs": specs,
            "tiers": sorted(tiers, key=lambda t: t["min"]), "currency": cur,
            "active": "obsolete" not in life.lower() and "discontinued" not in life.lower(),
            "suggested": (x.get("SuggestedReplacement") or ""), "differences": [], "step": None, "dwg": None,
            "image": x.get("ImagePath"), "datasheet": x.get("DataSheetUrl"), "url": x.get("ProductDetailUrl") or ""}


# ------------------------------------------------------------------ price files (Misumi, Fastenal, Grainger, …)
PN_HEAD = re.compile(r"(part|item|sku|catalog|product|article|stock|vendor|supplier).*(no|num|number|#|code|id)|^sku$|"
                     r"^item$|^part$|^p/?n$", re.I)
PRICE_HEAD = re.compile(r"(net|your|contract|unit|sell|customer).*(price|cost)|^price$|^cost$|^net$", re.I)
DESC_HEAD = re.compile(r"desc|name|title", re.I)
MIN_HEAD = re.compile(r"(min|break|moq).*(qty|quantity)?|^qty$|quantity break", re.I)


def read_table(path) -> list[list]:
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(p, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        return [[c for c in row] for row in ws.iter_rows(values_only=True)]
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    head = text[:4096]
    delim = max(",;\t", key=head.count) if head.strip() else ","
    return [row for row in csv.reader(text.splitlines(), delimiter=delim)]


def find_columns(rows: list[list]) -> tuple[int, dict]:
    """→ (header row index, {pn, price, desc?, min?})."""
    for i, row in enumerate(rows[:15]):
        heads = [str(c or "").strip() for c in row]
        cols = {}
        for j, h in enumerate(heads):
            if "pn" not in cols and PN_HEAD.search(h) and not PRICE_HEAD.search(h):
                cols["pn"] = j
            elif "price" not in cols and PRICE_HEAD.search(h):
                cols["price"] = j
            elif "desc" not in cols and DESC_HEAD.search(h):
                cols["desc"] = j
            elif "min" not in cols and MIN_HEAD.search(h):
                cols["min"] = j
        if "pn" in cols and "price" in cols:
            return i, cols
    raise CatalogError("Couldn't find the part number and price columns — the file needs a header row with e.g. "
                       "'Part Number' and 'Net Price'")


def _norm_pn(s) -> str:
    return re.sub(r"[\s\-_.]", "", str(s or "")).upper()


def import_price_file(inv, vendor: str, path, currency: str = "CAD") -> dict:
    """Put the vendor's prices on every DIMS part that has that vendor with a matching part number."""
    from . import model as M
    rows = read_table(path)
    hi, cols = find_columns(rows)
    prices: dict = {}
    for row in rows[hi + 1:]:
        if len(row) <= max(cols.values()):
            continue
        pn, price = row[cols["pn"]], _money(row[cols["price"]])
        if not pn or price is None:
            continue
        mn = _money(row[cols["min"]]) if "min" in cols else 1
        prices.setdefault(_norm_pn(pn), []).append({"min": float(mn or 1), "price": price, "unit": "Each",
                                                    "pn": str(pn).strip(),
                                                    "desc": str(row[cols["desc"]] or "") if "desc" in cols else ""})
    out = {"rows": sum(len(v) for v in prices.values()), "updated": [], "unmatched": 0}
    used = set()
    v_low = vendor.strip().lower()
    for p in inv.parts:
        for s in p.get("suppliers") or []:
            if (s.get("name") or "").strip().lower() != v_low or not s.get("partNumber"):
                continue
            tiers = prices.get(_norm_pn(s["partNumber"]))
            if not tiers:
                continue
            tiers = sorted(tiers, key=lambda t: t["min"])
            s["price"] = tiers[0]["price"]
            s["currency"] = s.get("currency") or currency
            s["priceTiers"] = [{k: t[k] for k in ("min", "price", "unit")} for t in tiers]
            s["checked"] = time.strftime("%Y-%m-%d")
            p["updatedAt"] = M.now_ms()
            used.add(_norm_pn(s["partNumber"]))
            out["updated"].append({"part": p["name"], "partNumber": s["partNumber"], "price": s["price"]})
    out["unmatched"] = len(set(prices) - used)
    return out


# ------------------------------------------------------------------ which vendors have an API here
API_VENDORS = {"McMaster-Carr": None, "Digi-Key": DigiKey, "Mouser": Mouser}


def configured(vendor: str) -> bool:
    from . import catalog as CAT
    if vendor == "McMaster-Carr":
        return CAT.configured()
    if vendor == "Digi-Key":
        return bool(setting("digikey/client_id", "") and setting("digikey/client_secret", ""))
    if vendor == "Mouser":
        return bool(setting("mouser/key", ""))
    return False


def provider(vendor: str):
    """A provider for the vendor when its API is set up, else None (use the website / a price file)."""
    from . import catalog as CAT
    if not configured(vendor):
        return None
    if vendor == "McMaster-Carr":
        return CAT.McMaster()
    return API_VENDORS[vendor]()
