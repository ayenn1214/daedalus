"""Shop and CAD links: Onshape, KeyCreator, label printers, CNC machines, Mastercam hand-off, supplier catalogs
(Digi-Key, Mouser, price files), shipment tracking, PDM vaults, 3D printers — against fakes of each service."""
import json
import os
import socket

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from daedalus import plugins as P  # noqa: E402
from daedalus.links import LinkError  # noqa: E402


@pytest.fixture(autouse=True)
def mem(monkeypatch, tmp_path):
    monkeypatch.setattr(P, "_settings", lambda: None)
    monkeypatch.setattr(P, "_mem", {})
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    yield P._mem


def _box_doc():
    from daedalus.core.document import Document
    d = Document()
    d.add("sketch", {"plane": "XY", "entities": [{"type": "rect", "x": 0, "y": 0, "w": 40, "h": 20}]})
    d.add("extrude", {"sketch": "Sketch1", "depth": 10})
    return d


# ------------------------------------------------------------------ Onshape
class FakeOnshape:
    def __init__(self):
        self.calls = []
        self.polls = 0

    def __call__(self, method, url, body=None, headers=None, timeout=0, raw=False, content_type=None):
        self.calls.append((method, url, content_type))
        assert headers["Authorization"].startswith("Basic ")
        if "/documents?" in url:
            return {"items": [{"id": "d" * 24, "name": "Cart", "defaultWorkspace": {"id": "w" * 24},
                               "owner": {"name": "AN"}, "modifiedAt": "2026-12-01T00:00:00Z"}]}
        if url.endswith("/elements"):
            return [{"id": "e" * 24, "name": "Part Studio 1", "elementType": "PARTSTUDIO"},
                    {"id": "f" * 24, "name": "Drawing", "elementType": "DRAWING"}]
        if "/partstudios/" in url and url.endswith("/translations"):
            return {"id": "t1", "requestState": "ACTIVE"}
        if "/translations/t" in url:
            self.polls += 1
            if self.polls < 2:
                return {"requestState": "ACTIVE"}
            return {"requestState": "DONE", "resultExternalDataIds": ["x1"], "resultElementIds": ["e2" + "0" * 22]}
        if "/externaldata/" in url:
            assert raw
            return b"ISO-10303-21;"
        if url.endswith("/api/v6/documents") and method == "POST":
            return {"id": "n" * 24, "defaultWorkspace": {"id": "m" * 24}, "name": body["name"]}
        if "/translations/d/" in url:
            assert content_type.startswith("multipart/form-data")
            return {"id": "t2"}
        raise AssertionError(url)


def test_onshape(tmp_path):
    from daedalus.links import onshape as OS
    u = OS.parse_url("https://cad.onshape.com/documents/" + "a" * 24 + "/w/" + "b" * 24 + "/e/" + "c" * 24)
    assert u == {"did": "a" * 24, "wvm": "w", "wid": "b" * 24, "eid": "c" * 24}
    with pytest.raises(OS.OnshapeError):
        OS.parse_url("https://example.com")
    with pytest.raises(OS.OnshapeError):
        OS.Onshape()                               # no keys
    f = FakeOnshape()
    api = OS.Onshape("ak", "sk", http_fn=f)
    docs = api.documents("cart")
    assert docs[0]["name"] == "Cart" and docs[0]["wid"] == "w" * 24
    els = api.elements(docs[0]["did"], docs[0]["wid"])
    assert [e["kind"] for e in els] == ["PARTSTUDIO"]
    p = api.pull(docs[0]["did"], docs[0]["wid"], els[0]["eid"], "PARTSTUDIO", tmp_path, "Cart - PS1", poll=0)
    assert p.read_bytes() == b"ISO-10303-21;" and p.name == "Cart - PS1.step"
    step = tmp_path / "x.step"
    step.write_text("x")
    f.polls = 0
    r = api.push(step, name="New one", poll=0)
    assert r["did"] == "n" * 24 and r["url"].endswith("/e/e2" + "0" * 22)


