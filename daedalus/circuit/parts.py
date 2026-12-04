"""The part library. Schematic symbols are drawn in grid units (1 = 2.54 mm, 100 mil) about the part origin, with
y up; pins sit on grid points. Footprints are in millimetres about the part origin, viewed from the top.

Symbol primitives: ("l", x1, y1, x2, y2) line · ("c", cx, cy, r) circle · ("a", cx, cy, r, a0, a1) arc (degrees,
CCW) · ("p", [(x, y), ...], filled) polygon · ("t", x, y, text, size) text ("{ref}" / "{value}" substituted).
Pins: (number, name, x, y, kind) with kind passive | input | output | power_in | power_out | bidir.
"""
from __future__ import annotations

from dataclasses import dataclass, field

GRID = 2.54  # mm per schematic grid unit


@dataclass
class Footprint:
    name: str
    pads: list            # (number, x, y, shape 'round'|'rect'|'oval', w, h, drill mm or 0 for SMD)
    outline: tuple         # courtyard (w, h) centred
    silk: list = field(default_factory=list)      # lines (x1, y1, x2, y2)
    body: dict = field(default_factory=dict)      # 3D: {shape box|cyl|cyl_h, w, d, h, r, color, at:(x,y)}


@dataclass
class PartDef:
    kind: str
    label: str
    prefix: str
    category: str
    symbol: list
    pins: list
    value: str = ""
    footprint: str = ""
    model: str = ""             # simulation element: R C L V I D LED Q M SW OPAMP REG GND NONE
    params: dict = field(default_factory=dict)
    description: str = ""


def _two_pin(body: list, kind, label, prefix, cat, value, fp, model, params=None, desc="", vertical=False):
    pins = [("1", "1", -2, 0, "passive"), ("2", "2", 2, 0, "passive")]
    sym = [("l", -2, 0, -1, 0), ("l", 1, 0, 2, 0)] + body + [("t", 0, 1.1, "{ref}", 0.8), ("t", 0, -1.3, "{value}", 0.8)]
    return PartDef(kind, label, prefix, cat, sym, pins, value, fp, model, params or {}, desc)


RES = [("l", -1, 0, -0.8, 0.35), ("l", -0.8, 0.35, -0.5, -0.35), ("l", -0.5, -0.35, -0.2, 0.35),
       ("l", -0.2, 0.35, 0.1, -0.35), ("l", 0.1, -0.35, 0.4, 0.35), ("l", 0.4, 0.35, 0.7, -0.35),
       ("l", 0.7, -0.35, 1, 0)]
CAP = [("l", -1, 0, -0.2, 0), ("l", 0.2, 0, 1, 0), ("l", -0.2, -0.6, -0.2, 0.6), ("l", 0.2, -0.6, 0.2, 0.6)]
CAPP = [("l", -1, 0, -0.2, 0), ("l", 0.25, 0, 1, 0), ("l", -0.2, -0.6, -0.2, 0.6), ("a", 0.75, 0, 0.5, 130, 230),
        ("t", -0.6, 0.6, "+", 0.6)]
IND = [("a", -0.75, 0, 0.25, 0, 180), ("a", -0.25, 0, 0.25, 0, 180), ("a", 0.25, 0, 0.25, 0, 180),
       ("a", 0.75, 0, 0.25, 0, 180)]
DIODE = [("l", -1, 0, -0.4, 0), ("l", 0.4, 0, 1, 0), ("p", [(-0.4, 0.45), (-0.4, -0.45), (0.4, 0)], True),
         ("l", 0.4, -0.45, 0.4, 0.45)]
LED = DIODE + [("l", 0.1, 0.55, 0.5, 0.95), ("l", 0.35, 0.45, 0.75, 0.85), ("p", [(0.5, 0.95), (0.35, 0.9), (0.45, 0.8)], True),
               ("p", [(0.75, 0.85), (0.6, 0.8), (0.7, 0.7)], True)]
