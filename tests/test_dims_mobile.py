"""DIMS Mobile (docs/shop/index.html) end to end: the web app in a real browser against the real DIMS database
(migrations, triggers, row-level security) through the test PostgREST / auth stand-in. Skipped without the test
Postgres or Chromium."""
import json
import os
import urllib.request
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")
pytest.importorskip("playwright.sync_api")

from daedalus.inventory import model as M  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "docs" / "shop" / "index.html"
MIGRATION = ROOT / "supabase" / "migrations" / "20261112000000_dims.sql"
STUB = ROOT / "tests" / "supabase_stub.sql"
ADMIN_DSN = os.environ.get("DIMS_TEST_PG", "host=/tmp/claude-0 port=54329 user=postgres dbname=postgres")
try:
    psycopg.connect(ADMIN_DSN, connect_timeout=2).close()
except Exception:  # noqa: BLE001
    pytest.skip("no test Postgres", allow_module_level=True)

from pg_shim import ANON, Shim, ready_db  # noqa: E402

ORIGIN = "http://dims.test"


def sql(dsn, q, *a):
    with psycopg.connect(dsn, autocommit=True) as con:
        cur = con.execute(q, a)
        return cur.fetchall() if cur.description else []


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("mobile")
    dsn = ready_db(ADMIN_DSN, "dims_mobile_test", str(MIGRATION), str(STUB))
    shim = Shim(dsn)
    ids = {w: shim.add_user(f"{w}@shop.ca", "pw") for w in ("ankur", "mike", "floor", "view")}
    with psycopg.connect(dsn, autocommit=True) as con:
        con.execute("update dims_profiles set role = 'floor' where email = 'floor@shop.ca'")
        con.execute("update dims_profiles set role = 'viewer' where email = 'view@shop.ca'")
        con.execute("update dims_profiles set display_name = 'Ankur' where email = 'ankur@shop.ca'")
        con.execute("update dims_profiles set display_name = 'Mike' where email = 'mike@shop.ca'")
    from daedalus.inventory.supabase_rows import SupabaseRowStore
    st = SupabaseRowStore(shim.url, ANON, cache=tmp / "seed.json")
    st.sign_in("ankur@shop.ca", "pw")
    st.inv.userName = "Ankur"
    st.load()
    inv = st.inv
    inv.locations = [{"id": "L1", "rack": "A", "shelf": 1, "binPosition": 2, "name": "A-1-2"}]
    inv.vendors = [{"id": "v1", "name": "Acme Fab", "contactName": "Pat Lee", "address": "12 Main St", "city": "Springfield",
                    "province": "OR", "postalCode": "97477", "country": "USA", "leadTimeMinDays": 5, "leadTimeMaxDays": 10}]
    plate = M.new_part(id="plate", name="BASE PLATE", partNumber="M10-0001", type="manufactured", weightLb=10)
    weld = M.new_part(id="weld", name="FRAME WELDMENT", partNumber="C20-0001", type="manufactured", isWeldment=True,
                      components=[{"partId": "plate", "qty": 2}, {"partId": "bolt", "qty": 4}])
    bolt = M.new_part(id="bolt", name="1/2-13 HHCS", partNumber="F-0001", type="fastener", currentStock=0, reorderPoint=20,
                      locationId="L1", suppliers=[{"name": "Acme Fab", "partNumber": "AF-77", "price": 0.5, "currency": "CAD"}])
    cup = M.new_part(id="cup", name="VACUUM CUP", type="purchased", currentStock=0,
                     suppliers=[{"name": "Acme Fab", "price": 12, "currency": "CAD"}])
    inv.parts = [plate, weld, bolt, cup]
    pid = inv.find_or_create_project("Cart")
    inv.set_allocation(weld, pid, 1)
    inv.set_allocation(cup, pid, 4)
    inv.productionOrders = [{"id": "po1", "projectId": pid, "qty": 2, "status": "Not Started", "dueDate": "2026-12-01",
                             "events": []}]
    inv.partOrders = [{"id": "o1", "partId": "cup", "qty": 10, "status": "Ordered", "vendorName": "Acme Fab",
                       "poNumber": "WC-0003", "orderDate": "2026-11-01", "expectedDate": "2026-11-10"}]
    inv.syncMeta = {"po": {"companyName": "Widget Co", "address": "1 Way\nTown ST 00000", "poPrefix": "WC-",
                           "nextPo": 7, "currency": "CAD", "footer": "Tax # 123"}}
    st.save()
    st.inv.record("bolt", "receiving", 30, "start")              # stock via a transaction: the trigger moves it
    st.save()
    yield shim, dsn, ids, pid
    shim.stop()


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception:  # noqa: BLE001
            pytest.skip("no Chromium")
        yield b
        b.close()