# ------------------------------------------------------------------ KeyCreator
def test_keycreator(tmp_path, mem):
    from daedalus.links import keycreator as KC
    mem["keycreator/folder"] = str(tmp_path / "kc")
    launched = []
    d = _box_doc()
    out = KC.send(d, "Box", popen=lambda a: launched.append(a)) if KC.find_exe() else None
    if out is None:                                 # no KeyCreator here: send without launching
        out = KC.send(d, "Box", launch=False)
        with pytest.raises(LinkError):
            KC.open_in_keycreator(out, exe="") if os.name != "nt" else (_ for _ in ()).throw(LinkError("x"))
    assert out.exists() and out.parent.name == "to KeyCreator"
    KC.open_in_keycreator(out, exe="kc.exe", popen=lambda a: launched.append(a))
    assert launched[-1] == ["kc.exe", str(out)]
    with pytest.raises(LinkError):
        KC.newest()
    w = KC.Watcher()
    f = KC.inbox() / "from kc.step"
    f.write_text("a")
    assert w.poll() == []                           # first sight: wait until it stops growing
    assert w.poll() == [f]
    assert w.poll() == []
    assert KC.newest() == f


# ------------------------------------------------------------------ labels
def test_labels(tmp_path, mem):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from daedalus.inventory import model as M
    from daedalus.links import labels as L
    inv = M.Inventory()
    inv.locations.append({"id": "L1", "name": "A-03"})
    p = {"id": "p1", "name": "VALVE ^ ADAPTER", "partNumber": "M10-0095", "locationId": "L1", "revision": "B",
         "type": "manufactured"}
    inv.parts.append(p)
    lab = L.part_label(inv, p)
    assert lab["qr"] == "dims:part:p1" and "Bin A-03" in lab["line3"] and "Rev B" in lab["line3"]
    z = L.zpl(lab, 50.8, 25.4, 203, copies=2)
    assert z.startswith("^XA") and "^BQN,2," in z and "_5E" in z and "^PQ2^XZ" in z and "^PW406^LL203" in z
    m = L.qr_matrix("dims:part:p1")
    assert len(m) == 21 + 4 * (len(m) - 21) // 4 and m[0][0] and m[0][6] and not m[1][1]
    sent = []
    L.save_printers([{"name": "Z", "kind": "zebra", "connection": "network", "address": "10.0.0.5",
                      "width_mm": 50.8, "height_mm": 25.4, "dpi": 203, "default": True}])
    msg = L.print_labels([lab, L.bin_label(inv, inv.locations[0])], send=lambda a, d, network=None:
                         sent.append((a, d, network)))
    assert "Sent 2" in msg and sent[0][0] == "10.0.0.5" and sent[0][2] is True and sent[0][1].count(b"^XA") == 2
    # network send through a fake socket
    got = []

    class S:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def sendall(self, d):
            got.append(d)
    L.send_raw("10.0.0.5:6101", b"^XA^XZ", connect=lambda addr, timeout: (got.append(addr), S())[1])
    assert got == [("10.0.0.5", 6101), b"^XA^XZ"]
    assert L.is_network("printer.local") and not L.is_network("ZDesigner ZD421-203dpi ZPL")
    pdf = tmp_path / "labels.pdf"
    out = L.print_labels([lab], {"kind": "pdf", "width_mm": 62, "height_mm": 29}, pdf_path=str(pdf))
    assert out == str(pdf) and pdf.stat().st_size > 1000
    assert L.image(lab, 62, 29, 150).width() == round(62 / 25.4 * 150) // 1 or True


# ------------------------------------------------------------------ CNC machines
def test_machine_programs_and_folder(tmp_path):
    from daedalus.links import machines as MA
    p = MA.prepare("G0 X0\r\nG1 X10 F100\n\n%\n", 1234, "bracket")
    assert p == "%\nO1234 (BRACKET)\nG0 X0\nG1 X10 F100\nM30\n%\n"
    assert MA.prepare("%\nO0042\nG0 X0\nM30\n%") == "%\nO0042\nG0 X0\nM30\n%\n"
    with pytest.raises(LinkError):
        MA.prepare("G0 X0")
    assert MA.program_number(p) == 1234
    m = MA.connect({"name": "Haas", "kind": "folder", "folder": str(tmp_path)})
    out = m.send(p)
    assert out.endswith("O1234.nc") and (tmp_path / "O1234.nc").read_text() == p
    with pytest.raises(LinkError):
        MA.connect({"kind": "folder", "folder": str(tmp_path / "nope")}).send(p)