ZENER = DIODE + [("l", 0.4, 0.45, 0.6, 0.6), ("l", 0.4, -0.45, 0.2, -0.6)]
FUSE = [("l", -1, 0, 1, 0), ("p", [(-0.7, 0.25), (0.7, 0.25), (0.7, -0.25), (-0.7, -0.25)], False)]
SW = [("l", -1, 0, -0.6, 0), ("c", -0.55, 0, 0.08), ("l", -0.5, 0.05, 0.5, 0.45), ("c", 0.55, 0, 0.08), ("l", 0.6, 0, 1, 0)]
BTN = [("l", -1, 0, -0.6, 0), ("c", -0.55, 0, 0.08), ("c", 0.55, 0, 0.08), ("l", 0.6, 0, 1, 0), ("l", -0.6, 0.35, 0.6, 0.35),
       ("l", 0, 0.35, 0, 0.75), ("l", -0.25, 0.75, 0.25, 0.75)]
LAMP = [("l", -1, 0, -0.5, 0), ("l", 0.5, 0, 1, 0), ("c", 0, 0, 0.5), ("l", -0.35, -0.35, 0.35, 0.35), ("l", -0.35, 0.35, 0.35, -0.35)]
MOTOR = [("l", -1, 0, -0.6, 0), ("l", 0.6, 0, 1, 0), ("c", 0, 0, 0.6), ("t", 0, -0.15, "M", 0.7)]
SPK = [("l", -1, 0, -0.4, 0), ("l", 0.4, 0, 1, 0), ("p", [(-0.4, 0.25), (0.4, 0.25), (0.4, -0.25), (-0.4, -0.25)], False),
       ("p", [(-0.4, 0.25), (-0.7, 0.7), (0.7, 0.7), (0.4, 0.25)], False)]
XTAL = [("l", -1, 0, -0.4, 0), ("l", 0.4, 0, 1, 0), ("l", -0.4, -0.5, -0.4, 0.5), ("l", 0.4, -0.5, 0.4, 0.5),
        ("p", [(-0.25, 0.4), (0.25, 0.4), (0.25, -0.4), (-0.25, -0.4)], False)]


def _src(sym_inner, kind, label, value, model, params, desc):
    """Vertical two-pin source: pin 1 (+) on top, pin 2 (−) below."""
    pins = [("1", "+", 0, 2, "power_out"), ("2", "-", 0, -2, "power_out")]
    sym = [("l", 0, 2, 0, 0.8), ("l", 0, -0.8, 0, -2), ("c", 0, 0, 0.8)] + sym_inner + \
          [("t", 1.3, 0.4, "{ref}", 0.8), ("t", 1.3, -0.6, "{value}", 0.8)]
    return PartDef(kind, label, "V" if model == "V" else ("I" if model == "I" else "BT"), "Sources", sym, pins, value,
                   "terminal_2", model, params, desc)


def _ic(kind, label, prefix, cat, left, right, value, fp, model, w=4, params=None, desc="", top=(), bottom=()):
    """Rectangular block: pins (number, name, kind) down the left and right sides, plus optional top / bottom."""
    n = max(len(left), len(right), 1)
    h = n + 1
    y0 = h / 2 - 1
    sym = [("p", [(-w / 2, h / 2), (w / 2, h / 2), (w / 2, -h / 2), (-w / 2, -h / 2)], False),
           ("t", 0, h / 2 + 0.6, "{ref}", 0.8), ("t", 0, -h / 2 - 0.9, "{value}", 0.8)]
    pins = []
    for i, (num, name, k) in enumerate(left):
        y = round(y0 - i, 3)
        pins.append((num, name, -w / 2 - 1, y, k))
        sym += [("l", -w / 2 - 1, y, -w / 2, y), ("t", -w / 2 + 0.25, y - 0.15, name, 0.55)]
    for i, (num, name, k) in enumerate(right):
        y = round(y0 - i, 3)
        pins.append((num, name, w / 2 + 1, y, k))
        sym += [("l", w / 2, y, w / 2 + 1, y), ("t", w / 2 - 0.25, y - 0.15, name, 0.55)]
    for i, (num, name, k) in enumerate(top):
        x = -((len(top) - 1) / 2) + i
        pins.append((num, name, x, h / 2 + 1, k))
        sym += [("l", x, h / 2, x, h / 2 + 1)]
    for i, (num, name, k) in enumerate(bottom):
        x = -((len(bottom) - 1) / 2) + i
        pins.append((num, name, x, -h / 2 - 1, k))
        sym += [("l", x, -h / 2, x, -h / 2 - 1)]
    return PartDef(kind, label, prefix, cat, sym, pins, value, fp, model, params or {}, desc)


