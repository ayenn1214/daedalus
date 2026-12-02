"""DIMS Mobile served from the PC: a local CA, an iPhone-acceptable server certificate, the app over https, the start
page and the certificate over http."""
import ssl
import urllib.request

import pytest

from daedalus.inventory import mobile_server as MS


@pytest.fixture
def srv(tmp_path):
    s = MS.MobileServer(0, 0, certs=tmp_path).start()
    yield s, tmp_path
    s.stop()


def test_serves_app_and_certificate(srv):
    s, d = srv
    from cryptography import x509
    from cryptography.x509.oid import ExtendedKeyUsageOID
    ctx = ssl.create_default_context(cafile=str(d / "ca.pem"))
    ctx.check_hostname = False                       # the test reaches it as 127.0.0.1 (in the certificate anyway)
    body = urllib.request.urlopen(f"https://127.0.0.1:{s.https_port}/", context=ctx).read()
    assert b"<html" in body.lower() and b"DIMS" in body
    man = urllib.request.urlopen(f"https://127.0.0.1:{s.https_port}/manifest.webmanifest", context=ctx)
    assert "manifest" in man.headers["Content-Type"]
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(f"https://127.0.0.1:{s.https_port}/../../daedalus/__init__.py", context=ctx)
    start = urllib.request.urlopen(f"http://127.0.0.1:{s.http_port}/").read().decode()
    assert "Certificate Trust Settings" in start and f":{s.https_port}/" in start
    der = urllib.request.urlopen(f"http://127.0.0.1:{s.http_port}/daedalus-ca.cer").read()
    ca = x509.load_der_x509_certificate(der)
    assert ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    leaf = x509.load_pem_x509_certificate((d / "server.pem").read_bytes())
    days = (leaf.not_valid_after_utc - leaf.not_valid_before_utc).days
    assert days <= 825 and ExtendedKeyUsageOID.SERVER_AUTH in leaf.extensions.get_extension_for_class(
        x509.ExtendedKeyUsage).value
    ips = [str(i) for i in leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
           .get_values_for_type(x509.IPAddress)]
    assert "127.0.0.1" in ips and s.addresses[0] in ips


def test_certificate_kept_until_addresses_change(tmp_path):
    a = MS.server_cert(["10.0.0.5"], tmp_path)[0].read_bytes()
    assert MS.server_cert(["10.0.0.5"], tmp_path)[0].read_bytes() == a
    assert MS.server_cert(["10.0.0.6"], tmp_path)[0].read_bytes() != a
    ca1 = (tmp_path / "ca.pem").read_bytes()
    MS.server_cert(["10.0.0.7"], tmp_path)
    assert (tmp_path / "ca.pem").read_bytes() == ca1          # the phone's trust stays valid