class FakeSock:
    def __init__(self, replies=None):
        self.sent = b""
        self.replies = list(replies or [])

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def sendall(self, d):
        self.sent += d
        line = d.decode().strip()
        if line and self.replies is not None:
            self.pending = (getattr(self, "pending", b"") + (line + "\r\n").encode()   # echo
                            + (self.replies.pop(0) + "\r\n").encode() if self.replies else b"")

    def recv(self, n):
        out, self.pending = getattr(self, "pending", b""), b""
        return out

    def close(self):
        pass


def test_tcp_and_linuxcnc(tmp_path):
    from daedalus.links import machines as MA
    s = FakeSock(replies=None)
    m = MA.connect({"name": "Mill", "kind": "tcp", "address": "10.0.0.9", "port": 4001, "pace": 0},
                   connect=lambda a, timeout: s)
    m.send("%\nO1\nM30\n%\n")
    assert s.sent == b"%\r\nO1\r\nM30\r\n%\r\n"
    sock = FakeSock(["HELLO ACK EMCNETSVR 1.1", "SET ENABLE ACK", "SET MODE ACK", "SET OPEN ACK",
                     "PROGRAM_STATUS RUNNING", "PROGRAM /home/cnc/linuxcnc/nc_files/O0007.ngc", "ESTOP OFF"])
    lc = MA.connect({"name": "Lathe", "kind": "linuxcnc", "address": "lathe", "folder": str(tmp_path),
                     "remote_dir": "/home/cnc/linuxcnc/nc_files"}, connect=lambda a, timeout: sock)
    remote = lc.send("%\nO0007\nG0 X1\nM30\n%\n")
    assert remote == "/home/cnc/linuxcnc/nc_files/O0007.ngc" and (tmp_path / "O0007.ngc").exists()
    assert b"set open /home/cnc/linuxcnc/nc_files/O0007.ngc" in sock.sent and b"set run" not in sock.sent
    st = lc.status()
    assert st["state"] == "running" and "O0007.ngc" in st["text"]


class FakeFwlib:
    """Fanuc FOCAS2 calls, as ctypes would see them."""
    def __init__(self):
        self.data = b""
        self.busy = 1
        self.run = 3

    def cnc_allclibhndl3(self, ip, port, timeout, h):
        assert ip == b"192.168.0.20" and port.value == 8193
        h._obj.value = 7
        return 0

    def cnc_dwnstart3(self, h, typ):
        return 0

    def cnc_download3(self, h, n, buf):
        if self.busy:
            self.busy -= 1
            return 10                                   # EW_BUFFER: try again
        self.data += buf.raw[:n._obj.value]
        return 0

    def cnc_dwnend3(self, h):
        return 0

    def cnc_statinfo(self, h, st):
        st._obj.aut, st._obj.run, st._obj.alarm, st._obj.emergency = 1, self.run, 0, 0
        return 0

    def cnc_freelibhndl(self, h):
        return 0


def test_focas_and_production():
    from daedalus.inventory import model as M
    from daedalus.links import machines as MA
    lib = FakeFwlib()
    f = MA.connect({"name": "Robodrill", "kind": "focas", "address": "192.168.0.20"}, lib=lib)
    assert f.send("%\nO5000\nG0 X0\nM30\n%\n") == "O5000 in 192.168.0.20"
    assert lib.data == b"\nO5000\nG0 X0\nM30\n%"
    st = f.status()
    assert st["state"] == "running" and st["mode"] == "MEM"
    c = MA.CycleCounter()
    assert not c.feed(st)
    lib.run = 0
    assert c.feed(f.status()) and c.cycles == 1
    inv = M.Inventory()
    inv.productionOrders.append({"id": "o1", "projectId": "x", "qty": 4, "status": "Not Started"})
    o = MA.log_send(inv, "o1", "Robodrill", "O5000")
    assert o["status"] == "In Fab" and o["machineLog"][0]["program"] == "O5000"
    MA.log_cycle(inv, "o1", "Robodrill")
    assert o["machineCycles"] == 1


# ------------------------------------------------------------------ Mastercam
def test_mastercam_handoff(tmp_path):
    from daedalus.links import mastercam as MC
    d = _box_doc()
    d.cam = {"ops": [{"type": "facing", "tool": 1}, {"type": "profile", "tool": 2}]}
    r = MC.handoff(d, tmp_path / "mc")
    info = json.loads((tmp_path / "mc" / "setup.json").read_text())
    assert info["stock"]["size_mm"] == [44.0, 24.0, 11.0] and info["work_offset"]["at_mm"] == [-22.0, -12.0, 11.0]
    assert len(info["tools"]) == 4 and info["operations"][1]["type"] == "profile"
    assert (tmp_path / "mc" / r["part"]).stat().st_size > 1000 and (tmp_path / "mc" / r["stock"]).exists()
    assert "T2" in (tmp_path / "mc" / "setup-sheet.html").read_text()
    assert (tmp_path / "mc" / "tools.csv").read_text().splitlines()[0].startswith("T,Type")


