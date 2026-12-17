

def test_bin_label_border():
    """Bins can print their label with a border: saved on the bin, drawn by every renderer."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from daedalus.inventory import model as M
    from daedalus.links import labels as L
    inv = M.Inventory()
    a = {"id": "b1", "rack": "Rack A", "shelf": 1, "binPosition": 1, "binSize": "small", "labelBorder": True}
    b = {"id": "b2", "rack": "Rack A", "shelf": 1, "binPosition": 2, "binSize": "small"}
    inv.locations += [a, b]
    la, lb = L.bin_label(inv, a), L.bin_label(inv, b)
    assert la["border"] is True and lb["border"] is False and la["bin_id"] == "b1"
    assert "^GB" in L.zpl(la) and "^GB" not in L.zpl(lb)
    ia, ib = L.image(la, dpi=150), L.image(lb, dpi=150)
    edge = lambda im: im.pixelColor(im.width() // 2, max(1, round(im.height() * 0.025))).value()
    assert edge(ia) < 100 and edge(ib) > 200                # a dark frame line near the top edge only when bordered
    # the print dialog toggles borders per bin and saves them on the bins
    from daedalus.ui.labels_ui import PrintLabelsDialog
    d = PrintLabelsDialog([la, lb], None, inv=inv)
    assert d.bins is not None and d.bins.rowCount() == 2
    d.set_border(1, True)
    assert b.get("labelBorder") is True and d.changed
    d.set_borders(False)
    assert "labelBorder" not in a and "labelBorder" not in b and not la["border"]
    d.close()


def test_w_bins():
    """A bordered bin can leave the rack/shelf/position sequence as a W bin: own W number, W serial, sorts last."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    import pytest
    from daedalus.inventory import analytics as A
    from daedalus.inventory import model as M
    from daedalus.links import labels as L
    inv = M.Inventory()
    mk = lambda i, pos, **k: {"id": i, "rack": "Rack A", "shelf": 2, "binPosition": pos, "binSize": "small", **k}
    a, b, c, d = mk("a", 1), mk("b", 2, labelBorder=True), mk("c", 3, labelBorder=True), mk("d", 4)
    inv.locations += [c, d, b, a]
    with pytest.raises(ValueError):
        inv.set_w_bin("a")                                  # no border → can't be a W bin
    inv.set_w_bin("c")
    inv.set_w_bin("b")
    assert (c["wNumber"], b["wNumber"]) == (1, 2)
    assert M.bin_serial(c) == "A2-W01" and M.bin_serial(b) == "A2-W02" and M.bin_serial(d) == "A2-04"
    assert inv.location_label(c) == "Rack A · Shelf 2 · W01 (S)"
    assert [l["id"] for l in inv.sorted_locations()] == ["a", "d", "c", "b"]   # numbered bins, then W bins
    assert [r["Bin"] for r in A.binning_rows(inv)] == ["A2-01", "A2-04", "A2-W01", "A2-W02"]
    lab = L.bin_label(inv, c)
    assert lab["border"] and lab["w_bin"]
    c.pop("labelBorder")                                    # a W bin's label always has a border
    assert L.bin_label(inv, c)["border"]
    inv.fix_w_bins()
    assert c["labelBorder"] is True
    b["shelf"] = 3                                          # moved shelf: keeps / gets a free W number there
    c["shelf"] = 3
    inv.fix_w_bins()
    assert {M.bin_serial(b), M.bin_serial(c)} == {"A3-W01", "A3-W02"}
    inv.set_w_bin("c", False)
    assert "wBin" not in c and "wNumber" not in c and M.bin_serial(c) == "A3-03"
    # print dialog: W column, border locked on for W bins
    from daedalus.ui.labels_ui import PrintLabelsDialog
    labs = [L.bin_label(inv, x) for x in inv.sorted_locations()]
    dlg = PrintLabelsDialog(labs, None, inv=inv)
    i = next(k for k, x in enumerate(labs) if x["bin_id"] == "c")
    dlg.set_w(i, True)
    assert c.get("wBin") and labs[i]["w_bin"] and labs[i]["title"].startswith(M.bin_serial(c))
    dlg.set_border(i, False)                                # ignored: W bins keep the border
    assert labs[i]["border"]
    dlg.close()


def test_thread_family_and_key_info():
    from daedalus.inventory import model as M
    from daedalus.links import labels as L

    def fp(size, ts, cat="Bolt", head="Hex", length=""):
        return {"name": M.fastener_name(size, ts, head, "", cat, length), "size": size, "threadStandard": ts,
                "category": cat, "headStyle": head, "length": length}
    assert L.thread_family(fp('3/8"', "Imperial UNC", length="1")) == "unc"
    assert L.thread_family(fp('3/8"', "Imperial UNF", length="1")) == "unf"
    assert L.thread_family(fp("M10", "Metric Coarse", length="30")) == "metric"
    assert L.thread_family({"name": '3/8" Flat Washer SAE', "size": '3/8"', "category": "Washer"}) == "imperial"
    assert L.thread_family({"name": "HHCS 3/8-24 x 1"}) == "unf"            # from the name: 24 TPI is UNF
    assert L.thread_family({"name": "HHCS 3/8-16 x 1"}) == "unc"
    assert L.thread_family({"name": "BRACKET, WELDED"}) is None
    assert L.fastener_text(fp('3/8"', "Imperial UNC", length="1-1/2")) == '3/8-16 × 1-1/2"\tHHCS'
    assert L.fastener_text(fp("M10", "Metric Coarse", length="30")) == "M10 × 30mm\tHHCS"
    assert L.fastener_text({"name": '3/8" Flat Washer SAE', "size": '3/8"', "category": "Washer"}) == '3/8"\tFlat Washer'
    assert "SAE" not in L.fastener_text({"name": "Flat washer 3/8 SAE", "category": "Washer"})
    inv = M.Inventory()
    inv.locations = [{"id": "x", "rack": "A", "shelf": 1, "binPosition": 1, "labelBorder": True}]
    inv.parts = [{**fp('1/4"', "Imperial UNC", length="1"), "id": "1", "locationId": "x"},
                 {**fp("M6", "Metric Coarse", length="20"), "id": "2", "locationId": "x"}]
    assert L.bin_label(inv, inv.locations[0])["family"] == "mixed"
    inv.parts.pop()
    lab = L.bin_label(inv, inv.locations[0])
    assert lab["family"] == "unc" and "UNC" not in L.zpl(lab)          # no family tag printed


