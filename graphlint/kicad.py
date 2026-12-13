"""Circuits: a KiCad netlist reader and rules for mistakes that ERC misses.

KiCad's own ERC checks pin types. These rules look for design-intent mistakes
that show up in AI-generated schematics (see HWE-Bench, arXiv:2603.18102):
UART TX wired to TX, a pin used for a role it doesn't have, a chip with no
decoupling capacitor, I2C with no pull-ups, an LED with no resistor.
"""

import re

from .findings import Finding
from .graph import Graph, Node

GROUND = re.compile(r"^(GND[A-Z]?|[ADP]GND|VSS[A-Z]?|0V|EARTH|GND_\w+)$", re.I)
SUPPLY = re.compile(r"^(\+?\d+V\d*|\+?\d+V\d+|V(CC|DD|IN|BAT|BUS|SYS|REF)\w*|[AD]VDD\w*|\+\w+|3V3|1V8|5V0?)$", re.I)
DRIVERS = {"output", "power_out"}
ROLES = ("SDA", "SCL", "MOSI", "MISO", "SCK", "TX", "RX", "CS")


# ---------- S-expressions ----------

TOKEN = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))')


def sexpr(text):
    stack, cur = [], []
    pos = 0
    text = text.strip()
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m or m.end() == pos:
            if text[pos:].strip() == "":
                break
            raise ValueError(f"cannot parse netlist near: {text[pos:pos + 30]!r}")
        pos = m.end()
        if m.group(1):
            stack.append(cur)
            cur = []
        elif m.group(2):
            if not stack:
                raise ValueError("unbalanced ')' in netlist")
            done, cur = cur, stack.pop()
            cur.append(done)
        elif m.group(3) is not None:
            cur.append(bytes(m.group(3), "utf-8").decode("unicode_escape"))
        else:
            cur.append(m.group(4))
    if stack:
        raise ValueError("unbalanced '(' in netlist")
    return cur[0] if len(cur) == 1 else cur


def _find(node, key):
    return [x for x in node if isinstance(x, list) and x and x[0] == key]


def _val(node, key, default=""):
    hits = _find(node, key)
    return hits[0][1] if hits and len(hits[0]) > 1 else default


def net_name(raw):
    name = raw.rsplit("/", 1)[-1] if raw.startswith("/") else raw
    return name or raw


def parse(text):
    tree = sexpr(text)
    if not tree or tree[0] != "export":
        raise ValueError("not a KiCad netlist (expected (export ...))")
    g = Graph()
    pinfo = {}
    for libparts in _find(tree, "libparts"):
        for lp in _find(libparts, "libpart"):
            key = (_val(lp, "lib"), _val(lp, "part"))
            for pins in _find(lp, "pins"):
                for p in _find(pins, "pin"):
                    pinfo[(key, _val(p, "num"))] = (_val(p, "name"), _val(p, "type"))
    parts = {}
    for comps in _find(tree, "components"):
        for c in _find(comps, "comp"):
            ref = _val(c, "ref")
            src = _find(c, "libsource")
            key = (_val(src[0], "lib"), _val(src[0], "part")) if src else ("", "")
            parts[ref] = key
            g.add(Node("C:" + ref, "component", _val(c, "value"), ref,
                       {"footprint": _val(c, "footprint"), "part": key[1]}))
    for nets in _find(tree, "nets"):
        for n in _find(nets, "net"):
            name = net_name(_val(n, "name"))
            nid = "N:" + _val(n, "code", name)
            g.add(Node(nid, "net", "", name))
            for node in _find(n, "node"):
                ref, pin = _val(node, "ref"), _val(node, "pin")
                if "C:" + ref not in g.nodes:
                    continue
                lib_name, lib_type = pinfo.get((parts.get(ref), pin), ("", ""))
                g.connect("C:" + ref, nid, "pin", pin=pin,
                          function=_val(node, "pinfunction", lib_name),
                          type=_val(node, "pintype", lib_type))
    return g


def read(path):
    with open(path, encoding="utf-8") as f:
        return parse(f.read())


