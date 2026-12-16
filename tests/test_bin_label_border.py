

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
    assert c.get("wBin") and labs[i]["w_bin"] and labs[i]["title"] == inv.location_label(c)
    dlg.set_border(i, False)                                # ignored: W bins keep the border
    assert labs[i]["border"]
    dlg.close()
