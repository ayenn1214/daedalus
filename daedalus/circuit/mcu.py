"""Simulated microcontroller: an Arduino-style program runs inside the transient simulation.

The program is an Arduino sketch (C/C++ subset: setup()/loop(), int/long/float/bool/byte/unsigned variables,
#define, const, if/else, for, while, do/while, ++/--, compound assignments, functions, arrays) or Python with
setup()/loop(). It runs in lock-step with simulation time: delay()/delayMicroseconds() advance the clock, each pass
through loop() costs 10 µs, and digitalRead()/analogRead() see the circuit's node voltages at that moment.

Pins: OUTPUT drives 0 / 5 V through 25 Ω (40 mA class port); analogWrite() drives the PWM average (or real 490 Hz
PWM with pwm='real'); INPUT is high impedance; INPUT_PULLUP adds 35 kΩ to 5 V. The 5V and 3V3 pins are supplies,
GND pins are the 0 V reference. Serial.print/println go to the serial monitor with time stamps; tone() drives a
square wave.

API: pinMode, digitalWrite, digitalRead, analogWrite, analogRead, delay, delayMicroseconds, millis, micros, map,
constrain, min, max, abs, random, randomSeed, tone, noTone, Serial.begin/print/println, HIGH/LOW, INPUT/OUTPUT/
INPUT_PULLUP, LED_BUILTIN (13), A0–A7.
"""
from __future__ import annotations

import math
import random as _random
import re
import threading

VCC = 5.0
R_OUT = 25.0
R_PULLUP = 35e3
LOOP_COST = 10e-6

EXAMPLES = {
    "Blink": """// Blink the LED on pin 13
void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
}

void loop() {
  digitalWrite(LED_BUILTIN, HIGH);
  delay(500);
  digitalWrite(LED_BUILTIN, LOW);
  delay(500);
}
""",
    "Button → LED": """// Button on pin 2 (to GND, internal pull-up) lights the LED on pin 13
const int buttonPin = 2;
const int ledPin = 13;

void setup() {
  pinMode(buttonPin, INPUT_PULLUP);
  pinMode(ledPin, OUTPUT);
}

void loop() {
  if (digitalRead(buttonPin) == LOW) {
    digitalWrite(ledPin, HIGH);
  } else {
    digitalWrite(ledPin, LOW);
  }
  delay(5);
}
""",
    "Fade (PWM)": """// Fade an LED on PWM pin 9
int brightness = 0;
int step = 15;

void setup() {
  pinMode(9, OUTPUT);
}

void loop() {
  analogWrite(9, brightness);
  brightness += step;
  if (brightness <= 0 || brightness >= 255) {
    step = -step;
  }
  delay(30);
}
""",
    "Analog read → Serial": """// Read a voltage on A0 and print it
void setup() {
  Serial.begin(9600);
}

void loop() {
  int raw = analogRead(A0);
  float volts = raw * 5.0 / 1023.0;
  Serial.print("A0 = ");
  Serial.println(volts);
  delay(100);
}
""",
    "Thermostat (hysteresis)": """// Fan on pin 8 when A0 rises above 3 V, off below 2.5 V
const int fan = 8;
bool on = false;

void setup() {
  pinMode(fan, OUTPUT);
  Serial.begin(9600);
}

void loop() {
  float v = analogRead(A0) * 5.0 / 1023.0;
  if (!on && v > 3.0) { on = true; Serial.println("fan on"); }
  if (on && v < 2.5) { on = false; Serial.println("fan off"); }
  digitalWrite(fan, on ? HIGH : LOW);
  delay(10);
}
""",
}

PWM_PINS = {3, 5, 6, 9, 10, 11}


class McuError(RuntimeError):
    pass


# ------------------------------------------------------------------ Arduino C → Python
_TYPES = r"(?:const\s+|static\s+|volatile\s+|unsigned\s+|signed\s+)*(?:int|long|short|float|double|bool|boolean|byte|char|word|" \
         r"uint8_t|uint16_t|uint32_t|int8_t|int16_t|int32_t|size_t|String|void|auto)(?:\s+long)?\s*\*?"