def open_app(browser, env, who):
    shim = env[0]
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    html = APP.read_text()

    def handle(route):
        req = route.request
        path = req.url[len(ORIGIN):]
        if path in ("/", "/index.html") or path.startswith("/?"):
            return route.fulfill(status=200, content_type="text/html", body=html)
        if not (path.startswith("/rest/") or path.startswith("/auth/")):
            return route.fulfill(status=404, body="")
        r = urllib.request.Request(shim.url + path, data=req.post_data_buffer if req.method != "GET" else None,
                                   method=req.method, headers={k: v for k, v in req.headers.items()
                                                               if k.lower() in ("apikey", "authorization", "content-type",
                                                                                "prefer", "accept")})
        try:
            with urllib.request.urlopen(r) as resp:
                body, code = resp.read(), resp.status
        except urllib.error.HTTPError as e:
            body, code = e.read(), e.code
        route.fulfill(status=code, content_type="application/json", body=body)
    page.route(ORIGIN + "/**", handle)
    page.route("https://fonts.googleapis.com/**", lambda r: r.fulfill(status=200, body=""))
    page.add_init_script(f"localStorage.setItem('dims-shop:server', JSON.stringify({{url: '{ORIGIN}', key: '{ANON}'}}));"
                         "window.print = () => { window.__printed = (window.__printed || 0) + 1; "
                         "window.__printHTML = document.getElementById('print').innerHTML; };")
    page.goto(ORIGIN + "/")
    page.fill("#email", f"{who}@shop.ca")
    page.fill("#pw", "pw")
    page.click("#signin button.primary")
    try:
        page.wait_for_selector("nav.tabs:not([hidden])", timeout=8000)
    except Exception:
        raise AssertionError(page.inner_text("body")[:600] + " | " + str(errors))
    return ctx, page, errors


SHOTS = os.environ.get("DIMS_SHOTS")                       # a folder: save screenshots of each screen there


def shot(page, name):
    if SHOTS:
        page.screenshot(path=os.path.join(SHOTS, name + ".png"), full_page=True)


def stock(dsn, pid):
    return float(sql(dsn, "select data->>'currentStock' from dims_records where collection='parts' and id=%s", pid)[0][0])


