"""Shipment tracking on DIMS part orders: tracking numbers (carrier recognised from the number), a link to the
carrier's tracking page, and — where the carrier's API keys are set (Settings ▸ Shipping) — status and expected
delivery fetched into the order, shown when you receive it.

  UPS          Tracking API (developer.ups.com ▸ app with the Tracking product: client ID + secret)
  FedEx        Track API (developer.fedex.com ▸ project with Track API: API key + secret key)
  Canada Post  Tracking (canadapost.ca/developers ▸ join the Developer Program: API username + password)
  Purolator    tracking page link (its API is SOAP-only and account-bound)
  DHL Express  tracking page link
Qt-free.
"""
from __future__ import annotations

import re
import time
import urllib.parse
import xml.etree.ElementTree as ET

from .catalog import setting

CARRIERS = {"ups": "UPS", "fedex": "FedEx", "canadapost": "Canada Post", "purolator": "Purolator", "dhl": "DHL Express",
            "other": "Other"}
URLS = {"ups": "https://www.ups.com/track?loc=en_CA&tracknum={n}",
        "fedex": "https://www.fedex.com/fedextrack/?trknbr={n}",
        "canadapost": "https://www.canadapost-postescanada.ca/track-reperage/en#/search?searchFor={n}",
        "purolator": "https://www.purolator.com/en/shipping/tracker?pins={n}",
        "dhl": "https://www.dhl.com/ca-en/home/tracking/tracking-express.html?submit=1&tracking-id={n}",
        "other": "https://www.google.com/search?q={n}+tracking"}


class ShippingError(RuntimeError):
    pass


def clean(n: str) -> str:
    return re.sub(r"[\s\-]", "", str(n or "")).upper()


def detect(number: str) -> list[str]:
    """Carriers this number could belong to, most likely first."""
    n = clean(number)
    if re.fullmatch(r"1Z[0-9A-Z]{16}", n) or re.fullmatch(r"(T\d{10}|\d{9}|\d{26})", n):
        return ["ups"]
    if re.fullmatch(r"[A-Z]{2}\d{9}CA", n):                       # S10 international, Canada
        return ["canadapost"]
    if re.fullmatch(r"\d{16}", n):
        return ["canadapost", "fedex"]
    if re.fullmatch(r"[A-Z]{3}\d{9}", n):
        return ["purolator"]
    if re.fullmatch(r"\d{12}", n):
        return ["fedex", "purolator"]
    if re.fullmatch(r"\d{15}|\d{20}|\d{22}|96\d{20}|\d{34}", n):
        return ["fedex"]
    if re.fullmatch(r"\d{10}", n):
        return ["dhl"]
    return ["other"]


def track_url(carrier: str, number: str) -> str:
    return URLS.get(carrier, URLS["other"]).format(n=urllib.parse.quote(clean(number)))


# ------------------------------------------------------------------ on orders
def add_tracking(order: dict, number: str, carrier: str | None = None) -> dict:
    n = clean(number)
    if not n:
        raise ShippingError("Enter a tracking number")
    lst = order.setdefault("tracking", [])
    t = next((x for x in lst if x["number"] == n), None)
    if t is None:
        t = {"number": n, "carrier": carrier or detect(n)[0], "status": "", "eta": "", "checked": ""}
        lst.append(t)
    elif carrier:
        t["carrier"] = carrier
    return t


def add_tracking_to_po(inv, po_number: str, number: str, carrier: str | None = None) -> int:
    """Every open order on that PO gets the tracking number."""
    n = 0
    for o in inv.partOrders:
        if po_number and o.get("poNumber") == po_number and o.get("status") == "Ordered":
            add_tracking(o, number, carrier)
            n += 1
    return n


def remove_tracking(order: dict, number: str):
    order["tracking"] = [t for t in order.get("tracking") or [] if t["number"] != clean(number)]


def summary(order: dict) -> str:
    parts = []
    for t in order.get("tracking") or []:
        s = f"{CARRIERS.get(t['carrier'], t['carrier'])} {t['number']}"
        if t.get("status"):
            s += f" — {t['status']}"
        if t.get("eta"):
            s += f" (expected {t['eta']})"
        parts.append(s)
    return "\n".join(parts)


# ------------------------------------------------------------------ carrier APIs
def _http(method, url, body=None, headers=None, form=None, raw=False):
    from ..links import LinkError, http
    data, ctype = body, None
    if form is not None:
        data, ctype = urllib.parse.urlencode(form), "application/x-www-form-urlencoded"
    try:
        return http(method, url, data, headers or {}, timeout=30, raw=raw, content_type=ctype)
    except LinkError as e:
        raise ShippingError(str(e)) from None


_tokens: dict = {}


def _token(key, fn):
    tok, exp = _tokens.get(key, ("", 0))
    if tok and time.time() < exp:
        return tok
    tok, life = fn()
    _tokens[key] = (tok, time.time() + life - 60)
    return tok


def configured(carrier: str) -> bool:
    keys = {"ups": ("ups/client_id", "ups/client_secret"), "fedex": ("fedex/key", "fedex/secret"),
            "canadapost": ("canadapost/user", "canadapost/password")}.get(carrier)
    return bool(keys) and all(setting(k, "") for k in keys)


