"""Design-tree and presentation data (3.1): folders, favourites, tags, comments and feature descriptions,
dependencies (parents / children), the freeze bar, the design journal and attachments, markups, appearances
(colour, metal / roughness, textures, decals) and scenes. Mixed into Document; persists in doc.ext."""
from __future__ import annotations

import base64
import datetime as _dt
from pathlib import Path

from .features import FeatureError

SCENES = {
    "Studio": {"top": "#f4f6f9", "bottom": "#c9d1db", "floor": False},
    "Plain white": {"top": "#ffffff", "bottom": "#ffffff", "floor": False},
    "Dark": {"top": "#2b2f36", "bottom": "#14161a", "floor": False},
    "Warehouse": {"top": "#d8d2c4", "bottom": "#7d776b", "floor": True},
    "Blueprint": {"top": "#1f4e8c", "bottom": "#123366", "floor": False},
    "Shop floor": {"top": "#e6e2da", "bottom": "#8d8f91", "floor": True},
}
APPEARANCES = {   # name: colour, metallic, roughness, opacity
    "Polished steel": ("#c9ccd1", 1.0, 0.15, 1.0), "Brushed aluminium": ("#d4d7db", 1.0, 0.45, 1.0),
    "Cast iron": ("#5a5c60", 0.8, 0.8, 1.0), "Black anodize": ("#1d1f22", 0.6, 0.4, 1.0),
    "Powder coat (black)": ("#202020", 0.0, 0.6, 1.0), "Powder coat (safety yellow)": ("#f2c200", 0.0, 0.55, 1.0),
    "Zinc plate": ("#b9c2c9", 0.9, 0.35, 1.0), "Brass": ("#c9a344", 1.0, 0.3, 1.0), "Copper": ("#b87333", 1.0, 0.3, 1.0),
    "ABS (white)": ("#f2f2ef", 0.0, 0.5, 1.0), "Nylon (natural)": ("#ece6d3", 0.0, 0.55, 1.0),
    "Rubber": ("#262626", 0.0, 0.95, 1.0), "Glass": ("#cfe7f2", 0.0, 0.05, 0.3), "Wood (maple)": ("#d8b77e", 0.0, 0.7, 1.0),
    "Acrylic (clear)": ("#e8f4fa", 0.0, 0.05, 0.4),
}