def _header(n):
    left = [(str(i + 1), str(i + 1), "passive") for i in range(n)]
    return _ic(f"conn_1x{n}", f"Header 1×{n}", "J", "Connectors", left, [], f"1x{n}", f"pinheader_1x{n}", "NONE", w=2,
               desc=f"{n}-pin 2.54 mm header")


BJT_NPN = [("l", -2, 0, -0.5, 0), ("l", -0.5, 0.7, -0.5, -0.7), ("l", -0.5, 0.3, 0.6, 1), ("l", 0.6, 1, 0.6, 2),
           ("l", -0.5, -0.3, 0.6, -1), ("l", 0.6, -1, 0.6, -2), ("p", [(0.6, -1), (0.25, -0.95), (0.42, -0.7)], True),
           ("c", 0, 0, 1.1), ("t", 1.6, 0.4, "{ref}", 0.8), ("t", 1.6, -0.6, "{value}", 0.8)]
BJT_PNP = [("l", -2, 0, -0.5, 0), ("l", -0.5, 0.7, -0.5, -0.7), ("l", -0.5, 0.3, 0.6, 1), ("l", 0.6, 1, 0.6, 2),
           ("l", -0.5, -0.3, 0.6, -1), ("l", 0.6, -1, 0.6, -2), ("p", [(-0.5, 0.3), (-0.1, 0.4), (-0.25, 0.65)], True),
           ("c", 0, 0, 1.1), ("t", 1.6, 0.4, "{ref}", 0.8), ("t", 1.6, -0.6, "{value}", 0.8)]
MOS_N = [("l", -2, 0, -0.6, 0), ("l", -0.6, 0.7, -0.6, -0.7), ("l", -0.35, 0.8, -0.35, -0.8), ("l", -0.35, 0.5, 0.6, 0.5),
         ("l", 0.6, 0.5, 0.6, 2), ("l", -0.35, -0.5, 0.6, -0.5), ("l", 0.6, -0.5, 0.6, -2),
         ("p", [(-0.35, 0), (0.05, 0.2), (0.05, -0.2)], True), ("l", -0.35, 0, 0.6, 0), ("l", 0.6, 0, 0.6, -0.5),
         ("c", 0, 0, 1.1), ("t", 1.6, 0.4, "{ref}", 0.8), ("t", 1.6, -0.6, "{value}", 0.8)]
MOS_P = [("l", -2, 0, -0.6, 0), ("l", -0.6, 0.7, -0.6, -0.7), ("l", -0.35, 0.8, -0.35, -0.8), ("l", -0.35, 0.5, 0.6, 0.5),
         ("l", 0.6, 0.5, 0.6, 2), ("l", -0.35, -0.5, 0.6, -0.5), ("l", 0.6, -0.5, 0.6, -2),
         ("p", [(0.15, 0), (-0.25, 0.2), (-0.25, -0.2)], True), ("l", -0.35, 0, 0.6, 0), ("l", 0.6, 0, 0.6, 0.5),
         ("c", 0, 0, 1.1), ("t", 1.6, 0.4, "{ref}", 0.8), ("t", 1.6, -0.6, "{value}", 0.8)]
OPAMP = [("p", [(-1.5, 1.8), (-1.5, -1.8), (1.8, 0)], False), ("l", -2.5, 1, -1.5, 1), ("l", -2.5, -1, -1.5, -1),
         ("l", 1.8, 0, 2.5, 0), ("l", 0, 1.2, 0, 2), ("l", 0, -1.2, 0, -2), ("t", -1.1, 0.85, "−", 0.7),
         ("t", -1.1, -1.15, "+", 0.7), ("t", 1.6, 1.4, "{ref}", 0.8), ("t", 1.6, -1.6, "{value}", 0.8)]

PARTS: dict[str, PartDef] = {}


def _add(p: PartDef):
    PARTS[p.kind] = p


_add(_two_pin(RES, "resistor", "Resistor", "R", "Passives", "1k", "axial_400", "R", desc="Fixed resistor"))
_add(_two_pin(CAP, "capacitor", "Capacitor", "C", "Passives", "100n", "radial_250", "C", desc="Ceramic / film capacitor"))
_add(_two_pin(CAPP, "capacitor_pol", "Electrolytic capacitor", "C", "Passives", "10u", "radial_250", "C",
              desc="Polarised; pin 1 = +"))