def test_admin_end_to_end(env, browser):
    shim, dsn, ids, pid = env
    ctx, page, errors = open_app(browser, env, "ankur")
    # home
    assert page.locator(".kpi").count() == 4 and "Hi Ankur" in page.inner_text("main")
    shot(page, "1-home")
    # find a part by vendor barcode → part page
    page.evaluate("window.__dims.onCode('AF-77')")
    page.wait_for_selector("text=Count: set on hand to this")
    assert "1/2-13 HHCS" in page.inner_text("main") and "FRAME WELDMENT" in page.inner_text("main")   # used in
    assert "inside its BOM" in page.inner_text("main")                             # on Cart through the weldment
    shot(page, "2-part")
    page.fill("#mq", "3")
    page.click("button[data-move='usage']")
    page.wait_for_selector("text=Used 3")
    assert stock(dsn, "bolt") == 27
    page.fill("#mq", "25")
    page.click("button[data-move='count']")
    page.wait_for_selector("text=Counted 25")
    assert stock(dsn, "bolt") == 25
    # edit the profile
    page.click("button[data-go='edit:bolt']")
    page.fill("#e-rp", "40")
    page.select_option("#e-loc", "L1")
    page.click("#editpart .primary")
    page.wait_for_selector("text=Count: set on hand to this")                     # back on the part
    data = sql(dsn, "select data from dims_records where id='bolt'")[0][0]
    assert data["reorderPoint"] == 40 and data["locationId"] == "L1" and data["currentStock"] == 25
    # build: status + kit pick
    page.click("nav button[data-tab='build']")
    page.click("button[data-go='prod:po1']")
    page.click("button[data-status='In Fab']")
    page.wait_for_selector("text=Status: In Fab")
    shot(page, "3-production")
    o = sql(dsn, "select data from dims_records where id='po1'")[0][0]
    assert o["status"] == "In Fab" and o["events"][-1]["what"] == "Status: In Fab"
    page.click("button[data-go='kit:po1']")
    page.wait_for_selector("text=lines picked")
    shot(page, "4-kit")
    page.click("button[data-pick='bolt']")                                         # 2 units × weldment × 4 bolts = 8
    page.wait_for_selector("text=Picked 8")
    tx = sql(dsn, "select data from dims_records where collection='transactions' and data->>'note' like '%%[kit prod:po1]%%'")
    assert len(tx) == 1 and tx[0][0]["qty"] == 8 and stock(dsn, "bolt") == 17
    # project: weldment tree
    page.click("nav button[data-tab='build']")
    page.click("button[data-seg='build:projects']")
    page.click(f"button[data-go='project:{pid}']")
    page.click("details summary .caret")
    assert "BASE PLATE" in page.inner_text("main") and "VACUUM CUP" in page.inner_text("main")
    shot(page, "5-project")
    # buy: reorder → PO → PDF + marked as ordered
    page.click("nav button[data-tab='buy']")
    assert "Acme Fab" in page.inner_text("main")
    shot(page, "6-reorder")
    page.click("button[data-po-vendor='Acme Fab']")
    shot(page, "7-po")
    assert page.input_value("#po-n") == "WC-0007"
    assert "Springfield, OR 97477" in page.input_value("#po-vb")
    page.click("button[data-act='po-save']")
    page.wait_for_selector("text=parts marked as ordered")
    assert page.evaluate("window.__printed") == 1
    doc = page.evaluate("window.__printHTML")
    if SHOTS:
        page.evaluate("document.getElementById('print').innerHTML = window.__printHTML")
        page.emulate_media(media="print")
        page.pdf(path=os.path.join(SHOTS, "po.pdf"), format="Letter")
        page.emulate_media(media="screen")
        page.evaluate("document.getElementById('print').innerHTML = ''")
    assert "Purchase Order" in doc and "WC-0007" in doc and "Widget Co" in doc and "AF-77" in doc and "Tax # 123" in doc
    rows = sql(dsn, "select data from dims_records where collection='part-orders' and data->>'poNumber'='WC-0007'")
    assert {r[0]["partId"] for r in rows} >= {"bolt"} and all(r[0]["status"] == "Ordered" for r in rows)
    assert rows[0][0]["expectedDate"]                                              # from the vendor's lead time
    meta = sql(dsn, "select value from dims_settings where key='sync-meta'")[0][0]
    assert meta["po"]["nextPo"] == 8 and meta["po"]["companyName"] == "Widget Co"
    # receive the older order
    page.click("button[data-seg='buy:orders']")
    page.fill("#rq-o1", "6")
    page.click("button[data-recv='o1']")
    page.wait_for_selector("text=Received 6")
    o1 = sql(dsn, "select data from dims_records where id='o1'")[0][0]
    assert o1["status"] == "Received" and o1["receivedQty"] == 6 and stock(dsn, "cup") == 6
    # put it away: To bin → pick the bin → Binned (order Binned, the part gets the bin)
    page.click("button[data-seg='buy:bin']")
    page.select_option("#bb-o1", "L1")
    shot(page, "9-tobin")
    page.click("button[data-binned='o1']")
    page.wait_for_selector("text=Binned in A-1-2")
    o1 = sql(dsn, "select data from dims_records where id='o1'")[0][0]
    assert o1["status"] == "Binned" and o1["binnedDate"] and o1["events"][-1]["what"].startswith("binned")
    assert sql(dsn, "select data->>'locationId' from dims_records where id='cup'")[0][0] == "L1"
    # a bin label scanned → the bin; count what's in it
    page.evaluate("window.__dims.onCode('dims:bin:L1')")
    page.wait_for_selector("button[data-bincount='bolt']")
    assert "VACUUM CUP" in page.inner_text("main") and "1/2-13 HHCS" in page.inner_text("main")
    shot(page, "10-bin")
    before = stock(dsn, "bolt")
    page.fill("#bc-bolt", str(int(before) + 2))
    page.click("button[data-bincount='bolt']")
    page.wait_for_selector("text=Counted")
    assert stock(dsn, "bolt") == before + 2
    page.click("#hback")
    page.wait_for_selector("text=Print binning list")
    assert "A-1-2" in page.inner_text("main")
    page.click("button[data-act='binprint']")
    assert "binning list" in page.evaluate("window.__printHTML") and "VACUUM CUP" in page.evaluate("window.__printHTML")
    # chat: team room, then a DM
    page.click("nav button[data-tab='chat']")
    page.fill("#msg", "hello team")
    page.click("#send button")
    page.wait_for_selector(".msg.me >> text=hello team")
    page.click("button[data-act='newchat']")
    page.check(f".ns-p[value='{ids['mike']}']")
    page.click("button[data-act='ns-go']")
    try:
        page.wait_for_selector("button[aria-pressed='true'] >> text=@ Mike", timeout=5000)
    except Exception:
        raise AssertionError(page.inner_text("#toast") + " | " + page.inner_text("body")[:300] + str(errors))
    page.fill("#msg", "private to mike")
    page.click("#send button")
    page.wait_for_selector(".msg.me >> text=private to mike")
    shot(page, "8-chat")
    rows = sql(dsn, "select channel, body from dims_chat order by at")
    assert rows[0] == ("general", "hello team") and rows[1][0].startswith("dm-") and rows[1][1] == "private to mike"
    from daedalus.inventory.chat import dm_id
    assert rows[1][0] == dm_id(ids["ankur"], ids["mike"])                         # the same room as the desktop
    # activity: updates from the audit trail
    page.click("#menu")
    page.click("button[data-act='closesheet:activity']")
    page.click("button[data-seg='act:updates']")
    page.wait_for_selector("text=reorderPoint")
    assert not errors, errors
    ctx.close()


