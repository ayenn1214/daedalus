"""Circuit simulation by modified nodal analysis.

Analyses: 'op' (DC operating point), 'tran' (transient, backward Euler), 'ac' (small-signal sweep about the operating
point). Linear elements are stamped directly; nonlinear ones (diodes, LEDs, BJTs, MOSFETs, op-amps, regulators) give
terminal currents as functions of terminal voltages and are solved by damped Newton–Raphson with a numerical Jacobian.

Element models: R, C, L, V (dc, sin, pulse; battery internal resistance), I, D (Shockley + series R + zener breakdown),
LED (Is from Vf at If), SW (10 mΩ / 1 GΩ), POT (two resistors at the wiper), MOTOR (R + L), Q (Ebers–Moll NPN/PNP),
M (level-1 MOSFET), OPAMP (high gain, output clamped inside the rails, output resistance), REG (78xx: OUT held at
min(Vout, IN − dropout) above GND). Parts with model NONE (ICs, modules, connectors) are skipped with a warning.
"""
from __future__ import annotations

import math

import numpy as np

from .model import Circuit, parse_value

VT = 0.025852          # thermal voltage at 300 K
GMIN = 1e-12


class SimError(RuntimeError):
    pass


def _src_value(p: dict, t: float | None) -> float:
    """Value of a source at time t (None = DC / t = 0)."""
    typ = p.get("type", "dc")
    if typ == "sin":
        off, amp, f = float(p.get("offset", 0)), float(p.get("amp", 1)), float(p.get("freq", 1000))
        return off if t is None else off + amp * math.sin(2 * math.pi * f * t)
    if typ == "pulse":
        v1, v2 = float(p.get("v1", 0)), float(p.get("v2", 5))
        if t is None:
            return v1
        per, duty, dl, tr = float(p.get("period", 1e-3)), float(p.get("duty", 0.5)), float(p.get("delay", 0)), \
            max(float(p.get("rise", 1e-6)), 1e-12)
        if t < dl:
            return v1
        ph = (t - dl) % per
        on = duty * per
        if ph < tr:
            return v1 + (v2 - v1) * ph / tr
        if ph < on:
            return v2
        if ph < on + tr:
            return v2 + (v1 - v2) * (ph - on) / tr
        return v1
    return float(p.get("dc", 0.0))


def _source_params(part) -> dict:
    p = dict(part.prm())
    typ = p.get("type", "dc")
    if typ == "dc":
        p["dc"] = parse_value(part.value, 0.0)
    elif typ == "sin" and str(part.value).upper().startswith("SIN("):
        a = [parse_value(x) for x in part.value[4:].rstrip(")").split()]
        p.update({k: v for k, v in zip(("offset", "amp", "freq"), a)})
    elif typ == "pulse" and str(part.value).upper().startswith("PULSE("):
        a = [parse_value(x) for x in part.value[6:].rstrip(")").split()]
        p.update({k: v for k, v in zip(("v1", "v2", "period"), a)})
    return p