_add(_two_pin(IND, "inductor", "Inductor", "L", "Passives", "10m", "axial_400", "L", desc="Inductor"))
_add(_two_pin(FUSE, "fuse", "Fuse", "F", "Passives", "1A", "axial_400", "R", {"r": 0.05}, "Fuse (simulated as 50 mΩ)"))
_add(_two_pin(XTAL, "crystal", "Crystal", "Y", "Passives", "16MHz", "hc49", "NONE", desc="Quartz crystal (not simulated)"))
_add(_two_pin(DIODE, "diode", "Diode", "D", "Semiconductors", "1N4148", "axial_400", "D",
              {"is": 2.52e-9, "n": 1.752, "rs": 0.568}, "Pin 1 = anode, pin 2 = cathode"))
_add(_two_pin(DIODE, "diode_power", "Rectifier diode", "D", "Semiconductors", "1N4007", "axial_500", "D",
              {"is": 7.0e-9, "n": 1.8, "rs": 0.04}, "1 A rectifier"))
_add(_two_pin(ZENER, "zener", "Zener diode", "D", "Semiconductors", "5V1", "axial_400", "D",
              {"is": 2e-9, "n": 1.7, "rs": 1.0, "bv": 5.1}, "Reverse breakdown at the value voltage"))
for colour, vf, c in (("red", 1.8, "#e03030"), ("green", 2.1, "#30b040"), ("blue", 3.0, "#3070e0"),
                      ("yellow", 2.0, "#e0c020"), ("white", 3.1, "#f4f4f4")):
    _add(_two_pin(LED, f"led_{colour}", f"LED ({colour})", "D", "Semiconductors", colour, "led_5mm", "LED",
                  {"vf": vf, "if": 0.02, "n": 2.0, "rs": 2.0, "color": c}, f"5 mm {colour} LED, Vf ≈ {vf} V at 20 mA"))
_add(_two_pin(SW, "switch", "Switch (SPST)", "SW", "Electromechanical", "SPST", "terminal_2", "SW", {"closed": False},
              "Toggle switch; 'closed' sets its state"))
_add(_two_pin(BTN, "button", "Push button", "SW", "Electromechanical", "PB", "sw_tact_6mm", "SW", {"closed": False},
              "Momentary push button"))
_add(_two_pin(LAMP, "lamp", "Lamp", "LA", "Electromechanical", "12V 5W", "terminal_2", "R", {"r": 28.8},
              "Lamp (simulated as its hot resistance)"))
_add(_two_pin(MOTOR, "motor_dc", "DC motor", "M", "Electromechanical", "12V", "terminal_2", "MOTOR",
              {"r": 2.0, "l": 1e-3}, "DC motor (simulated as winding R + L)"))
_add(_two_pin(SPK, "speaker", "Speaker", "LS", "Electromechanical", "8Ω", "terminal_2", "R", {"r": 8.0}, "Speaker / buzzer"))

_add(PartDef("potentiometer", "Potentiometer", "RV", "Passives",
             RES + [("l", -2, 0, -1, 0), ("l", 1, 0, 2, 0), ("l", 0, 1.5, 0, 0.55), ("p", [(0, 0.45), (-0.2, 0.8), (0.2, 0.8)], True),
                    ("t", 0.9, 1.3, "{ref}", 0.8), ("t", 0, -1.2, "{value}", 0.8)],
             [("1", "1", -2, 0, "passive"), ("2", "W", 0, 2, "passive"), ("3", "3", 2, 0, "passive")],
             "10k", "pot_3", "POT", {"pos": 0.5}, "Wiper position 'pos' 0–1"))

_add(_src([("t", 0, 0.15, "+", 0.6), ("t", 0, -0.55, "−", 0.6)], "vdc", "DC voltage source", "5V", "V",
          {"type": "dc"}, "Ideal DC voltage"))
_add(_src([("a", -0.25, 0, 0.25, 0, 180), ("a", 0.25, 0, 0.25, 180, 360)], "vsin", "Sine source", "SIN(0 1 1k)", "V",
          {"type": "sin", "offset": 0.0, "amp": 1.0, "freq": 1000.0}, "offset, amplitude, frequency"))
