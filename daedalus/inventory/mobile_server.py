"""DIMS Mobile from this PC: the phone app (docs/shop) served on your Wi-Fi, no website needed.

Phones only open the camera scanner on https pages, so Daedalus makes its own small certificate authority
(~/.daedalus/mobile/) and a certificate for this PC's network addresses, then serves:

  https://<this PC>:8771/          the app (Safari ▸ Share ▸ Add to Home Screen)
  http://<this PC>:8770/           a start page: install the certificate once, then open the app
  http://<this PC>:8770/daedalus-ca.cer   the certificate (iPhone: Settings ▸ General ▸ VPN & Device Management ▸
                                   install, then General ▸ About ▸ Certificate Trust Settings ▸ turn it on)

The app talks to the team server directly (the same account, roles and data as DIMS in Daedalus); this PC only
hands out the page. Only devices on the same network reach it. Qt-free.
"""
from __future__ import annotations

import datetime as dt
import html
import ipaddress
import os
import socket
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HTTP_PORT, HTTPS_PORT = 8770, 8771
CA_NAME = "Daedalus Local CA"
TYPES = {".html": "text/html; charset=utf-8", ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml",
         ".png": "image/png", ".js": "text/javascript", ".css": "text/css", ".json": "application/json"}


class MobileError(RuntimeError):
    pass


def app_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "docs" / "shop"


def cert_dir() -> Path:
    d = Path(os.environ.get("DAEDALUS_HOME") or Path.home() / ".daedalus") / "mobile"
    d.mkdir(parents=True, exist_ok=True)
    return d


def lan_addresses() -> list[str]:
    """This PC's IPv4 addresses on the local network (the one with the default route first)."""
    out = []
    try:                                                    # the address used to reach the internet / router
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))                         # TEST-NET: nothing is sent
        out.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in out:
                out.append(ip)
    except OSError:
        pass
    good = [ip for ip in out if not ip.startswith(("127.", "169.254."))]
    return good or ["127.0.0.1"]


# ------------------------------------------------------------------ certificates
def _key():
    from cryptography.hazmat.primitives.asymmetric import ec
    return ec.generate_private_key(ec.SECP256R1())


def _pem_key(k) -> bytes:
    from cryptography.hazmat.primitives import serialization
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                           serialization.NoEncryption())


def _load_key(p: Path):
    from cryptography.hazmat.primitives import serialization
    return serialization.load_pem_private_key(p.read_bytes(), None)


def ensure_ca(d: Path | None = None):
    """The local certificate authority (made once, ten years)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.x509.oid import NameOID
    d = d or cert_dir()
    kp, cp = d / "ca.key", d / "ca.pem"
    if kp.exists() and cp.exists():
        return _load_key(kp), x509.load_pem_x509_certificate(cp.read_bytes())
    key = _key()
    host = socket.gethostname()
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{CA_NAME} ({host})"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Daedalus")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                         content_commitment=False, key_encipherment=False, data_encipherment=False,
                                         key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    from cryptography.hazmat.primitives import serialization
    kp.write_bytes(_pem_key(key))
    cp.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    try:
        os.chmod(kp, 0o600)
    except OSError:
        pass
    return key, cert


def server_cert(addresses: list[str], d: Path | None = None) -> tuple[Path, Path]:
    """A certificate for this PC's addresses, signed by the local CA; remade when the addresses change.
    825 days at most and serverAuth — what iPhones accept."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    d = d or cert_dir()
    ca_key, ca = ensure_ca(d)
    kp, cp = d / "server.key", d / "server.pem"
    host = socket.gethostname()
    want = sorted(set(addresses) | {"127.0.0.1"})
    if kp.exists() and cp.exists():
        try:
            c = x509.load_pem_x509_certificate(cp.read_bytes())
            san = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            have = sorted(str(i) for i in san.get_values_for_type(x509.IPAddress))
            if have == want and c.not_valid_after_utc > dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=30) \
                    and c.issuer == ca.subject:
                return cp, kp
        except Exception:  # noqa: BLE001
            pass
    key = _key()
    now = dt.datetime.now(dt.timezone.utc)
    names = [x509.DNSName(host), x509.DNSName(f"{host}.local"), x509.DNSName("localhost")]
    names += [x509.IPAddress(ipaddress.ip_address(a)) for a in want]
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"DIMS Mobile on {host}")]))
            .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=800))
            .add_extension(x509.SubjectAlternativeName(names), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    kp.write_bytes(_pem_key(key))
    cp.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + ca.public_bytes(serialization.Encoding.PEM))
    try:
        os.chmod(kp, 0o600)
    except OSError:
        pass
    return cp, kp


def ca_der(d: Path | None = None) -> bytes:
    from cryptography.hazmat.primitives import serialization
    _k, ca = ensure_ca(d)
    return ca.public_bytes(serialization.Encoding.DER)