# ---------- rules ----------

def _pins(g, net_id):
    return [(g.nodes[e.a], e.attrs) for e, _ in g.edges_of(net_id, "in", {"pin"})]


def _nets_of(g, comp_id):
    return [(g.nodes[nid], e.attrs) for e, nid in g.edges_of(comp_id, "out", {"pin"})]


def _is(comp, prefix):
    return re.match(prefix + r"\d", comp.label or "") is not None


def _roles(text):
    words = set(re.split(r"[^A-Z0-9]+", (text or "").upper()))
    found = set()
    for r in ROLES:
        if r in words or any(w.endswith("_" + r) or w.startswith(r) and w[len(r):].isdigit()
                             for w in words):
            found.add(r)
    if {"TXD"} & words:
        found.add("TX")
    if {"RXD"} & words:
        found.add("RX")
    if {"SCLK", "CLK"} & words and "SCL" not in found:
        found.add("SCK")
    if {"SDI", "COPI"} & words:
        found.add("MOSI")
    if {"SDO", "CIPO"} & words:
        found.add("MISO")
    if {"NSS", "SS", "CSN", "NCS"} & words:
        found.add("CS")
    return found


def single_pin_nets(g, rule):
    for net in g.nodes.values():
        if net.kind != "net":
            continue
        pins = _pins(g, net.id)
        if net.name.lower().startswith("unconnected-"):
            continue
        if len(pins) == 1 and "no_connect" not in pins[0][1].get("type", ""):
            comp, a = pins[0]
            yield [net.name], (f"net {net.name} reaches only {comp.label} pin {a['pin']}"
                               f"{' (' + a['function'] + ')' if a.get('function') else ''}")


def driver_conflicts(g, rule):
    for net in g.nodes.values():
        if net.kind != "net":
            continue
        drivers = [(c, a) for c, a in _pins(g, net.id) if a.get("type") in DRIVERS]
        if len(drivers) > 1:
            who = ", ".join(f"{c.label}.{a['pin']}" for c, a in drivers)
            yield [net.name], f"net {net.name} is driven by {len(drivers)} outputs ({who})"


def uart_crossing(g, rule):
    for net in g.nodes.values():
        if net.kind != "net":
            continue
        tx = [(c, a) for c, a in _pins(g, net.id)
              if "TX" in _roles(a.get("function")) and "RX" not in _roles(a.get("function"))]
        if len({c.id for c, _ in tx}) > 1:
            who = " and ".join(f"{c.label} {a['function']}" for c, a in tx)
            yield [net.name], f"net {net.name} joins two transmit pins ({who}); TX should go to RX"
        rx = [(c, a) for c, a in _pins(g, net.id)
              if "RX" in _roles(a.get("function")) and "TX" not in _roles(a.get("function"))]
        if len({c.id for c, _ in rx}) > 1 and not tx:
            who = " and ".join(f"{c.label} {a['function']}" for c, a in rx)
            yield [net.name], f"net {net.name} joins two receive pins ({who}) and nothing drives it"


def pin_role_mismatch(g, rule):
    for net in g.nodes.values():
        if net.kind != "net":
            continue
        want = _roles(net.name) - {"CS"}
        if len(want) != 1:
            continue
        role = next(iter(want))
        for comp, a in _pins(g, net.id):
            fn = a.get("function") or ""
            have = _roles(fn)
            if not _is(comp, "U") or not fn or not have:
                continue
            ok = role in have or (role in ("TX", "RX") and {"TX", "RX"} & have)
            if not ok:
                yield ([net.name, comp.label],
                       f"net {net.name} uses {comp.label} pin {a['pin']} ({fn}), "
                       f"which has no {role} function")


def missing_decoupling(g, rule):
    for comp in g.nodes.values():
        if comp.kind != "component" or not _is(comp, "U"):
            continue
        for net, a in _nets_of(g, comp.id):
            if a.get("type") != "power_in" or GROUND.match(net.name):
                continue
            caps = []
            for other, _ in _pins(g, net.id):
                if _is(other, "C") and any(GROUND.match(n.name) for n, _ in _nets_of(g, other.id)):
                    caps.append(other)
            if not caps:
                yield ([comp.label, net.name],
                       f"{comp.label} supply pin {a['pin']} ({a.get('function') or net.name}) "
                       f"has no capacitor to ground on {net.name}")
                break