_add(_src([("l", -0.45, -0.3, -0.15, -0.3), ("l", -0.15, -0.3, -0.15, 0.3), ("l", -0.15, 0.3, 0.2, 0.3), ("l", 0.2, 0.3, 0.2, -0.3),
           ("l", 0.2, -0.3, 0.45, -0.3)], "vpulse", "Pulse source", "PULSE(0 5 1m)", "V",
          {"type": "pulse", "v1": 0.0, "v2": 5.0, "period": 1e-3, "duty": 0.5, "delay": 0.0, "rise": 1e-6},
          "Square wave: v1, v2, period, duty"))
_add(_src([("l", 0, -0.5, 0, 0.5), ("p", [(0, 0.55), (-0.2, 0.2), (0.2, 0.2)], True)], "idc", "DC current source", "1mA",
          "I", {"type": "dc"}, "Ideal DC current, flowing out of pin 1"))
_add(PartDef("battery", "Battery", "BT", "Sources",
             [("l", 0, 2, 0, 0.35), ("l", 0, -0.35, 0, -2), ("l", -0.8, 0.35, 0.8, 0.35), ("l", -0.4, 0.1, 0.4, 0.1),
              ("l", -0.8, -0.1, 0.8, -0.1), ("l", -0.4, -0.35, 0.4, -0.35), ("t", 1.4, 0.4, "{ref}", 0.8),
              ("t", 1.4, -0.6, "{value}", 0.8), ("t", -0.6, 0.6, "+", 0.6)],
             [("1", "+", 0, 2, "power_out"), ("2", "-", 0, -2, "power_out")], "9V", "terminal_2", "V",
             {"type": "dc", "r": 0.5}, "Battery with 0.5 Ω internal resistance"))
_add(PartDef("gnd", "Ground", "#GND", "Power", [("l", 0, 0, 0, -0.5), ("l", -0.7, -0.5, 0.7, -0.5), ("l", -0.45, -0.75, 0.45, -0.75),
                                               ("l", -0.2, -1, 0.2, -1)],
             [("1", "GND", 0, 0, "power_in")], "GND", "", "GND", {}, "Ground (0 V reference, net GND)"))
for net in ("VCC", "+5V", "+3V3", "+12V", "VBAT"):
    _add(PartDef(f"pwr_{net.lower().replace('+', 'p')}", f"Power {net}", "#PWR", "Power",
                 [("l", 0, 0, 0, 0.6), ("l", -0.5, 0.6, 0.5, 0.6), ("t", 0, 1.0, net, 0.7)],
                 [("1", net, 0, 0, "power_in")], net, "", "NET", {"net": net}, f"Power port: joins net {net}"))

_add(PartDef("npn", "NPN transistor", "Q", "Semiconductors", BJT_NPN,
             [("1", "E", 0.6, -2, "passive"), ("2", "B", -2, 0, "input"), ("3", "C", 0.6, 2, "passive")],
             "2N3904", "to92_ebc", "Q", {"type": "npn", "bf": 300.0, "is": 6.7e-15, "br": 4.0},
             "TO-92, pins E-B-C"))
_add(PartDef("pnp", "PNP transistor", "Q", "Semiconductors", BJT_PNP,
             [("1", "E", 0.6, 2, "passive"), ("2", "B", -2, 0, "input"), ("3", "C", 0.6, -2, "passive")],
             "2N3906", "to92_ebc", "Q", {"type": "pnp", "bf": 200.0, "is": 1.4e-14, "br": 4.0},
             "TO-92, pins E-B-C (emitter on top)"))
_add(PartDef("nmos", "N-channel MOSFET", "Q", "Semiconductors", MOS_N,
             [("1", "G", -2, 0, "input"), ("2", "D", 0.6, 2, "passive"), ("3", "S", 0.6, -2, "passive")],
             "IRLZ44N", "to220_gds", "M", {"type": "n", "vth": 1.5, "k": 25.0, "lambda": 0.01},
             "Logic-level power MOSFET, TO-220 G-D-S"))
_add(PartDef("pmos", "P-channel MOSFET", "Q", "Semiconductors", MOS_P,
             [("1", "G", -2, 0, "input"), ("2", "D", 0.6, -2, "passive"), ("3", "S", 0.6, 2, "passive")],
             "IRF9540", "to220_gds", "M", {"type": "p", "vth": -2.5, "k": 5.0, "lambda": 0.01},
             "Power MOSFET, TO-220 G-D-S (source on top)"))