def _split_statements(src: str) -> list[str]:
    """Tokens: statements ending in ';', '{' and '}' as their own items (outside strings, parens, brackets)."""
    out, cur, depth, i, n = [], "", 0, 0, len(src)
    while i < n:
        ch = src[i]
        if ch in "\"'":
            j = i + 1
            while j < n and src[j] != ch:
                j += 2 if src[j] == "\\" else 1
            cur += src[i:j + 1]
            i = j + 1
            continue
        if ch == "{" and depth == 0 and cur.rstrip().endswith("="):      # array initializer: part of the statement
            j, d = i, 0
            while j < n:
                d += {"{": 1, "}": -1}.get(src[j], 0)
                if d == 0:
                    break
                j += 1
            cur += src[i:j + 1]
            i = j + 1
            continue
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if depth == 0 and ch == ";":
            out.append(cur.strip() + ";")
            cur = ""
        elif depth == 0 and ch in "{}":
            if cur.strip():
                out.append(cur.strip())
            out.append(ch)
            cur = ""
        else:
            cur += ch
        i += 1
    if cur.strip():
        out.append(cur.strip())
    return [s for s in out if s and s != ";"]


def _expr(e: str) -> str:
    e = e.strip()
    e = re.sub(r"\btrue\b", "True", e)
    e = re.sub(r"\bfalse\b", "False", e)
    e = re.sub(r"\bNULL\b", "None", e)
    e = e.replace("&&", " and ").replace("||", " or ")
    e = re.sub(r"!(?!=)", " not ", e)
    e = re.sub(r"\(\s*(?:unsigned\s+)?(?:int|long|float|double|byte|bool|uint8_t|uint16_t|uint32_t|int16_t)\s*\)", "", e)
    e = re.sub(r"(\d+(?:\.\d*)?)[uUlLfF]+\b", r"\1", e)
    e = _ternary(e)
    return e


def _ternary(e: str) -> str:
    """c ? a : b  →  ((a) if (c) else (b)), at any nesting depth (inside calls, after commas)."""
    for _ in range(20):
        q = _find_top(e, "?")
        if q is None:
            return e
        # condition: back to the enclosing '(' or ',' (or the start)
        depth, k = 0, q - 1
        while k >= 0:
            ch = e[k]
            if ch in ")]":
                depth += 1
            elif ch in "([":
                if depth == 0:
                    break
                depth -= 1
            elif ch == "," and depth == 0:
                break
            elif ch == "=" and depth == 0 and (k == 0 or e[k - 1] not in "=!<>") and (k + 1 < len(e) and e[k + 1] != "="):
                break
            k -= 1
        start = k + 1
        colon = _find_top(e, ":", q + 1)
        if colon is None:
            return e
        depth, k = 0, colon + 1
        while k < len(e):
            ch = e[k]
            if ch in "([":
                depth += 1
            elif ch in ")]":
                if depth == 0:
                    break
                depth -= 1
            elif ch == "," and depth == 0:
                break
            k += 1
        cond, a, b = e[start:q].strip(), e[q + 1:colon].strip(), e[colon + 1:k].strip()
        e = e[:start] + f" (({a}) if ({cond}) else ({b}))" + e[k:]
    return e


def _find_top(e: str, ch: str, start: int = 0):
    """Index of ch outside strings (ignoring '::'), or None."""
    i, n = start, len(e)
    while i < n:
        c = e[i]
        if c in "\"'":
            j = i + 1
            while j < n and e[j] != c:
                j += 2 if e[j] == "\\" else 1
            i = j + 1
            continue
        if c == ch and not (ch == ":" and (e[i - 1:i] == ":" or e[i + 1:i + 2] == ":")):
            return i
        i += 1
    return None


def _decl(stmt: str):
    """'int a = 3, b[4] = {1,2,3,4}' → [('a', '3'), ('b', '[1,2,3,4]')], or None if not a declaration."""
    m = re.match(rf"^{_TYPES}\s+(.+)$", stmt)
    if not m or "(" in stmt.split("=")[0]:
        return None
    body = m.group(1).rstrip(";")
    parts, depth, cur = [], 0, ""
    for ch in body:
        if ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    out = []
    for p in parts:
        name, _, val = p.partition("=")
        name = name.strip()
        arr = re.match(r"^(\w+)\s*\[\s*(\w*)\s*\]$", name)
        if arr:
            name = arr.group(1)
            if val.strip():
                val = "[" + val.strip().strip("{}") + "]"
            else:
                val = f"[0] * ({arr.group(2) or 0})"
        elif not val.strip():
            val = "0"
        out.append((name.strip(), _expr(val.strip().strip("{}")) if not val.strip().startswith("[") else val.strip()))
    return out