def test_floor_and_viewer_see_what_they_can_do(env, browser):
    _shim, dsn, _ids, _pid = env
    ctx, page, errors = open_app(browser, env, "floor")
    page.evaluate("window.__dims.onCode('F-0001')")
    page.wait_for_selector("button[data-move='usage']")
    assert page.locator("button[data-go='edit:bolt']").count() == 0                # floor: stock moves only
    before = stock(dsn, "bolt")
    page.fill("#mq", "1")
    page.click("button[data-move='usage']")
    page.wait_for_selector("text=Used 1")
    assert stock(dsn, "bolt") == before - 1
    page.click("nav button[data-tab='buy']")
    page.click("button[data-seg='buy:orders']")
    assert page.locator("button[data-recv]").count() == 0
    assert not errors, errors
    ctx.close()
    ctx, page, errors = open_app(browser, env, "view")
    page.evaluate("window.__dims.onCode('F-0001')")
    page.wait_for_selector("text=Share in chat")
    assert page.locator("button[data-move]").count() == 0                           # viewer: read only
    page.fill("#email", "x") if page.locator("#email").count() else None
    assert not errors, errors
    ctx.close()


def test_scan_codes_and_labels(env, browser):
    ctx, page, errors = open_app(browser, env, "ankur")
    assert page.evaluate("window.__dims.findByCode('dims:part:weld').map(p => p.id)") == ["weld"]
    assert page.evaluate("window.__dims.findByCode('c20-0001').map(p => p.id)") == ["weld"]
    assert page.evaluate("window.__dims.findByCode('nothing').length") == 0
    page.evaluate("window.__dims.onCode('zzz-unknown')")
    assert page.input_value("#q") == "zzz-unknown"
    assert not errors, errors
    ctx.close()