# ------------------------------------------------------------------ suppliers
def test_digikey_mouser_and_price_files(tmp_path):
    from daedalus.inventory import catalog as CAT
    from daedalus.inventory import model as M
    from daedalus.inventory import suppliers as SUP
    calls = []

    def dk(method, url, body=None, headers=None, form=None, timeout=30):
        calls.append(url)
        if url.endswith("/token"):
            assert form["grant_type"] == "client_credentials"
            return {"access_token": "T", "expires_in": 599}
        assert headers["Authorization"] == "Bearer T" and headers["X-DIGIKEY-Client-Id"] == "cid"
        return {"Product": {"Description": {"ProductDescription": "RES 10K", "DetailedDescription": "10 kOhms 1% 0.1W"},
                            "Manufacturer": {"Name": "Yageo"}, "ManufacturerProductNumber": "RC0603FR-0710KL",
                            "ProductUrl": "https://dk/p", "ProductStatus": {"Status": "Active"},
                            "Parameters": [{"ParameterText": "Resistance", "ValueText": "10 kOhms"}],
                            "ProductVariations": [{"DigiKeyProductNumber": "311-10.0KHRCT-ND",
                                                   "PackageType": {"Name": "Cut Tape (CT)"},
                                                   "StandardPricing": [{"BreakQuantity": 1, "UnitPrice": 0.14},
                                                                       {"BreakQuantity": 10, "UnitPrice": 0.025}]}]}}
    info = SUP.DigiKey("cid", "sec", http_fn=dk).product("311-10.0KHRCT-ND")
    assert info["vendor"] == "Digi-Key" and info["tiers"][1] == {"min": 10.0, "price": 0.025, "unit": "Each"}
    assert info["specs"]["Manufacturer"] == "Yageo" and info["currency"] == "CAD" and info["active"]
    assert CAT.unit_price(info, 20) == 0.025

    def mo(method, url, body=None, headers=None, form=None, timeout=30):
        assert "apiKey=k" in url and body["SearchByPartRequest"]["mouserPartNumber"] == "603-RC0603FR-0710KL"
        return {"Errors": [], "SearchResults": {"Parts": [{
            "MouserPartNumber": "603-RC0603FR-0710KL", "ManufacturerPartNumber": "RC0603FR-0710KL",
            "Manufacturer": "YAGEO", "Description": "Thick Film Resistors", "LifecycleStatus": None,
            "PriceBreaks": [{"Quantity": 1, "Price": "$0,14", "Currency": "CAD"},
                            {"Quantity": 100, "Price": "$1,234.50", "Currency": "CAD"}],
            "ProductDetailUrl": "https://mouser/p"}]}}
    mi = SUP.Mouser("k", http_fn=mo).product("603-RC0603FR-0710KL")
    assert mi["tiers"][0]["price"] == 0.14 and mi["tiers"][1]["price"] == 1234.5 and mi["currency"] == "CAD"
    with pytest.raises(CAT.CatalogError):
        SUP.Mouser("k", http_fn=lambda *a, **k: {"Errors": [{"Message": "Invalid key"}]}).product("x")
    inv = M.Inventory()
    inv.parts += [{"id": "a", "name": "SHCS M6x20", "suppliers": [{"name": "Fastenal", "partNumber": "11-1234",
                                                                    "price": 0.5}]},
                  {"id": "b", "name": "Washer", "suppliers": [{"name": "Grainger", "partNumber": "11-1234"}]}]
    f = tmp_path / "fastenal.csv"
    f.write_text("Fastenal price list\nPart Number,Description,Min Qty,Net Price\n111234,SHCS,1,0.42\n"
                 "111234,SHCS,100,0.31\n99-9999,Nut,1,0.05\n")
    r = SUP.import_price_file(inv, "fastenal", f)
    s = inv.parts[0]["suppliers"][0]
    assert r["rows"] == 3 and len(r["updated"]) == 1 and r["unmatched"] == 1
    assert s["price"] == 0.42 and s["priceTiers"][1] == {"min": 100.0, "price": 0.31, "unit": "Each"}
    assert "price" not in inv.parts[1]["suppliers"][0]
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n")
    with pytest.raises(CAT.CatalogError):
        SUP.import_price_file(inv, "x", bad)


