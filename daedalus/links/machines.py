"""CNC machines: send programs to controllers and bring their status back into DIMS production.

Connections (Settings are kept per machine, Tools ▸ Shop floor ▸ Machines…):
  folder    a DNC / network share the control reads (Haas, Fanuc with a data server, Mazak, any PC-based control):
            the program is written there as O####.nc (or the name you choose)
  tcp       raw DNC over Ethernet (a serial-to-Ethernet adapter on the control's RS-232 port, e.g. Moxa / Lantronix):
            the program is streamed as text, % to %
  linuxcnc  LinuxCNC through linuxcncrsh (port 5007): the program is copied to the machine's program folder (a share)
            and loaded; status is read back
  focas     Fanuc FOCAS2 over Ethernet (0i, 16i/18i/21i, 30i/31i/32i with the Ethernet option): the program is
            downloaded into the control's memory and status (mode, running, alarm) is read back. Needs Fanuc's
            Fwlib64.dll (from the FOCAS2 library) — point to it in the machine's settings.

Daedalus never presses Cycle Start: programs are sent and loaded, the operator runs them.
"""
from __future__ import annotations

import ctypes
import re
import socket
import time
from pathlib import Path

from . import LinkError, json_setting, set_json_setting

KINDS = {"folder": "DNC / network folder", "tcp": "Ethernet DNC (serial adapter)", "linuxcnc": "LinuxCNC",
         "focas": "Fanuc FOCAS (Ethernet)"}
O_RE = re.compile(r"^\s*[O:](\d{1,5})", re.M)


def machines() -> list[dict]:
    v = json_setting("machines/list", [])
    return v if isinstance(v, list) else []


def save_machines(lst: list[dict]):
    set_json_setting("machines/list", lst)


def program_number(text: str) -> int | None:
    m = O_RE.search(text or "")
    return int(m.group(1)) if m else None