def i2c_pullups(g, rule):
    for net in g.nodes.values():
        if net.kind != "net" or not ({"SDA", "SCL"} & _roles(net.name)):
            continue
        pulled = False
        for comp, _ in _pins(g, net.id):
            if _is(comp, "R") and any(SUPPLY.match(n.name) for n, _ in _nets_of(g, comp.id)):
                pulled = True
        if not pulled:
            yield [net.name], f"I2C line {net.name} has no pull-up resistor to a supply"


def led_resistor(g, rule):
    for comp in g.nodes.values():
        if comp.kind != "component" or not _is(comp, "D"):
            continue
        if "LED" not in (comp.type + comp.attrs.get("part", "")).upper():
            continue
        limited = any(_is(other, "R") for net, _ in _nets_of(g, comp.id)
                      if not GROUND.match(net.name) and not SUPPLY.match(net.name)
                      for other, _ in _pins(g, net.id) if other.id != comp.id)
        if not limited:
            yield [comp.label], f"{comp.label} ({comp.type}) has no series resistor"


def floating_reset(g, rule):
    for comp in g.nodes.values():
        if comp.kind != "component" or not _is(comp, "U"):
            continue
        for net, a in _nets_of(g, comp.id):
            fn = (a.get("function") or "").upper()
            if not re.search(r"(^|[^A-Z])(N?RST|N?RESET|EN|CHIP_EN)([^A-Z]|$)", fn):
                continue
            others = [c for c, _ in _pins(g, net.id) if c.id != comp.id]
            if not any(_is(c, "R") for c in others) and not SUPPLY.match(net.name):
                yield ([comp.label, net.name],
                       f"{comp.label} {a.get('function')} on {net.name} has no pull resistor, "
                       f"so it can float")


CHECKS = {
    "single-pin-net": (single_pin_nets, "warning", "Connect the pin or mark it no-connect"),
    "driver-conflict": (driver_conflicts, "error", "Leave one output driving the net"),
    "uart-tx-to-tx": (uart_crossing, "error", "Cross the lines: TX to RX and RX to TX"),
    "pin-role-mismatch": (pin_role_mismatch, "error",
                          "Move the net to a pin that has this function, or rename the net"),
    "missing-decoupling": (missing_decoupling, "warning",
                           "Place a 100 nF capacitor from the supply pin to ground"),
    "i2c-pullup": (i2c_pullups, "warning", "Add a pull-up (2.2 to 10 kOhm) to the I/O supply"),
    "led-series-resistor": (led_resistor, "warning", "Add a current-limiting resistor in series"),
    "floating-reset": (floating_reset, "warning", "Add a pull-up resistor (and usually a small capacitor)"),
}


def run(g, enabled=None, severities=None):
    out = []
    for rid, (fn, sev, fix) in CHECKS.items():
        if enabled is not None and rid not in enabled:
            continue
        for nodes, msg in fn(g, None):
            out.append(Finding(rid, (severities or {}).get(rid, sev), msg, nodes, fix))
    return out


ABOUT = {
    "single-pin-net": "A net that reaches only one pin",
    "driver-conflict": "Two outputs driving the same net",
    "uart-tx-to-tx": "UART transmit wired to transmit, or receive to receive",
    "pin-role-mismatch": "A net named for a bus role on a pin without that role",
    "missing-decoupling": "A chip supply pin with no capacitor to ground",
    "i2c-pullup": "An I2C line with no pull-up resistor",
    "led-series-resistor": "An LED with no current-limiting resistor",
    "floating-reset": "A reset or enable pin with no pull resistor",
}


def rules_info():
    return [{"id": rid, "severity": sev, "message": ABOUT[rid]}
            for rid, (_fn, sev, _fix) in CHECKS.items()]