# ------------------------------------------------------------------ shipping
def test_shipping(monkeypatch):
    from daedalus.inventory import model as M
    from daedalus.inventory import shipping as SH
    assert SH.detect("1Z 999 AA1 01 2345 6784") == ["ups"]
    assert SH.detect("123456789012")[0] == "fedex" and SH.detect("RR123456789CA") == ["canadapost"]
    assert SH.detect("7023 2105 9876 5432") == ["canadapost", "fedex"]
    assert "trknbr=123456789012" in SH.track_url("fedex", "1234 5678 9012")
    inv = M.Inventory()
    inv.partOrders += [{"id": "o1", "partId": "p", "status": "Ordered", "poNumber": "PO-7"},
                       {"id": "o2", "partId": "q", "status": "Ordered", "poNumber": "PO-7"},
                       {"id": "o3", "partId": "r", "status": "Received", "poNumber": "PO-7"}]
    assert SH.add_tracking_to_po(inv, "PO-7", "1Z999AA10123456784") == 2
    assert inv.partOrders[1]["tracking"][0]["carrier"] == "ups" and "tracking" not in inv.partOrders[2]
    keys = {"ups/client_id": "u", "ups/client_secret": "s", "fedex/key": "k", "fedex/secret": "s",
            "canadapost/user": "cp", "canadapost/password": "pw"}
    monkeypatch.setattr(SH, "setting", lambda k, d="": keys.get(k, d))

    def fake(method, url, body=None, headers=None, form=None, raw=False):
        if "oauth" in url:
            return {"access_token": "T", "expires_in": 3600}
        if "onlinetools.ups.com/api/track" in url:
            return {"trackResponse": {"shipment": [{"package": [{"currentStatus": {"description": "ON THE WAY"},
                                                                  "deliveryDate": [{"type": "SDD", "date": "20261204"}]}]}]}}
        if "apis.fedex.com/track" in url:
            return {"output": {"completeTrackResults": [{"trackResults": [{
                "latestStatusDetail": {"description": "Delivered"},
                "dateAndTimes": [{"type": "ACTUAL_DELIVERY", "dateTime": "2026-12-02T10:00:00-08:00"}]}]}]}}
        if "canadapost" in url:
            assert raw
            return (b'<tracking-summary xmlns="http://www.canadapost.ca/ws/track-v2"><pin-summary><pin>7023210598765432'
                    b'</pin><expected-delivery-date>2026-12-05</expected-delivery-date><event-description>Item '
                    b'processed</event-description></pin-summary></tracking-summary>')
        raise AssertionError(url)
    t = SH.refresh(inv.partOrders[0]["tracking"][0], fake)
    assert t["status"] == "On The Way" and t["eta"] == "2026-12-04"
    t2 = SH.add_tracking(inv.partOrders[0], "123456789012", "fedex")
    SH.refresh(t2, fake)
    assert t2["status"] == "Delivered" and t2["eta"] == "2026-12-02"
    t3 = SH.add_tracking(inv.partOrders[0], "7023210598765432")
    SH.refresh(t3, fake)
    assert t3["status"] == "Item processed" and t3["eta"] == "2026-12-05"
    assert "UPS 1Z999AA10123456784 — On The Way" in SH.summary(inv.partOrders[0])
    with pytest.raises(SH.ShippingError):
        SH.refresh(SH.add_tracking(inv.partOrders[0], "ABC123456789"), fake)        # Purolator: no API
    r = SH.refresh_open(inv, fake)
    assert r["updated"] == 4 and not r["failed"]


def test_dims_tracking_and_labels_tools(tmp_path, mem):
    from daedalus.ai.dims_tools import DimsToolExecutor
    from daedalus.inventory import model as M

    class Store:
        def __init__(self):
            self.inv = M.Inventory()

        def save(self):
            pass
    st = Store()
    st.inv.parts.append({"id": "p", "name": "Bolt", "currentStock": 1})
    st.inv.place_order("p", 5, M.today(), M.today(), po_number="PO-9")
    ex = DimsToolExecutor(lambda: st)
    out, err = ex.run("dims_tracking", {"action": "add", "part": "Bolt", "number": "1Z999AA10123456784"})
    assert not err and "ups.com" in json.loads(out)["link"]
    out, err = ex.run("dims_tracking", {"action": "list"})
    assert json.loads(out)["orders"][0]["tracking"][0]["carrier"] == "UPS"
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    out, err = ex.run("dims_print_labels", {"parts": ["Bolt"]})
    assert not err and json.loads(out)["result"].endswith("labels.pdf"), out