def test_bin_label_slots():
    """Every bin label has .a / .b / .c: sections where the bin has them, else the parts in order; — when empty."""
    from daedalus.inventory import model as M
    from daedalus.links import labels as L
    inv = M.Inventory()
    inv.locations = [{"id": "x", "rack": "Rack A", "shelf": 2, "binPosition": 7}]
    assert L.bin_label(inv, inv.locations[0])["items"] == ["B:  —", "M:  —", "F:  —"]
    inv.parts = [{"id": str(i), "name": n, "locationId": "x"} for i, n in enumerate(["P1", "P2", "P3", "P4"])]
    lab = L.bin_label(inv, inv.locations[0])
    assert lab["items"] == ["B:  P1", "M:  P2", "F:  P3", "    P4"] and lab["title"].startswith("A2-07")
    assert L.thread_family({"name": "x"}) is None and len(lab["item_families"]) == 4


def test_sections_front_middle_back():
    from daedalus.inventory import model as M
    assert [M.parse_section(x) for x in ("F", "M", "B", "a", "b", "c", "Front", "back", ".M", "x")] == \
        ["a", "b", "c", "a", "b", "c", "a", "c", "b", None]
    inv = M.Inventory()
    inv.locations = [{"id": "s", "rack": "Rack A", "shelf": 1, "binPosition": 2, "sections": True}]
    inv.parts = [{"id": "p", "name": "NUT"}]
    inv.assign_bin(["p"], "s::B")                           # B is back → stored as c
    assert inv.parts[0]["locationId"] == "s::c" and inv.location_label_for("s::c").endswith(".B")
    assert [lab[-2:] for _, lab in inv.location_options()] == [".B", ".M", ".F"]



def test_blank_circles():
    from daedalus.inventory import model as M
    from daedalus.links import labels as L
    inv = M.Inventory()
    inv.locations = [{"id": "x", "rack": "Rack A", "shelf": 1, "binPosition": 1}]
    z = L.zpl(L.bin_label(inv, inv.locations[0]))
    assert z.count("^GC") == 10 and all(",2,B" in ln or ",3,B" in ln for ln in z.splitlines() if "^GC" in ln)


def test_pick_bins_to_print():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from daedalus.inventory import model as M
    from daedalus.links import labels as L
    from daedalus.ui.labels_ui import PrintLabelsDialog
    inv = M.Inventory()
    inv.locations = [{"id": f"b{i}", "rack": "Rack A" if i < 3 else "Rack B", "shelf": 1, "binPosition": i}
                     for i in range(1, 6)]
    inv.parts = [{"id": "w", "name": "Flat washer 3/8", "category": "Washer", "locationId": "b2"}]
    labs = [L.bin_label(inv, x) for x in inv.sorted_locations()]
    d = PrintLabelsDialog(labs, None, inv=inv)
    assert len(d.chosen()) == 5                             # all ticked to start
    d.set_picked(["b2", "b4"])
    assert [x["bin_id"] for x in d.chosen()] == ["b2", "b4"] and "2 labels" in d.windowTitle()
    d.rack.setCurrentIndex(d.rack.findData("Rack B"))
    shown = [i for i in range(5) if not d.bins.isRowHidden(i)]
    assert [labs[i]["bin_id"] for i in shown] == ["b3", "b4", "b5"]
    d.pick_shown(True)
    assert {x["bin_id"] for x in d.chosen()} >= {"b2", "b4", "b5"}
    d.rack.setCurrentIndex(0)
    d.find.setText("washer")
    assert [labs[i]["bin_id"] for i in range(5) if not d.bins.isRowHidden(i)] == ["b2"]
    d.pick_shown(False)
    assert "b2" not in {x["bin_id"] for x in d.chosen()}
    d.close()


def test_qr_links_and_relink(monkeypatch):
    from daedalus.links import labels as L
    assert L.hosted_url().endswith(".github.io/daedalus/shop/")
    monkeypatch.setattr(L, "qr_url", lambda: "")
    lab = {"qr": L.qr_payload("bin", "q6184e2f549e")}
    assert lab["qr"] == "dims:bin:q6184e2f549e"                       # no address: a plain code
    monkeypatch.setattr(L, "qr_url", lambda: "https://x.github.io/daedalus/shop/")
    L.relink([lab])
    assert lab["qr"] == "https://x.github.io/daedalus/shop/#scan=dims:bin:q6184e2f549e"
    assert L.code_from(lab["qr"]) == "dims:bin:q6184e2f549e"