# ------------------------------------------------------------------ the servers
def _start_page(app_url: str, ca_url: str) -> str:
    e = html.escape
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>DIMS Mobile</title>
<style>body{{font-family:-apple-system,system-ui,Arial,sans-serif;margin:0;padding:24px;background:#f4f6f8;color:#1b2430}}
h1{{font-size:24px;margin:0 0 4px}}p{{line-height:1.45}}.card{{background:#fff;border-radius:14px;padding:18px;margin:14px 0;
box-shadow:0 1px 3px #0001}}a.btn{{display:block;text-align:center;background:#0f6e5c;color:#fff;padding:14px;border-radius:10px;
text-decoration:none;font-weight:600;margin-top:10px}}a.alt{{background:#e7ecef;color:#1b2430}}ol{{padding-left:20px;line-height:1.6}}
small{{color:#5b6672}}</style></head><body>
<h1>DIMS Mobile</h1><small>served by Daedalus on this network</small>
<div class="card"><b>1 · Once per phone: trust this PC</b>
<ol><li>Tap <b>Get the certificate</b> and allow the download.</li>
<li>iPhone: Settings ▸ General ▸ <b>VPN &amp; Device Management</b> ▸ the Daedalus profile ▸ Install.</li>
<li>Settings ▸ General ▸ About ▸ <b>Certificate Trust Settings</b> ▸ turn on <i>{e(CA_NAME)}</i>.</li></ol>
<small>Android: Settings ▸ Security ▸ Encryption &amp; credentials ▸ Install a certificate ▸ CA certificate.</small>
<a class="btn alt" href="{e(ca_url)}">Get the certificate</a></div>
<div class="card"><b>2 · Open the app</b><p>Then Share ▸ <b>Add to Home Screen</b> and sign in with your DIMS account.</p>
<a class="btn" href="{e(app_url)}">Open DIMS Mobile</a></div></body></html>"""


class MobileServer:
    def __init__(self, http_port: int = HTTP_PORT, https_port: int = HTTPS_PORT, root: Path | None = None,
                 bind: str = "0.0.0.0", certs: Path | None = None):
        self.root = Path(root or app_dir())
        if not (self.root / "index.html").exists():
            raise MobileError(f"DIMS Mobile's page isn't in this install ({self.root})")
        self.http_port, self.https_port, self.bind = http_port, https_port, bind
        self.certs = certs
        self.addresses = lan_addresses()
        self._servers = []
        self.hits = 0

    @property
    def host(self) -> str:
        return self.addresses[0]

    def app_url(self, host: str | None = None) -> str:
        return f"https://{host or self.host}:{self.https_port}/"

    def start_url(self, host: str | None = None) -> str:
        return f"http://{host or self.host}:{self.http_port}/"

    def _handler(self, secure: bool):
        srv = self

        class H(BaseHTTPRequestHandler):
            server_version = "DaedalusMobile"

            def log_message(self, *a):
                pass

            def _send(self, code, body: bytes, ctype: str, extra: dict | None = None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-cache")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def do_HEAD(self):
                self.do_GET()

            def do_GET(self):
                srv.hits += 1
                path = self.path.split("?", 1)[0].split("#", 1)[0]
                host = (self.headers.get("Host") or srv.host).rsplit(":", 1)[0]
                if not secure:
                    if path in ("/daedalus-ca.cer", "/ca.cer"):
                        return self._send(200, ca_der(srv.certs), "application/x-x509-ca-cert",
                                          {"Content-Disposition": 'attachment; filename="daedalus-ca.cer"'})
                    if path in ("/", "/index.html"):
                        return self._send(200, _start_page(srv.app_url(host), f"http://{host}:{srv.http_port}"
                                                           "/daedalus-ca.cer").encode(), TYPES[".html"])
                    return self._send(302, b"", "text/plain", {"Location": srv.app_url(host) + path.lstrip("/")})
                if path in ("", "/"):
                    path = "/index.html"
                name = path.lstrip("/")
                f = (srv.root / name).resolve()
                if srv.root.resolve() not in f.parents or not f.is_file():
                    return self._send(404, b"Not found", "text/plain")
                self._send(200, f.read_bytes(), TYPES.get(f.suffix.lower(), "application/octet-stream"))

        return H

    def start(self):
        if self._servers:
            return self
        cp, kp = server_cert(self.addresses, self.certs)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(str(cp), str(kp))
        try:
            https = ThreadingHTTPServer((self.bind, self.https_port), self._handler(True))
            http = ThreadingHTTPServer((self.bind, self.http_port), self._handler(False))
        except OSError as e:
            for s in self._servers:
                s.server_close()
            raise MobileError(f"Port {self.http_port} / {self.https_port} is in use ({e}) — is DIMS Mobile already "
                              "being served?") from e
        https.socket = ctx.wrap_socket(https.socket, server_side=True)
        self.https_port, self.http_port = https.server_address[1], http.server_address[1]
        for s in (https, http):
            s.daemon_threads = True
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self._servers.append(s)
        return self

    def stop(self):
        for s in self._servers:
            try:
                s.shutdown()
                s.server_close()
            except Exception:  # noqa: BLE001
                pass
        self._servers = []

    @property
    def running(self) -> bool:
        return bool(self._servers)


_SERVER: MobileServer | None = None


def get() -> MobileServer | None:
    return _SERVER


def start(**kw) -> MobileServer:
    global _SERVER
    if _SERVER is None or not _SERVER.running:
        _SERVER = MobileServer(**kw).start()
    return _SERVER


def stop():
    global _SERVER
    if _SERVER is not None:
        _SERVER.stop()
    _SERVER = None