class _Net:
    """Netlist ready for analysis: node indices (GND = -1), linear elements and nonlinear devices."""

    def __init__(self, c: Circuit):
        self.c = c
        nets, pin_net = c._connectivity()
        self.warnings = []
        names = sorted(n for n in nets if n != "GND")
        self.extra = 0
        self.node = {n: i for i, n in enumerate(names)}
        self.node["GND"] = -1
        self.names = names
        self.R, self.C, self.L, self.V, self.I, self.dev = [], [], [], [], [], []
        self.meas = {}                                   # ref -> how to read its current
        self.scale = 1.0                                 # source scaling (operating-point source stepping)
        self.mcus: list = []                             # (Mcu, {pin name: node})
        self.t = 0.0

        def pn(p, pin):
            return self.node[pin_net[(p.ref, pin)]]

        def internal(tag):
            k = f"_{tag}"
            self.node[k] = len(self.names) + self.extra
            self.extra += 1
            return self.node[k]

        for p in c.parts:
            m = p.defn.model
            pr = p.prm()
            if m in ("GND", "NET"):
                continue
            if m == "NONE":
                self.warnings.append(f"{p.ref} ({p.defn.label}) has no simulation model: left out")
                continue
            if m == "R":
                r = float(pr["r"]) if "r" in pr else parse_value(p.value, 1e3)
                self.R.append((p.ref, pn(p, "1"), pn(p, "2"), max(r, 1e-6)))
                self.meas[p.ref] = ("R", len(self.R) - 1)
            elif m == "C":
                self.C.append((p.ref, pn(p, "1"), pn(p, "2"), parse_value(p.value, 1e-7)))
                self.meas[p.ref] = ("C", len(self.C) - 1)
            elif m == "L":
                self.L.append((p.ref, pn(p, "1"), pn(p, "2"), parse_value(p.value, 1e-3)))
                self.meas[p.ref] = ("L", len(self.L) - 1)
            elif m == "MOTOR":
                mid = internal(p.ref + "m")
                self.R.append((p.ref, pn(p, "1"), mid, float(pr.get("r", 2.0))))
                self.L.append((p.ref + ":L", mid, pn(p, "2"), float(pr.get("l", 1e-3))))
                self.meas[p.ref] = ("R", len(self.R) - 1)
            elif m == "SW":
                closed = bool(pr.get("closed"))
                self.R.append((p.ref, pn(p, "1"), pn(p, "2"), 0.01 if closed else 1e9))
                self.meas[p.ref] = ("R", len(self.R) - 1)
            elif m == "POT":
                rt = parse_value(p.value, 1e4)
                pos = min(max(float(pr.get("pos", 0.5)), 0.0), 1.0)
                self.R.append((p.ref + ":a", pn(p, "1"), pn(p, "2"), max(rt * pos, 0.01)))
                self.R.append((p.ref + ":b", pn(p, "2"), pn(p, "3"), max(rt * (1 - pos), 0.01)))
                self.meas[p.ref] = ("R", len(self.R) - 2)
            elif m == "V":
                sp = _source_params(p)
                a, b = pn(p, "1"), pn(p, "2")
                if float(pr.get("r", 0)) > 0:
                    mid = internal(p.ref + "r")
                    self.R.append((p.ref + ":r", mid, a, float(pr["r"])))
                    a = mid
                self.V.append((p.ref, a, b, sp))
                self.meas[p.ref] = ("V", len(self.V) - 1)
            elif m == "I":
                sp = _source_params(p)
                self.I.append((p.ref, pn(p, "1"), pn(p, "2"), sp))
                self.meas[p.ref] = ("I", len(self.I) - 1)
            elif m in ("D", "LED"):
                rs = float(pr.get("rs", 0.5))
                a, k = pn(p, "1"), pn(p, "2")
                n = float(pr.get("n", 1.8))
                if m == "LED":
                    is_ = float(pr.get("if", 0.02)) / math.exp(float(pr.get("vf", 2.0)) / (n * VT))
                else:
                    is_ = float(pr.get("is", 1e-9))
                bv = float(pr.get("bv", 0)) or (parse_value(p.value, 0) if p.kind == "zener" else 0)
                if rs > 0:
                    mid = internal(p.ref + "d")
                    self.R.append((p.ref + ":rs", a, mid, rs))
                    a = mid
                self.dev.append((p.ref, "D", [a, k], {"is": is_, "n": n, "bv": bv}))
                self.meas[p.ref] = ("dev", len(self.dev) - 1, 0)
            elif m == "Q":
                e, b, cc = pn(p, "1"), pn(p, "2"), pn(p, "3")
                self.dev.append((p.ref, "Q", [cc, b, e], {"type": pr.get("type", "npn"), "is": float(pr.get("is", 1e-14)),
                                                          "bf": float(pr.get("bf", 100)), "br": float(pr.get("br", 4))}))
                self.meas[p.ref] = ("dev", len(self.dev) - 1, 0)
            elif m == "M":
                g, d, s = pn(p, "1"), pn(p, "2"), pn(p, "3")
                self.dev.append((p.ref, "M", [d, g, s], {"type": pr.get("type", "n"), "vth": float(pr.get("vth", 2)),
                                                         "k": float(pr.get("k", 1)), "lambda": float(pr.get("lambda", 0.01))}))
                self.meas[p.ref] = ("dev", len(self.dev) - 1, 0)
            elif m == "OPAMP":
                nodes = [pn(p, "3"), pn(p, "2"), pn(p, "1"), pn(p, "8"), pn(p, "4")]   # +, -, out, V+, V-
                self.dev.append((p.ref, "OPAMP", nodes, {"gain": float(pr.get("gain", 1e5)),
                                                         "rout": float(pr.get("rout", 50)),
                                                         "gbw": float(pr.get("gbw", 1e6))}))
                self.meas[p.ref] = ("dev", len(self.dev) - 1, 2)
            elif m == "MCU":
                from .mcu import Mcu, McuError
                pins = {}
                for num, name, *_ in p.defn.pins:
                    key = name.split("/")[0]                     # 'D0/RX' → D0, 'A4/SDA' → A4
                    if key in ("GND", "RESET", "RST", "AREF", "IOREF"):
                        continue
                    pins[key] = pn(p, num)
                try:
                    mc = Mcu(p.ref, pr.get("code", ""), list(pins), pwm=pr.get("pwm", "average"))
                except McuError as e:
                    raise SimError(str(e)) from e
                self.mcus.append((mc, pins))
            elif m == "REG":
                nodes = [pn(p, "1"), pn(p, "2"), pn(p, "3")]
                import re as _re
                mm = _re.search(r"78[A-Z]*(\d\d)", str(p.value))
                vout = (3.3 if mm.group(1) == "33" else float(mm.group(1))) if mm else float(pr.get("vout", 5.0))
                self.dev.append((p.ref, "REG", nodes, {"vout": vout, "drop": float(pr.get("dropout", 2.0)), "r": 0.05}))
                self.meas[p.ref] = ("dev", len(self.dev) - 1, 2)
            else:
                self.warnings.append(f"{p.ref}: model {m} not supported")
        self.n = len(self.names) + self.extra
        self.exp_nodes = sorted({i for _r, k, nodes, _p in self.dev if k in ("D", "Q") for i in nodes if i >= 0})
        self.nb = len(self.V) + len(self.L)
        if self.n == 0:
            raise SimError("Nothing to simulate: place parts and wire them")
        grounded = bool(nets.get("GND"))
        if not grounded:
            raise SimError("No ground: add a GND symbol (the 0 V reference) and wire it to the circuit")

    # ------------------------------------------------------------ device currents
    @staticmethod
    def dev_currents(kind, prm, v):
        """Currents flowing INTO the device at each terminal (sum = 0)."""
        if kind == "D":
            vd = v[0] - v[1]
            nvt = prm["n"] * VT
            i = prm["is"] * (_exp(vd / nvt) - 1)
            if prm.get("bv"):
                i -= prm["is"] * _exp(-(vd + prm["bv"]) / nvt)
            return [i, -i]
        if kind == "Q":
            vc, vb, ve = v
            sgn = 1 if prm["type"] == "npn" else -1
            vbe, vbc = sgn * (vb - ve), sgn * (vb - vc)
            is_, bf, br = prm["is"], prm["bf"], prm["br"]
            ef, er = _exp(vbe / VT) - 1, _exp(vbc / VT) - 1
            ic = is_ * (ef - er) - is_ / br * er
            ib = is_ / bf * ef + is_ / br * er
            ic, ib = sgn * ic, sgn * ib
            return [ic, ib, -(ic + ib)]
        if kind == "M":
            vd, vg, vs = v
            sgn = 1 if prm["type"] == "n" else -1
            vgs, vds = sgn * (vg - vs), sgn * (vd - vs)
            flip = vds < 0
            if flip:
                vgs, vds = vgs - vds, -vds
            vov = vgs - sgn * prm["vth"] if sgn == 1 else vgs + prm["vth"]
            k, lam = prm["k"], prm["lambda"]
            if vov <= 0:
                idr = 1e-12 * vds
            elif vds < vov:
                idr = k * (vov * vds - vds * vds / 2) * (1 + lam * vds)
            else:
                idr = k / 2 * vov * vov * (1 + lam * vds)
            if flip:
                idr = -idr
            idr *= sgn
            return [idr, 0.0, -idr]
        if kind == "OPAMP":
            vp, vn, vo, vcc, vee = v
            hi, lo = vcc - 0.05, vee + 0.05
            if hi <= lo:
                hi, lo = 15.0, -15.0
            u = prm["gain"] * (vp - vn)                          # linear VCVS inside the rails …
            target = lo + _softplus(u - lo) - _softplus(u - hi)  # … with soft clamps 50 mV wide at each rail
            iout = (vo - target) / prm["rout"]                  # into the device at OUT
            # sourcing (iout < 0) draws from V+; sinking (iout > 0) returns to V−
            return [0.0, 0.0, iout, -iout if iout < 0 else 0.0, -iout if iout > 0 else 0.0]
        if kind == "REG":
            vin, vg, vo = v
            tgt = vg + min(prm["vout"], max(vin - vg - prm["drop"], 0.0))
            iout = (vo - tgt) / prm["r"]                         # into the device at OUT
            iin = max(-iout, 0.0) + 5e-3 * (1 if vin - vg > 0.5 else 0)
            return [iin, -(iin + iout), iout]
        raise SimError(kind)

    # ------------------------------------------------------------ assembly
    def _stamp_linear(self, A, z, mode, t, dt, prev, omega=None):
        n = self.n

        def g(a, b, y):
            if a >= 0:
                A[a, a] += y
            if b >= 0:
                A[b, b] += y
            if a >= 0 and b >= 0:
                A[a, b] -= y
                A[b, a] -= y

        def inj(a, b, i):           # current i flowing from a to b through the element (out of a)
            if a >= 0:
                z[a] -= i
            if b >= 0:
                z[b] += i

        for _r, a, b, r in self.R:
            g(a, b, 1.0 / r)
        for k, (_r, a, b, cap) in enumerate(self.C):
            if mode == "ac":
                g(a, b, 1j * omega * cap)
            elif mode == "tran":
                geq = cap / dt
                g(a, b, geq)
                vprev = (prev[a] if a >= 0 else 0) - (prev[b] if b >= 0 else 0)
                inj(a, b, -geq * vprev)
        for k, (_r, a, b, sp) in enumerate(self.I):
            val = 0.0 if mode == "ac" else _src_value(sp, t) * self.scale
            # the source pushes `val` out of pin 1 (+) into the circuit (it flows 2 → 1 inside)
            if a >= 0:
                z[a] += val
            if b >= 0:
                z[b] -= val
        for k, (_r, a, b, sp) in enumerate(self.V):
            row = n + k
            if a >= 0:
                A[a, row] += 1
                A[row, a] += 1
            if b >= 0:
                A[b, row] -= 1
                A[row, b] -= 1
            if mode == "ac":
                z[row] = getattr(self, "ac_src", {}).get(_r, 0.0)
            else:
                z[row] = _src_value(sp, t) * self.scale
        for k, (_r, a, b, ind) in enumerate(self.L):
            row = n + len(self.V) + k
            if a >= 0:
                A[a, row] += 1
                A[row, a] += 1
            if b >= 0:
                A[b, row] -= 1
                A[row, b] -= 1
            if mode == "ac":
                A[row, row] -= 1j * omega * ind
            elif mode == "tran":
                A[row, row] -= ind / dt
                z[row] -= ind / dt * prev[row]
            else:
                A[row, row] -= 1e-9                            # DC: a near-short
        for mc, pins in self.mcus:                            # microcontroller pins: Thevenin drives
            for name, node in pins.items():
                if node < 0:
                    continue
                if name in ("5V", "3V3"):
                    v, r = (5.0 if name == "5V" else 3.3), 0.05
                elif name == "VIN":
                    continue
                else:
                    kind, v = mc.drive(name, t if mode == "tran" else 0.0)
                    if kind == "out":
                        r = 25.0
                    elif kind == "pullup":
                        r = 35e3
                    else:
                        continue
                A[node, node] += 1.0 / r
                if mode != "ac":
                    z[node] += v / r * self.scale
        for i in range(n):
            A[i, i] += GMIN

    def _stamp_devices(self, A, z, x, jac_only=False, omega=None):
        for _r, kind, nodes, prm in self.dev:
            v = np.array([x[i] if i >= 0 else 0.0 for i in nodes], dtype=float)
            i0 = np.array(self.dev_currents(kind, prm, v), dtype=float)
            J = np.zeros((len(nodes), len(nodes)))
            for j in range(len(nodes)):
                if nodes[j] < 0:
                    continue
                h = 1e-6 * max(1.0, abs(v[j]))
                v2 = v.copy()
                v2[j] += h
                J[:, j] = (np.array(self.dev_currents(kind, prm, v2)) - i0) / h
            if omega is not None and kind == "OPAMP":           # AC: single-pole open-loop response (GBW)
                fp = max(float(prm.get("gbw", 1e6)) / max(prm["gain"], 1.0), 1e-3)
                J = J.astype(complex)
                k = 1.0 / (1.0 + 1j * omega / (2 * math.pi * fp))
                J[:, 0] *= k
                J[:, 1] *= k
            for a, ra in enumerate(nodes):
                if ra < 0:
                    continue
                rhs = -(i0[a] - J[a] @ v)
                if not jac_only:
                    z[ra] += rhs
                for b, rb in enumerate(nodes):
                    if rb >= 0:
                        A[ra, rb] += J[a, b]

    def solve_nonlinear(self, mode, t=0.0, dt=1.0, prev=None, x0=None, it=200):
        N = self.n + self.nb
        x = np.zeros(N) if x0 is None else x0.copy()
        prev = np.zeros(N) if prev is None else prev
        for k in range(it):
            A = np.zeros((N, N))
            z = np.zeros(N)
            self._stamp_linear(A, z, mode, t, dt, prev)
            self._stamp_devices(A, z, x)
            try:
                xn = np.linalg.solve(A, z)
            except np.linalg.LinAlgError:
                xn = np.linalg.lstsq(A, z, rcond=None)[0]
            dx = xn[:self.n] - x[:self.n]
            m = np.max(np.abs(dx)) if len(dx) else 0
            if self.exp_nodes:                                # step limiting on junction nodes keeps exponentials tame
                idx = self.exp_nodes
                mj = np.max(np.abs(dx[idx]))
                if mj > 0.5:
                    xn[:self.n] = x[:self.n] + dx * (0.5 / mj)
            if not self.dev:
                return xn
            if m < 1e-7 or (k > 20 and m < 1e-6 * max(1.0, float(np.max(np.abs(xn[:self.n]))))):
                return xn
            x = xn
        raise SimError("The solver did not converge — check for floating parts or impossible connections")

    def op(self):
        amps = [d for d in self.dev if d[1] == "OPAMP"]
        if amps:                                              # gain stepping: high-gain loops converge from low gain
            full = [d[3]["gain"] for d in amps]
            x = None
            try:
                for g in (10.0, 100.0, 1e3, 1e4, None):
                    for d, fg in zip(amps, full):
                        d[3]["gain"] = fg if g is None else min(g, fg)
                    x = self.solve_nonlinear("op", x0=x, it=400)
                return x
            except SimError:
                for d, fg in zip(amps, full):
                    d[3]["gain"] = fg
        try:
            return self.solve_nonlinear("op")
        except SimError:
            pass
        x = None                                              # source stepping: ramp every source up from 10 %
        try:
            for frac in (0.05, 0.1, 0.2, 0.35, 0.5, 0.7, 0.85, 1.0):
                self.scale = frac
                x = self.solve_nonlinear("op", x0=x, it=400)
        finally:
            self.scale = 1.0
        return x

    # ------------------------------------------------------------ results
    def currents(self, x, mode="op", dt=1.0, prev=None, omega=None):
        out = {}
        n = self.n
        V = lambda i: (x[i] if i >= 0 else 0.0)   # noqa: E731
        for ref, meas in self.meas.items():
            kind = meas[0]
            if kind == "R":
                _r, a, b, r = self.R[meas[1]]
                out[ref] = (V(a) - V(b)) / r
            elif kind == "C":
                _r, a, b, cap = self.C[meas[1]]
                if mode == "tran" and prev is not None:
                    out[ref] = cap * ((V(a) - V(b)) - ((prev[a] if a >= 0 else 0) - (prev[b] if b >= 0 else 0))) / dt
                elif mode == "ac":
                    out[ref] = 1j * omega * cap * (V(a) - V(b))
                else:
                    out[ref] = 0.0
            elif kind == "L":
                out[ref] = x[n + len(self.V) + meas[1]]
            elif kind == "V":
                out[ref] = -x[n + meas[1]]                     # current delivered out of pin 1
            elif kind == "I":
                out[ref] = _src_value(self.I[meas[1]][3], None)
            elif kind == "dev":
                _r, dk, nodes, prm = self.dev[meas[1]]
                if mode == "ac":
                    out[ref] = 0.0
                else:
                    v = [V(i) for i in nodes]
                    out[ref] = self.dev_currents(dk, prm, v)[meas[2]] * (-1 if dk in ("OPAMP", "REG") else 1)
        return out

    def sense(self, x):
        for mc, pins in self.mcus:
            for name, node in pins.items():
                mc.volts[name] = float(x[node]) if node >= 0 else 0.0

    def voltages(self, x):
        return {nm: x[i] for nm, i in self.node.items() if not nm.startswith("_") and i >= 0} | {"GND": 0.0}


