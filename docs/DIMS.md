<p align="center"><img src="logo.png" width="96" alt="Daedalus logo"></p>

# DIMS — Daedalus Inventory Management System

Parts, stock, projects, production and purchasing, built from the design.

[← Back to the README](../README.md)

---

## Team server

**DIMS team server:** Inventory ▸ Where the data lives ▸ Team server. Paste `supabase/migrations/20261112000000_dims.sql`
into Supabase ▸ SQL Editor (or click *Copy DIMS setup SQL*) — one row per record, stock moved by a database trigger,
roles (admin / editor / floor / viewer, first sign-in is admin), audit trail, row-level security. Old web-app data
imports with one click; servers without the tables keep working in the old single-table mode.

## MRP-lite


- **Part numbers** (Engineering ▸ Part Numbers): the shop structure — `C10` machined part, `C20` sub-assembly /
  weldment, `C30` top-level assembly (letter = product line), `P00`–`P04`… purchased by category, `1000-001`
  purchased material. Type a prefix, get the next free number, reserve a block for a project, then create the
  profile or assign it to a part. Lists every number in use with who created it and when. On the team server the
  database hands numbers out, so two people never get the same one (needs `20261113000000_dims_mrp.sql`).
- **Item profile:** number, description, revision, primary / secondary / alternate vendor with vendor part #,
  price, quoted / last / average lead time, bin, stock, thumbnail, creator, order history, where used.