def translate(c_src: str) -> str:
    """Translate an Arduino sketch (C subset) to Python with setup() / loop()."""
    src = re.sub(r"/\*.*?\*/", "", c_src, flags=re.S)
    src = re.sub(r"//[^\n]*", "", src)
    lines = []
    for ln in src.splitlines():
        m = re.match(r"^\s*#define\s+(\w+)\s+(.+)$", ln)
        if m:
            lines.append(f"{m.group(1)} = {_expr(m.group(2))};")
        elif ln.strip().startswith("#"):
            continue
        else:
            lines.append(ln)
    toks = _split_statements("\n".join(lines))
    out: list[str] = []
    globals_: list[str] = []
    ind = 0
    stack: list[dict] = []          # block info: {"kind", "incr", "do_cond"}
    pending: dict | None = None     # header waiting for its '{' (or a single statement)
    in_func = 0

    def emit(text):
        out.append("    " * ind + text)

    def statement(s: str):
        s = s.rstrip(";").strip()
        if not s:
            return
        if s.startswith("return"):
            emit("return " + _expr(s[6:]) if s[6:].strip() else "return")
            return
        if s in ("break", "continue"):
            if s == "continue" and stack:
                loop = next((b for b in reversed(stack) if b["kind"] in ("for", "while", "do")), None)
                if loop and loop.get("incr"):
                    emit(loop["incr"])
            emit(s)
            return
        d = _decl(s)
        if d is not None:
            for name, val in d:
                emit(f"{name} = {val}")
                if not in_func:
                    globals_.append(name)
            return
        m = re.match(r"^(\w+(?:\[[^\]]+\])?)\s*(\+\+|--)$", s) or re.match(r"^(\+\+|--)\s*(\w+(?:\[[^\]]+\])?)$", s)
        if m:
            name = m.group(1) if m.group(1) not in ("++", "--") else m.group(2)
            op = "+" if "++" in s else "-"
            emit(f"{name} {op}= 1")
            return
        m = re.match(r"^(.+?)\s*(\+=|-=|\*=|/=|%=|\|=|&=|\^=|<<=|>>=)\s*(.+)$", s)
        if m:
            emit(f"{m.group(1)} {m.group(2)} {_expr(m.group(3))}")
            return
        emit(_expr(s))

    def header(s: str) -> dict | None:
        s = s.strip()
        m = re.match(rf"^{_TYPES}\s+(\w+)\s*\(([^)]*)\)$", s)
        if m and not in_func:
            args = [a.strip().split()[-1].lstrip("*&").split("[")[0] for a in m.group(2).split(",")
                    if a.strip() and a.strip() != "void"]
            return {"kind": "def", "text": f"def {m.group(1)}({', '.join(args)}):"}
        m = re.match(r"^(else\s+)?if\s*\((.*)\)$", s, re.S)
        if m:
            return {"kind": "if", "text": f"{'elif' if m.group(1) else 'if'} {_expr(m.group(2))}:"}
        if s == "else":
            return {"kind": "else", "text": "else:"}
        m = re.match(r"^while\s*\((.*)\)$", s, re.S)
        if m:
            return {"kind": "while", "text": f"while {_expr(m.group(1))}:"}
        m = re.match(r"^for\s*\((.*)\)$", s, re.S)
        if m:
            parts = [p.strip() for p in m.group(1).split(";")]
            if len(parts) != 3:
                raise McuError(f"Can't read this for loop: {s}")
            init, cond, inc = parts
            pre = []
            if init:
                d = _decl(init)
                pre = [f"{n} = {v}" for n, v in d] if d else [_expr(init)]
            incm = re.match(r"^(\w+)\s*(\+\+|--)$", inc) or re.match(r"^(\+\+|--)\s*(\w+)$", inc)
            if incm:
                nm = incm.group(1) if incm.group(1) not in ("++", "--") else incm.group(2)
                incr = f"{nm} {'+' if '++' in inc else '-'}= 1"
            elif inc:
                mm = re.match(r"^(.+?)\s*(\+=|-=|\*=|/=)\s*(.+)$", inc)
                incr = f"{mm.group(1)} {mm.group(2)} {_expr(mm.group(3))}" if mm else _expr(inc)
            else:
                incr = ""
            return {"kind": "for", "pre": pre, "text": f"while {_expr(cond) or 'True'}:", "incr": incr}
        if s == "do":
            return {"kind": "do", "text": "while True:"}
        return None

    i = 0
    while i < len(toks):
        t = toks[i]
        if t == "{":
            h = pending or {"kind": "block", "text": "if True:"}
            pending = None
            for pre in h.get("pre", []):
                emit(pre)
            emit(h["text"])
            if h["kind"] == "def":
                in_func += 1
                emit("    global " + ", ".join(globals_) if globals_ else "    pass")
            stack.append(h)
            ind += 1
        elif t == "}":
            h = stack.pop() if stack else {"kind": "block"}
            if h.get("incr"):
                emit(h["incr"])
            if h["kind"] == "do":
                # the next token is 'while (cond);'
                nxt = toks[i + 1] if i + 1 < len(toks) else ""
                m = re.match(r"^while\s*\((.*)\)\s*;$", nxt, re.S)
                if m:
                    emit(f"if not ({_expr(m.group(1))}): break")
                    i += 1
            emit("pass")
            ind -= 1
            if h["kind"] == "def":
                in_func -= 1
        else:
            h = header(t)
            if h:
                pending = h
            else:
                # a header followed by a single statement on the same token: 'if (x) y;'
                m = re.match(r"^((?:else\s+)?if\s*\(.*?\)|else|while\s*\(.*?\)|for\s*\(.*?\))\s+(.+;)$", t, re.S)
                hh = None
                if m:
                    hdr = m.group(1)
                    # balance parentheses for the header
                    depth, cut = 0, None
                    for k, ch in enumerate(t):
                        if ch == "(":
                            depth += 1
                        elif ch == ")":
                            depth -= 1
                            if depth == 0:
                                cut = k + 1
                                break
                    if t.startswith("else") and not t.startswith("else if"):
                        hdr, rest = "else", t[4:].strip()
                    elif cut:
                        hdr, rest = t[:cut], t[cut:].strip()
                    else:
                        rest = m.group(2)
                    hh = header(hdr)
                if hh:
                    for pre in hh.get("pre", []):
                        emit(pre)
                    emit(hh["text"])
                    ind += 1
                    statement(rest)
                    if hh.get("incr"):
                        emit(hh["incr"])
                    ind -= 1
                elif pending is not None:          # braceless body: one statement
                    emit(pending["text"])
                    ind += 1
                    statement(t)
                    if pending.get("incr"):
                        emit(pending["incr"])
                    ind -= 1
                    pending = None
                else:
                    statement(t)
        i += 1
    py = "\n".join(out) + "\n"
    return py