_add(PartDef("opamp", "Op-amp", "U", "ICs", OPAMP,
             [("2", "IN-", -2.5, 1, "input"), ("3", "IN+", -2.5, -1, "input"), ("1", "OUT", 2.5, 0, "output"),
              ("8", "V+", 0, 2, "power_in"), ("4", "V-", 0, -2, "power_in")],
             "LM358", "dip8", "OPAMP", {"gain": 1e5, "rout": 50.0, "gbw": 1e6},
             "Op-amp: rails from V+ / V−, 1 MHz GBW"))
_add(_ic("reg_7805", "Voltage regulator 78xx", "U", "ICs", [("1", "IN", "power_in")], [("3", "OUT", "power_out")], "7805",
         "to220_igo", "REG", w=4, params={"vout": 5.0, "dropout": 2.0}, desc="Linear regulator (IN-GND-OUT)",
         bottom=[("2", "GND", "power_in")]))
_add(_ic("ne555", "555 timer", "U", "ICs",
         [("2", "TRIG", "input"), ("6", "THR", "input"), ("5", "CV", "input"), ("4", "RST", "input")],
         [("3", "OUT", "output"), ("7", "DIS", "output")], "NE555", "dip8", "NONE", w=4,
         top=[("8", "VCC", "power_in")], bottom=[("1", "GND", "power_in")], desc="555 timer (not simulated)"))
_add(_ic("arduino_uno", "Arduino Uno", "A", "Modules",
         [("D0", "D0/RX", "bidir"), ("D1", "D1/TX", "bidir")] + [(f"D{i}", f"D{i}", "bidir") for i in range(2, 14)],
         [("A0", "A0", "bidir"), ("A1", "A1", "bidir"), ("A2", "A2", "bidir"), ("A3", "A3", "bidir"), ("A4", "A4/SDA", "bidir"),
          ("A5", "A5/SCL", "bidir"), ("5V", "5V", "power_out"), ("3V3", "3V3", "power_out"), ("VIN", "VIN", "power_in"),
          ("GND1", "GND", "power_in"), ("GND2", "GND", "power_in"), ("RST", "RESET", "input"), ("AREF", "AREF", "input"),
          ("IOREF", "IOREF", "power_out")],
         "Uno R3", "arduino_uno", "MCU", w=6, params={"code": "", "pwm": "average"},
         desc="Arduino Uno R3 — runs its program in the simulation (Program… in Properties)"))
_add(_ic("arduino_nano", "Arduino Nano", "A", "Modules",
         [(f"D{i}", f"D{i}", "bidir") for i in range(2, 14)] + [("D0", "D0/RX", "bidir"), ("D1", "D1/TX", "bidir"),
                                                                ("RST1", "RST", "input")],
         [(f"A{i}", f"A{i}", "bidir") for i in range(8)] + [("5V", "5V", "power_out"), ("3V3", "3V3", "power_out"),
                                                           ("VIN", "VIN", "power_in"), ("GND1", "GND", "power_in"),
                                                           ("GND2", "GND", "power_in"), ("AREF", "AREF", "input"),
                                                           ("RST2", "RST", "input")],
         "Nano", "arduino_nano", "MCU", w=5, params={"code": "", "pwm": "average"},
         desc="Arduino Nano — runs its program in the simulation (Program… in Properties)"))
for _n in (2, 3, 4, 6, 8):
    _add(_header(_n))
_add(PartDef("terminal_2", "Screw terminal 2-pin", "J", "Connectors",
             [("p", [(-1, 1.5), (1, 1.5), (1, -1.5), (-1, -1.5)], False), ("l", -2, 0.5, -1, 0.5), ("l", -2, -0.5, -1, -0.5),
              ("t", 0, 1.9, "{ref}", 0.8)],
             [("1", "1", -2, 0.5, "passive"), ("2", "2", -2, -0.5, "passive")], "5.08mm", "terminal_2", "NONE", {},
             "2-way 5.08 mm screw terminal"))

CATEGORIES = ["Passives", "Semiconductors", "ICs", "Sources", "Power", "Electromechanical", "Connectors", "Modules"]