def _softplus(z, w=0.05):
    return max(z, 0.0) + w * math.log1p(math.exp(-abs(z) / w))


def _exp(a):
    if a > 40:
        return math.exp(40) * (1 + a - 40)
    return math.exp(a)


def simulate(c: Circuit, analysis: str = "op", tstop: float = 0.0, steps: int = 1000, fstart: float = 10.0,
             fstop: float = 1e6, points: int = 60, source: str | None = None) -> dict:
    """Run an analysis. Returns {analysis, warnings, nets, op: {v, i, p}} plus, for tran {t, v, i}, for ac {f, v (complex
    magnitude / phase), source}. Voltages are keyed by net name, currents by part reference."""
    net = _Net(c)
    res = {"analysis": analysis, "warnings": list(net.warnings), "nets": net.names}
    try:
        return _simulate(net, c, res, analysis, tstop, steps, fstart, fstop, points, source)
    finally:
        for mc, _p in net.mcus:
            mc.stop()


def _mcu_report(net) -> dict:
    return {mc.ref: {"serial": [[round(t, 6), line] for t, line in mc.serial[:2000]], "error": mc.error,
                     "pin_modes": dict(mc.mode), "changes": len(mc.events)} for mc, _p in net.mcus}


def _simulate(net, c, res, analysis, tstop, steps, fstart, fstop, points, source):
    if net.mcus:                                              # the circuit as it stands before the program runs
        net.sense(net.op())
    for mc, _p in net.mcus:
        mc.start()                                            # runs setup() up to its first delay / loop pass
    x = net.op()
    if net.mcus:
        net.sense(x)
        for _ in range(3):                                    # let inputs read at t = 0 settle the outputs
            x = net.op()
            net.sense(x)
    v0, i0 = net.voltages(x), net.currents(x)
    power = {}
    for p in c.parts:
        if p.ref in i0 and p.defn.model in ("R", "D", "LED", "SW", "POT", "MOTOR"):
            pins = p.pin_points()
            pn = c.pin_net()
            va, vb = v0.get(pn.get((p.ref, pins[0][0])), 0.0), v0.get(pn.get((p.ref, pins[-1][0])), 0.0)
            power[p.ref] = abs((va - vb) * i0[p.ref])
    res["op"] = {"v": {k: float(v) for k, v in v0.items()}, "i": {k: float(np.real(v)) for k, v in i0.items()},
                 "p": power}
    if analysis == "op":
        if net.mcus:
            res["mcu"] = _mcu_report(net)
        return res
    if analysis == "tran":
        if tstop <= 0:
            tstop = _default_tstop(net)
        dt = tstop / steps
        prev = x.copy()
        ts, vs, is_ = [0.0], {k: [v] for k, v in v0.items()}, {k: [float(np.real(v))] for k, v in i0.items()}
        for s in range(1, steps + 1):
            t = s * dt
            for mc, _p in net.mcus:                            # the programs run up to t, seeing the last voltages
                mc.advance(t)
            xn = net.solve_nonlinear("tran", t=t, dt=dt, prev=prev, x0=prev)
            if net.mcus:
                net.sense(xn)
            vv, ii = net.voltages(xn), net.currents(xn, "tran", dt, prev)
            ts.append(t)
            for k, val in vv.items():
                vs.setdefault(k, []).append(float(val))
            for k, val in ii.items():
                is_.setdefault(k, []).append(float(np.real(val)))
            prev = xn
        res.update(t=ts, v=vs, i=is_, tstop=tstop)
        if net.mcus:
            res["mcu"] = _mcu_report(net)
            res["warnings"] += [f"{r}: {m['error']}" for r, m in res["mcu"].items() if m["error"]]
        return res
    if analysis == "ac":
        srcs = [r for r, _a, _b, sp in net.V]
        if not srcs:
            raise SimError("AC analysis needs a voltage source to drive the circuit")
        src = source or next((r for r, _a, _b, sp in net.V if sp.get("type") == "sin"), srcs[0])
        net.ac_src = {src: 1.0}
        N = net.n + net.nb
        fs = list(np.logspace(math.log10(fstart), math.log10(fstop), points))
        mags, phs = {k: [] for k in net.voltages(x)}, {k: [] for k in net.voltages(x)}
        for f in fs:
            w = 2 * math.pi * f
            A = np.zeros((N, N), dtype=complex)
            z = np.zeros(N, dtype=complex)
            net._stamp_linear(A, z, "ac", 0.0, 1.0, np.zeros(N), omega=w)
            Ad = np.zeros((N, N), dtype=complex)
            zd = np.zeros(N, dtype=complex)
            net._stamp_devices(Ad, zd, x, jac_only=True, omega=w)
            A += Ad
            xa = np.linalg.solve(A, z)
            for k, val in net.voltages(xa).items():
                mags[k].append(float(abs(val)))
                phs[k].append(float(math.degrees(np.angle(val))) if k != "GND" else 0.0)
        res.update(f=fs, v=mags, phase=phs, source=src)
        return res
    raise SimError(f"Unknown analysis '{analysis}' (op, tran, ac)")


