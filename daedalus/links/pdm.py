"""PDM vaults: keep Daedalus parts (and their release packages) checked in to the company vault.

SolidWorks PDM (Professional / Standard)
  COM: ConisioLib.EdmVault (IEdmVault5…). Signs in with your Windows login (LoginAuto — no password stored).
  Parts must be inside the vault's local view (e.g. C:\\<Vault>\\…). Check out (LockFile), check in (UnlockFile, with
  the Daedalus check-in message), add new files (AddFile), get latest (GetFileCopy), undo check-out.

Autodesk Vault (Basic / Professional)
  The Vault client's .NET SDK through pythonnet (pip install pythonnet). Signs in with Windows authentication, or a
  Vault account. A working folder maps to a Vault folder ($/…). Same operations.

With "Check in to the vault too" on, every Daedalus check-in (File ▸ Check in) and release package goes to the vault.
Written against the documented APIs; they could not be run here (no Windows / no vault), so every call is guarded
and errors name the step that failed.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import LinkError, setting

KINDS = {"swpdm": "SolidWorks PDM", "vault": "Autodesk Vault"}


class PdmError(LinkError):
    pass


def _hwnd() -> int:
    return 0


def _inside(path, root) -> bool:
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (ValueError, OSError):
        return False


# ------------------------------------------------------------------ SolidWorks PDM
class SwPdm:
    kind = "swpdm"

    def __init__(self, vault_name: str | None = None, com=None):
        self.name = vault_name or str(setting("pdm/vault", "") or "")
        if not self.name:
            raise PdmError("Set the PDM vault name in Settings ▸ PDM")
        self._v = com
        self.root = ""

    def vault(self):
        if self._v is None:
            if sys.platform != "win32":
                raise PdmError("SolidWorks PDM works on Windows")
            try:
                import win32com.client
                v = win32com.client.Dispatch("ConisioLib.EdmVault")
            except Exception as e:  # noqa: BLE001
                raise PdmError(f"SolidWorks PDM client isn't installed or registered ({e})") from e
            try:
                v.LoginAuto(self.name, _hwnd())
            except Exception as e:  # noqa: BLE001
                raise PdmError(f"Couldn't sign in to vault '{self.name}' with your Windows login ({e})") from e
            self._v = v
        try:
            self.root = str(self._v.RootFolderPath)
        except Exception:  # noqa: BLE001
            pass
        return self._v

    def _file(self, path):
        v = self.vault()
        if self.root and not _inside(path, self.root):
            raise PdmError(f"{Path(path).name} isn't in the vault view ({self.root}) — save it inside the vault "
                           "first")
        try:
            r = v.GetFileFromPath(str(path))
        except Exception as e:  # noqa: BLE001
            raise PdmError(f"PDM couldn't look up {Path(path).name} ({e})") from e
        f, folder = (r if isinstance(r, tuple) else (r, None))
        if folder is None:
            try:
                folder = v.GetFolderFromPath(str(Path(path).parent))
            except Exception:  # noqa: BLE001
                folder = None
        return f, folder

    def status(self, path) -> dict:
        f, _folder = self._file(path)
        if f is None:
            return {"in_vault": False, "text": "Not in the vault yet (Check in adds it)"}
        try:
            locked = bool(f.IsLocked)
            who = f.LockedByUser.Name if locked else ""
            ver = int(f.CurrentVersion)
            state = f.CurrentState.Name
        except Exception as e:  # noqa: BLE001
            raise PdmError(f"PDM: reading the file's state failed ({e})") from e
        mine = locked and who.lower() == os.environ.get("USERNAME", "").lower()
        return {"in_vault": True, "checked_out": locked, "by": who, "mine": mine, "version": ver, "state": state,
                "text": f"Version {ver} · {state} · " + (f"checked out by {who}" if locked else "checked in")}

    def check_out(self, path):
        f, folder = self._file(path)
        if f is None:
            raise PdmError("Not in the vault yet")
        try:
            f.LockFile(folder.ID, _hwnd(), 0)
        except Exception as e:  # noqa: BLE001
            raise PdmError(f"PDM: check out failed ({e})") from e

    def check_in(self, paths, comment: str):
        out = []
        for path in paths:
            f, folder = self._file(path)
            try:
                if f is None:
                    if folder is None:
                        raise PdmError(f"{Path(path).parent} isn't a vault folder")
                    folder.AddFile(_hwnd(), str(path), "", 0)
                    f, folder = self._file(path)
                    out.append(f"added {Path(path).name}")
                if f is not None and f.IsLocked:
                    f.UnlockFile(_hwnd(), comment or "Checked in from Daedalus", 0, None)
                    out.append(f"checked in {Path(path).name}")
            except PdmError:
                raise
            except Exception as e:  # noqa: BLE001
                raise PdmError(f"PDM: check in of {Path(path).name} failed ({e})") from e
        return out

    def undo_check_out(self, path):
        f, _ = self._file(path)
        try:
            f.UndoLockFile(_hwnd(), True)
        except Exception as e:  # noqa: BLE001
            raise PdmError(f"PDM: undo check out failed ({e})") from e

    def get_latest(self, path):
        f, folder = self._file(path)
        if f is None:
            raise PdmError("Not in the vault")
        try:
            f.GetFileCopy(_hwnd(), 0, folder.ID, 0, "")
        except Exception as e:  # noqa: BLE001
            raise PdmError(f"PDM: get latest failed ({e})") from e


# ------------------------------------------------------------------ Autodesk Vault
class AdskVault:
    kind = "vault"

    def __init__(self, conn=None):
        self.server = str(setting("adskvault/server", "") or "")
        self.vault_name = str(setting("adskvault/vault", "") or "")
        self.workdir = str(setting("adskvault/workdir", "") or "")
        self.vault_root = str(setting("adskvault/root", "$") or "$").rstrip("/")
        self._conn = conn
        if conn is None and not (self.server and self.vault_name and self.workdir):
            raise PdmError("Set the Vault server, vault name and working folder in Settings ▸ PDM")

    def conn(self):
        if self._conn is not None:
            return self._conn
        sdk = str(setting("adskvault/sdk", "") or "")
        try:
            import clr  # pythonnet
        except ImportError as e:
            raise PdmError("Autodesk Vault needs pythonnet — Settings ▸ PDM ▸ Install pythonnet "
                           "(or pip install pythonnet)") from e
        try:
            if sdk:
                sys.path.append(sdk)
            clr.AddReference("Autodesk.Connectivity.WebServices")
            clr.AddReference("Autodesk.DataManagement.Client.Framework.Vault")
            from Autodesk.DataManagement.Client.Framework.Vault.Currency.Connections import AuthenticationFlags
            from Autodesk.DataManagement.Client.Framework.Vault.Library import ConnectionManager
        except Exception as e:  # noqa: BLE001
            raise PdmError(f"The Vault client SDK wasn't found ({e}) — set its folder in Settings ▸ PDM") from e
        user, pw = str(setting("adskvault/user", "") or ""), str(setting("adskvault/password", "") or "")
        flags = AuthenticationFlags.Standard if user else AuthenticationFlags.WindowsAuthentication
        res = ConnectionManager.LogIn(self.server, self.vault_name, user, pw, flags, None)
        if not res.Success:
            raise PdmError(f"Vault sign-in failed: {', '.join(str(e) for e in res.ErrorMessages.Values) or 'denied'}")
        self._conn = res.Connection
        return self._conn

    def vault_path(self, path) -> str:
        if not _inside(path, self.workdir):
            raise PdmError(f"{Path(path).name} isn't in the Vault working folder {self.workdir}")
        rel = Path(path).resolve().relative_to(Path(self.workdir).resolve()).as_posix()
        return f"{self.vault_root}/{rel}"

    def _latest(self, path):
        ds = self.conn().WebServiceManager.DocumentService
        files = ds.FindLatestFilesByPaths([self.vault_path(path)])
        f = files[0] if files else None
        return f if f is not None and int(getattr(f, "Id", -1)) > 0 else None

    def status(self, path) -> dict:
        f = self._latest(path)
        if f is None:
            return {"in_vault": False, "text": "Not in the vault yet (Check in adds it)"}
        out = bool(f.CheckedOut)
        return {"in_vault": True, "checked_out": out, "version": int(f.VerNum), "state": str(getattr(
            f.FileLfCyc, "LfCycStateName", "") if getattr(f, "FileLfCyc", None) else ""),
            "text": f"Version {int(f.VerNum)} · " + ("checked out" if out else "checked in")}

    def _iteration(self, f):
        from Autodesk.DataManagement.Client.Framework.Vault.Currency.Entities import FileIteration
        return FileIteration(self.conn(), f)

    def check_out(self, path):
        from Autodesk.DataManagement.Client.Framework.Vault.Settings import AcquireFilesSettings
        f = self._latest(path)
        if f is None:
            raise PdmError("Not in the vault yet")
        s = AcquireFilesSettings(self.conn())
        s.DefaultAcquisitionOption = AcquireFilesSettings.AcquisitionOption.Checkout
        s.AddFileToAcquire(self._iteration(f), s.DefaultAcquisitionOption)
        self.conn().FileManager.AcquireFiles(s)

    def check_in(self, paths, comment: str):
        from Autodesk.DataManagement.Client.Framework.Currency import FilePathAbsolute
        conn, out = self.conn(), []
        for path in paths:
            f = self._latest(path)
            try:
                if f is None:
                    folder_path = self.vault_path(path).rsplit("/", 1)[0]
                    fld = conn.WebServiceManager.DocumentService.GetFolderByPath(folder_path)
                    from Autodesk.DataManagement.Client.Framework.Vault.Currency.Entities import Folder
                    conn.FileManager.AddFile(Folder(conn, fld), comment, None, None, None, False,
                                             FilePathAbsolute(str(path)))
                    out.append(f"added {Path(path).name}")
                elif f.CheckedOut:
                    conn.FileManager.CheckinFile(self._iteration(f), comment, False, None, None, False, None, None,
                                                 False, FilePathAbsolute(str(path)))
                    out.append(f"checked in {Path(path).name}")
            except PdmError:
                raise
            except Exception as e:  # noqa: BLE001
                raise PdmError(f"Vault: check in of {Path(path).name} failed ({e})") from e
        return out

    def undo_check_out(self, path):
        f = self._latest(path)
        if f is not None:
            self.conn().FileManager.UndoCheckoutFile(self._iteration(f), None)

    def get_latest(self, path):
        from Autodesk.DataManagement.Client.Framework.Vault.Settings import AcquireFilesSettings
        f = self._latest(path)
        if f is None:
            raise PdmError("Not in the vault")
        s = AcquireFilesSettings(self.conn())
        s.AddFileToAcquire(self._iteration(f), AcquireFilesSettings.AcquisitionOption.Download)
        self.conn().FileManager.AcquireFiles(s)


def connect(kind: str | None = None):
    k = kind or str(setting("pdm/kind", "") or "")
    if k == "swpdm":
        return SwPdm()
    if k == "vault":
        return AdskVault()
    raise PdmError("Choose your vault in Settings ▸ PDM (SolidWorks PDM or Autodesk Vault)")


def enabled() -> bool:
    v = setting("pdm/auto", False)
    return (v if isinstance(v, bool) else str(v).lower() in ("true", "1")) and bool(setting("pdm/kind", ""))


def files_for(path, entry: dict | None = None) -> list[str]:
    """The part and, after a release, its package files."""
    out = [str(path)]
    for f in (entry or {}).get("package") or []:
        if Path(f).exists():
            out.append(str(f))
    return out


def install_hooks():
    """Daedalus check-in / release → the vault too (Settings ▸ PDM ▸ Check in to the vault too)."""
    from .. import plugins

    def on_check_in(doc=None, path="", version=0, entry=None, **_):
        if enabled():
            try:
                connect().check_in(files_for(path), f"v{version}: {(entry or {}).get('message', '')}")
            except LinkError as e:
                plugins.REG.log.append(f"PDM: {e}")

    def on_release(path="", version=0, letter="", entry=None, **_):
        if enabled():
            try:
                connect().check_in(files_for(path, entry)[1:], f"Rev {letter} release package")
            except LinkError as e:
                plugins.REG.log.append(f"PDM: {e}")
    for ev, fn in (("check_in", on_check_in), ("release", on_release)):
        lst = plugins.REG.handlers.setdefault(ev, [])
        if not any(k == "_pdm" for k, _f in lst):
            lst.append(("_pdm", fn))
