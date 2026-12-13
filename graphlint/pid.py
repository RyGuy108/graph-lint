"""P&IDs: a reader for a subset of DEXPI (Proteus XML) and default plant rules.

Supported elements: Equipment (with Nozzle children), PipingComponent,
ProcessInstrumentationFunction, Connection (FromID/ToID) and Association
(ItemID). Nozzles are folded into their equipment, so a pipe from TK-1's
outlet nozzle is a pipe from TK-1. Tags come from a GenericAttribute whose
Name contains "TagName", falling back to the element's ID.

Default rules follow examples in Schulze Balhorn et al., "Rule-Based
Autocorrection of P&IDs on Graphs" (arXiv:2502.18493, 2025).
"""

import xml.etree.ElementTree as ET

from .graph import Graph, Node

PIPING = {"PipingComponent", "PipingNetworkSegmentItem"}


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _tag(el):
    for ga in el.iter():
        if _local(ga.tag) == "GenericAttribute" and "TagName" in (ga.get("Name") or ""):
            if ga.get("Value"):
                return ga.get("Value")
    return el.get("TagName") or el.get("ID")


def parse(xml_text):
    root = ET.fromstring(xml_text)
    g = Graph()
    alias = {}
    for el in root.iter():
        name = _local(el.tag)
        eid = el.get("ID")
        if not eid:
            continue
        cls = el.get("ComponentClass") or name
        if name == "Equipment":
            g.add(Node(eid, "equipment", cls, _tag(el)))
            for child in el.iter():
                if _local(child.tag) == "Nozzle" and child.get("ID"):
                    alias[child.get("ID")] = eid
        elif name in PIPING:
            g.add(Node(eid, "piping", cls, _tag(el)))
        elif name in ("ProcessInstrumentationFunction", "ProcessSignalGeneratingFunction"):
            cat = ""
            for ga in el.iter():
                if _local(ga.tag) == "GenericAttribute" and "Category" in (ga.get("Name") or ""):
                    cat = ga.get("Value") or ""
            g.add(Node(eid, "instrument", cls, _tag(el), {"category": cat}))
    resolve = lambda i: alias.get(i, i)
    for el in root.iter():
        name = _local(el.tag)
        if name == "Connection" and el.get("FromID") and el.get("ToID"):
            a, b = resolve(el.get("FromID")), resolve(el.get("ToID"))
            if a in g.nodes and b in g.nodes:
                g.connect(a, b, "process")
        elif name in ("ProcessInstrumentationFunction", "ProcessSignalGeneratingFunction"):
            for assoc in el:
                if _local(assoc.tag) == "Association" and assoc.get("ItemID"):
                    target = resolve(assoc.get("ItemID"))
                    if target in g.nodes and el.get("ID") in g.nodes:
                        g.connect(el.get("ID"), target, "signal")
    return g


def read(path):
    with open(path, encoding="utf-8") as f:
        return parse(f.read())


PUMP = {"kind": "equipment", "type": ".*Pump.*"}
VESSEL = {"kind": "equipment", "type": ".*(Vessel|Tank|Drum|Column).*"}
LINE = {"kind": "piping"}
BLOCK = {"type": "(Gate|Ball|Butterfly|Plug)Valve"}

DEFAULT_RULES = [
    {"id": "pump-suction-block-valve", "severity": "error",
     "message": "{name} has no block valve on its suction side",
     "fix": "Add a gate or ball valve upstream of {name} so it can be isolated",
     "select": PUMP,
     "require": [{"direction": "upstream", "find": BLOCK, "within": 5, "through": LINE,
                  "edges": ["process"]}]},
    {"id": "pump-discharge-block-valve", "severity": "error",
     "message": "{name} has no block valve on its discharge side",
     "fix": "Add a gate or ball valve downstream of {name}",
     "select": PUMP,
     "require": [{"direction": "downstream", "find": BLOCK, "within": 5, "through": LINE,
                  "edges": ["process"]}]},
    {"id": "pump-discharge-check-valve", "severity": "error",
     "message": "{name} has no check valve on its discharge, so flow can run back through it",
     "fix": "Add a check valve between {name} and its discharge block valve",
     "select": PUMP,
     "require": [{"direction": "downstream", "find": {"type": ".*CheckValve"}, "within": 5,
                  "through": LINE, "edges": ["process"]}]},
    {"id": "pump-suction-strainer", "severity": "warning",
     "message": "{name} has no strainer on its suction side",
     "fix": "Add a strainer upstream of {name}",
     "select": PUMP,
     "require": [{"direction": "upstream", "find": {"type": ".*Strainer.*"}, "within": 5,
                  "through": LINE, "edges": ["process"]}]},
    {"id": "vessel-level-instrument", "severity": "warning",
     "message": "{name} has no level measurement",
     "fix": "Add a level transmitter or gauge on {name}",
     "select": VESSEL,
     "require": [{"direction": "any", "find": {"kind": "instrument", "attrs": {"category": "^L"}},
                  "within": 1, "edges": ["signal"]}]},
    {"id": "vessel-pressure-relief", "severity": "warning",
     "message": "{name} has no pressure relief device",
     "fix": "Add a safety or relief valve on {name}",
     "select": {"kind": "equipment", "type": ".*(Vessel|Drum|Column).*"},
     "require": [{"direction": "any", "find": {"type": ".*(Safety|Relief).*Valve.*"}, "within": 2,
                  "through": LINE, "edges": ["process"]}]},
    {"id": "dangling-line", "severity": "warning",
     "message": "{name} is connected on one side only",
     "fix": "Connect both ends of {name}, or add an end cap or blind",
     "select": {"kind": "piping", "type": "(?!.*(Safety|Relief|Vent|Drain|Cap|Blind)).*"},
     "require": [{"direction": "upstream", "within": 1, "edges": ["process"],
                  "message": "{name} has nothing upstream of it"},
                 {"direction": "downstream", "within": 1, "edges": ["process"],
                  "message": "{name} has nothing downstream of it"}]},
]