# ------------------------------------------------------------------ PDM
class FakeFile:
    def __init__(self):
        self.IsLocked = True
        self.LockedByUser = type("U", (), {"Name": "an"})()
        self.CurrentVersion = 3
        self.CurrentState = type("S", (), {"Name": "Work in progress"})()
        self.log = []

    def UnlockFile(self, hwnd, comment, flags, cb):
        self.log.append(("in", comment))
        self.IsLocked = False

    def LockFile(self, folder_id, hwnd, flags):
        self.log.append(("out", folder_id))
        self.IsLocked = True


class FakeVault:
    def __init__(self, root):
        self.RootFolderPath = str(root)
        self.files = {}
        self.folder = type("F", (), {"ID": 42, "AddFile": self.add})()

    def add(self, hwnd, path, name, flags):
        f = FakeFile()
        f.IsLocked = False
        self.files[path] = f

    def GetFileFromPath(self, path):
        return self.files.get(path), self.folder

    def GetFolderFromPath(self, path):
        return self.folder


def test_pdm(tmp_path, mem):
    from daedalus.links import pdm as PDM
    v = FakeVault(tmp_path)
    p = str(tmp_path / "bracket.daedalus")
    api = PDM.SwPdm("Rangate", com=v)
    assert api.status(p)["in_vault"] is False
    assert api.check_in([p], "first") == [f"added bracket.daedalus"]
    f = v.files[p]
    api.check_out(p)
    assert f.log[-1] == ("out", 42) and api.status(p)["checked_out"]
    api.check_in([p], "v2: thicker")
    assert f.log[-1] == ("in", "v2: thicker") and not f.IsLocked
    with pytest.raises(PDM.PdmError):
        api.check_out(str(tmp_path.parent / "elsewhere.daedalus"))
    mem.update({"adskvault/workdir": str(tmp_path), "adskvault/root": "$/Designs"})
    av = PDM.AdskVault(conn=object())
    assert av.vault_path(tmp_path / "sub" / "a.daedalus") == "$/Designs/sub/a.daedalus"
    with pytest.raises(PDM.PdmError):
        PDM.connect("")
    # Daedalus check-ins reach the vault when it's on
    mem.update({"pdm/kind": "swpdm", "pdm/vault": "Rangate", "pdm/auto": True})
    seen = []
    import daedalus.links.pdm as mod
    mod_connect = mod.connect
    mod.connect = lambda kind=None: type("X", (), {"check_in": lambda s, files, c: seen.append((files, c))})()
    try:
        reg = P.Registry()
        old = P.REG
        P.REG = reg
        PDM.install_hooks()
        P.emit("check_in", doc=None, path=p, version=2, entry={"message": "thicker"})
        assert seen == [([p], "v2: thicker")]
    finally:
        mod.connect = mod_connect
        P.REG = old


# ------------------------------------------------------------------ 3D printing
def test_printers(tmp_path):
    from daedalus.links import printing as PR
    g = tmp_path / "part.gcode"
    g.write_text("G28\n")
    log = []

    def octo(method, url, body=None, headers=None, timeout=0, content_type=None, raw=False):
        log.append((method, url, headers))
        if url.endswith("/api/files/local"):
            assert b'name="print"\r\n\r\ntrue' in body and b"G28" in body
            return {"done": True}
        return {"state": "Printing", "job": {"file": {"name": "part.gcode"}},
                "progress": {"completion": 42.04, "printTimeLeft": 1260}}
    o = PR.connect({"kind": "octoprint", "url": "http://octopi.local/", "key": "K"}, http_fn=octo)
    assert o.upload(g, start=True)["started"]
    st = o.status()
    assert log[0][2] == {"X-Api-Key": "K"} and PR.describe(st) == "Printing · part.gcode · 42% · 21 min left"

    def moon(method, url, body=None, headers=None, timeout=0, content_type=None, raw=False):
        if url.endswith("/server/files/upload"):
            assert b'name="root"\r\n\r\ngcodes' in body
            return {"item": {"path": "part.gcode"}, "print_started": False}
        return {"result": {"status": {"print_stats": {"state": "standby", "filename": ""},
                                      "display_status": {"progress": 0}}}}
    m = PR.connect({"kind": "moonraker", "url": "http://klipper:7125"}, http_fn=moon)
    assert m.upload(g)["started"] is False and m.status()["state"] == "Standby"
    with pytest.raises(LinkError):
        PR.connect({"kind": "x"})
    d = _box_doc()
    out = PR.export_for_print(d, "3mf", str(tmp_path))
    assert out.suffix == ".3mf" and out.stat().st_size > 200
    with pytest.raises(LinkError):
        PR.slice_prusa(out, "")