def ups_status(n: str, http_fn=_http) -> dict:
    from ..links import basic
    cid, sec = setting("ups/client_id", ""), setting("ups/client_secret", "")

    def login():
        r = http_fn("POST", "https://onlinetools.ups.com/security/v1/oauth/token",
                    headers={"Authorization": basic(cid, sec)}, form={"grant_type": "client_credentials"})
        return r["access_token"], int(r.get("expires_in") or 3600)
    tok = _token("ups", login)
    r = http_fn("GET", f"https://onlinetools.ups.com/api/track/v1/details/{urllib.parse.quote(n)}?locale=en_US",
                headers={"Authorization": f"Bearer {tok}", "transId": f"dims{int(time.time())}",
                         "transactionSrc": "DIMS"})
    try:
        pkg = r["trackResponse"]["shipment"][0]["package"][0]
    except (KeyError, IndexError, TypeError):
        raise ShippingError(f"UPS has nothing for {n}") from None
    status = (pkg.get("currentStatus") or {}).get("description", "")
    eta = ""
    for d in pkg.get("deliveryDate") or []:
        if d.get("date"):
            eta = f"{d['date'][:4]}-{d['date'][4:6]}-{d['date'][6:8]}"
            if d.get("type") == "DEL":
                status = status or "Delivered"
    return {"status": status.strip().title() if status.isupper() else status.strip(), "eta": eta}


def fedex_status(n: str, http_fn=_http) -> dict:
    key, sec = setting("fedex/key", ""), setting("fedex/secret", "")

    def login():
        r = http_fn("POST", "https://apis.fedex.com/oauth/token",
                    form={"grant_type": "client_credentials", "client_id": key, "client_secret": sec})
        return r["access_token"], int(r.get("expires_in") or 3600)
    tok = _token("fedex", login)
    r = http_fn("POST", "https://apis.fedex.com/track/v1/trackingnumbers",
                {"includeDetailedScans": False, "trackingInfo": [{"trackingNumberInfo": {"trackingNumber": n}}]},
                headers={"Authorization": f"Bearer {tok}", "X-locale": "en_CA"})
    try:
        tr = r["output"]["completeTrackResults"][0]["trackResults"][0]
    except (KeyError, IndexError, TypeError):
        raise ShippingError(f"FedEx has nothing for {n}") from None
    if tr.get("error"):
        raise ShippingError(f"FedEx: {tr['error'].get('message', 'not found')}")
    eta = ""
    for d in tr.get("dateAndTimes") or []:
        if d.get("type") in ("ACTUAL_DELIVERY", "ESTIMATED_DELIVERY") and d.get("dateTime"):
            eta = d["dateTime"][:10]
            if d["type"] == "ACTUAL_DELIVERY":
                break
    return {"status": (tr.get("latestStatusDetail") or {}).get("description", ""), "eta": eta}


def canadapost_status(n: str, http_fn=_http) -> dict:
    from ..links import basic
    r = http_fn("GET", f"https://soa-gw.canadapost.ca/vis/track/pin/{urllib.parse.quote(n)}/summary",
                headers={"Authorization": basic(setting("canadapost/user", ""), setting("canadapost/password", "")),
                         "Accept": "application/vnd.cpc.track-v2+xml", "Accept-language": "en-CA"}, raw=True)
    try:
        root = ET.fromstring(r)
    except ET.ParseError:
        raise ShippingError("Canada Post answered oddly") from None

    def find(tag):
        for el in root.iter():
            if el.tag.split("}")[-1] == tag and (el.text or "").strip():
                return el.text.strip()
        return ""
    if find("code") and not find("pin"):
        raise ShippingError(f"Canada Post: {find('description') or 'not found'}")
    actual = find("actual-delivery-date")
    return {"status": find("event-description") or ("Delivered" if actual else ""),
            "eta": actual or find("expected-delivery-date")}


STATUS = {"ups": ups_status, "fedex": fedex_status, "canadapost": canadapost_status}


def refresh(t: dict, http_fn=_http) -> dict:
    """Fetch one tracking entry's status (in place)."""
    fn = STATUS.get(t.get("carrier"))
    if fn is None:
        raise ShippingError(f"No tracking API for {CARRIERS.get(t.get('carrier'), t.get('carrier'))} — open the "
                            "carrier's page")
    if not configured(t["carrier"]):
        raise ShippingError(f"Add your {CARRIERS[t['carrier']]} API keys in Settings ▸ Shipping")
    r = fn(t["number"], http_fn=http_fn)
    t.update({"status": r.get("status", ""), "eta": r.get("eta", ""), "checked": time.strftime("%Y-%m-%d %H:%M")})
    return t


def refresh_open(inv, http_fn=_http) -> dict:
    """Every open order's tracking numbers with an API → {updated, failed}."""
    out = {"updated": 0, "failed": {}}
    for o in inv.partOrders:
        if o.get("status") != "Ordered":
            continue
        for t in o.get("tracking") or []:
            if t.get("carrier") in STATUS and configured(t["carrier"]):
                try:
                    refresh(t, http_fn)
                    out["updated"] += 1
                except ShippingError as e:
                    out["failed"][t["number"]] = str(e)
    return out