# ------------------------------------------------------------------ runner
class _Serial:
    def __init__(self, mcu):
        self.mcu = mcu
        self.buf = ""

    def begin(self, *_a):
        pass

    def _fmt(self, v, digits=2):
        if isinstance(v, float):
            return f"{v:.{int(digits)}f}"
        if isinstance(v, bool):
            return "1" if v else "0"
        return str(v)

    def print(self, v="", digits=2):
        self.buf += self._fmt(v, digits)

    def println(self, v="", digits=2):
        self.buf += self._fmt(v, digits)
        self.mcu.serial.append((self.mcu.t, self.buf))
        self.buf = ""

    def available(self):
        return 0

    def read(self):
        return -1

    def write(self, v):
        self.print(v)


class _Stop(Exception):
    pass


class Mcu:
    """One running program. The simulator calls step(t) before solving each time point and feeds node voltages back
    with sense(volts); pin_state(name) gives the drive of each pin."""

    def __init__(self, ref: str, code: str, pins: list[str], analog_count: int = 6, pwm: str = "average"):
        self.ref = ref
        self.code = code or ""
        self.pins = pins
        self.pwm_mode = pwm
        self.mode: dict[str, str] = {}
        self.level: dict[str, float] = {}           # driven voltage for OUTPUT pins (PWM average or 0/5)
        self.pwm: dict[str, float] = {}             # duty 0–1 for pins on analogWrite
        self.tone: dict[str, float] = {}
        self.volts: dict[str, float] = {}           # sensed node voltages
        self.serial: list = []
        self.t = 0.0
        self.wake = 0.0
        self.error = None
        self.events: list = []                      # (t, pin, value)
        self.analog_count = analog_count
        self._go = threading.Event()
        self._blocked = threading.Event()
        self._stop = False
        self._thread = None
        self._iterations = 0
        self.t_target = 0.0
        self._spins = 0
        self.py = self._compile()

    # --------------------------------------------------- program
    def _compile(self) -> str:
        code = self.code
        if not code.strip():
            return "def setup():\n    pass\ndef loop():\n    delay(1000)\n"
        if re.search(r"^\s*def\s+(setup|loop)\s*\(", code, re.M):
            return code
        try:
            py = translate(code)
            compile(py, f"<{self.ref} sketch>", "exec")
            return py
        except SyntaxError as e:
            raise McuError(f"{self.ref}: couldn't translate the sketch (line {e.lineno} of the translation: "
                           f"{(e.text or '').strip()})") from e

    def _env(self):
        m = self
        pinname = self._pin_name

        def pinMode(p, mode):
            m.mode[pinname(p)] = mode
            if mode != "OUTPUT":
                m.level.pop(pinname(p), None)

        def digitalWrite(p, v):
            n = pinname(p)
            if m.mode.get(n) != "OUTPUT":             # writing HIGH to an input turns the pull-up on (AVR)
                if m.mode.get(n, "INPUT") == "INPUT" and v:
                    m.mode[n] = "INPUT_PULLUP"
                    return
                if m.mode.get(n) == "INPUT_PULLUP" and not v:
                    m.mode[n] = "INPUT"
                    return
            m.pwm.pop(n, None)
            m.level[n] = VCC if v else 0.0
            m.events.append((m.t, n, m.level[n]))

        def digitalRead(p):
            n = pinname(p)
            if m.mode.get(n) == "OUTPUT":
                return 1 if m.level.get(n, 0) > VCC / 2 else 0
            return 1 if m.volts.get(n, 0.0) > VCC * 0.5 else 0

        def analogWrite(p, v):
            n = pinname(p)
            duty = max(0.0, min(1.0, float(v) / 255.0))
            m.mode[n] = "OUTPUT"
            if duty in (0.0, 1.0):
                m.pwm.pop(n, None)
            else:
                m.pwm[n] = duty
            m.level[n] = VCC * duty
            m.events.append((m.t, n, m.level[n]))

        def analogRead(p):
            n = pinname(p if not isinstance(p, int) or p >= 14 or p < 0 else f"A{p}")
            return int(max(0, min(1023, round(m.volts.get(n, 0.0) / VCC * 1023))))

        def delay(ms):
            m._sleep(max(float(ms), 0.0) * 1e-3)

        def delayMicroseconds(us):
            m._sleep(max(float(us), 0.0) * 1e-6)

        def millis():
            return int(m.t * 1000)

        def micros():
            return int(m.t * 1e6)

        def map_(x, a, b, c, d):
            return (x - a) * (d - c) // (b - a) + c if all(isinstance(v, int) for v in (x, a, b, c, d)) else \
                (x - a) * (d - c) / (b - a) + c

        def constrain(x, a, b):
            return max(a, min(b, x))

        rnd = _random.Random(0)

        def random_(a, b=None):
            return rnd.randrange(0, a) if b is None else rnd.randrange(a, b)

        def randomSeed(s):
            rnd.seed(s)

        def tone(p, f, dur=None):
            m.tone[pinname(p)] = float(f)
            m.mode[pinname(p)] = "OUTPUT"

        def noTone(p):
            m.tone.pop(pinname(p), None)
            m.level[pinname(p)] = 0.0

        env = {"pinMode": pinMode, "digitalWrite": digitalWrite, "digitalRead": digitalRead,
               "analogWrite": analogWrite, "analogRead": analogRead, "delay": delay,
               "delayMicroseconds": delayMicroseconds, "millis": millis, "micros": micros, "map": map_,
               "constrain": constrain, "random": random_, "randomSeed": randomSeed, "tone": tone, "noTone": noTone,
               "Serial": _Serial(m), "HIGH": 1, "LOW": 0, "INPUT": "INPUT", "OUTPUT": "OUTPUT",
               "INPUT_PULLUP": "INPUT_PULLUP", "LED_BUILTIN": 13, "PI": math.pi, "abs": abs, "min": min, "max": max,
               "round": round, "int": int, "float": float, "bool": bool, "range": range, "len": len,
               "sqrt": math.sqrt, "pow": pow, "sin": math.sin, "cos": math.cos, "print": lambda *a: None,
               "True": True, "False": False, "None": None}
        for i in range(8):
            env[f"A{i}"] = 14 + i
        env["__builtins__"] = {"range": range, "len": len, "abs": abs, "min": min, "max": max, "int": int,
                               "float": float, "round": round, "str": str, "bool": bool, "Exception": Exception,
                               "isinstance": isinstance, "list": list, "dict": dict, "tuple": tuple}
        return env

    def _pin_name(self, p) -> str:
        if isinstance(p, str):
            return p if p.startswith(("D", "A")) else f"D{p}"
        p = int(p)
        if p >= 14:
            return f"A{p - 14}"
        return f"D{p}"

    def _trace(self, frame, event, arg):
        """Line watchdog for the program's own code: stop requests and endless loops without delay()."""
        if event == "call":
            return self._trace if frame.f_code.co_filename == f"<{self.ref} program>" else None
        if event == "line":
            self._lines += 1
            if self._stop:
                raise _Stop()
            if self._lines > 3_000_000:
                raise McuError("the program runs without delay() and never lets time pass (an endless loop?)")
        return self._trace

    def _run(self):
        import sys
        self._lines = 0
        sys.settrace(self._trace)
        try:
            env = self._env()
            exec(compile(self.py, f"<{self.ref} program>", "exec"), env)      # the user's own sketch  # noqa: S102
            setup, loop = env.get("setup"), env.get("loop")
            if not callable(loop):
                raise McuError("The program needs a loop() function")
            if callable(setup):
                setup()
            while not self._stop:
                loop()
                self._iterations += 1
                self._sleep(LOOP_COST)
        except _Stop:
            pass
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"
        finally:
            sys.settrace(None)
            self.wake = float("inf")
            self._blocked.set()

    def _sleep(self, dt):
        if self._stop:
            raise _Stop()
        self._lines = 0
        self.wake = self.t + dt
        if self.wake <= self.t_target:                 # still inside the current step: keep running
            self.t = self.wake
            self._spins += 1
            if self._spins > 200000:
                raise McuError("loop() runs without delay faster than the simulation can follow")
            return
        self._blocked.set()
        self._go.wait()
        self._go.clear()
        if self._stop:
            raise _Stop()
        self.t = self.wake

    def start(self):
        self.t_target = 0.0
        self._spins = 0
        self._thread = threading.Thread(target=self._run, name=f"mcu-{self.ref}", daemon=True)
        self._blocked.clear()
        self._thread.start()
        self._blocked.wait(timeout=10)
        self._blocked.clear()

    def advance(self, t: float):
        """Run the program up to simulation time t (it stops at the first wake-up after t)."""
        if self._thread is None or self.wake == float("inf"):
            self.t = max(self.t, t)
            return
        self.t_target = t
        self._spins = 0
        if self.wake <= t:
            self._go.set()
            if not self._blocked.wait(timeout=8):
                self.error = "The program stopped responding (an endless loop without delay?)"
                self.stop()
            self._blocked.clear()

    def stop(self):
        self._stop = True
        self._go.set()

    # --------------------------------------------------- electrical view
    def drive(self, pin: str, t: float) -> tuple[str, float]:
        """('out', volts) | ('pullup', VCC) | ('in', 0)."""
        mode = self.mode.get(pin, "INPUT")
        if pin in self.tone and mode == "OUTPUT":
            f = self.tone[pin]
            return "out", VCC if (t * f) % 1.0 < 0.5 else 0.0
        if mode == "OUTPUT":
            if pin in self.pwm and self.pwm_mode == "real":
                return "out", VCC if (t * 490.0) % 1.0 < self.pwm[pin] else 0.0
            return "out", self.level.get(pin, 0.0)
        if mode == "INPUT_PULLUP":
            return "pullup", VCC
        return "in", 0.0