def prepare(text: str, number: int | None = None, comment: str = "") -> str:
    """Normalise a program for a control: one leading %, O-number line, trailing M30 / %, CR LF line ends
    stripped to LF, no blank lines."""
    lines = [ln.rstrip() for ln in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    lines = [ln for ln in lines if ln.strip() and ln.strip() != "%"]
    has_o = bool(lines) and O_RE.match(lines[0])
    if number is not None:
        o = f"O{int(number):04d}" + (f" ({comment[:30].upper()})" if comment else "")
        lines = [o] + (lines[1:] if has_o else lines)
    elif not has_o:
        raise LinkError("The program has no O-number — give it one")
    if not any(re.search(r"\bM(30|02|2|99)\b", ln) for ln in lines[-3:]):
        lines.append("M30")
    return "%\n" + "\n".join(lines) + "\n%\n"


# ------------------------------------------------------------------ connections
class Machine:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.name = cfg.get("name") or KINDS.get(cfg.get("kind"), "Machine")

    def send(self, program: str, name: str = "") -> str:
        raise NotImplementedError

    def status(self) -> dict:
        return {"ok": True, "state": "unknown", "text": "No status for this connection"}

    def close(self):
        pass


class FolderMachine(Machine):
    def send(self, program, name=""):
        d = Path(self.cfg.get("folder") or "")
        if not str(d) or not d.is_dir():
            raise LinkError(f"{self.name}: the program folder {d or '(not set)'} isn't reachable")
        n = program_number(program)
        fn = name or (f"O{n:04d}" if n is not None else "PROGRAM")
        ext = self.cfg.get("ext") or ".nc"
        out = d / (fn if Path(fn).suffix else fn + ext)
        tmp = out.with_suffix(out.suffix + ".part")
        tmp.write_text(program, encoding="ascii", errors="replace", newline="\r\n" if self.cfg.get("crlf") else "\n")
        tmp.replace(out)
        return str(out)


class TcpMachine(Machine):
    def __init__(self, cfg, connect=socket.create_connection):
        super().__init__(cfg)
        self._connect = connect

    def send(self, program, name=""):
        host, port = self.cfg.get("address", ""), int(self.cfg.get("port") or 4001)
        if not host:
            raise LinkError(f"{self.name}: no address")
        data = program.replace("\n", "\r\n").encode("ascii", "replace")
        try:
            with self._connect((host, port), timeout=10) as s:
                for i in range(0, len(data), 512):         # small blocks: serial adapters buffer little
                    s.sendall(data[i:i + 512])
                    time.sleep(float(self.cfg.get("pace", 0.02)))
        except OSError as e:
            raise LinkError(f"{self.name}: couldn't reach {host}:{port} ({e}) — is the control waiting to read "
                            "(EDIT mode, READ)?") from e
        return f"{host}:{port}"


class LinuxCNC(Machine):
    """linuxcncrsh: line-based text protocol (start it on the machine: linuxcncrsh -p 5007 …)."""

    def __init__(self, cfg, connect=socket.create_connection):
        super().__init__(cfg)
        self._connect = connect
        self._s = None
        self._buf = b""

    def _open(self):
        if self._s is None:
            host, port = self.cfg.get("address", ""), int(self.cfg.get("port") or 5007)
            try:
                self._s = self._connect((host, port), timeout=5)
            except OSError as e:
                raise LinkError(f"{self.name}: couldn't reach linuxcncrsh at {host}:{port} ({e})") from e
            self._cmd(f"hello {self.cfg.get('password') or 'EMC'} daedalus 1.1")
            self._cmd("set enable " + (self.cfg.get("enable") or "EMCTOO"))
        return self._s

    def _line(self) -> str:
        while b"\n" not in self._buf:
            chunk = self._s.recv(4096)
            if not chunk:
                raise LinkError(f"{self.name}: linuxcncrsh closed the connection")
            self._buf += chunk
        ln, _, self._buf = self._buf.partition(b"\n")
        return ln.decode("utf-8", "replace").strip()

    def _cmd(self, c: str) -> str:
        s = self._s
        s.sendall((c + "\r\n").encode())
        r = self._line()
        while r.lower() == c.lower() or not r:             # echo is on by default
            r = self._line()
        if "NAK" in r.upper():
            raise LinkError(f"{self.name}: LinuxCNC refused '{c}': {r}")
        return r

    def get(self, what: str) -> str:
        self._open()
        r = self._cmd(f"get {what}")
        return r.split(None, 1)[1] if " " in r else r

    def send(self, program, name=""):
        d = Path(self.cfg.get("folder") or "")
        if not str(d) or not d.is_dir():
            raise LinkError(f"{self.name}: set the machine's program folder (a share of ~/linuxcnc/nc_files)")
        n = program_number(program)
        fn = (name or (f"O{n:04d}" if n is not None else "daedalus")) + ".ngc"
        (d / fn).write_text(program, encoding="ascii", errors="replace")
        remote = (self.cfg.get("remote_dir") or "~/linuxcnc/nc_files").rstrip("/") + "/" + fn
        self._open()
        self._cmd("set mode auto")
        self._cmd(f"set open {remote}")
        return remote

    def status(self):
        try:
            st = self.get("program_status")
            prog = self.get("program")
            estop = self.get("estop")
        except LinkError as e:
            return {"ok": False, "state": "offline", "text": str(e)}
        state = {"IDLE": "idle", "RUNNING": "running", "PAUSED": "hold"}.get(st.upper(), st.lower())
        return {"ok": True, "state": "estop" if estop.upper() == "ON" else state, "program": prog,
                "text": f"{st} · {Path(prog).name if prog else 'no program'}" + (" · E-STOP" if estop.upper() == "ON"
                                                                                 else "")}

    def close(self):
        if self._s is not None:
            try:
                self._s.sendall(b"quit\r\n")
                self._s.close()
            except OSError:
                pass
            self._s = None


# ------------------------------------------------------------------ Fanuc FOCAS2
EW_OK, EW_BUFFER = 0, 10
FOCAS_ERRORS = {-16: "socket error (wrong IP / port, or the control's FOCAS isn't on)", -15: "DLL missing or wrong",
                -8: "handle error", -1: "busy", 1: "function not supported on this control", 2: "data length error",
                3: "number error", 4: "attribute error", 5: "data error", 6: "option missing", 7: "write protected",
                8: "memory overflow", 9: "parameter error", 10: "buffer full", 11: "path error", 12: "mode error",
                13: "rejected (in edit / running)", 15: "alarm", 16: "stop / emergency"}
AUT = {0: "MDI", 1: "MEM", 2: "—", 3: "EDIT", 4: "HANDLE", 5: "JOG", 6: "TEACH-JOG", 7: "TEACH-HANDLE", 8: "INC",
       9: "REF", 10: "RMT"}
RUN = {0: "reset", 1: "stop", 2: "hold", 3: "running", 4: "running"}


class _ODBST(ctypes.Structure):
    # 0i / 16i / 18i / 21i: dummy[2], aut, run, motion, mstb, emergency, alarm, edit
    # 30i / 31i / 32i: hdck, tmmode, aut, run, motion, mstb, emergency, alarm, edit — same offsets for what we read
    _fields_ = [("d0", ctypes.c_short), ("d1", ctypes.c_short), ("aut", ctypes.c_short), ("run", ctypes.c_short),
                ("motion", ctypes.c_short), ("mstb", ctypes.c_short), ("emergency", ctypes.c_short),
                ("alarm", ctypes.c_short), ("edit", ctypes.c_short)]


class Focas(Machine):
    def __init__(self, cfg, lib=None):
        super().__init__(cfg)
        self._lib = lib
        self._h = None

    def lib(self):
        if self._lib is None:
            dll = self.cfg.get("dll") or "Fwlib64.dll"
            try:
                self._lib = ctypes.WinDLL(dll) if hasattr(ctypes, "WinDLL") else ctypes.CDLL(dll)
            except OSError as e:
                raise LinkError(f"{self.name}: couldn't load {dll} — FOCAS needs Fanuc's Fwlib64.dll (FOCAS2 "
                                "library); set its path in the machine's settings") from e
        return self._lib

    def _check(self, rc, what):
        if rc != EW_OK:
            raise LinkError(f"{self.name}: {what} failed — {FOCAS_ERRORS.get(rc, f'error {rc}')}")

    def handle(self):
        if self._h is None:
            h = ctypes.c_ushort(0)
            rc = self.lib().cnc_allclibhndl3(self.cfg.get("address", "").encode(), ctypes.c_ushort(
                int(self.cfg.get("port") or 8193)), ctypes.c_long(int(self.cfg.get("timeout") or 6)), ctypes.byref(h))
            self._check(rc, "connecting")
            self._h = h
        return self._h

    def send(self, program, name=""):
        lib, h = self.lib(), self.handle()
        body = program.strip().strip("%").strip("\n")
        data = ("\n" + body + "\n%").encode("ascii", "replace")
        self._check(lib.cnc_dwnstart3(h, ctypes.c_short(0)), "starting the download")
        try:
            i = 0
            while i < len(data):
                chunk = data[i:i + 1280]
                n = ctypes.c_long(len(chunk))
                buf = ctypes.create_string_buffer(chunk, len(chunk))
                rc = lib.cnc_download3(h, ctypes.byref(n), buf)
                if rc == EW_BUFFER:
                    time.sleep(0.05)
                    continue
                self._check(rc, "downloading")
                i += max(int(n.value), 0) or len(chunk)
        except BaseException:
            lib.cnc_dwnend3(h)
            raise
        self._check(lib.cnc_dwnend3(h), "finishing the download (does that O-number exist already? delete it "
                                         "or use another)")
        n = program_number(program)
        return f"O{n:04d} in {self.cfg.get('address')}" if n is not None else str(self.cfg.get("address"))

    def status(self):
        try:
            st = _ODBST()
            self._check(self.lib().cnc_statinfo(self.handle(), ctypes.byref(st)), "reading the status")
        except LinkError as e:
            self.close()
            return {"ok": False, "state": "offline", "text": str(e)}
        run = RUN.get(st.run, str(st.run))
        state = "estop" if st.emergency else ("alarm" if st.alarm else ("running" if st.run >= 3 else
                                                                         "hold" if st.run == 2 else "idle"))
        return {"ok": True, "state": state, "mode": AUT.get(st.aut, str(st.aut)), "run": run,
                "text": f"{AUT.get(st.aut, st.aut)} · {run}" + (" · ALARM" if st.alarm else "")
                + (" · E-STOP" if st.emergency else "")}

    def close(self):
        if self._h is not None and self._lib is not None:
            try:
                self._lib.cnc_freelibhndl(self._h)
            except Exception:  # noqa: BLE001
                pass
        self._h = None


def connect(cfg: dict, **kw) -> Machine:
    k = cfg.get("kind")
    if k == "folder":
        return FolderMachine(cfg)
    if k == "tcp":
        return TcpMachine(cfg, **kw)
    if k == "linuxcnc":
        return LinuxCNC(cfg, **kw)
    if k == "focas":
        return Focas(cfg, **kw)
    raise LinkError(f"Unknown machine type {k}")


# ------------------------------------------------------------------ production
def log_send(inv, order_id: str, machine: str, program: str, who: str = "") -> dict | None:
    """Note on a DIMS production order that a program went to a machine; Not Started → In Fab."""
    from ..inventory import model as M
    o = next((x for x in inv.productionOrders if x.get("id") == order_id), None)
    if o is None:
        return None
    if o.get("status") == "Not Started":
        o["status"] = "In Fab"
        o.setdefault("fabStart", M.today())
    o.setdefault("machineLog", []).append({"at": M.now_ms(), "machine": machine, "program": program,
                                           "what": "sent", "by": who or inv.userName or ""})
    return o


class CycleCounter:
    """Feed status() results; counts running → idle transitions as finished cycles."""

    def __init__(self):
        self.last = None
        self.cycles = 0

    def feed(self, st: dict) -> bool:
        s = st.get("state")
        done = self.last == "running" and s == "idle"
        if done:
            self.cycles += 1
        if s in ("running", "idle", "hold"):
            self.last = s
        return done


def log_cycle(inv, order_id: str, machine: str) -> dict | None:
    from ..inventory import model as M
    o = next((x for x in inv.productionOrders if x.get("id") == order_id), None)
    if o is None:
        return None
    o["machineCycles"] = int(o.get("machineCycles") or 0) + 1
    o.setdefault("machineLog", []).append({"at": M.now_ms(), "machine": machine, "what": "cycle complete"})
    return o
