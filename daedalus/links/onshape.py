"""Onshape: pull Part Studios / Assemblies into Daedalus as STEP, push Daedalus parts into an Onshape document.

REST API (cad.onshape.com/glassworks/explorer), API keys from the Onshape Developer Portal (dev-portal.onshape.com ▸
API keys) sent as HTTP Basic (access key : secret key). Enterprise accounts use their own address
(https://<company>.onshape.com).

  documents(q)                      search your documents
  elements(did, wid)                Part Studios and Assemblies in a document
  pull(did, wid, eid, kind, out)    translate to STEP, wait, download → path
  push(path, did=None, name=None)   upload a STEP into a document (a new one when did is None) and translate it
"""
from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import quote, urlencode

from . import LinkError, basic, http, multipart, setting

API = "/api/v6"
URL_RE = r"/documents/([0-9a-f]{24})/(w|v|m)/([0-9a-f]{24})(?:/e/([0-9a-f]{24}))?"


class OnshapeError(LinkError):
    pass


def parse_url(url: str) -> dict:
    """An Onshape browser address → {did, wvm, wid, eid}."""
    import re
    m = re.search(URL_RE, url or "")
    if not m:
        raise OnshapeError("That isn't an Onshape document address (…/documents/<id>/w/<id>/e/<id>)")
    return {"did": m.group(1), "wvm": m.group(2), "wid": m.group(3), "eid": m.group(4) or ""}


class Onshape:
    def __init__(self, access: str | None = None, secret: str | None = None, base: str | None = None, http_fn=None):
        self.access = access if access is not None else str(setting("onshape/access_key", "") or "")
        self.secret = secret if secret is not None else str(setting("onshape/secret_key", "") or "")
        self.base = (base or str(setting("onshape/base", "") or "") or "https://cad.onshape.com").rstrip("/")
        self._http = http_fn or http
        if not self.access or not self.secret:
            raise OnshapeError("Add your Onshape API keys in Settings ▸ Onshape (dev-portal.onshape.com ▸ API keys)")

    def _h(self, extra=None):
        h = {"Authorization": basic(self.access, self.secret), "Accept": "application/json;charset=UTF-8; qs=0.09"}
        h.update(extra or {})
        return h

    def call(self, method, path, body=None, query=None, raw=False, content_type=None, timeout=60):
        url = self.base + (path if path.startswith("/api") else API + path)
        if query:
            url += "?" + urlencode({k: v for k, v in query.items() if v is not None})
        try:
            return self._http(method, url, body, self._h(), timeout=timeout, raw=raw, content_type=content_type)
        except LinkError as e:
            msg = str(e)
            if msg.startswith("401") or msg.startswith("403"):
                raise OnshapeError("Onshape refused the API keys — check them in Settings ▸ Onshape (and that the "
                                   "key has read / write access)") from e
            raise OnshapeError(f"Onshape: {msg}") from e

    # -- browsing
    def me(self) -> dict:
        return self.call("GET", "/users/sessioninfo")

    def documents(self, q: str = "", limit: int = 30) -> list[dict]:
        r = self.call("GET", "/documents", query={"q": q or None, "filter": 0, "limit": limit,
                                                  "sortColumn": "modifiedAt", "sortOrder": "desc"})
        out = []
        for d in (r or {}).get("items", []):
            ws = d.get("defaultWorkspace") or {}
            out.append({"did": d.get("id"), "name": d.get("name"), "wid": ws.get("id"),
                        "modified": d.get("modifiedAt", ""), "owner": (d.get("owner") or {}).get("name", "")})
        return out

    def elements(self, did: str, wid: str, wvm: str = "w") -> list[dict]:
        r = self.call("GET", f"/documents/d/{did}/{wvm}/{wid}/elements")
        return [{"eid": e.get("id"), "name": e.get("name"), "kind": e.get("elementType")}
                for e in (r or []) if e.get("elementType") in ("PARTSTUDIO", "ASSEMBLY")]

    # -- translations
    def _wait(self, tid: str, timeout: float = 300.0, poll: float = 1.5) -> dict:
        t0 = time.time()
        while True:
            st = self.call("GET", f"/translations/{tid}")
            state = (st or {}).get("requestState")
            if state == "DONE":
                return st
            if state == "FAILED":
                raise OnshapeError(f"Onshape couldn't translate it: {st.get('failureReason') or 'failed'}")
            if time.time() - t0 > timeout:
                raise OnshapeError("Onshape is still translating — try again in a minute")
            time.sleep(poll)

    def pull(self, did: str, wid: str, eid: str, kind: str = "PARTSTUDIO", out_dir: str | Path = ".",
             name: str = "", wvm: str = "w", poll: float = 1.5) -> Path:
        """Translate an element to STEP and download it → path of the .step file."""
        seg = "assemblies" if kind.upper() == "ASSEMBLY" else "partstudios"
        r = self.call("POST", f"/{seg}/d/{did}/{wvm}/{wid}/e/{eid}/translations",
                      {"formatName": "STEP", "storeInDocument": False, "stepVersionString": "AP242",
                       "includeExportIds": False, "flattenAssemblies": False})
        st = self._wait(r["id"], poll=poll)
        ids = st.get("resultExternalDataIds") or []
        if not ids:
            raise OnshapeError("Onshape finished but returned no file")
        data = self.call("GET", f"/documents/d/{did}/externaldata/{ids[0]}", raw=True, timeout=300)
        out = Path(out_dir) / f"{_safe(name or eid)}.step"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return out

    def new_document(self, name: str) -> dict:
        r = self.call("POST", "/documents", {"name": name, "isPublic": False})
        return {"did": r["id"], "wid": (r.get("defaultWorkspace") or {}).get("id"), "name": r.get("name", name)}

    def push(self, path: str | Path, did: str | None = None, wid: str | None = None, name: str | None = None,
             poll: float = 1.5) -> dict:
        """Upload a STEP (or other CAD file) into a document workspace and translate it into a Part Studio."""
        path = Path(path)
        if did is None:
            d = self.new_document(name or path.stem)
            did, wid = d["did"], d["wid"]
        if not wid:
            raise OnshapeError("Which workspace? (the document's default workspace id)")
        body, ctype = multipart({"translate": "true", "storeInDocument": "true", "flattenAssemblies": "false",
                                 "yAxisIsUp": "false", "allowFaultyParts": "true", "formatName": "STEP"},
                                {"file": path})
        r = self.call("POST", f"/translations/d/{did}/w/{wid}", body, content_type=ctype, timeout=300)
        st = self._wait(r["id"], poll=poll)
        eids = st.get("resultElementIds") or []
        return {"did": did, "wid": wid, "eid": eids[0] if eids else "",
                "url": f"{self.base}/documents/{did}/w/{wid}" + (f"/e/{eids[0]}" if eids else "")}


def _safe(n):
    import re
    return re.sub(r'[<>:"/\\|?*]+', "-", str(n)).strip() or "onshape"


def browser_url(base: str, did: str, wid: str, eid: str = "") -> str:
    return f"{base.rstrip('/')}/documents/{quote(did)}/w/{quote(wid)}" + (f"/e/{quote(eid)}" if eid else "")
