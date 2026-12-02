"""Links to other programs and machines: Onshape, KeyCreator, Mastercam, PDM vaults, CNC controllers, 3D printers
and label printers. Shared plumbing: settings and small HTTP helpers (no extra packages)."""
from __future__ import annotations

import base64
import json
import mimetypes
import uuid
from pathlib import Path
from urllib import error as UE
from urllib import parse as UP
from urllib import request as UR


class LinkError(RuntimeError):
    pass


def setting(key, default=""):
    from ..plugins import setting as s
    return s(key, default)


def set_setting(key, value):
    from ..plugins import set_setting as s
    s(key, value)


def json_setting(key, default):
    try:
        v = json.loads(setting(key, "") or "null")
    except (TypeError, ValueError):
        v = None
    return default if v is None else v


def set_json_setting(key, value):
    set_setting(key, json.dumps(value))


def multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    """fields: {name: str}; files: {name: path | (filename, bytes, mime)} → (body, content type)."""
    b = uuid.uuid4().hex
    out = bytearray()
    for k, v in fields.items():
        out += f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    for k, f in files.items():
        if isinstance(f, (str, Path)):
            name, data = Path(f).name, Path(f).read_bytes()
            mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        else:
            name, data, mime = f
        out += (f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{name}\"\r\n"
                f"Content-Type: {mime}\r\n\r\n").encode() + data + b"\r\n"
    out += f"--{b}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={b}"


def basic(user: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


def http(method: str, url: str, body=None, headers: dict | None = None, timeout: float = 30.0, raw: bool = False,
         content_type: str | None = None, opener=None):
    """→ parsed JSON (or bytes when raw / not JSON). dict / list bodies are sent as JSON."""
    h = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            data = body.encode()
        else:
            data = body
        if content_type:
            h["Content-Type"] = content_type
    req = UR.Request(url, data=data, method=method, headers=h)
    try:
        with (opener.open if opener else UR.urlopen)(req, timeout=timeout) as r:
            out = r.read()
            ctype = r.headers.get("Content-Type", "")
    except UE.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise LinkError(f"{e.code} {e.reason}: {detail}".strip()) from e
    except UE.URLError as e:
        raise LinkError(f"Couldn't reach {UP.urlsplit(url).netloc}: {e.reason}") from e
    except OSError as e:
        raise LinkError(f"Couldn't reach {UP.urlsplit(url).netloc}: {e}") from e
    if raw:
        return out
    if "json" in ctype or out[:1] in (b"{", b"["):
        try:
            return json.loads(out or b"null")
        except ValueError:
            return out
    return out


def data_dir(name: str) -> Path:
    import os
    d = Path(os.path.expanduser("~")) / "Documents" / "Daedalus" / name
    d.mkdir(parents=True, exist_ok=True)
    return d