class Tree31Mixin:
    # ================================================================ folders, favourites, tags
    def tree_folders(self) -> dict:
        return self.ext.setdefault("folders", {})

    def add_to_folder(self, folder: str, features: list[str], checkpoint=True):
        """Group features in a named folder in the tree (a feature is in one folder at most)."""
        if not folder.strip():
            raise FeatureError("Folder name is empty")
        for n in features:
            self.get(n)
        if checkpoint:
            self.checkpoint()
        fd = self.tree_folders()
        for k in list(fd):
            fd[k] = [n for n in fd[k] if n not in features]
            if not fd[k]:
                del fd[k]
        fd.setdefault(folder, []).extend(features)
        self._emit()

    def dissolve_folder(self, folder: str):
        self.tree_folders().pop(folder, None)
        self._emit()

    def folder_of(self, feature: str) -> str | None:
        return next((k for k, v in self.tree_folders().items() if feature in v), None)

    def favorites(self) -> list[str]:
        return self.ext.setdefault("favorites", [])

    def set_favorite(self, name: str, on=True):
        self.get(name)
        fav = self.favorites()
        if on and name not in fav:
            fav.append(name)
        if not on and name in fav:
            fav.remove(name)
        self._emit()

    def tags(self) -> dict:
        return self.ext.setdefault("tags", {})

    def set_tags(self, name: str, tags: list[str]):
        self.get(name)
        t = sorted({x.strip() for x in tags if x and x.strip()})
        if t:
            self.tags()[name] = t
        else:
            self.tags().pop(name, None)
        self._emit()

    def features_tagged(self, tag: str) -> list[str]:
        return [n for n, t in self.tags().items() if tag in t]

    # ================================================================ comments, descriptions
    def comments(self) -> dict:
        return self.ext.setdefault("comments", {})

    def add_comment(self, target: str, text: str, author: str = "") -> dict:
        """A comment on a feature, component, mate (or '__doc__' for a stand-alone comment)."""
        if not text.strip():
            raise FeatureError("Empty comment")
        c = {"text": text.strip(), "author": author or _user(), "date": _dt.datetime.now().isoformat(timespec="minutes")}
        self.comments().setdefault(target, []).append(c)
        self._emit()
        return c

    def delete_comment(self, target: str, index: int):
        lst = self.comments().get(target) or []
        if not 0 <= index < len(lst):
            raise FeatureError("No such comment")
        lst.pop(index)
        if not lst:
            self.comments().pop(target, None)
        self._emit()

    def all_comments(self) -> list[dict]:
        return [dict(c, target=t, index=i) for t, lst in self.comments().items() for i, c in enumerate(lst)]

    def set_description(self, name: str, text: str):
        self.get(name)
        d = self.ext.setdefault("descriptions", {})
        if text.strip():
            d[name] = text.strip()
        else:
            d.pop(name, None)
        self._emit()

    def description_of(self, name: str) -> str:
        return self.ext.get("descriptions", {}).get(name, "")

    # ================================================================ dependencies
    def parents_of(self, name: str) -> list[str]:
        f = self.get(name)
        names = self._fnames()
        return [r for r in f.references() if r in names]

    def children_of(self, name: str) -> list[str]:
        self.get(name)
        return [g.name for g in self.features if name in g.references()]

    def dependency_tree(self, name: str, depth: int = 6) -> dict:
        def down(n, k):
            return {c: down(c, k - 1) for c in self.children_of(n)} if k else {}

        def up(n, k):
            return {p: up(p, k - 1) for p in self.parents_of(n)} if k else {}
        return {"feature": name, "parents": up(name, depth), "children": down(name, depth)}

    # ================================================================ freeze bar
    def freeze_index(self) -> int | None:
        fz = self.ext.get("freeze")
        if fz is None:
            return None
        try:
            return [f.name for f in self.features].index(fz)
        except ValueError:
            return None

    def set_freeze(self, name: str | None):
        """Freeze the history up to and including `name` (None: thaw): frozen features can't be edited,
        suppressed or deleted, and new features go after them."""
        if name is not None:
            self.get(name)
        self.ext["freeze"] = name
        self._emit()

    def is_frozen(self, name: str) -> bool:
        i = self.freeze_index()
        if i is None:
            return False
        try:
            return [f.name for f in self.features].index(name) <= i
        except ValueError:
            return False

    # ================================================================ design journal, attachments
    def journal(self) -> dict:
        return self.ext.setdefault("journal", {"text": "", "attachments": []})

    def set_journal(self, text: str):
        self.journal()["text"] = text
        self._emit()

    def attach(self, path, embed: bool = False) -> dict:
        """Attach a file to the design binder (linked by path, or embedded when small)."""
        p = Path(path)
        if not p.exists():
            raise FeatureError(f"{p} doesn't exist")
        a = {"name": p.name, "path": str(p.resolve()), "date": _dt.date.today().isoformat()}
        if embed:
            if p.stat().st_size > 5_000_000:
                raise FeatureError("Embed files up to 5 MB; link bigger ones")
            a["data"] = base64.b64encode(p.read_bytes()).decode()
        self.journal()["attachments"].append(a)
        self._emit()
        return {k: v for k, v in a.items() if k != "data"}

    def extract_attachment(self, name: str, dest) -> str:
        a = next((x for x in self.journal()["attachments"] if x["name"] == name), None)
        if a is None:
            raise FeatureError(f"No attachment '{name}'")
        out = Path(dest)
        if out.is_dir():
            out = out / name
        if a.get("data"):
            out.write_bytes(base64.b64decode(a["data"]))
        else:
            out.write_bytes(Path(a["path"]).read_bytes())
        return str(out)

    # ================================================================ markups
    def markups(self) -> list[dict]:
        return self.ext.setdefault("markups", [])

    def add_markup(self, name: str, strokes: list, camera: dict | None = None, image_png: bytes | None = None,
                   note: str = "") -> dict:
        """A markup: freehand strokes [{color, width, pts [[x, y] 0-1 of the view]}] over a saved camera,
        optionally with the screenshot it was drawn on."""
        m = {"name": name, "strokes": strokes, "camera": camera or {}, "note": note,
             "date": _dt.datetime.now().isoformat(timespec="minutes"), "author": _user()}
        if image_png:
            m["image"] = base64.b64encode(image_png).decode()
        lst = self.markups()
        lst[:] = [x for x in lst if x["name"] != name] + [m]
        self._emit()
        return m

    def export_markups(self, folder) -> list[str]:
        """Each markup as a PNG (screenshot + strokes) in folder."""
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QImage, QPainter, QPen
        out = []
        Path(folder).mkdir(parents=True, exist_ok=True)
        for m in self.markups():
            img = QImage()
            if m.get("image"):
                img.loadFromData(base64.b64decode(m["image"]), "PNG")
            if img.isNull():
                img = QImage(1200, 800, QImage.Format_ARGB32)
                img.fill(QColor("white"))
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            for s in m["strokes"]:
                pen = QPen(QColor(s.get("color", "#e0302a")), float(s.get("width", 3)))
                pen.setCapStyle(Qt.RoundCap)
                p.setPen(pen)
                pts = [QPointF(x * img.width(), y * img.height()) for x, y in s["pts"]]
                for a, b in zip(pts, pts[1:]):
                    p.drawLine(a, b)
            p.end()
            fn = Path(folder) / f"{m['name']}.png"
            img.save(str(fn))
            out.append(str(fn))
        return out

    # ================================================================ appearances, scenes
    def appearances(self) -> dict:
        return self.ext.setdefault("appearances", {})

    def set_appearance(self, obj: str, preset: str | None = None, color: str | None = None,
                       metallic: float | None = None, roughness: float | None = None, opacity: float | None = None,
                       texture: str | None = None, decal: dict | None = None, checkpoint=True) -> dict:
        """A component's appearance: a preset (see APPEARANCES), colour, PBR metallic / roughness (0-1),
        opacity, an image texture (box-mapped) and a decal {image, face_near [x,y,z], size [w,h], angle}."""
        self.obj(obj)
        if checkpoint:
            self.checkpoint()
        a = self.appearances().setdefault(obj, {})
        if preset:
            if preset not in APPEARANCES:
                raise FeatureError(f"Appearance: one of {', '.join(APPEARANCES)}")
            col, met, rough, op = APPEARANCES[preset]
            a.update(preset=preset, color=col, metallic=met, roughness=rough, opacity=op)
        for k, v in (("color", color), ("metallic", metallic), ("roughness", roughness), ("opacity", opacity)):
            if v is not None:
                a[k] = v if k == "color" else max(0.0, min(1.0, float(v)))
        if texture is not None:
            if texture and not Path(texture).exists():
                raise FeatureError(f"{texture} doesn't exist")
            a["texture"] = texture or None
        if decal is not None:
            if decal and not Path(decal.get("image", "")).exists():
                raise FeatureError("Decal image not found")
            a["decal"] = decal or None
        if a.get("color"):
            self.obj(obj).color = a["color"]
        if a.get("opacity") is not None:
            self.obj(obj).transparency = round(1.0 - a["opacity"], 3)
        self._emit()
        return a

    def remove_appearances(self, obj: str | None = None):
        if obj:
            self.appearances().pop(obj, None)
        else:
            self.appearances().clear()
        self._emit()

    def set_scene(self, name: str):
        if name not in SCENES:
            raise FeatureError(f"Scene: one of {', '.join(SCENES)}")
        self.ext["scene"] = name
        self._emit()


def _user():
    import getpass
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001
        return ""