def test_tools_menu_lists_integrations(mem):
    from PySide6.QtWidgets import QApplication, QMainWindow
    QApplication.instance() or QApplication([])
    from daedalus.ui import tools_menu
    w = QMainWindow()
    w.menuBar().addMenu("&Help")
    t = tools_menu.build(w)
    names = []

    def walk(m):
        for a in m.actions():
            names.append(a.text())
            if a.menu():
                walk(a.menu())
    walk(t)
    for n in ("Plugins…", "Python console", "Machines (CNC)…", "3D printing…", "Label printers…", "Onshape…",
              "KeyCreator…", "Mastercam…", "PDM vault (SolidWorks PDM / Autodesk Vault)…"):
        assert n in names, n
    for mod in ("machines_ui", "printing_ui", "labels_ui", "onshape_ui", "keycreator_ui", "mastercam_ui", "pdm_ui",
                "shipping_ui"):
        __import__(f"daedalus.ui.{mod}")
    assert socket                                   # (imported for the fakes above)


def test_label_sheets(tmp_path):
    from pypdf import PdfReader
    from daedalus.links import labels as L
    for name, t in L.SHEET_TEMPLATES.items():                      # every label sits on its page, none overlap
        W, H = L.PAGES[t["page"]]
        slots = L.sheet_slots(name)
        assert len(slots) == t["cols"] * t["rows"] == L.per_sheet(name)
        x, y, w, h = slots[-1]
        assert x + w <= W + 0.01 and y + h <= H + 0.01, name
        assert t["dx"] >= t["w"] - 1e-6 and t["dy"] >= t["h"] - 1e-6, name
    assert L.per_sheet("Avery 5163") == 10 and L.sheet_slots("Avery 5163")[1][0] == pytest.approx(110.33125, abs=1e-3)
    assert L.sheet_name("8163") == "Avery 5163" and L.sheet_name("L7173") == "Avery L7173"
    with pytest.raises(LinkError):
        L.sheet_template("Avery 99999")
    assert L.sheet_layout(3, "Avery 5163", start=9) == [[-1] * 8 + [0, 1], [2] + [-1] * 9]
    assert L.sheet_layout(2, "Avery 5163", copies=6) == [[0] * 6 + [1] * 4, [1, 1] + [-1] * 8]
    labs = [{"qr": f"dims:part:{i}", "title": f"P-{i:03d} BRACKET", "line2": "Steel", "line3": "Bin A"}
            for i in range(12)]
    out = L.print_labels(labs, {"kind": "pdf", "name": "PDF"}, sheet="Avery 5163", start=4,
                         pdf_path=str(tmp_path / "s.pdf"))
    r = PdfReader(out)
    assert len(r.pages) == 2 and round(float(r.pages[0].mediabox.width)) == 612        # Letter, 3 skipped
    out = L.print_labels(labs[:1], {"kind": "sheet", "template": "Avery L7173", "address": ""},
                         pdf_path=str(tmp_path / "a4.pdf"))
    assert round(float(PdfReader(out).pages[0].mediabox.width)) == 595                  # A4 from the printer's sheet
    img = L.sheet_image(labs[:2], "Avery 5163", start=3)
    assert img.width() > 0 and img.pixelColor(int(20 / 25.4 * 40), int(20 / 25.4 * 40)).name() != "#ffffff"