def get(kind: str) -> PartDef:
    if kind not in PARTS:
        raise KeyError(f"No part '{kind}'. Parts: {', '.join(sorted(PARTS))}")
    return PARTS[kind]


def search(text: str = "") -> list[PartDef]:
    t = text.lower().strip()
    return [p for p in PARTS.values() if not t or t in p.kind or t in p.label.lower() or t in p.category.lower()
            or t in p.value.lower() or t in p.description.lower()]


# ------------------------------------------------------------------ footprints (mm, top view)
def _row(n, pitch, x0=0.0, y=0.0, drill=1.0, pad=1.7, square_first=True, numbers=None):
    out = []
    for i in range(n):
        out.append(((numbers or [str(k + 1) for k in range(n)])[i], x0 + i * pitch, y,
                    "rect" if (i == 0 and square_first) else "round", pad, pad, drill))
    return out


def _dip(n, rows=7.62):
    half = n // 2
    pads = []
    for i in range(half):
        pads.append((str(i + 1), -(half - 1) * 1.27 + i * 2.54, -rows / 2, "rect" if i == 0 else "oval", 1.6, 2.0, 0.8))
    for i in range(half):
        pads.append((str(half + i + 1), (half - 1) * 1.27 - i * 2.54, rows / 2, "oval", 1.6, 2.0, 0.8))
    return pads


FOOTPRINTS: dict[str, Footprint] = {
    "axial_400": Footprint("axial_400", [("1", -5.08, 0, "rect", 1.8, 1.8, 0.9), ("2", 5.08, 0, "round", 1.8, 1.8, 0.9)],
                           (12.5, 3.5), [(-3.2, -1.2, 3.2, -1.2), (-3.2, 1.2, 3.2, 1.2), (-3.2, -1.2, -3.2, 1.2), (3.2, -1.2, 3.2, 1.2)],
                           {"shape": "cyl_h", "r": 1.2, "w": 6.3, "h": 1.2, "color": "#d8b47a"}),
    "axial_500": Footprint("axial_500", [("1", -6.35, 0, "rect", 2.0, 2.0, 1.1), ("2", 6.35, 0, "round", 2.0, 2.0, 1.1)],
                           (15, 4), [(-3, -1.5, 3, -1.5), (-3, 1.5, 3, 1.5)],
                           {"shape": "cyl_h", "r": 1.4, "w": 5.2, "h": 1.4, "color": "#303030"}),
    "radial_250": Footprint("radial_250", [("1", -1.25, 0, "rect", 1.6, 1.6, 0.8), ("2", 1.25, 0, "round", 1.6, 1.6, 0.8)],
                            (6.5, 6.5), [], {"shape": "cyl", "r": 2.5, "h": 7.0, "color": "#2a4f9e"}),
    "led_5mm": Footprint("led_5mm", [("1", -1.27, 0, "rect", 1.8, 1.8, 0.9), ("2", 1.27, 0, "round", 1.8, 1.8, 0.9)],
                         (6.5, 6.5), [], {"shape": "led", "r": 2.5, "h": 8.6, "color": "#e03030"}),
    "to92_ebc": Footprint("to92_ebc", _row(3, 2.54, -2.54, 0, 0.8, 1.5, True), (7.5, 4.5), [],
                          {"shape": "box", "w": 4.6, "d": 3.6, "h": 4.6, "color": "#202020"}),
    "to220_gds": Footprint("to220_gds", _row(3, 2.54, -2.54, 0, 1.1, 1.9, True), (10.5, 5), [],
                           {"shape": "to220", "w": 10.2, "d": 4.5, "h": 15.5, "color": "#202020"}),
    "to220_igo": Footprint("to220_igo", _row(3, 2.54, -2.54, 0, 1.1, 1.9, True), (10.5, 5), [],
                           {"shape": "to220", "w": 10.2, "d": 4.5, "h": 15.5, "color": "#202020"}),
    "dip8": Footprint("dip8", _dip(8), (10.5, 11), [], {"shape": "box", "w": 9.8, "d": 6.4, "h": 3.3, "color": "#1c1c1c"}),
    "terminal_2": Footprint("terminal_2", [("1", -2.54, 0, "rect", 2.4, 2.4, 1.3), ("2", 2.54, 0, "round", 2.4, 2.4, 1.3)],
                            (10.2, 8), [], {"shape": "box", "w": 10.2, "d": 7.6, "h": 10.0, "color": "#2a7a3a"}),
    "sw_tact_6mm": Footprint("sw_tact_6mm", [("1", -3.25, 0, "rect", 2.0, 2.0, 1.0), ("2", 3.25, 0, "round", 2.0, 2.0, 1.0)],
                             (7.5, 7.5), [], {"shape": "button", "w": 6.0, "d": 6.0, "h": 5.0, "color": "#303030"}),
    "pot_3": Footprint("pot_3", _row(3, 2.54, -2.54, 0, 1.0, 1.8, True), (10, 10), [],
                       {"shape": "cyl", "r": 4.5, "h": 6.0, "color": "#2858a8"}),
    "hc49": Footprint("hc49", [("1", -2.44, 0, "round", 1.5, 1.5, 0.8), ("2", 2.44, 0, "round", 1.5, 1.5, 0.8)],
                      (11, 5), [], {"shape": "box", "w": 10.8, "d": 4.6, "h": 3.5, "color": "#c8c8c8"}),
}
for _n in (2, 3, 4, 6, 8):
    FOOTPRINTS[f"pinheader_1x{_n}"] = Footprint(
        f"pinheader_1x{_n}", _row(_n, 2.54, -(_n - 1) * 1.27, 0, 1.0, 1.7), (_n * 2.54 + 0.5, 3),
        [], {"shape": "header", "w": _n * 2.54, "d": 2.54, "h": 8.5, "color": "#202020"})