def test_label_links_projects_and_bins(env, browser):
    _shim, dsn, _ids, _pid = env

    def rec(coll, rid):
        r = sql(dsn, "select data, deleted from dims_records where collection=%s and id=%s", coll, rid)
        return (r[0][0], r[0][1]) if r else (None, None)
    ctx, page, errors = open_app(browser, env, "ankur")
    page.on("dialog", lambda d: d.accept())
    ev = page.evaluate
    assert ev("window.__dims.codeFrom('https://x.ca/shop/#scan=dims%3Apart%3Abolt')") == "dims:part:bolt"
    assert ev("window.__dims.codeFrom('dims:bin:L1')") == "dims:bin:L1"
    assert ev("window.__dims.scanLink('dims:part:bolt')") == ORIGIN + "/#scan=dims:part:bolt"
    # a part label: which projects use it (inside the weldment's BOM: 4 per cart, 2 carts building) and its bin
    ev("window.__dims.onCode('" + ORIGIN + "/#scan=dims%3Apart%3Abolt')")
    page.wait_for_selector("text=Projects using it")
    body = page.inner_text("#view")
    assert "Cart" in body and "4 per unit" in body and "inside its BOM" in body and "need 8" in body
    assert "A-1-2" in body and "Open bin" in body and "Rack" in body
    shot(page, "9-scanned-part")
    # opened from a phone camera: the label link lands on the bin
    page.goto(ORIGIN + "/#scan=dims%3Abin%3AL1")
    page.wait_for_selector("text=Edit bin")
    assert "1/2-13 HHCS" in page.inner_text("#view") and "#scan" not in page.url
    # the home-screen Scan shortcut (#scan) opens straight into the scanner (or says to tap Scan without a camera)
    page.evaluate("window.__scanCalls = 0; const gum = () => { window.__scanCalls++; "
                  "return Promise.reject(new Error('no camera')); }; "
                  "if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia = gum; "
                  "else Object.defineProperty(navigator, 'mediaDevices', {value: {getUserMedia: gum}})")
    page.evaluate("location.hash = '#scan'")
    page.wait_for_function("window.__scanCalls > 0")
    assert "#scan" not in page.url
    page.wait_for_selector("text=Camera not allowed")
    # new bin
    page.click("#hback")
    page.click("button[data-act='binnew']")
    page.fill("#b-rack", "B")
    page.fill("#b-shelf", "2")
    page.fill("#b-pos", "3")
    page.select_option("#b-size", "large")
    page.fill("#b-desc", "Vacuum parts")
    shot(page, "9-new-bin")
    page.click("#binform button.primary")
    page.wait_for_selector("text=Bin added")
    new_id = ev("window.__dims.state().stack.slice(-1)[0].id")
    data, deleted = rec("locations", new_id)
    assert data["rack"] == "B" and data["shelf"] == 2 and data["binPosition"] == 3 and data["binSize"] == "large" and not deleted
    page.click("#hback")                                                          # the same bin again → refused
    page.click("button[data-act='binnew']")
    page.fill("#b-rack", "B")
    page.fill("#b-shelf", "2")
    page.fill("#b-pos", "3")
    page.select_option("#b-size", "large")
    page.click("#binform button.primary")
    page.wait_for_selector("text=That bin already exists")
    page.click("button[data-act='closesheet']")
    ev(f"window.__dims.onCode('dims:bin:{new_id}')")
    page.click(f"button[data-act='binedit:{new_id}']")                          # edit: name + sections
    page.fill("#b-name", "VAC-1")
    page.check("#b-sec")
    page.click("#binform button.primary")
    page.wait_for_selector("text=Bin saved")
    data, _ = rec("locations", new_id)
    assert data["name"] == "VAC-1" and data["sections"] is True
    page.click(f"button[data-act='binput:{new_id}']")                           # put a part in by search
    page.fill("#bp-q", "vacuum")
    page.click("button[data-act='binput-go:cup']")
    page.wait_for_selector("text=VACUUM CUP → VAC-1")
    assert rec("parts", "cup")[0]["locationId"] == new_id
    page.click(f"button[data-act='binscan:{new_id}']")                          # scan a label into the bin
    page.wait_for_timeout(300)
    ev("window.__dims.onCode('dims:part:plate')")
    page.wait_for_selector("text=BASE PLATE → VAC-1")
    assert rec("parts", "plate")[0]["locationId"] == new_id
    page.click("button[data-act='binmove:cup']")                                 # move to a section
    page.select_option("#mv-to", f"{new_id}::b")
    page.click("button[data-act='binmove-go:cup']")
    page.locator("text=VAC-1.M >> visible=true").first.wait_for()      # stored b is the middle: M
    shot(page, "9-bin")
    assert rec("parts", "cup")[0]["locationId"] == f"{new_id}::b"
    page.click("button[data-act='binrm:plate']")                                 # take one out
    page.wait_for_selector("text=BASE PLATE → no bin")
    assert rec("parts", "plate")[0]["locationId"] is None
    page.click(f"button[data-act='bindel:{new_id}']")                           # delete: its parts lose the bin
    page.wait_for_selector("text=Bin deleted")
    assert rec("locations", new_id)[1] is True and rec("parts", "cup")[0]["locationId"] is None
    assert not errors, errors
    ctx.close()
    ctx, page, errors = open_app(browser, env, "view")                          # viewers can't change bins
    page.evaluate("window.__dims.onCode('dims:bin:L1')")
    page.wait_for_selector("text=Bin label")
    assert page.locator("button[data-act^='binedit'], button[data-act^='binmove'], button[data-act^='bindel']").count() == 0
    assert not errors, errors
    ctx.close()