- **BOM workbench:** build multi-level BOMs from profiled parts (assembly or weldment), level checks
  (a C20 can't sit inside a C10), rolled-up cost; raw material and surface finish per fabricated part.
- **Job order & kit:** explode a build quantity, net of stock, and route each line to who supplies it — one PO
  draft per vendor (Excel with vendor address / contact), logged as part orders, plus a pick list by bin.
- **Material needs:** raw material for open production orders or active projects, for buying and bulk-buy
  comparisons. **Where used:** what each part goes into, shared vs unique.
- **Vendors:** full directory (address, contact, account, terms) — import from Excel; vendor prices import from a
  spreadsheet (e.g. the pricing Google Sheet saved as .xlsx).
- **Time-Phased:** incoming orders by week and where they're going, projected stock with the date each part runs
  short, and the order log (ordered / received / binned / shipped).

## Projects, orders and production
- **Projects:** one table per project, grouped MFG / Purchased / Fasteners / Other; weldments nested with their parts
  (or flat / hidden). Parts inside a project part's BOM — weldment pieces, sub-weldments, assembly parts, any depth —
  belong to that project; a weldment used by several projects is the same part on all of them. **Unassigned** lists
  parts on no project (right-click → Assign to project / + New project…).
- **Project Profile:** 3D preview of the linked STEP / STL (drag to turn, View ▾ / Orient ▾), overall size, weight and
  budget rolled up through the BOM, longest lead, options and what each adds, vendors with open POs, drawing revisions.
- **Project customizer:** pick-one options and add-ons per project. **Orders ▸ + Add…** configures each line: qty per
  unit of the project's top-level MFG parts plus custom options; confirmed orders create demand and production.
- **Production:** production inbox (unread per person), PO checklist by vendor (fasteners, powder coat, zinc,
  purchased), production Gantt and dates, finishing (zinc $/lb × weight, powder-coat quotes).
- **Buy List ▸ Create PO…** (also the Dashboard's company profile card): purchase order PDFs per vendor with your
  company details and logo, PO numbering, editable lines; the parts are marked as ordered. Generic, for any company.
- **Team chat:** team room, direct messages and group chats (members only, enforced on the server); Shift-click
  anything in DIMS to drop a live link to it into the chat; pop the chat out into its own window.
- **Activity log ▸ Updates:** every part profile change (who, when, old → new); parts changed in the last 7 days are
  highlighted.
- **Speed:** team-server saves go up in the background, several records at once, so the window never waits.

## Extras
- **Analytics tab:** usage trends (months of stock left, run-out date, suggested reorder point), cost analysis
  (stock value by type / vendor / category / rack, project cost per unit), vendor price cross-reference (cheapest
  quote, savings per year), production history (date range; completion dates from the team server's audit trail),
  discontinued parts. Every report exports to Excel.
- **Parts:** sort and filter by vendor, part pictures and wireframe thumbnails of 3D models (STL / STEP /
  .daedalus; SolidWorks files show their saved preview), discontinued parts with a replacement (never reordered).
- **Read drawings…** (Parts tab, or File ▸ Read into DIMS… in the PDF window): reads drawing PDFs — title block
  (part number, description, revision, weight, material, finish, drawn by / date, scale), BOM table, revision table
  and notes — straight from the PDF's text (OCR with Tesseract for scans). Each drawing is matched to DIMS by part
  number; for an existing part you tick what to add to its profile, new parts can be created, and the BOM can set a
  weldment's parts.
- **MFG revisions…** checks manufactured parts against their model and drawing files: a higher "Rev" file in the
  folder, a file saved since it was checked in, or a revision letter that doesn't match.
- **Locations ▸ Print binning list:** every bin with its parts and stock, with a blank Count column — print, PDF
  or Excel.
- **Icarus in DIMS:** the ✦ Icarus button opens a chat that reads the inventory and, when asked, records stock,
  counts, orders, projects, production orders, revisions and discontinued parts (each change can be undone). The
  3D workspace's Icarus has the same inventory tools.
- **Tables like a spreadsheet:** drag or double-click column edges, right-click to autofit, resize or hide columns,
  click a header to sort; row height, spacing, grid lines and text size in Settings ▸ DIMS.
- **Report bug** (also Help ▸ Report a bug…): a short form plus system details, sent as an email to the team
  contact, a GitHub issue, or copied / saved with a screenshot. Crashes are saved and offered as a report at the next
  start (Help ▸ Crash reports folder).

## Bins, labels and DIMS Mobile

- **Bins:** Locations lists every rack and bin. Assign fasteners straight to bins (per bin, or every fastener with a
  Bin column). A **locked bin** takes no new parts, on the desktop and on the phone.
- **Labels:** QR part and bin labels; a bin label lists the name of every part in it. Print on Zebra (ZPL), Brother,
  DYMO or any label printer, or on office label sheets (Avery 5163 — 10 per sheet — 5160/5161/5162/5164/5167,
  L7160/L7163/L7165/L7173/L7651), starting part-way into a used sheet.
- **DIMS Mobile** (Tools ▸ Shop floor ▸ DIMS Mobile on your phone): the inventory on a phone or tablet, served from
  your PC over Wi-Fi. Home, Parts with scanning, Build with kits, Buy with reorder / receive / purchase orders, Chat.
  Scanning a label from any phone camera opens the part — with its bin and the projects that use it — or the bin.
  Editors add, edit and delete bins and put, move or remove parts by search or scan; bin counts and put-away of
  received orders.

## Raw material

Turn on **Settings ▸ DIMS ▸ Raw material** to keep plate, bar and tube in stock: a *Raw Material* part type with
material, grade, stock size and unit (lb, kg, ft, in, m, mm, sheet, piece). Quote then shows what each job needs, what's
on hand, what's left after and what's short, prices from stock and can take the material out of inventory. Laser
nesting picks sheets from the same stock.

## Supplier catalogs and quotes

- **Request quotes** (DIMS ▸ Reorder): one email per vendor for the selected parts or everything showing — their part
  numbers and ours, quantities, a reply-by date — generated, not sent. *Open as draft* opens it in Outlook / Mail /
  Thunderbird ready to send with the line list attached (CSV or Excel); *Open in mail* uses a mailto link; *Copy*
  puts it on the clipboard. The template, your signature and RFQ numbering are set once. **Quotes…** enters the
  prices that come back (typed, or read from the vendor's filled-in sheet) into each part's supplier prices and the
  vendor's lead time. Icarus: `dims_rfq`.
- **Catalog lookup** (DIMS ▸ Vendors): a McMaster-Carr part number → description, specifications, price tiers,
  discontinued → suggested replacement and the 3-D model; add it as a DIMS part, put its prices on an existing part,
  or add the STEP to the standard parts library. **Refresh prices** updates every part that buys from McMaster-Carr
  (the reorder quantity picks the price tier) and flags discontinued ones. Uses McMaster-Carr's Product Information
  API, which needs an approved account (client certificate + sign-in, Settings ▸ Suppliers; ask
  eCommerce@mcmaster.com); without it Look up opens the vendor's page. Icarus: `dims_catalog`.
- **Digi-Key and Mouser** look up through their own APIs (Settings ▸ Suppliers: a Digi-Key client ID and secret, a
  Mouser Search API key) with the same Add to DIMS, Update a part and Refresh prices.
- **Misumi, Fastenal, Grainger** (no public API): **Import price file…** reads the CSV / Excel price list your rep
  sends, and every part that buys from that vendor gets its price tiers.
- **Shipment tracking:** tracking numbers on part orders (DIMS ▸ Reorder ▸ Parts On Order ▸ Tracking, or for a whole PO).
  The carrier is recognised from the number: UPS, FedEx, Canada Post, Purolator or DHL. Each number links to the
  carrier's page, and the status and expected delivery come from the UPS, FedEx and Canada Post APIs
  (Settings ▸ Shipping). They show when you receive. Icarus: `dims_tracking`.

## Microsoft 365

**Settings ▸ Microsoft 365:**

- **Teams alerts:** paste a channel's Workflows webhook (Teams ▸ channel ▸ ⋯ ▸ Workflows ▸ *Post to a channel when a
  webhook request is received*) and tick what to announce — a part dropping below its reorder point, a production
  order completed, quotes requested, a part released. Each alert is a card with the details; the same alert isn't
  repeated within a day. *Send test alert* checks the channel.
- **Shared workbook:** paste the OneDrive / SharePoint link of the inventory workbook, sign in with Microsoft
  (a short code at microsoft.com/devicelogin, using your organisation's app registration), then DIMS ▸ Import /
  Export ▸ **Pull from OneDrive** reads it into DIMS and **Push to OneDrive** writes DIMS back — only if nobody
  changed it since the pull (otherwise it asks you to pull first). If the OneDrive app already syncs that folder to
  your PC, Import / Export on the local file does the same with no sign-in.

The webhook address and the sign-in are kept on this PC and never exported with the settings.

## Accounting (QuickBooks Online / Xero)

Off unless turned on in **Settings ▸ Accounting**. Connect signs in through the browser with your organisation's app
(QuickBooks: client ID + secret from developer.intuit.com; Xero: an *Auth code with PKCE* app from developer.xero.com;
redirect URI `http://localhost:8765/callback`). Then:

- **Purchase orders:** saving a PO in DIMS can also create it there — the vendor is matched by name (or created),
  lines go to the item with the part's *QuickBooks part number* (Xero item code), others to the expense account you
  set. Xero POs arrive as drafts.
- **Pull vendors** fills in vendor emails, phones and addresses; **Pull item costs** sets unit costs on parts whose
  QuickBooks part number / Xero item code matches.
