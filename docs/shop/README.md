# DIMS Mobile

DIMS on a phone or tablet: the same team server, accounts, roles, audit trail and chat as DIMS in Daedalus.
One self-contained page (`index.html`) plus a manifest and an icon. It installs to the home screen and needs no build step.

## What it does

| Tab | What's there |
|---|---|
| **Home** | To reorder / out, open builds, on order and late, unread messages; Scan, Find part, Kits, Receive; due next; latest stock moves; the activity log from the ⋯ menu |
| **Parts** | Search by name, part number, bin, vendor or vendor part number, plus filters; scan a label or barcode |
| **Part page** | Stock, reorder point, open-build need, projects (including parts inside a project's BOM), on order, vendors with prices and lead times, BOM and weldment pieces, where used, recent moves, profile changes |
| **Part actions** | **Use / Receive / Count**; Share in chat; Print label (QR); Edit and Order… for editors |
| **Build** | Production orders: status, finish-by date, history, top level and kit. Projects: options, top-level tree, weight, approx. budget, production. Kits for any project, sorted by bin, with picks logged as usage |
| **Buy** | **Reorder**: same rules as the desktop, grouped by vendor, suggested quantities that count what's on order. **On order**: receive by vendor / PO. **PO**: purchase order with your company profile, printed or saved as PDF, parts marked as ordered, PO number advanced |
| **Chat** | Team room, direct messages and groups (the same rooms as the desktop), with links to parts, projects and builds |

### What each role can do

The server enforces roles; the app only hides what your role can't do.

- **Viewer**: reads everything.
- **Floor**: also records stock moves (use, receive, count, kit picks).
- **Editor / admin**: also edits parts, production status, orders and POs, and sees the update history.

## Put it online (GitHub Pages)

1. On GitHub, open the repository's **Settings ▸ Pages**.
2. Under **Source**, choose **Deploy from a branch**.
3. Pick branch `main` and folder `/docs`, then Save.
4. A minute later the app is at `https://<user>.github.io/<repo>/shop/`.

The page talks to the team server directly. It uses the publishable key, which is safe to publish because row-level security protects the data.

## Install on a phone

- **iPhone**: Safari ▸ Share ▸ **Add to Home Screen**.
- **Android**: Chrome ▸ ⋮ ▸ **Install app**.

Sign in with your DIMS account.

## Notes

- **Scanning**: uses the camera through the browser's barcode detector, with a fallback for iPhone. Part labels carry a QR code (`dims:part:<id>`). Vendor barcodes are matched against part numbers and vendor part numbers.
- **Purchase orders**: use the company profile set in Daedalus ▸ Dashboard ▸ Company profile (name, address, logo, ship-to, footer, PO numbering).
- **Desktop only**: drawing reading, CAD and drawing file links, 3D preview, Excel import/export, BOM Workbench and analytics.