def test_bin_lock_mobile(env, browser):
    _shim, dsn, _ids, _pid = env

    def rec(coll, rid):
        return sql(dsn, "select data from dims_records where collection=%s and id=%s", coll, rid)[0][0]
    ctx, page, errors = open_app(browser, env, "ankur")
    answers = iter(["Full"])
    page.on("dialog", lambda d: d.accept(next(answers, "")) if d.type == "prompt" else d.accept())
    page.evaluate("window.__dims.onCode('dims:bin:L1')")
    page.click("button[data-act='binlock:L1']")
    page.wait_for_selector("text=Locked A-1-2")
    data = rec("locations", "L1")
    assert data["locked"] is True and data["lockNote"] == "Full" and data["lockedBy"]
    body = page.inner_text("#view")
    assert "🔒" in body and "takes no new parts" in body and "Unlock bin" in body
    assert page.locator("button[data-act^='binput'], button[data-act^='binscan']").count() == 0   # nothing new in
    assert page.locator("button[data-act='binedit:L1'], button[data-act='binmove:bolt']").count() == 2
    page.evaluate("window.__dims.onCode('dims:part:plate')")                      # other parts can't pick it
    page.click("button[data-act='binmove:plate']")
    assert "L1" not in page.eval_on_selector_all("#mv-to option", "os => os.map(o => o.value).join(',')")
    page.click("button[data-act='closesheet']")
    page.evaluate("window.__dims.onCode('dims:part:bolt')")                       # its own part can leave
    page.click("button[data-act='binmove:bolt']")
    page.select_option("#mv-to", "")
    page.click("button[data-act='binmove-go:bolt']")
    page.wait_for_selector("text=→ no bin")
    assert rec("parts", "bolt")["locationId"] is None
    page.evaluate("window.__dims.onCode('dims:bin:L1')")
    page.click("button[data-act='binlock:L1']")                                   # unlock
    page.wait_for_selector("text=Unlocked A-1-2")
    assert "locked" not in rec("locations", "L1") and page.locator("button[data-act='binput:L1']").count() == 1
    assert not errors, errors
    ctx.close()


def test_scan_waits_for_a_steady_read(env, browser):
    """The scanner ignores the first moments, and takes a code only after it reads the same one steadily."""
    ctx, page, errors = open_app(browser, env, "ankur")
    ev = page.evaluate
    # a neighbour's label glimpsed while settling, then the right one held: accepted after ~0.5 s of steady reads
    seq = [["dims:bin:a", 0], ["dims:bin:b", 300], ["dims:bin:c", 800], ["dims:bin:c", 920],
           ["dims:bin:c", 1040], ["dims:bin:c", 1160], ["dims:bin:c", 1320]]
    assert ev(f"window.__dims.scanSim({seq})") == 6
    # flicking between two labels never locks
    flick = [["dims:bin:a", 0]] + [["dims:bin:" + "bc"[i % 2], 800 + i * 120] for i in range(12)]
    assert ev(f"window.__dims.scanSim({flick})") == -1
    # a code that drops out resets the hold
    gap = [[None, 0], ["dims:bin:c", 800], ["dims:bin:c", 920], [None, 1500], ["dims:bin:c", 1600], ["dims:bin:c", 1720]]
    assert ev(f"window.__dims.scanSim({gap})".replace("None", "null")) == -1
    assert not errors, errors