def _arduino_uno():
    # Uno R3 shield headers (approximate, mm from the board's lower-left corner moved to the centre)
    pads = []
    ox, oy = -68.6 / 2, -53.3 / 2
    digital = ["D0", "D1", "D2", "D3", "D4", "D5", "D6", "D7"]
    digital2 = ["D8", "D9", "D10", "D11", "D12", "D13", "GND1", "AREF"]
    for i, n in enumerate(reversed(digital)):
        pads.append((n, ox + 46.0 + i * 2.54, oy + 50.8, "rect" if n == "D0" else "round", 1.7, 1.7, 1.0))
    for i, n in enumerate(reversed(digital2)):
        pads.append((n, ox + 18.1 + i * 2.54, oy + 50.8, "round", 1.7, 1.7, 1.0))
    power = ["IOREF", "RST", "3V3", "5V", "GND2", "GND3", "VIN"]
    for i, n in enumerate(power):
        if n == "GND3":
            continue
        pads.append((n, ox + 28.0 + i * 2.54, oy + 2.5, "round", 1.7, 1.7, 1.0))
    for i in range(6):
        pads.append((f"A{i}", ox + 50.8 + i * 2.54, oy + 2.5, "round", 1.7, 1.7, 1.0))
    return Footprint("arduino_uno", pads, (68.6, 53.3), [(-34.3, -26.65, 34.3, -26.65), (34.3, -26.65, 34.3, 26.65),
                                                          (34.3, 26.65, -34.3, 26.65), (-34.3, 26.65, -34.3, -26.65)],
                     {"shape": "module", "w": 68.6, "d": 53.3, "h": 12.0, "color": "#1a6fa8"})


def _arduino_nano():
    left = [f"D{i}" for i in range(13, 1, -1)] + ["D0", "D1", "RST1"]
    right = [f"A{i}" for i in range(8)] + ["5V", "3V3", "VIN", "GND1", "GND2", "AREF", "RST2"]
    pads = []
    for i, n in enumerate(left):
        pads.append((n, -17.78 + i * 2.54, -7.62, "rect" if i == 0 else "round", 1.7, 1.7, 1.0))
    for i, n in enumerate(right):
        pads.append((n, -17.78 + i * 2.54, 7.62, "round", 1.7, 1.7, 1.0))
    return Footprint("arduino_nano", pads, (43.2, 18.5), [], {"shape": "module", "w": 43.2, "d": 18.0, "h": 8.0,
                                                               "color": "#1a6fa8"})


FOOTPRINTS["arduino_uno"] = _arduino_uno()
FOOTPRINTS["arduino_nano"] = _arduino_nano()


def footprint(name: str) -> Footprint | None:
    return FOOTPRINTS.get(name)