def _default_tstop(net) -> float:
    ts = []
    if net.mcus:
        ts.append(2.0)                                        # a program: two seconds of run time
    for _r, _a, _b, sp in net.V:
        if sp.get("type") == "sin":
            ts.append(5.0 / max(float(sp.get("freq", 1000)), 1e-3))
        elif sp.get("type") == "pulse":
            ts.append(5.0 * float(sp.get("period", 1e-3)))
    if not ts:
        taus = []
        for _r, a, b, cap in net.C:
            taus.append(cap * 1e3 * 5)
        ts.append(max(taus) if taus else 1e-3)
    return max(ts)


def spice_lines(c: Circuit) -> str:
    """A SPICE netlist of the circuit (ngspice / LTspice)."""
    pin_net = c.pin_net()
    nn = lambda p, pin: "0" if pin_net[(p.ref, pin)] == "GND" else pin_net[(p.ref, pin)].replace("+", "P")  # noqa: E731
    out = [f"* {c.name} — exported by Daedalus"]
    models = set()
    for p in c.parts:
        m, pr = p.defn.model, p.prm()
        r = p.ref
        if m == "R":
            out.append(f"R{r} {nn(p, '1')} {nn(p, '2')} {pr.get('r', p.value)}")
        elif m == "SW":
            out.append(f"R{r} {nn(p, '1')} {nn(p, '2')} {'10m' if pr.get('closed') else '1G'}")
        elif m == "POT":
            rt = parse_value(p.value, 1e4)
            pos = float(pr.get("pos", 0.5))
            out.append(f"R{r}a {nn(p, '1')} {nn(p, '2')} {max(rt * pos, 0.01):g}")
            out.append(f"R{r}b {nn(p, '2')} {nn(p, '3')} {max(rt * (1 - pos), 0.01):g}")
        elif m == "C":
            out.append(f"C{r} {nn(p, '1')} {nn(p, '2')} {p.value}")
        elif m == "L":
            out.append(f"L{r} {nn(p, '1')} {nn(p, '2')} {p.value}")
        elif m == "MOTOR":
            out.append(f"R{r} {nn(p, '1')} {r}_m {pr.get('r', 2)}")
            out.append(f"L{r} {r}_m {nn(p, '2')} {pr.get('l', 1e-3)}")
        elif m == "V":
            sp = _source_params(p)
            if sp.get("type") == "sin":
                spec = f"SIN({sp['offset']:g} {sp['amp']:g} {sp['freq']:g}) AC 1"
            elif sp.get("type") == "pulse":
                per = float(sp["period"])
                spec = (f"PULSE({sp['v1']:g} {sp['v2']:g} {float(sp.get('delay', 0)):g} {float(sp.get('rise', 1e-6)):g} "
                        f"{float(sp.get('rise', 1e-6)):g} {per * float(sp.get('duty', 0.5)):g} {per:g})")
            else:
                spec = f"DC {sp['dc']:g}"
            out.append(f"V{r} {nn(p, '1')} {nn(p, '2')} {spec}")
        elif m == "I":
            out.append(f"I{r} {nn(p, '2')} {nn(p, '1')} DC {parse_value(p.value):g}")
        elif m in ("D", "LED"):
            mn = f"D_{p.kind}"
            out.append(f"D{r} {nn(p, '1')} {nn(p, '2')} {mn}")
            if m == "LED":
                n = float(pr.get("n", 2))
                is_ = float(pr.get("if", 0.02)) / math.exp(float(pr.get("vf", 2)) / (n * VT))
                models.add(f".model {mn} D(Is={is_:.3g} N={n:g} Rs={pr.get('rs', 2)})")
            else:
                bv = f" BV={pr['bv']}" if pr.get("bv") else ""
                models.add(f".model {mn} D(Is={pr.get('is', 1e-9):.3g} N={pr.get('n', 1.8):g} Rs={pr.get('rs', 0.5)}{bv})")
        elif m == "Q":
            mn = f"Q_{p.value}".replace("-", "_")
            out.append(f"Q{r} {nn(p, '3')} {nn(p, '2')} {nn(p, '1')} {mn}")
            models.add(f".model {mn} {pr.get('type', 'npn').upper()}(Is={pr.get('is', 1e-14):.3g} Bf={pr.get('bf', 100):g} "
                       f"Br={pr.get('br', 4):g})")
        elif m == "M":
            mn = f"M_{p.value}".replace("-", "_")
            out.append(f"M{r} {nn(p, '2')} {nn(p, '1')} {nn(p, '3')} {nn(p, '3')} {mn}")
            typ = "NMOS" if pr.get("type", "n") == "n" else "PMOS"
            models.add(f".model {mn} {typ}(Vto={pr.get('vth', 2):g} Kp={pr.get('k', 1):g} Lambda={pr.get('lambda', 0.01):g})")
        elif m == "OPAMP":
            out.append(f"E{r} {r}_o 0 {nn(p, '3')} {nn(p, '2')} {pr.get('gain', 1e5):g}")
            out.append(f"R{r}o {r}_o {nn(p, '1')} {pr.get('rout', 50):g}")
        elif m == "REG":
            out.append(f"* {r} {p.value}: regulator modelled as a source")
            out.append(f"V{r} {nn(p, '3')} {nn(p, '2')} DC {p.prm().get('vout', 5):g}")
        elif m == "NONE":
            out.append(f"* {r} {p.defn.label} ({p.value}) not modelled")
    out += sorted(models)
    out += [".op", ".end"]
    return "\n".join(out)