def test_scanner_reads_the_label_in_the_square(tmp_path, browser):
    """A camera picture with three labels stacked: the scanner reads the one in the square, with the jsQR reader the
    iPhone uses (no BarcodeDetector), from the bundled library — and the Photo button reads a still."""
    import shutil
    import subprocess
    if not shutil.which("ffmpeg"):
        pytest.skip("no ffmpeg")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from daedalus.links import labels as L
    inv = M.Inventory()
    inv.locations = [{"id": f"L{i}", "rack": "Rack B", "shelf": 2, "binPosition": i, "name": f"B2-W0{i}",
                      "wBin": True, "wNumber": i, "labelBorder": True} for i in (1, 2, 3)]
    labs = [dict(L.bin_label(inv, x), qr=f"dims:bin:L{i + 1}") for i, x in enumerate(inv.locations)]
    frame = QImage(1280, 720, QImage.Format_RGB32)
    frame.fill(QColor("#8a8f96"))
    p = QPainter(frame)
    for lab, dy in zip(labs, (-235, 0, 235)):                 # the middle label's QR code at the picture's centre
        im = L.image(lab, dpi=210)
        p.drawImage(640 - im.width() // 2 - 153, 360 - im.height() // 2 - 48 + dy, im)
    p.setPen(QColor(120, 120, 120, 150))                        # fine stripes, like a phone filming a screen (moiré)
    for y in range(0, 720, 2):
        p.drawLine(0, y, 1279, y)
    p.end()
    png, y4m = tmp_path / "frame.png", tmp_path / "cam.y4m"
    frame.save(str(png))
    single = tmp_path / "one.png"
    L.image(labs[1], dpi=300).save(str(single))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-i", str(png), "-t", "4", "-r", "10",
                    "-pix_fmt", "yuv420p", str(y4m)], check=True)
    shop = APP.parent
    CAM = "http://localhost:8799"                               # camera needs a secure origin: localhost

    def serve(route):
        path = route.request.url[len(CAM):].split("?")[0].split("#")[0] or "/"
        f = shop / ("index.html" if path == "/" else path.lstrip("/"))
        if f.is_file():
            return route.fulfill(status=200, body=f.read_bytes(),
                                 content_type="text/html" if f.suffix == ".html" else "text/javascript")
        return route.fulfill(status=404, body="")
    for _ in (1,):                                              # a second Chromium with the fake camera
        try:
            b = browser.browser_type.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                         f"--use-file-for-fake-video-capture={y4m}"])
        except Exception:  # noqa: BLE001
            pytest.skip("no Chromium")
        ctx = b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera"])
        ctx.add_init_script("delete window.BarcodeDetector; window.__got = [];"
                            "window.__scanAccept = t => window.__got.push(t);")
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(CAM + "/**", serve)
        page.route("https://cdn.jsdelivr.net/**", lambda r: r.abort())      # the bundled copies have to do
        page.goto(CAM + "/")
        page.wait_for_function("window.__dims")
        page.evaluate("window.__dims.startScan()")
        page.wait_for_function("window.__got.length > 0", timeout=20000)
        assert page.evaluate("window.__got") == ["dims:bin:L2"]
        assert page.evaluate("!!window.jsQR")
        page.evaluate("window.__dims.stopScan()")
        page.set_input_files("#scanphoto input", str(single))              # the phone's own camera: a still
        page.wait_for_function("window.__got.length > 1", timeout=20000)
        assert page.evaluate("window.__got")[1] == "dims:bin:L2"
        b.close()
    assert not errors, errors