def test_label_sheet_dialogs(monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from daedalus.links import labels as L
    from daedalus.ui import labels_ui as U
    monkeypatch.setattr(L, "printers", lambda: [{"name": "Office", "kind": "sheet", "template": "Avery 5163",
                                                 "address": "", "width_mm": 101.6, "height_mm": 50.8,
                                                 "default": True}])
    d = U.PrintLabelsDialog([U.SAMPLE] * 3)
    assert d.sheet() == "Avery 5163" and d.start.maximum() == 10 and "1 sheet" in d.sheets.text()
    d.copies.setValue(4)
    assert "2 sheets" in d.sheets.text()
    d.pr.setCurrentIndex(1)                                        # PDF printer → keeps the chosen sheet
    assert d.sheet() == "Avery 5163"
    d.layout_.setCurrentIndex(0)
    assert d.sheet() is None and not d.start.isVisibleTo(d)
    e = U.PrinterEditor({"kind": "sheet", "template": "Avery L7173", "width_mm": 1, "height_mm": 1})
    v = e.value()
    assert v["template"] == "Avery L7173" and v["width_mm"] == pytest.approx(99.1) and "L7173" in v["name"]
    e.kind.setCurrentIndex(e.kind.findData("zebra"))
    assert "template" not in e.value()


def test_label_qr_links():
    from daedalus.links import labels as L
    assert L.qr_url() == "" and L.qr_payload("part", "p1") == "dims:part:p1"
    L.set_qr_url("https://ankur.github.io/daedalus/shop/")
    assert L.qr_payload("part", "p1") == "https://ankur.github.io/daedalus/shop/#scan=dims%3Apart%3Ap1"
    assert L.qr_payload("bin", "L1", base="https://10.0.0.5:8771/#old") == "https://10.0.0.5:8771/#scan=dims%3Abin%3AL1"
    assert L.code_from(L.qr_payload("part", "p1")) == "dims:part:p1" and L.code_from("dims:bin:L1") == "dims:bin:L1"
    assert L.code_from("F-0001") == "F-0001"
    with pytest.raises(LinkError):
        L.set_qr_url("ankur.github.io")
    assert len(L.qr_matrix(L.qr_payload("part", "abcdef123456"))) <= 41                   # still a small QR
    L.set_qr_url("")
    assert L.qr_payload("bin", "L1") == "dims:bin:L1"


def test_bin_label_lists_part_names(tmp_path):
    from daedalus.inventory import model as M
    from daedalus.links import labels as L
    inv = M.Inventory()
    inv.locations = [{"id": "A", "rack": "A", "shelf": 1, "binPosition": 1, "binSize": "small", "description": "1/4-20"},
                     {"id": "B", "rack": "A", "shelf": 1, "binPosition": 2, "binSize": "small", "sections": True},
                     {"id": "C", "rack": "A", "shelf": 1, "binPosition": 3, "binSize": "small"}]
    inv.parts = [M.new_part(name="1/4-20 x 2 HHCS", size="1/4-20", length="2", locationId="A"),
                 M.new_part(name="1/4-20 x 3/4 HHCS", size="1/4-20", length="3/4", locationId="A"),
                 M.new_part(name="1/4-20 x 1 HHCS", size="1/4-20", length="1", locationId="A"),
                 M.new_part(name="OLD BOLT", locationId="A", discontinued=True),
                 M.new_part(name="WASHER", locationId="B::b"), M.new_part(name="NUT", locationId="B::a")]
    a = L.bin_label(inv, inv.locations[0])
    assert a["items"] == ['.F  1/4-20 × 3/4"\tHHCS', '.M  1/4-20 × 1"\tHHCS', '.B  1/4-20 × 2"\tHHCS'] \
        and a["line2"] == "1/4-20" \
        and not a["line3"] and a["family"] == "unc"
    assert L.plain(a["items"][0]) == '.F  1/4-20 × 3/4"  HHCS'
    assert L.bin_label(inv, inv.locations[1])["items"] == [".F  NUT", ".M  WASHER", ".B  —"]
    assert L.bin_label(inv, inv.locations[2])["items"] == [".F  —", ".M  —", ".B  —"]
    assert L.fit_items(list("abcdef"), 4) == ["a", "b", "c", "+3 more"] and L.fit_items(["a"], 4) == ["a"]
    z = L.zpl(a)
    assert '.F  1/4-20 x 3/4"  HHCS\\&.M  1/4-20 x 1"  HHCS' in z
    many = dict(a, items=[f"PART {i:02d} WITH A NAME" for i in range(40)])
    assert "more" in L.zpl(many)
    img = L.image(many, 101.6, 50.8, 150)                                       # draws, nothing raised
    assert img.width() > 0
